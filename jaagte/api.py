"""The public status page, and a small admin API behind a token."""

import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

import asyncpg
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, HttpUrl
from redis.asyncio import Redis

from . import visitors
from .config import MAX_TIMEOUT_SECONDS, Settings
from .db import connect, migrate
from .demo import Demo
from .queue import DueQueue
from .status import status_summary
from .store import describe_duration

log = logging.getLogger("jaagte.api")
HERE = Path(__file__).parent
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.filters["duration"] = describe_duration


def _printable(name: str) -> str:
    name = name.strip()
    if not name or not name.isprintable():
        raise ValueError("must be plain text on one line")
    return name


def _no_login(url: HttpUrl) -> HttpUrl:
    if url.username or url.password:
        raise ValueError("must not contain a username or password: site addresses are public")
    return url


Name = Annotated[str, Field(max_length=100), AfterValidator(_printable)]
Url = Annotated[HttpUrl, AfterValidator(_no_login)]
Interval = Annotated[int, Field(ge=10, le=86400)]
Timeout = Annotated[float, Field(gt=0, le=MAX_TIMEOUT_SECONDS)]
Threshold = Annotated[int, Field(ge=1, le=20)]


class NewSite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    url: Url
    interval_seconds: Interval = 60
    timeout_seconds: Timeout = 10
    fail_threshold: Threshold = 3
    recover_threshold: Threshold = 2


