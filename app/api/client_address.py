"""The network address a request came from, for the limits on logging in and signing up.

Behind a host's proxy, the connection comes from the proxy, and the real address is in
`X-Forwarded-For`. Anyone can send that header with made-up entries, but each proxy adds
the address it saw at the **end**. So only the last `TRUSTED_PROXY_HOPS` entries can be
believed, and the client is the first of those. With 0 (development) the header is ignored.
"""

import ipaddress

from fastapi import Request

from app.config import get_settings


def client_address(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    hops = get_settings().trusted_proxy_hops
    if hops == 0:
        return _group(peer)
    header = ",".join(request.headers.getlist("x-forwarded-for"))
    entries = [entry.strip() for entry in header.split(",") if entry.strip()]
    return _group(entries[-hops] if len(entries) >= hops else peer)


def _group(address: str) -> str:
    """One IPv6 user usually holds a whole /64 block, so the block is what is counted."""
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return address[:64]
    if isinstance(parsed, ipaddress.IPv6Address):
        return str(ipaddress.ip_network(f"{parsed}/64", strict=False))
    return str(parsed)
