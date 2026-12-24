import asyncio
import socket
import time

import pytest

from jaagte.checker import check, make_client


@pytest.fixture
async def client():
    async with make_client(200) as c:
        yield c


async def test_good_answer(client, fake):
    result = await check(client, fake.url, 1)
    assert (result.ok, result.status_code, result.error) == (True, 200, None)


@pytest.mark.parametrize(
    "mode, error",
    [("error", "HTTP 500"), ("slow", "no answer within 0.2s"), ("drop", "connection broke")],
)
async def test_bad_answers(client, fake, mode, error):
    fake.mode = mode
    result = await check(client, fake.url, 0.2)
    assert not result.ok and result.error == error


async def test_nobody_listening(client):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    result = await check(client, f"http://127.0.0.1:{port}/", 1)
    assert result.error == "could not connect"


async def test_timeout_covers_a_page_that_drips(client):
    """Each byte arrives quickly, but the answer never completes."""

    async def drip(reader, writer):
        try:
            writer.write(b"HTTP/1.1 200 OK\r\nX-Slow: ")
            while True:
                writer.write(b"z")
                await writer.drain()
                await asyncio.sleep(0.02)
        except ConnectionError:
            pass
        finally:
            writer.close()

    server = await asyncio.start_server(drip, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    result = await check(client, f"http://127.0.0.1:{port}/", 0.3)
    server.close()
    assert result.error == "no answer within 0.3s"


async def test_a_hundred_slow_sites_are_checked_together(client, fake):
    fake.mode = "slow"
    started = time.monotonic()
    results = await asyncio.gather(*(check(client, fake.url, 0.5) for _ in range(100)))
    assert not any(r.ok for r in results)
    assert time.monotonic() - started < 5  # one after another would take 50s
