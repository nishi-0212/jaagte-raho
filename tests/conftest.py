"""Tests use a real Postgres and a real Redis: the locking is the thing being tested.

TEST_DATABASE_URL is wiped on every test, so its database name must contain "test".
"""

import asyncio
import os
import time
import uuid
from urllib.parse import urlsplit

import pytest
from redis.asyncio import Redis

from jaagte.config import Settings
from jaagte.db import connect, migrate
from jaagte.fakesite import FakeSite
from jaagte.queue import DueQueue

DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/jaagte_test"
)
REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        database_url=DATABASE_URL,
        redis_url=REDIS_URL,
        admin_token="a-test-token-0123456789",
        poll_seconds=0.02,
        reconcile_seconds=0.2,
    )


@pytest.fixture
async def pool():
    assert "test" in urlsplit(DATABASE_URL).path, "refusing to wipe a non-test database"
    pool = await connect(DATABASE_URL, max_size=20)
    await pool.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    await migrate(pool)
    yield pool
    await pool.close()


@pytest.fixture
async def redis():
    client = Redis.from_url(REDIS_URL, decode_responses=True)
    yield client
    await client.aclose()


@pytest.fixture
async def queue_prefix(redis):
    prefix = f"test-{uuid.uuid4().hex}"
    yield prefix
    await redis.delete(f"{prefix}:due", f"{prefix}:workers")


@pytest.fixture
def queue(redis, queue_prefix):
    return DueQueue(redis, queue_prefix)


@pytest.fixture
async def fake():
    site = FakeSite()
    site.url = await site.start()
    yield site
    await site.stop()


@pytest.fixture
def add_site(pool):
    async def add(url="http://example.test/", *, interval=1, patience=0.3, fail=3, recover=2):
        return await pool.fetchval(
            "INSERT INTO sites (name, url, interval_seconds, timeout_seconds, fail_threshold, "
            "recover_threshold) VALUES ('Demo', $1, $2, $3, $4, $5) RETURNING id",
            url,
            interval,
            patience,
            fail,
            recover,
        )

    return add


async def eventually(condition, within=15.0):
    """Wait until an async condition returns something truthy."""
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        if value := await condition():
            return value
        await asyncio.sleep(0.05)
    raise AssertionError(f"not true within {within}s")
