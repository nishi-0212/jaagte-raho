import asyncio
from datetime import timedelta

import pytest

from jaagte.checker import Result
from jaagte.store import describe_duration, load_site, record

GOOD = Result(True, 5, 200)
BAD = Result(False, 5, 500, "HTTP 500")


async def play(pool, site_id, results, channels=("email", "telegram")):
    for r in results:
        site = await load_site(pool, site_id)
        assert await record(pool, site_id, site["seq"], GOOD if r == "." else BAD, list(channels))


async def alerts(pool):
    rows = await pool.fetch("SELECT kind, channel FROM alerts ORDER BY id")
    return [(r["kind"], r["channel"]) for r in rows]


async def test_a_blip_is_kept_in_history_but_sends_nothing(pool, add_site):
    site_id = await add_site()
    await play(pool, site_id, ".xx.")
    assert await alerts(pool) == []
    assert await pool.fetchval("SELECT count(*) FROM checks WHERE NOT ok") == 2
    assert await pool.fetchval("SELECT count(*) FROM incidents") == 0


async def test_an_outage_queues_one_alert_each_way_per_channel(pool, add_site):
    await play(pool, await add_site(), ".xxxxx.x..")
    assert await alerts(pool) == [
        ("down", "email"),
        ("down", "telegram"),
        ("up", "email"),
        ("up", "telegram"),
    ]


async def test_outage_runs_from_first_failure_to_first_good_check(pool, add_site):
    site_id = await add_site()
    await play(pool, site_id, ".xxx..")
    times = [r[0] for r in await pool.fetch("SELECT checked_at FROM checks ORDER BY id")]
    incident = await pool.fetchrow("SELECT * FROM incidents")
    assert (incident["started_at"], incident["ended_at"]) == (times[1], times[4])


async def test_overlapping_checks_count_once(pool, add_site):
    """Twenty workers see the same failure at the same moment: still one failure."""
    site_id = await add_site(fail=3)
    for round_ in range(1, 4):
        site = await load_site(pool, site_id)
        saved = await asyncio.gather(
            *(record(pool, site_id, site["seq"], BAD, ["email"]) for _ in range(20))
        )
        assert saved.count(True) == 1
        assert await pool.fetchval("SELECT count(*) FROM checks") == round_
        assert len(await alerts(pool)) == (1 if round_ == 3 else 0)


@pytest.mark.parametrize(
    "seconds, text",
    [(0, "0s"), (59, "59s"), (125, "2m 5s"), (3604, "1h"), (7500, "2h 5m"), (90000, "1d 1h")],
)
def test_describe_duration(seconds, text):
    assert describe_duration(timedelta(seconds=seconds)) == text