class SiteChanges(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Omit a field to leave it alone; null is not accepted.
    name: Name = None
    url: Url = None
    interval_seconds: Interval = None
    timeout_seconds: Timeout = None
    fail_threshold: Threshold = None
    recover_threshold: Threshold = None
    enabled: bool = None


class Wanted(BaseModel):
    url: Annotated[str, Field(min_length=1, max_length=500)]


bearer = HTTPBearer(auto_error=False)


def require_admin(
    request: Request, given: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> None:
    expected = request.app.state.settings.admin_token
    if given is None or not secrets.compare_digest(given.credentials.encode(), expected.encode()):
        raise HTTPException(401, "Admin token required", {"WWW-Authenticate": "Bearer"})


def create_app(settings: Settings | None = None, queue_prefix: str = "jaagte") -> FastAPI:
    settings = settings or Settings()
    if len(settings.admin_token) < 16:
        raise ValueError("Set ADMIN_TOKEN to a random value of at least 16 characters")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.pool = await connect(settings.database_url)
        redis = Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=5)
        app.state.queue = DueQueue(redis, queue_prefix)
        try:
            await migrate(app.state.pool)
            if settings.demo:
                app.state.demo = await Demo.open(app.state.pool, settings.demo_interval_seconds)
                await check_soon(app.state.demo.site_id)
            yield
        finally:
            if app.state.demo:
                await app.state.demo.close()
            await redis.aclose()
            await app.state.pool.close()

    app = FastAPI(title="Jaagte raho", lifespan=lifespan)
    app.state.settings = settings
    app.state.demo = None
    adds = visitors.RateLimit(visitors.ADDS_PER_HOUR)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    async def check_soon(site_id: int) -> None:
        # Not fatal: if Redis is away, a worker adds the site when it next reconciles.
        try:
            await app.state.queue.check_now(site_id)
        except Exception:
            log.warning("could not queue site %s; a worker will pick it up", site_id)

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def home_page(request: Request) -> Response:
        owner = visitors.owner_of(request.cookies.get(visitors.COOKIE))
        mine: dict[str, Any] = {"sites": [], "incidents": []}
        if owner and settings.visitor_sites:
            await visitors.still_here(app.state.pool, owner)
            mine = await status_summary(app.state.pool, owner)
        public = (await status_summary(app.state.pool))["sites"]
        broken = app.state.demo and await app.state.pool.fetchval(
            "SELECT status = 'down' FROM sites WHERE is_demo AND enabled"
        )
        return _page(
            request,
            "home.html",
            mine
            | {
                "mood": "down" if broken else "well",
                "neighbours": [s for s in public if s["url"]][:3],  # the demo hides its address
                "demo": app.state.demo is not None,
                "visitor_sites": settings.visitor_sites,
                "limit": visitors.SITES_PER_VISITOR,
                "keep_days": visitors.KEEP_DAYS,
                "every_minutes": visitors.INTERVAL_SECONDS // 60,
                "naps": settings.naps,
                "repo_url": settings.repo_url,
            },
        )

    @app.get("/status", response_class=HTMLResponse, include_in_schema=False)
    async def status_page(request: Request) -> Response:
        summary = await status_summary(app.state.pool)
        return _page(request, "status.html", summary | {"repo_url": settings.repo_url})

    @app.get("/how", response_class=HTMLResponse, include_in_schema=False)
    async def how_page(request: Request) -> Response:
        return _page(request, "how.html", {"repo_url": settings.repo_url})

    @app.get("/play", response_class=HTMLResponse, include_in_schema=False)
    async def play_page(request: Request) -> Response:
        return _page(request, "play.html", {"repo_url": settings.repo_url})

    def visitors_welcome() -> None:
        if not settings.visitor_sites:
            raise HTTPException(404, "Adding sites is not switched on")

    @app.post(
        "/watch",
        status_code=201,
        include_in_schema=False,
        dependencies=[Depends(visitors_welcome)],
    )
    async def watch(request: Request, response: Response, wanted: Wanted) -> dict[str, int]:
        cookie = request.cookies.get(visitors.COOKIE) or visitors.new_cookie()
        # The first address is the client's own word, so it is only good for a soft limit.
        # The limit on everyone together does not depend on it.
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        who = forwarded or (request.client.host if request.client else "?")
        if not adds.allow(who[:64]):
            raise HTTPException(429, "That is a lot of sites. Please try again in an hour.")
        own = {settings.render_external_hostname.lower(), (request.url.hostname or "").lower()}
        try:
            url = await visitors.clean_address(wanted.url, own)
            site_id = await visitors.add(app.state.pool, visitors.owner_of(cookie), url)
        except visitors.Refused as exc:
            raise HTTPException(400, str(exc)) from None
        await check_soon(site_id)
        response.set_cookie(
            visitors.COOKIE,
            cookie,
            max_age=365 * 86400,
            httponly=True,
            samesite="lax",
            secure=request.headers.get("x-forwarded-proto", request.url.scheme) == "https",
        )
        return {"id": site_id}

    @app.delete(
        "/watch/{site_id}",
        status_code=204,
        include_in_schema=False,
        dependencies=[Depends(visitors_welcome)],
    )
    async def unwatch(request: Request, site_id: int) -> None:
        owner = visitors.owner_of(request.cookies.get(visitors.COOKIE))
        if not await visitors.remove(app.state.pool, owner, site_id):
            raise HTTPException(404, "That site is not on your list")

    @app.get("/admin", response_class=HTMLResponse, include_in_schema=False)
    async def admin_page(request: Request) -> Response:
        """An empty shell: everything on it comes from the admin API, using the token."""
        return _page(request, "admin.html", {"max_timeout": MAX_TIMEOUT_SECONDS})

    def the_demo() -> Demo:
        if app.state.demo is None:
            raise HTTPException(404, "The demo is not switched on")
        return app.state.demo

    @app.get("/demo", include_in_schema=False)
    async def demo_story() -> dict[str, Any]:
        return await the_demo().story()

    @app.post("/demo/{kind}", status_code=202, include_in_schema=False)
    async def demo_start(kind: Literal["blip", "outage"]) -> dict[str, Any]:
        """Open to everyone: a run is short, ends by itself, and only one goes at a time."""
        if not await the_demo().start(kind):
            raise HTTPException(409, "Someone is already trying it. Watch along.")
        return await the_demo().story()

    @app.get("/api/status")
    async def status_json() -> dict[str, Any]:
        """The same facts as the public status page."""
        return await status_summary(app.state.pool)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        """Is this web process able to serve? Used by the container health check."""
        await app.state.pool.fetchval("SELECT 1")
        return {"status": "ok"}

    @app.get("/healthz/workers")
    async def workers() -> dict[str, int]:
        """Is anyone on watch? Point a second, outside monitor at this."""
        try:
            awake = await app.state.queue.workers_awake()
        except Exception:
            raise HTTPException(503, "The queue is unreachable") from None
        if not awake:
            raise HTTPException(503, "No worker is awake")
        return {"awake": awake}

    admin = [Depends(require_admin)]

    @app.get("/api/sites", dependencies=admin)
    async def list_sites() -> list[dict[str, Any]]:
        rows = await app.state.pool.fetch("SELECT * FROM sites ORDER BY id")
        return [_site(r) for r in rows]

    @app.post("/api/sites", status_code=201, dependencies=admin)
    async def add_site(new: NewSite) -> dict[str, Any]:
        row = await app.state.pool.fetchrow(
            "INSERT INTO sites (name, url, interval_seconds, timeout_seconds, fail_threshold, "
            "recover_threshold) VALUES ($1, $2, $3, $4, $5, $6) RETURNING *",
            new.name,
            str(new.url),
            new.interval_seconds,
            new.timeout_seconds,
            new.fail_threshold,
            new.recover_threshold,
        )
        await check_soon(row["id"])
        return _site(row)

    @app.patch("/api/sites/{site_id}", dependencies=admin)
    async def change_site(site_id: int, changes: SiteChanges) -> dict[str, Any]:
        """Edit, pause (`enabled: false`) or resume a site.

        Pausing during an outage closes that incident quietly: no "back up" alert,
        because nobody saw it come back.
        """
        async with app.state.pool.acquire() as conn, conn.transaction():
            site = await conn.fetchrow("SELECT * FROM sites WHERE id = $1 FOR UPDATE", site_id)
            if site is None:
                raise HTTPException(404, "No such site")
            new = dict(site) | changes.model_dump(mode="json", exclude_unset=True)
            pausing = site["enabled"] and not new["enabled"]
            if pausing:
                new["status"] = "unknown"
                await conn.execute(
                    "UPDATE incidents SET ended_at = now(), end_reason = 'paused' "
                    "WHERE site_id = $1 AND ended_at IS NULL",
                    site_id,
                )
            if pausing or new["url"] != site["url"]:
                new["streak"], new["streak_started_at"] = 0, None
            # Moving seq discards any check already in progress under the old settings.
            row = await conn.fetchrow(
                "UPDATE sites SET name = $2, url = $3, interval_seconds = $4, "
                "timeout_seconds = $5, fail_threshold = $6, recover_threshold = $7, "
                "enabled = $8, status = $9, streak = $10, streak_started_at = $11, "
                "seq = seq + 1 WHERE id = $1 RETURNING *",
                site_id,
                *(new[k] for k in SiteChanges.model_fields),
                new["status"],
                new["streak"],
                new["streak_started_at"],
            )
        if row["enabled"]:
            await check_soon(site_id)
        return _site(row)

    @app.delete("/api/sites/{site_id}", status_code=204, dependencies=admin)
    async def delete_site(site_id: int) -> None:
        """Delete a site and all its history."""
        if await app.state.pool.execute("DELETE FROM sites WHERE id = $1", site_id) == "DELETE 0":
            raise HTTPException(404, "No such site")

    @app.get("/api/sites/{site_id}/checks", dependencies=admin)
    async def list_checks(
        site_id: int, limit: Annotated[int, Field(ge=1, le=1000)] = 100
    ) -> list[dict[str, Any]]:
        rows = await app.state.pool.fetch(
            "SELECT checked_at, ok, status_code, latency_ms, error FROM checks "
            "WHERE site_id = $1 ORDER BY checked_at DESC LIMIT $2",
            site_id,
            limit,
        )
        return [dict(r) for r in rows]

    @app.get("/api/alerts", dependencies=admin)
    async def list_alerts(
        limit: Annotated[int, Field(ge=1, le=1000)] = 100,
    ) -> list[dict[str, Any]]:
        """What was sent, what is waiting, and what failed and why."""
        rows = await app.state.pool.fetch(
            "SELECT id, incident_id, kind, channel, subject, status, attempts, created_at, "
            "sent_at, last_error FROM alerts ORDER BY id DESC LIMIT $1",
            limit,
        )
        return [dict(r) for r in rows]

    return app


def _page(request: Request, template: str, context: dict[str, Any]) -> Response:
    """Only the page's own script may run, and it may only talk to this server."""
    nonce = secrets.token_urlsafe(16)
    return templates.TemplateResponse(
        request,
        template,
        context | {"nonce": nonce},
        headers={
            "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; "
            f"style-src 'self' 'nonce-{nonce}'; font-src 'self'; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
        },
    )


def _site(row: asyncpg.Record) -> dict[str, Any]:
    hidden = ("seq", "streak_started_at", "owner", "expires_at")
    shown = {k: v for k, v in row.items() if k not in hidden}
    return shown | {"visitor": row["owner"] is not None}
