"""Lets anyone watch a few sites from the home page, without an account.

A visitor is a random cookie. The database holds only its hash. Limits are kept in memory
where losing them does no harm, and in the database where they must hold.
"""

import hashlib
import secrets
import time
from collections import defaultdict, deque
from urllib.parse import urlsplit

import asyncpg

from .guard import PORTS, NotAllowed, public_address

COOKIE = "jaagte_visitor"
SITES_PER_VISITOR = 5
SITES_IN_TOTAL = 200
KEEP_DAYS = 7
INTERVAL_SECONDS = 300
ADDS_PER_HOUR = 15  # by one address; everyone together gets ten times this
ADD_LOCK = 0x76697369


class Refused(Exception):
    """The message is shown to the visitor."""


def new_cookie() -> str:
    return secrets.token_urlsafe(24)


def owner_of(cookie: str | None) -> str | None:
    return hashlib.sha256(cookie.encode()).hexdigest() if cookie else None


class RateLimit:
    def __init__(self, per_hour: int) -> None:
        self._per_hour = per_hour
        self._seen: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, who: str) -> bool:
        now = time.monotonic()
        for key in [k for k, times in self._seen.items() if now - times[-1] > 3600]:
            del self._seen[key]
        everyone, mine = self._seen["*"], self._seen[who]
        for times in (everyone, mine):
            while times and now - times[0] > 3600:
                times.popleft()
        allowed = len(mine) < self._per_hour and len(everyone) < self._per_hour * 10
        if allowed:
            mine.append(now)
            everyone.append(now)
        for key in (who, "*"):
            if not self._seen[key]:
                del self._seen[key]
        return allowed


async def clean_address(typed: str, own_hosts: set[str]) -> str:
    """Turn what was typed into an address that may be watched, or say why not."""
    typed = typed.strip()
    unclear = Refused("That does not look like a website address.")
    if any(c.isspace() or not c.isprintable() for c in typed):
        raise unclear
    if "://" not in typed:
        typed = "https://" + typed
    try:
        parts = urlsplit(typed)
        host = (parts.hostname or "").rstrip(".").encode("idna").decode()
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise unclear from None
    if parts.scheme not in ("http", "https") or "." not in host:
        raise unclear
    if parts.username or parts.password:
        raise Refused("Please leave out the username and password.")
    if host in own_hosts:
        raise Refused("A watchman cannot watch himself. Try another site.")
    if port not in PORTS:
        raise Refused("Only ordinary web addresses can be watched here.")
    try:
        await public_address(host, port)
    except NotAllowed:
        raise Refused("Only public websites can be watched here.") from None
    except OSError:
        raise Refused("We could not find that website. Check the spelling.") from None
    default = 443 if parts.scheme == "https" else 80
    place = host if port == default else f"{host}:{port}"
    query = f"?{parts.query}" if parts.query else ""
    return f"{parts.scheme}://{place}{parts.path or '/'}{query}"


async def add(pool: asyncpg.Pool, owner: str, url: str) -> int:
    async with pool.acquire() as conn, conn.transaction():
        # One at a time, so that two quick clicks cannot both slip under a limit.
        await conn.execute("SELECT pg_advisory_xact_lock($1)", ADD_LOCK)
        mine = await conn.fetch("SELECT id, url FROM sites WHERE owner = $1", owner)
        for site in mine:
            if site["url"] == url:
                return site["id"]
        if len(mine) >= SITES_PER_VISITOR:
            raise Refused(f"You can watch {SITES_PER_VISITOR} sites. Remove one to add another.")
        total = await conn.fetchval("SELECT count(*) FROM sites WHERE owner IS NOT NULL")
        if total >= SITES_IN_TOTAL:
            raise Refused("The watchman has his hands full. Please try again tomorrow.")
        host = urlsplit(url).hostname or url
        return await conn.fetchval(
            "INSERT INTO sites (name, url, interval_seconds, timeout_seconds, owner, expires_at) "
            "VALUES ($1, $2, $3, 10, $4, now() + make_interval(days => $5)) RETURNING id",
            host.removeprefix("www.")[:100],
            url,
            INTERVAL_SECONDS,
            owner,
            KEEP_DAYS,
        )


async def remove(pool: asyncpg.Pool, owner: str | None, site_id: int) -> bool:
    done = await pool.execute("DELETE FROM sites WHERE id = $1 AND owner = $2", site_id, owner)
    return done != "DELETE 0"


async def still_here(pool: asyncpg.Pool, owner: str) -> None:
    """A visit keeps the list alive. Written at most once a day per site."""
    await pool.execute(
        "UPDATE sites SET expires_at = now() + make_interval(days => $2) "
        "WHERE owner = $1 AND expires_at < now() + make_interval(days => $2 - 1)",
        owner,
        KEEP_DAYS,
    )
