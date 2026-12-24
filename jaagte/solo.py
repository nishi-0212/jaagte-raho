"""Everything in one process, for small free hosts: python -m jaagte.solo

The web pages and two workers share one process. The workers still coordinate only
through Redis and Postgres, exactly as separate machines would.
"""

import asyncio
import logging
import signal

import uvicorn
from redis.asyncio import Redis

from .alerts import channels_from
from .api import create_app
from .config import Settings
from .db import connect, migrate
from .queue import DueQueue
from .worker import Worker


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its URLs can contain a token
    settings = Settings()
    app = create_app(settings)
    pool = await connect(settings.database_url)
    redis = Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=10)
    try:
        await migrate(pool)
        workers = [
            Worker(settings, pool, DueQueue(redis), channels_from(settings)) for _ in range(2)
        ]

        def stop() -> None:
            for worker in workers:
                worker.stop()

        # uvicorn handles the signal first, then passes it on to these.
        for sig in (signal.SIGTERM, signal.SIGINT):
            asyncio.get_running_loop().add_signal_handler(sig, stop)
        server = uvicorn.Server(
            uvicorn.Config(app, host="0.0.0.0", port=settings.port, access_log=False)
        )

        async def serve() -> None:
            try:
                await server.serve()
            finally:
                stop()  # also when the web part could not start

        async with asyncio.TaskGroup() as parts:
            parts.create_task(serve())
            for worker in workers:
                parts.create_task(worker.run())
    finally:
        await redis.aclose()
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
