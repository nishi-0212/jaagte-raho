"""The watchman. Run as many copies as you like: python -m jaagte.worker"""

import asyncio
import logging
import os
import signal
import socket
import uuid
from collections.abc import Awaitable, Callable

import asyncpg
from redis.asyncio import Redis

from . import store
from .alerts import Channel, channels_from, deliver_one
from .checker import check, make_client
from .config import MAX_TIMEOUT_SECONDS, Settings
from .db import connect, migrate
from .guard import GuardedTransport
from .queue import Claim, DueQueue

log = logging.getLogger("jaagte.worker")


class Worker:
    def __init__(
        self,
        settings: Settings,
        pool: asyncpg.Pool,
        queue: DueQueue,
        channels: list[Channel],
    ) -> None:
        if settings.claim_lease_seconds <= MAX_TIMEOUT_SECONDS:
            raise ValueError(f"CLAIM_LEASE_SECONDS must be more than {MAX_TIMEOUT_SECONDS}")
        if settings.alert_lease_seconds <= settings.alert_send_timeout_seconds:
            raise ValueError("ALERT_LEASE_SECONDS must be more than ALERT_SEND_TIMEOUT_SECONDS")
        self.name = f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        self._settings = settings
        self._pool = pool
        self._queue = queue
        self._channels = channels
        self._stopping = asyncio.Event()
        self._in_flight: set[asyncio.Task[None]] = set()

    def stop(self) -> None:
        self._stopping.set()

    async def run(self) -> None:
        s = self._settings
        log.info("worker %s awake; alerts by %s", self.name, [c.name for c in self._channels])
        guarded = GuardedTransport(s.concurrency, {s.render_external_hostname})
        async with (
            make_client(s.concurrency) as self._client,
            make_client(s.concurrency, guarded) as self._guarded_client,
        ):
            async with asyncio.TaskGroup() as loops:
                loops.create_task(self._repeat(self._claim_and_check, s.poll_seconds))
                loops.create_task(self._repeat(self._reconcile, s.reconcile_seconds))
                loops.create_task(self._repeat(self._heartbeat, 10))
                loops.create_task(self._repeat(self._prune, 3600))
                for channel in self._channels:
                    loops.create_task(self._repeat(self._deliverer(channel), s.poll_seconds))
            # Loops end between steps, so a message being sent is never cut off half way.
            if self._in_flight:
                await asyncio.wait(self._in_flight, timeout=10)
            leftover = list(self._in_flight)
            for task in leftover:
                task.cancel()
            await asyncio.gather(*leftover, return_exceptions=True)
        try:
            await self._queue.sign_off(self.name)
        except Exception:
            log.warning("could not sign off; the heartbeat will expire by itself")
        log.info("worker %s asleep", self.name)

    async def _repeat(self, job: Callable[[], Awaitable[bool | None]], every: float) -> None:
        """Run a job until asked to stop. A failing job is logged and tried again.

        A job returning True has more to do right away.
        """
        while not self._stopping.is_set():
            pause = every
            try:
                if await job():
                    continue
            except Exception:
                log.exception("%s failed; will retry", getattr(job, "__name__", job))
                pause = max(every, 2)
            try:
                async with asyncio.timeout(pause):
                    await self._stopping.wait()
            except TimeoutError:
                pass

    async def _claim_and_check(self) -> None:
        free = self._settings.concurrency - len(self._in_flight)
        if free <= 0:
            return
        for claim in await self._queue.claim(free, self._settings.claim_lease_seconds):
            task = asyncio.create_task(self._check(claim))
            self._in_flight.add(task)
            task.add_done_callback(self._in_flight.discard)

    async def _check(self, claim: Claim) -> None:
        # If anything here fails, the claim simply expires and the site comes round again.
        try:
            site = await store.load_site(self._pool, claim.site_id)
            if site is None:
                await self._queue.remove(claim.site_id)
                return
            client = self._guarded_client if site["visitor"] else self._client
            result = await check(client, site["url"], site["timeout_seconds"])
            await store.record(
                self._pool, site["id"], site["seq"], result, [c.name for c in self._channels]
            )
            wait = await store.next_check_in(self._pool, site["id"])
            await self._queue.done(claim, wait or site["interval_seconds"])
        except Exception:
            log.exception("check of site %s was not completed", claim.site_id)

    async def _reconcile(self) -> None:
        """Rebuild whatever Redis is missing from Postgres, which is the source of truth."""
        rows = await self._pool.fetch(
            "SELECT id, greatest(0, coalesce(interval_seconds - "
            "extract(epoch FROM now() - last_checked_at), 0))::float8 AS due_in "
            "FROM sites WHERE enabled"
        )
        await self._queue.add_missing({r["id"]: r["due_in"] for r in rows})

    async def _heartbeat(self) -> None:
        await self._queue.heartbeat(self.name)

    async def _prune(self) -> None:
        await store.forget_expired(self._pool)
        await store.prune_checks(self._pool, self._settings.keep_checks_days)

    def _deliverer(self, channel: Channel) -> Callable[[], Awaitable[bool]]:
        async def deliver() -> bool:
            return await deliver_one(self._pool, channel, self._settings)

        return deliver


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    # httpx logs full URLs at INFO, and the Telegram URL contains the bot token.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings()
    channels = channels_from(settings)
    pool = await connect(settings.database_url)
    redis = Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=10)
    try:
        await migrate(pool)
        worker = Worker(settings, pool, DueQueue(redis), channels)
        for sig in (signal.SIGTERM, signal.SIGINT):
            asyncio.get_running_loop().add_signal_handler(sig, worker.stop)
        await worker.run()
    finally:
        await redis.aclose()
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
