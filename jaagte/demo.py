"""The "try it" part of the public page: visitors break a website and watch what happens.

Nothing here is acted out. The fake website really fails, the ordinary workers really
check it, and the story is read back from the checks and alerts they recorded.
"""

from datetime import datetime, timedelta
from typing import Any

import asyncpg

from .decide import Event, State, Status, step
from .fakesite import FakeSite

FAILS, RECOVERS = 3, 2
# Each run ends by itself, so nobody can leave the demo site broken.
RUNS = {
    "blip": {"failures": FAILS - 1, "checks": FAILS},
    "outage": {"failures": FAILS + 2, "checks": FAILS + 2 + RECOVERS},
}


class Demo:
    def __init__(self, pool: asyncpg.Pool, site: FakeSite, site_id: int, interval: int) -> None:
        self._pool = pool
        self._site = site
        self.site_id = site_id
        self._interval = interval
        self._kind: str | None = None
        self._started: datetime | None = None

    @classmethod
    async def open(cls, pool: asyncpg.Pool, interval: int) -> "Demo":
        site = FakeSite()
        url = await site.start()
        site_id = await pool.fetchval(
            "INSERT INTO sites (name, url, interval_seconds, timeout_seconds, fail_threshold, "
            "recover_threshold, is_demo) VALUES ('Demo site', $1, $2, 2, $3, $4, true) "
            "ON CONFLICT (is_demo) WHERE is_demo DO UPDATE SET url = excluded.url, "
            "interval_seconds = excluded.interval_seconds, seq = sites.seq + 1 RETURNING id",
            url,
            interval,
            FAILS,
            RECOVERS,
        )
        return cls(pool, site, site_id, interval)

    async def close(self) -> None:
        await self._site.stop()

    async def start(self, kind: str) -> bool:
        """Begin a run. Returns False if one is still going."""
        if (await self.story())["running"]:
            return False
        self._started = await self._pool.fetchval("SELECT now()")
        self._kind = kind
        self._site.script.clear()
        self._site.script.extend(["error"] * RUNS[kind]["failures"])
        return True

    async def story(self) -> dict[str, Any]:
        if self._kind is None:
            return {"running": False, "steps": []}
        checks = await self._pool.fetch(
            "SELECT ok FROM checks WHERE site_id = $1 AND checked_at >= $2 ORDER BY id LIMIT 50",
            self.site_id,
            self._started,
        )
        sent = await self._pool.fetch(
            "SELECT a.kind, a.subject FROM alerts a JOIN incidents i ON i.id = a.incident_id "
            "WHERE i.site_id = $1 AND a.created_at >= $2 AND a.status = 'sent' ORDER BY a.id",
            self.site_id,
            self._started,
        )
        results = [c["ok"] for c in checks]
        while results and results[0]:  # good checks from before the trouble reached it
            results.pop(0)
        planned = RUNS[self._kind]["checks"]
        steps = tell(results[:planned], {a["kind"]: a["subject"] for a in sent})
        now = await self._pool.fetchval("SELECT now()")
        # If checks have stopped (the site is switched off, say), do not block the button.
        overdue = now - self._started > timedelta(seconds=(planned + 3) * self._interval + 10)
        alerts_due = 0 if self._kind == "blip" else 2
        done = len(results) >= planned and len(sent) >= alerts_due
        return {"running": not done and not overdue, "steps": steps}


def tell(results: list[bool], alerts: dict[str, str]) -> list[dict[str, str]]:
    """Put recorded checks into words, using the same rule the workers use."""
    steps = []
    state = State(Status.UP)

    def say(tone: str, text: str) -> None:
        steps.append({"tone": tone, "text": text})

    def alert(event: Event) -> None:
        if event.value in alerts:
            say("alert", f"Alert raised: {alerts[event.value]}")

    for ok in results:
        before = state
        state, event = step(state, ok, fail_threshold=FAILS, recover_threshold=RECOVERS)
        if event is Event.WENT_DOWN:
            say("bad", f"Check failed, {FAILS} of {FAILS}. This is a real outage.")
            alert(event)
        elif event is Event.RECOVERED:
            say("good", f"Check passed, {RECOVERS} of {RECOVERS}. It is back up.")
            alert(event)
        elif before.status is Status.DOWN and ok:
            say("good", f"Check passed, {state.streak} of {RECOVERS}. Waiting to be sure.")
        elif before.status is Status.DOWN:
            say("bad", "Still down. No second alert.")
        elif not ok:
            say("bad", f"Check failed, {state.streak} of {FAILS}. No alert yet.")
        elif before.streak:
            say("good", "Check passed. Only a blip, so no alert was sent.")
    return steps
