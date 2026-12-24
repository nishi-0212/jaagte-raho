"""Postgres side of a check: record the result, and any alert it causes, atomically."""

import logging
from datetime import datetime, timedelta

import asyncpg

from .checker import Result
from .decide import Event, State, Status, step

log = logging.getLogger("jaagte.store")


async def load_site(pool: asyncpg.Pool, site_id: int) -> asyncpg.Record | None:
    return await pool.fetchrow(
        "SELECT id, url, interval_seconds, timeout_seconds, seq, "
        "owner IS NOT NULL AS visitor FROM sites "
        "WHERE id = $1 AND enabled",
        site_id,
    )


async def record(
    pool: asyncpg.Pool, site_id: int, seq: int, result: Result, channels: list[str]
) -> bool:
    """Save one result. Returns False if it was discarded as out of date.

    `seq` is the site's number as read before the check began. If it has moved, another
    worker already recorded an overlapping check (or the site was edited), and counting
    this one too could turn a single blip into "several failures in a row".
    """
    async with pool.acquire() as conn, conn.transaction():
        site = await conn.fetchrow("SELECT * FROM sites WHERE id = $1 FOR UPDATE", site_id)
        if site is None or not site["enabled"] or site["seq"] != seq:
            return False

        # The database clock, read while holding the lock, so times never run backwards.
        now: datetime = await conn.fetchval("SELECT clock_timestamp()")
        checked_at = now - timedelta(milliseconds=result.latency_ms)

        before = State(Status(site["status"]), site["streak"])
        after, event = step(
            before,
            result.ok,
            fail_threshold=site["fail_threshold"],
            recover_threshold=site["recover_threshold"],
        )
        # An outage starts at its first failed check, not when we became sure of it.
        streak_began = site["streak_started_at"] if before.streak else checked_at

        await conn.execute(
            "UPDATE sites SET status = $2, streak = $3, streak_started_at = $4, "
            "last_checked_at = $5, seq = seq + 1 WHERE id = $1",
            site_id,
            after.status,
            after.streak,
            streak_began if after.streak else None,
            checked_at,
        )
        await conn.execute(
            "INSERT INTO checks (site_id, checked_at, ok, status_code, latency_ms, error) "
            "VALUES ($1, $2, $3, $4, $5, $6)",
            site_id,
            checked_at,
            result.ok,
            result.status_code,
            result.latency_ms,
            result.error,
        )
        await conn.execute(
            "INSERT INTO daily_stats (site_id, day, good, total) "
            "VALUES ($1, ($2::timestamptz AT TIME ZONE 'UTC')::date, $3, 1) "
            "ON CONFLICT (site_id, day) DO UPDATE "
            "SET good = daily_stats.good + excluded.good, total = daily_stats.total + 1",
            site_id,
            checked_at,
            int(result.ok),
        )
        if event:
            # Visitors read about their sites on the page. The owner is not woken for them.
            channels = [] if site["owner"] else channels
            await _open_or_close_incident(conn, site, event, streak_began, result, channels)
    if event:
        log.info("site %s: %s", site_id, event.name)
    return True


async def next_check_in(pool: asyncpg.Pool, site_id: int) -> int | None:
    """Usually the interval. While in doubt, no more than a minute, to be sure sooner."""
    return await pool.fetchval(
        "SELECT CASE WHEN streak > 0 THEN least(interval_seconds, 60) ELSE interval_seconds END "
        "FROM sites WHERE id = $1",
        site_id,
    )


async def _open_or_close_incident(
    conn: asyncpg.Connection,
    site: asyncpg.Record,
    event: Event,
    at: datetime,
    result: Result,
    channels: list[str],
) -> None:
    name, url = site["name"], site["url"]
    if event is Event.WENT_DOWN:
        incident_id = await conn.fetchval(
            "INSERT INTO incidents (site_id, started_at, cause) VALUES ($1, $2, $3) RETURNING id",
            site["id"],
            at,
            result.error,
        )
        subject = f"DOWN: {name}"
        body = (
            f"{name} is down.\n{url}\n\n"
            f"Failing since {_utc(at)}. Failed checks in a row: {site['fail_threshold']}.\n"
            f"Latest problem: {result.error}"
        )
    else:
        incident = await conn.fetchrow(
            "UPDATE incidents SET ended_at = $2, end_reason = 'recovered' "
            "WHERE site_id = $1 AND ended_at IS NULL RETURNING id, started_at",
            site["id"],
            at,
        )
        incident_id = incident["id"]
        subject = f"BACK UP: {name}"
        body = (
            f"{name} is back up.\n{url}\n\n"
            f"Down from {_utc(incident['started_at'])} to {_utc(at)} "
            f"({describe_duration(at - incident['started_at'])})."
        )
    await conn.executemany(
        "INSERT INTO alerts (incident_id, kind, channel, subject, body) "
        "VALUES ($1, $2, $3, $4, $5)",
        [(incident_id, event.value, channel, subject, body) for channel in channels],
    )


async def forget_expired(pool: asyncpg.Pool) -> None:
    await pool.execute("DELETE FROM sites WHERE expires_at < now()")


async def prune_checks(pool: asyncpg.Pool, keep_days: int) -> None:
    """Delete old raw checks in small batches. Daily totals and incidents stay."""
    while True:
        deleted = await pool.execute(
            "DELETE FROM checks WHERE id IN (SELECT id FROM checks "
            "WHERE checked_at < now() - make_interval(days => $1) LIMIT 5000)",
            keep_days,
        )
        if deleted == "DELETE 0":
            return


def _utc(at: datetime) -> str:
    return at.strftime("%d %b %Y %H:%M:%S UTC")


def describe_duration(length: timedelta) -> str:
    seconds = max(0, int(length.total_seconds()))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, seconds = divmod(rest, 60)
    parts = [(days, "d"), (hours, "h"), (minutes, "m"), (seconds, "s")]
    while len(parts) > 1 and parts[0][0] == 0:
        parts.pop(0)
    # The largest unit and the one below it: "2h 5m", never "2h 4s".
    return " ".join(f"{n}{unit}" for n, unit in parts[:2] if n) or "0s"
