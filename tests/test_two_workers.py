"""End to end: real worker processes, a website that fails on purpose, a fake Telegram."""

import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager

import pytest

from .conftest import DATABASE_URL, REDIS_URL, eventually


@pytest.fixture
async def telegram():
    """Accepts sendMessage and remembers the first line of each message."""
    messages = []

    async def handle(reader, writer):
        head = (await reader.readuntil(b"\r\n\r\n")).decode().lower()
        length = int(head.split("content-length:")[1].split("\r\n")[0])
        messages.append(json.loads(await reader.readexactly(length))["text"].splitlines()[0])
        await asyncio.sleep(0.2)  # leave time for a second worker to barge in
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    messages_url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
    yield messages, messages_url
    server.close()


@pytest.fixture
async def clean_queue(redis):
    # These workers are separate processes using the default key names.
    await redis.delete("jaagte:due", "jaagte:workers")
    yield
    await redis.delete("jaagte:due", "jaagte:workers")


@asynccontextmanager
async def workers(count, telegram_url):
    env = os.environ | {
        "DATABASE_URL": DATABASE_URL,
        "REDIS_URL": REDIS_URL,
        "TELEGRAM_BOT_TOKEN": "123:SECRET",
        "TELEGRAM_CHAT_ID": "1",
        "TELEGRAM_API_BASE": telegram_url,
        "POLL_SECONDS": "0.05",
        "RECONCILE_SECONDS": "0.5",
        "NO_PROXY": "127.0.0.1",
    }
    running = [
        await asyncio.create_subprocess_exec(sys.executable, "-m", "jaagte.worker", env=env)
        for _ in range(count)
    ]
    try:
        yield running
    finally:
        for p in running:
            if p.returncode is None:
                p.terminate()
        codes = await asyncio.gather(*(p.wait() for p in running))
    assert all(c in (0, -9) for c in codes), codes


async def test_two_workers_one_alert_each_way(pool, redis, clean_queue, add_site, fake, telegram):
    messages, url = telegram
    await add_site(fake.url)

    async def checks():
        return await pool.fetchval("SELECT count(*) FROM checks")

    async def all_sent(n):
        return await pool.fetchval("SELECT count(*) FROM alerts WHERE status = 'sent'") == n

    async with workers(2, url):
        await eventually(lambda: redis.zcard("jaagte:workers"))
        # A blip: two failures, then fine.
        fake.script.extend(["ok", "error", "drop", "ok"])

        async def blip_over():
            return not fake.script and await checks() >= 5

        await eventually(blip_over)
        assert messages == []

        # A real outage, left running well past the threshold.
        fake.mode = "error"
        await eventually(lambda: all_sent(1))
        await asyncio.sleep(3)
        assert messages == ["DOWN: Demo"]

        fake.mode = "ok"
        await eventually(lambda: all_sent(2))
        await asyncio.sleep(2)
        assert messages == ["DOWN: Demo", "BACK UP: Demo"]

    # Both workers shared one schedule: no check was made and then thrown away.
    assert fake.hits - await checks() <= 1


async def test_outage_is_still_reported_when_a_worker_is_killed_and_redis_is_wiped(
    pool, redis, clean_queue, add_site, fake, telegram
):
    messages, url = telegram
    site_id = await add_site(fake.url)
    fake.mode = "error"

    async with workers(2, url) as running:
        await eventually(lambda: pool.fetchval("SELECT streak FROM sites WHERE id = $1", site_id))
        running[0].kill()
        await redis.delete("jaagte:due")
        await eventually(lambda: pool.fetchval("SELECT 1 FROM alerts WHERE status = 'sent'"))
        await asyncio.sleep(2)
    assert messages == ["DOWN: Demo"]
