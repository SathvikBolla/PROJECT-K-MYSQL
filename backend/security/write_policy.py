"""Request policy for Government dataset mutations."""
from dataclasses import dataclass
from ipaddress import ip_address, ip_network
from typing import Optional
from urllib.parse import urlsplit

from backend.services.revisions import ChangeActor

PRIVATE_RANGES = tuple(ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"))
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
FORWARDING_HEADERS = {"forwarded", "x-forwarded-for", "x-real-ip"}


@dataclass(frozen=True)
class WritePolicy:
    mode: str = "disabled"
    origin: str = ""
    networks: tuple = ()

    @classmethod
    def configure(cls, mode, origin, network_list, *, production):
        if mode == "disabled":
            return cls()
        if mode not in {"local-demo", "private-network", "editor-session"}:
            raise ValueError("Unsupported PK_WRITE_MODE")
        url = urlsplit(origin)
        try:
            host = url.hostname
            port = url.port
        except ValueError:
            raise ValueError("PK_WRITE_ORIGIN must be a single browser origin") from None
        if (not host or url.scheme not in {"http", "https"} or url.username is not None
                or url.path or url.query or url.fragment or origin != f"{url.scheme}://{url.netloc}"
                or any(char.isspace() for char in origin) or port == 0):
            raise ValueError("PK_WRITE_ORIGIN must be a single browser origin")
        if mode == "local-demo":
            if production or host not in {"localhost", "127.0.0.1", "::1"} or network_list:
                raise ValueError("Local-demo writes require a non-production loopback origin")
            return cls(mode, origin)
        if mode == "editor-session":
            if url.scheme != "https" or network_list:
                raise ValueError("Editor sessions require an HTTPS origin without trusted network shortcuts")
            return cls(mode, origin)
        networks = tuple(ip_network(cidr.strip()) for cidr in network_list.split(",") if cidr.strip())
        if (url.scheme != "https" or not networks
                or any(not any(net.version == parent.version and net.subnet_of(parent)
                               for parent in PRIVATE_RANGES) for net in networks)):
            raise ValueError("Private-network writes require an HTTPS origin and explicit private CIDRs")
        return cls(mode, origin, networks)

    def actor(self, request, *, capability=False) -> Optional[ChangeActor]:
        if self.mode == "editor-session":
            editor = getattr(request.app.state, "editor_auth", None)
            if editor is not None and editor.current(request, csrf=not capability) is not None:
                return ChangeActor.AUTHENTICATED_EDITOR
            return None
        origins = request.headers.getlist("origin")
        if capability and not origins and request.headers.get("sec-fetch-site") != "cross-site":
            origins = [f"{request.url.scheme}://{request.url.netloc}"]
        if (self.mode == "disabled" or request.client is None
                or origins != [self.origin]
                or FORWARDING_HEADERS.intersection(request.headers.keys())):
            return None
        try:
            peer = ip_address(request.client.host)
        except ValueError:
            return None
        if self.mode == "local-demo" and peer.is_loopback:
            return ChangeActor.ANONYMOUS_LOCAL_DEMO
        if self.mode == "private-network" and any(peer in network for network in self.networks):
            return ChangeActor.ANONYMOUS_PRIVATE_NETWORK
        return None
