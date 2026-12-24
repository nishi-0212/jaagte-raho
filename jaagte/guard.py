"""Keeps addresses typed by strangers away from anything that is not the public web.

The check happens at the moment of connecting, on the address actually used. Checking only
the typed address would miss redirects and names that later point somewhere else.
"""

import asyncio
import ipaddress
import socket
from collections.abc import Iterable

import httpcore
import httpx

PORTS = (80, 443)
NAT64 = ipaddress.ip_network("64:ff9b::/96")  # can wrap a private IPv4 address


class NotAllowed(Exception):
    pass


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.partition("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        if ip in NAT64 or ip.sixtofour or ip.teredo:
            return False
        ip = ip.ipv4_mapped or ip
    return ip.is_global and not ip.is_multicast


async def public_address(host: str, port: int) -> str:
    """Look a name up once and return an address that is safe to connect to."""
    loop = asyncio.get_running_loop()
    found = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = [str(entry[4][0]) for entry in found]
    if not addresses or not all(is_public(a) for a in addresses):
        raise NotAllowed(host)
    # Free hosts often lack IPv6, so prefer IPv4 when there is a choice.
    return min(addresses, key=lambda a: ":" in a)


class _GuardedBackend(httpcore.AsyncNetworkBackend):
    def __init__(self, blocked_hosts: Iterable[str]) -> None:
        self._real = httpcore.AnyIOBackend()
        self._blocked = {h.lower() for h in blocked_hosts}

    async def connect_tcp(  # the signature is httpcore's
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # noqa: ASYNC109
        local_address: str | None = None,
        socket_options: Iterable | None = None,
    ) -> httpcore.AsyncNetworkStream:
        if port not in PORTS or host.lower().rstrip(".") in self._blocked:
            raise httpcore.ConnectError("address not allowed")
        try:
            address = await public_address(host, port)
        except (NotAllowed, OSError, ValueError) as exc:
            raise httpcore.ConnectError("address not allowed") from exc
        return await self._real.connect_tcp(address, port, timeout, local_address, socket_options)

    async def sleep(self, seconds: float) -> None:
        await self._real.sleep(seconds)


class GuardedTransport(httpx.AsyncHTTPTransport):
    def __init__(self, concurrency: int, blocked_hosts: Iterable[str]) -> None:
        super().__init__()
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=httpx.create_ssl_context(),
            max_connections=concurrency,
            max_keepalive_connections=0,
            network_backend=_GuardedBackend(blocked_hosts),
        )
