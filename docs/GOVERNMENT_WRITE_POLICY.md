# Government write policy

Both portals and ordinary read endpoints are available directly. The write guard covers non-safe HTTP methods under `/api/v1/government`. It defaults to HTTP 403 and runs before a handler can change data. Read operations must remain side-effect free.

| Setting | Request boundary |
| --- | --- |
| `PK_WRITE_MODE=disabled` | Default for public and local deployment. Government mutation requests are denied. |
| `PK_WRITE_MODE=local-demo` | Non-production only. Bind Uvicorn to loopback with `--no-proxy-headers`. Set `PK_WRITE_ORIGIN` to the exact browser origin, such as `http://127.0.0.1:8019`. Each request needs a loopback TCP peer and that Origin header. |
| `PK_WRITE_MODE=private-network` | Use a separate private listener with a firewall or VPN, an exact HTTPS `PK_WRITE_ORIGIN`, and comma-separated narrow RFC 1918 or IPv6 ULA CIDRs in `PK_TRUSTED_WRITE_NETWORKS`. Each request needs an allowed TCP peer and that Origin header. Keep the public instance in `disabled` mode. |

The proxy-free peer address is the network control. The origin check prevents cross-origin browser submission. It identifies the requesting web origin, while the network deployment controls who can send requests. A proxy that concentrates public traffic onto an allowed source address defeats source-based isolation. Keep public proxies off the private writer network, preserve the real TCP peer, and keep Uvicorn proxy headers disabled. The guard rejects requests carrying forwarding address headers. Production HTTPS may terminate at a layer that preserves the client TCP address.

Allowed requests carry `anonymous_local_demo` or `anonymous_private_network` as an internal actor kind. A migration or import uses `system`. New writes use these values in the linked audit record and a null staff FK. Audit details do not attest to an official identity. The default app account has table-scoped SELECT grants and cannot modify records, locations, audits or the model. Configure a separately provisioned `PK_WRITER_USER` and `PK_WRITER_PASSWORD` only on an enabled instance. The writer can read the necessary tables, insert new records, and update only selected mutable columns. It can insert audit and revision records but cannot update or delete audit entries, and cannot hard-delete observations. The private deployment must grant these privileges to its dedicated MySQL identity, restrict the account to the trusted application source, and verify actual HTTPS and private ingress before enabling writes. Local automated verification uses simulated trusted/untrusted peers over the real MySQL writer path.

The local initializer provisions a separate reader and writer for `project_k_mysql_demo` and writes credentials to a mode-0600 ignored file. Follow the [README](../README.md#start-the-isolated-government-crud-demo). Public startup works without writer credentials.
