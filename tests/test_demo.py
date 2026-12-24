import asyncio
import os
import socket
import sys

import httpx
import pytest

from jaagte.db import connect
from jaagte.demo import tell

from .conftest import DATABASE_URL, REDIS_URL, eventually


def texts(results, alerts=()):
    return [s["text"] for s in tell([r == "." for r in results], dict(alerts))]


def test_the_story_of_a_blip():
    assert texts("xx.") == [
        "Check failed, 1 of 3. No alert yet.",
        "Check failed, 2 of 3. No alert yet.",
        "Check passed. Only a blip, so no alert was sent.",
    ]


def test_an_alert_is_mentioned_only_once_it_was_really_sent():
    assert not any("Alert raised" in t for t in texts("xxx"))
    told = texts("xxxx..", {"down": "DOWN: Demo site", "up": "BACK UP: Demo site"})
    assert told[3:5] == ["Alert raised: DOWN: Demo site", "Still down. No second alert."]
    assert told[-1] == "Alert raised: BACK UP: Demo site"


async def test_hosted_postgres_urls_are_accepted():
    pool = await connect(f"{DATABASE_URL}?channel_binding=require&application_name=x")
    assert await pool.fetchval("SHOW application_name") == "x"
    await pool.close()


@pytest.fixture
async def solo(pool, redis):
    """The all-in-one program, as a free host would run it."""
    await redis.delete("jaagte:due", "jaagte:workers")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = os.environ | {
        "DATABASE_URL": DATABASE_URL,
        "REDIS_URL": REDIS_URL,
        "ADMIN_TOKEN": "a-test-token-0123456789",
        "PORT": str(port),
        "DEMO": "true",
        "DEMO_INTERVAL_SECONDS": "1",
        "POLL_SECONDS": "0.05",
    }
    process = await asyncio.create_subprocess_exec(sys.executable, "-m", "jaagte.solo", env=env)
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:

        async def ready():
            try:
                return (await client.get("/healthz/workers")).json().get("awake") == 2
            except httpx.TransportError:
                return False

        try:
            await eventually(ready)
            yield client
        finally:
            process.terminate()
            code = await process.wait()
            await redis.delete("jaagte:due", "jaagte:workers")
    assert code == 0


async def test_a_visitor_can_break_the_demo_site(pool, solo):
    async def finished():
        story = (await solo.get("/demo")).json()
        return None if story["running"] else [s["text"] for s in story["steps"]]

    assert (await solo.post("/demo/blip")).status_code == 202
    assert (await solo.post("/demo/outage")).status_code == 409  # one at a time
    assert (await eventually(finished))[-1] == "Check passed. Only a blip, so no alert was sent."
    assert await pool.fetchval("SELECT count(*) FROM alerts") == 0

    assert (await solo.post("/demo/outage")).status_code == 202
    told = await eventually(finished)
    assert [t for t in told if t.startswith("Alert")] == [
        "Alert raised: DOWN: Demo site",
        "Alert raised: BACK UP: Demo site",
    ]
    assert await pool.fetchval("SELECT status FROM sites") == "up"  # it mended itself
    assert "127.0.0.1" not in (await solo.get("/status")).text
    assert (await solo.post("/demo/anything")).status_code == 422
