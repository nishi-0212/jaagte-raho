import asyncio

import httpx
import pytest

from jaagte.alerts import Email, SendFailed, Telegram, channels_from, deliver_one

from .conftest import eventually
from .test_store import play


class Recorder:
    name = "email"

    def __init__(self, failures=0, delay=0.0):
        self.sent, self.failures, self.delay = [], failures, delay

    async def send(self, alert_id, subject, body):
        await asyncio.sleep(self.delay)
        if self.failures:
            self.failures -= 1
            raise SendFailed("no luck")
        self.sent.append(subject)


async def skip_wait(pool):
    await pool.execute("UPDATE alerts SET next_attempt_at = now() WHERE status <> 'sent'")


async def test_many_dispatchers_send_each_alert_once(pool, add_site, settings):
    for _ in range(10):
        await play(pool, await add_site(), "xxx", ["email"])
    channel = Recorder(delay=0.02)

    async def dispatcher():
        while await deliver_one(pool, channel, settings):
            pass

    await asyncio.gather(*(dispatcher() for _ in range(8)))
    assert len(channel.sent) == 10


async def test_failed_send_is_retried_and_back_up_waits_for_down(pool, add_site, settings):
    await play(pool, await add_site(), "xxx..", ["email"])
    channel = Recorder(failures=1)
    assert await deliver_one(pool, channel, settings)
    assert not await deliver_one(pool, channel, settings)  # "up" must not jump ahead
    await skip_wait(pool)
    assert await deliver_one(pool, channel, settings)
    assert await deliver_one(pool, channel, settings)
    assert channel.sent == ["DOWN: Demo", "BACK UP: Demo"]


async def test_gives_up_after_the_limit_and_says_why(pool, add_site, settings):
    settings.alert_max_attempts = 2
    await play(pool, await add_site(), "xxx", ["email"])
    channel = Recorder(failures=99)
    for _ in range(4):
        await deliver_one(pool, channel, settings)
        await pool.execute("UPDATE alerts SET next_attempt_at = now()")
    row = await pool.fetchrow("SELECT status, attempts, last_error FROM alerts")
    assert tuple(row) == ("failed", 2, "no luck")


async def test_alert_claimed_by_a_dead_worker_is_sent_after_its_lease(pool, add_site, settings):
    await play(pool, await add_site(), "xxx", ["email"])
    dying = asyncio.create_task(deliver_one(pool, Recorder(delay=60), settings))
    await eventually(lambda: pool.fetchval("SELECT 1 FROM alerts WHERE status = 'sending'"))
    dying.cancel()
    await asyncio.gather(dying, return_exceptions=True)

    channel = Recorder()
    assert not await deliver_one(pool, channel, settings)  # lease still running
    await skip_wait(pool)
    assert await deliver_one(pool, channel, settings)
    assert channel.sent == ["DOWN: Demo"]


@pytest.mark.parametrize("mode", ["error", "drop"])
async def test_telegram_errors_never_contain_the_token(settings, fake, mode):
    fake.mode = mode
    settings.telegram_api_base = fake.url
    settings.telegram_bot_token = "SECRET"
    with pytest.raises(SendFailed) as caught:
        await Telegram(settings).send(1, "s", "b")
    assert "SECRET" not in str(caught.value) and caught.value.__cause__ is None


async def test_telegram_asks_us_to_wait(settings, monkeypatch):
    async def post(self, url, json):
        return httpx.Response(429, json={"parameters": {"retry_after": 42}})

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    with pytest.raises(SendFailed) as caught:
        await Telegram(settings).send(1, "s", "b")
    assert caught.value.retry_after == 42


async def test_email_over_smtp(settings):
    received = []

    async def smtp(reader, writer):
        async def say(text):
            writer.write(text.encode() + b"\r\n")
            await writer.drain()

        await say("220 test")
        while line := (await reader.readline()).decode().strip().upper():
            if line.startswith("DATA"):
                await say("354 go")
                received.append((await reader.readuntil(b"\r\n.\r\n")).decode())
            await say("221 bye" if line == "QUIT" else "250 ok")
        writer.close()

    server = await asyncio.start_server(smtp, "127.0.0.1", 0)
    settings.smtp_host = "127.0.0.1"
    settings.smtp_port = server.sockets[0].getsockname()[1]
    settings.smtp_security = "none"
    settings.alert_email_from = "watch@example.test"
    settings.alert_email_to = "me@example.test"
    await Email(settings).send(7, "DOWN: Demo", "It is down.")
    server.close()
    assert "Subject: DOWN: Demo" in received[0]
    assert "Message-ID: <jaagte-alert-7@example.test>" in received[0]


def test_channels_from_settings(settings):
    assert [c.name for c in channels_from(settings)] == ["log"]
    settings.telegram_bot_token = "t"
    with pytest.raises(ValueError, match="TELEGRAM_CHAT_ID"):
        channels_from(settings)
    settings.telegram_chat_id = "1"
    assert [c.name for c in channels_from(settings)] == ["telegram"]
