"""Operator-only configuration for routing, place search and browser tile providers."""
from dataclasses import dataclass
from math import isfinite
import os
import re
from urllib.parse import urlsplit

PUBLIC_OSRM = "https://routing.openstreetmap.de/routed-car"
PUBLIC_SEARCH = "https://nominatim.openstreetmap.org"
OSM_TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
USGS_MAP = "https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer"
USGS_TILES = USGS_MAP + "/tile/{z}/{y}/{x}"
USGS_CREDIT = "USGS The National Map"
PUBLIC_HOSTS = {"routing.openstreetmap.de", "router.project-osrm.org", "nominatim.openstreetmap.org"}
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def origin(value):
    parsed = urlsplit(value)
    host = parsed.hostname
    if (not host or any(char.isspace() for char in value) or parsed.username is not None
            or parsed.query or parsed.fragment or not re.fullmatch(r"[A-Za-z0-9.\-:\[\]]+", parsed.netloc)
            or not (parsed.scheme == "https" or (parsed.scheme == "http" and host in LOOPBACK))):
        raise ValueError("Provider URLs require HTTPS or an explicit loopback HTTP endpoint without credentials")
    _ = parsed.port
    return f"{parsed.scheme}://{parsed.netloc}"


@dataclass(frozen=True)
class ProviderConfig:
    osrm_url: str = ""
    osrm_fallback_url: str = ""
    search_url: str = ""
    tile_url: str = ""
    tile_credit: str = "© OpenStreetMap contributors"
    tile_credit_url: str = "https://www.openstreetmap.org/copyright"
    profile: str = "driving"
    user_agent: str = "ProjectK/1.0 (+https://github.com/SathvikBolla/PROJECT-K-MYSQL)"
    connect_timeout: float = 3
    read_timeout: float = 8
    pace_seconds: float = 1.1
    concurrency: int = 1
    cache_entries: int = 24
    offline_fallback: bool = True

    def __post_init__(self):
        urls = (self.osrm_url, self.osrm_fallback_url, self.search_url, self.tile_url)
        for url in filter(None, urls):
            origin(url)
        if self.osrm_fallback_url and self.osrm_url:
            primary, secondary = (urlsplit(url).hostname for url in urls[:2])
            fossgis = {"routing.openstreetmap.de", "router.project-osrm.org"}
            if primary == secondary or {primary, secondary} <= fossgis:
                raise ValueError("Use an independent route provider for the secondary endpoint")
        if self.tile_url:
            if set(re.findall(r"\{([^{}]+)\}", self.tile_url)) != {"x", "y", "z"}:
                raise ValueError("Tiles must use an xyz template")
            if urlsplit(self.tile_url).hostname == "tile.openstreetmap.org" and self.tile_url != OSM_TILES:
                raise ValueError("Use the exact OSM Standard tile URL")
            origin(self.tile_credit_url)
            if not self.tile_credit.strip() or len(self.tile_credit) > 120:
                raise ValueError("Set the required tile attribution")
        if (not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", self.profile) or not self.user_agent.isascii()
                or not self.user_agent.strip() or any(ord(char) < 32 or ord(char) == 127 for char in self.user_agent)
                or not all(isfinite(t) and 0 < t <= 25 for t in (self.connect_timeout, self.read_timeout))
                or not isfinite(self.pace_seconds) or not 0 <= self.pace_seconds <= 60
                or not 1 <= self.concurrency <= 4 or not 1 <= self.cache_entries <= 48):
            raise ValueError("Invalid provider pacing, timeout, cache, profile or identification")
        if any(urlsplit(url).hostname in PUBLIC_HOSTS for url in urls[:3]) and (
                self.pace_seconds < 1 or self.concurrency != 1):
            raise ValueError("Public OSM providers require at most one start per second and one in-flight request")

    @property
    def tile_origin(self):
        return origin(self.tile_url) if self.tile_url else ""

    @classmethod
    def from_env(cls):
        tile_url = os.getenv("PK_TILE_URL", "")
        return cls(
            osrm_url=os.getenv("PK_OSRM_URL", "").rstrip("/"),
            osrm_fallback_url=os.getenv("PK_OSRM_FALLBACK_URL", "").rstrip("/"),
            search_url=os.getenv("PK_PLACE_SEARCH_URL", "").rstrip("/"),
            tile_url=tile_url,
            tile_credit=os.getenv("PK_TILE_CREDIT", USGS_CREDIT if tile_url == USGS_TILES else cls.tile_credit),
            tile_credit_url=os.getenv("PK_TILE_CREDIT_URL", USGS_MAP if tile_url == USGS_TILES else cls.tile_credit_url),
            profile=os.getenv("PK_OSRM_PROFILE", cls.profile),
            user_agent=os.getenv("PK_PROVIDER_USER_AGENT", cls.user_agent),
            connect_timeout=float(os.getenv("PK_PROVIDER_CONNECT_TIMEOUT", cls.connect_timeout)),
            read_timeout=float(os.getenv("PK_PROVIDER_READ_TIMEOUT", cls.read_timeout)),
            pace_seconds=float(os.getenv("PK_PROVIDER_PACE", cls.pace_seconds)),
            concurrency=int(os.getenv("PK_PROVIDER_CONCURRENCY", cls.concurrency)),
            cache_entries=int(os.getenv("PK_PROVIDER_CACHE_ENTRIES", cls.cache_entries)),
            offline_fallback=os.getenv("PK_OFFLINE_FALLBACK", "1") == "1",
        )
