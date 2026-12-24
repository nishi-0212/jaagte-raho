"""Deliver alerts from the outbox table, by email and Telegram."""

import asyncio
import logging
from email.message import EmailMessage
from typing import Protocol

import aiosmtplib
import asyncpg
import httpx

from .config import Settings

log = logging.getLogger("jaagte.alerts")


class SendFailed(Exception):
    """The message must be free of secrets: it is stored and logged."""

    def __init__(self, reason: str, retry_after: float = 0) -> None:
        super().__init__(reason)
        self.retry_after = retry_after


class Channel(Protocol):
    name: str

    async def send(self, alert_id: int, subject: str, body: str) -> None: ...


class Telegram:
    name = "telegram"

    def __init__(self, settings: Settings) -> None:
        base = settings.telegram_api_base.rstrip("/")
        self._url = f"{base}/bot{settings.telegram_bot_token}/sendMessage"
        self._chat_id = settings.telegram_chat_id

    async def send(self, alert_id: int, subject: str, body: str) -> None:
        # httpx errors can include the URL, which contains the bot token. Never let one out.
        try:
            async with httpx.AsyncClient(timeout=None) as client:
                response = await client.post(
                    self._url, json={"chat_id": self._chat_id, "text": f"{subject}\n\n{body}"}
                )
        except httpx.HTTPError as exc:
            raise SendFailed(f"Telegram: {type(exc).__name__}") from None
        if response.status_code != 200:
            raise SendFailed(f"Telegram: HTTP {response.status_code}", _retry_after(response))


def _retry_after(response: httpx.Response) -> float:
    try:
        return float(response.json()["parameters"]["retry_after"])
    except (ValueError, KeyError, TypeError):
        return 0


class Email:
    name = "email"

    def __init__(self, settings: Settings) -> None:
        if settings.smtp_security not in ("starttls", "tls", "none"):
            raise ValueError("SMTP_SECURITY must be starttls, tls or none")
        self._settings = settings

    async def send(self, alert_id: int, subject: str, body: str) -> None:
        s = self._settings
        message = EmailMessage()
        message["From"] = s.alert_email_from
        message["To"] = s.alert_email_to
        message["Subject"] = subject
        # The same on every retry, so a mail system that de-duplicates by ID can do so.
        domain = s.alert_email_from.rpartition("@")[2].strip("> ")
        message["Message-ID"] = f"<jaagte-alert-{alert_id}@{domain}>"
        message.set_content(body)
        try:
            await aiosmtplib.send(
                message,
                hostname=s.smtp_host,
                port=s.smtp_port,
                username=s.smtp_username or None,
                password=s.smtp_password or None,
                use_tls=s.smtp_security == "tls",
                start_tls=s.smtp_security == "starttls",
                timeout=s.alert_send_timeout_seconds,
            )
        except (aiosmtplib.SMTPException, OSError) as exc:
            raise SendFailed(f"Email: {type(exc).__name__}") from None


class LogOnly:
    """Used when no channel is configured, so a trial run still shows its alerts."""

    name = "log"

    async def send(self, alert_id: int, subject: str, body: str) -> None:
        log.warning("ALERT (no channel configured) %s | %s", subject, body.replace("\n", " "))


def channels_from(settings: Settings) -> list[Channel]:
    """Half-filled settings stop the worker at startup, not at the first outage."""
    s = settings
    channels: list[Channel] = []
    if _all_or_none(TELEGRAM_BOT_TOKEN=s.telegram_bot_token, TELEGRAM_CHAT_ID=s.telegram_chat_id):
        channels.append(Telegram(s))
    if _all_or_none(
        SMTP_HOST=s.smtp_host,
        ALERT_EMAIL_FROM=s.alert_email_from,
        ALERT_EMAIL_TO=s.alert_email_to,
    ):
        channels.append(Email(s))
    return channels or [LogOnly()]


def _all_or_none(**values: str) -> bool:
    missing = [name for name, value in values.items() if not value]
    if missing and len(missing) < len(values):
        raise ValueError(f"Alert channel is only partly configured; also set {', '.join(missing)}")
    return not missing


# One claim per row: SKIP LOCKED sends concurrent dispatchers to different rows, and a
# claimed row is invisible until its lease ends. "Back up" waits for its "down" message.
CLAIM = """
UPDATE alerts SET status = 'sending', attempts = attempts + 1,
                  next_attempt_at = now() + make_interval(secs => $2)
WHERE id = (
    SELECT c.id FROM alerts c
    WHERE c.status IN ('pending', 'sending') AND c.next_attempt_at <= now() AND c.channel = $1
      AND NOT (c.kind = 'up' AND EXISTS (
          SELECT 1 FROM alerts d
          WHERE d.incident_id = c.incident_id AND d.channel = c.channel
            AND d.kind = 'down' AND d.status IN ('pending', 'sending')))
    ORDER BY c.id LIMIT 1
    FOR UPDATE SKIP LOCKED
)
RETURNING id, subject, body, attempts
"""

# Every update after a claim checks `attempts`, so a dispatcher that lost its lease
# cannot overwrite what the next one did.
SENT = """
UPDATE alerts SET status = 'sent', sent_at = now(), last_error = NULL
WHERE id = $1 AND attempts = $2 AND status = 'sending'
"""
NOT_SENT = """
UPDATE alerts SET status = $3, last_error = $4, next_attempt_at = now() + make_interval(secs => $5)
WHERE id = $1 AND attempts = $2 AND status = 'sending'
"""


async def deliver_one(pool: asyncpg.Pool, channel: Channel, settings: Settings) -> bool:
    """Send the next waiting alert on this channel. Returns False if there was none."""
    alert = await pool.fetchrow(CLAIM, channel.name, settings.alert_lease_seconds)
    if alert is None:
        return False
    alert_id, attempt = alert["id"], alert["attempts"]
    try:
        async with asyncio.timeout(settings.alert_send_timeout_seconds):
            await channel.send(alert_id, alert["subject"], alert["body"])
    except Exception as exc:
        reason = str(exc) if isinstance(exc, SendFailed) else type(exc).__name__
        retry_after = exc.retry_after if isinstance(exc, SendFailed) else 0
        give_up = attempt >= settings.alert_max_attempts
        wait = max(retry_after, min(900, 5 * 2 ** (attempt - 1)))
        log.error("alert %s attempt %s failed: %s", alert_id, attempt, reason)
        await pool.execute(
            NOT_SENT, alert_id, attempt, "failed" if give_up else "pending", reason, wait
        )
    else:
        await pool.execute(SENT, alert_id, attempt)
        log.info("alert %s sent by %s", alert_id, channel.name)
    return True
