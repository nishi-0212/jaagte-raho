"""What the public may see: names, addresses, uptime and past outages."""

import math
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import asyncpg

WINDOWS = (7, 30)


def uptime_percent(good: int, total: int) -> float | None:
    """Rounded down, so 100% is only ever shown when every check passed."""
    return math.floor(good * 10000 / total) / 100 if total else None


def _public_url(url: str) -> str:
    parts = urlsplit(url)  # a query string might hold a key, so it is not shown
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


async def status_summary(pool: asyncpg.Pool) -> dict[str, Any]:
    async with (
        pool.acquire() as conn,
        conn.transaction(isolation="repeatable_read", readonly=True),
    ):
        now = await conn.fetchval("SELECT now()")
        today: date = await conn.fetchval("SELECT (now() AT TIME ZONE 'UTC')::date")
        first_day = today - timedelta(days=max(WINDOWS) - 1)
        sites = await conn.fetch(
            "SELECT id, name, url, status, last_checked_at, is_demo, "
            # Several checks overdue means we do not know, and the page should say so.
            "coalesce(last_checked_at, created_at) < now() - make_interval(secs => "
            "3 * interval_seconds + timeout_seconds + 60) AS overdue "
            "FROM sites WHERE enabled ORDER BY name, id"
        )
        stats = await conn.fetch(
            "SELECT site_id, day, good, total FROM daily_stats WHERE day >= $1", first_day
        )
        incidents = await conn.fetch(
            "SELECT s.id AS site_id, s.name AS site, i.started_at, i.ended_at, "
            "i.end_reason, i.cause, "
            "coalesce(i.ended_at, now()) - i.started_at AS lasted "
            "FROM incidents i JOIN sites s ON s.id = i.site_id "
            "WHERE s.enabled AND coalesce(i.ended_at, now()) > now() - interval '30 days' "
            "ORDER BY i.started_at DESC LIMIT 200"
        )

    by_site: dict[int, dict[date, tuple[int, int]]] = {}
    for r in stats:
        by_site.setdefault(r["site_id"], {})[r["day"]] = (r["good"], r["total"])

    shown = []
    for site in sites:
        days = []
        for offset in range(max(WINDOWS)):
            day = first_day + timedelta(days=offset)
            good, total = by_site.get(site["id"], {}).get(day, (0, 0))
            days.append(
                {
                    "day": day,
                    "good": good,
                    "total": total,
                    "uptime": uptime_percent(good, total),
                }
            )
        shown.append(
            {
                "id": site["id"],
                "name": site["name"],
                "url": None if site["is_demo"] else _public_url(site["url"]),
                "is_demo": site["is_demo"],
                "status": "stale" if site["overdue"] else site["status"],
                "last_checked_at": site["last_checked_at"],
                "uptime": {
                    f"{n}d": uptime_percent(
                        sum(d["good"] for d in days[-n:]), sum(d["total"] for d in days[-n:])
                    )
                    for n in WINDOWS
                },
                "days": days,
            }
        )
    return {"generated_at": now, "sites": shown, "incidents": [dict(i) for i in incidents]}
