"""Where a request comes from, and which requests the API answers at all.

- `local` environment: only requests made on this machine. The client address must be a loopback address, which holds
  even if the server is started on 0.0.0.0, and the Host header must be a loopback name, which stops web pages from
  reaching the local API through DNS rebinding.
- `staging`: only requests whose Host header is one of ASA_GOLF_ALLOWED_HOSTS. Authentication and authorization then
  apply to every route that serves data.

The client address used for rate limiting comes from X-Forwarded-For only when the direct peer is a trusted proxy
(ASA_GOLF_TRUSTED_PROXIES), and then from the right, so a client cannot choose its own address.
"""

from collections.abc import Iterable, Sequence
from ipaddress import IPv4Network, IPv6Network, ip_address, ip_network

IPNetwork = IPv4Network | IPv6Network
LOCAL_CLIENTS = frozenset({"127.0.0.1", "::1"})
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})


def host_name(host_header: str) -> str:
    """The Host header without its port, lower-cased: "127.0.0.1:8000" -> "127.0.0.1", "[::1]:8000" -> "[::1]"."""
    host = host_header.strip().lower()
    if host.startswith("["):
        return host[: host.find("]") + 1]
    return host.split(":", 1)[0]


def parse_networks(values: Iterable[str], name: str) -> tuple[IPNetwork, ...]:
    networks = []
    for value in values:
        try:
            networks.append(ip_network(value, strict=False))
        except ValueError:
            raise ValueError(f"{name} has an entry that is not an IP address or network") from None
    return tuple(networks)


def _is_trusted(address: str, networks: Sequence[IPNetwork]) -> bool:
    try:
        ip = ip_address(address)
    except ValueError:
        return False
    return any(ip in network for network in networks)


def client_address(peer: str | None, forwarded_for: Sequence[str], trusted: Sequence[IPNetwork]) -> str:
    """The client's address. Each trusted proxy appends the address it received the request from to X-Forwarded-For,
    so the first address from the right that is not a trusted proxy is the client. Anything to its left was sent by
    the client and is ignored."""
    if peer is None:
        return "unknown"
    if not trusted or not _is_trusted(peer, trusted):
        return peer
    hops = [hop.strip() for value in forwarded_for for hop in value.split(",") if hop.strip()]
    for hop in reversed(hops):
        try:
            ip_address(hop)
        except ValueError:
            return peer
        if not _is_trusted(hop, trusted):
            return hop
    return hops[0] if hops else peer
