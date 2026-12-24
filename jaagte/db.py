from importlib.resources import files
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import asyncpg

MIGRATION_LOCK = 0x6A616167  # any constant shared by every process


async def connect(database_url: str, *, max_size: int = 10) -> asyncpg.Pool:
    parts = urlsplit(database_url)
    # Hosted Postgres adds this libpq option to its URLs; asyncpg would pass it on as a setting.
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if k != "channel_binding"])
    return await asyncpg.create_pool(
        urlunsplit(parts._replace(query=query)),
        min_size=1,
        max_size=max_size,
        command_timeout=30,
        # Connections behind a pooler are shared, so prepared statements cannot be reused.
        statement_cache_size=0 if "-pooler." in (parts.hostname or "") else 100,
    )


async def migrate(pool: asyncpg.Pool) -> None:
    """Apply numbered .sql files once each. Safe when several processes start together."""
    migrations = sorted(
        (f for f in files("jaagte").joinpath("migrations").iterdir() if f.name.endswith(".sql")),
        key=lambda f: f.name,
    )
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock($1)", MIGRATION_LOCK)
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {r["name"] for r in await conn.fetch("SELECT name FROM schema_migrations")}
        for migration in migrations:
            if migration.name not in done:
                await conn.execute(migration.read_text())
                await conn.execute(
                    "INSERT INTO schema_migrations (name) VALUES ($1)", migration.name
                )
