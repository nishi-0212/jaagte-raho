"""One check of one website."""

import asyncio
import ssl
import time
from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class Result:
    ok: bool
    latency_ms: int
    status_code: int | None = None
    error: str | None = None


def make_client(
    concurrency: int, transport: httpx.AsyncBaseTransport | None = None
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=transport,
        trust_env=transport is None,  # a proxy would go around a guarded transport
        # The whole check has one deadline (below), so httpx's per-read timeouts are off.
        timeout=None,
        follow_redirects=True,
        max_redirects=5,
        # A fresh connection each time: we want to notice when connecting is what broke.
        limits=httpx.Limits(max_connections=concurrency, max_keepalive_connections=0),
        headers={"User-Agent": "jaagte-raho/0.1 (uptime check)"},
    )


async def check(client: httpx.AsyncClient, url: str, timeout_seconds: float) -> Result:
    """GET the URL. Healthy means a final 2xx answer within the timeout.

    Only the headers are read, so a large page costs nothing. Errors are short fixed
    phrases: they are shown publicly, and exception text can contain internal details.
    """
    started = time.monotonic()
    status_code = None
    error = None
    try:
        async with asyncio.timeout(timeout_seconds):
            async with client.stream("GET", url) as response:
                status_code = response.status_code
        if not 200 <= status_code < 300:
            error = f"HTTP {status_code}"
    except TimeoutError:
        error = f"no answer within {timeout_seconds:g}s"
    except httpx.TooManyRedirects:
        error = "too many redirects"
    except httpx.ConnectError as exc:
        error = "TLS certificate problem" if _is_tls(exc) else "could not connect"
    except httpx.TransportError:
        error = "connection broke"
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, OSError):
        error = "invalid response or address"
    latency_ms = round((time.monotonic() - started) * 1000)
    return Result(error is None, latency_ms, status_code, error)


def _is_tls(exc: BaseException | None) -> bool:
    while exc is not None:
        if isinstance(exc, ssl.SSLError):
            return True
        exc = exc.__cause__ or exc.__context__
    return False
