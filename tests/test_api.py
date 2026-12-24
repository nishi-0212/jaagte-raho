from datetime import timedelta

import httpx
import pytest

from jaagte.api import create_app
from jaagte.checker import Result
from jaagte.status import uptime_percent
from jaagte.store import load_site, record

from .test_store import BAD, alerts, play

AUTH = {"Authorization": "Bearer a-test-token-0123456789"}
SITE = {"name": "My demo", "url": "https://demo.example.com/health?key=hush"}


@pytest.fixture
async def api(pool, settings, queue_prefix):
    app = create_app(settings, queue_prefix)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test", headers=AUTH
        ) as client,
    ):
        yield client


async def test_admin_routes_need_the_token(api):
    for headers in ({"Authorization": ""}, {"Authorization": "Bearer wrong"}):
        assert (await api.get("/api/sites", headers=headers)).status_code == 401
        assert (await api.post("/api/sites", headers=headers, json=SITE)).status_code == 401
        assert (await api.patch("/api/sites/1", headers=headers, json={})).status_code == 401
        assert (await api.delete("/api/sites/1", headers=headers)).status_code == 401
        assert (await api.get("/api/sites/1/checks", headers=headers)).status_code == 401
        assert (await api.get("/api/alerts", headers=headers)).status_code == 401


def test_refuses_to_start_without_a_token(settings):
    settings.admin_token = ""
    with pytest.raises(ValueError, match="ADMIN_TOKEN"):
        create_app(settings)


async def test_added_site_is_queued_at_once(api, queue):
    created = await api.post("/api/sites", json=SITE | {"interval_seconds": 30})
    assert created.status_code == 201
    assert created.json()["interval_seconds"] == 30
    assert [c.site_id for c in await queue.claim(5, 60)] == [created.json()["id"]]


@pytest.mark.parametrize(
    "bad",
    [
        {"url": "ftp://example.com"},
        {"url": "https://user:pass@example.com"},
        {"name": "two\nlines"},
        {"name": " "},
        {"interval_seconds": 1},
        {"timeout_seconds": 61},
        {"typo": 1},
    ],
)
async def test_bad_input_is_refused(api, bad):
    assert (await api.post("/api/sites", json=SITE | bad)).status_code == 422


async def test_edit_discards_a_check_in_progress(api, pool, add_site):
    site_id = await add_site()
    before = await load_site(pool, site_id)
    changed = await api.patch(f"/api/sites/{site_id}", json={"url": "https://new.example.com"})
    assert changed.json()["url"] == "https://new.example.com/"
    assert changed.json()["name"] == "Demo"
    assert not await record(pool, site_id, before["seq"], BAD, ["email"])
    assert (await api.patch(f"/api/sites/{site_id}", json={"name": None})).status_code == 422
    assert (await api.patch("/api/sites/999", json={})).status_code == 404


async def test_pausing_closes_the_outage_quietly(api, pool, add_site):
    site_id = await add_site()
    await play(pool, site_id, "xxx", ["email"])
    await api.patch(f"/api/sites/{site_id}", json={"enabled": False})
    assert await load_site(pool, site_id) is None
    await api.patch(f"/api/sites/{site_id}", json={"enabled": True})
    await play(pool, site_id, "...", ["email"])
    assert await alerts(pool) == [("down", "email")]
    assert await pool.fetchval("SELECT end_reason FROM incidents") == "paused"


async def test_delete(api, pool, add_site):
    site_id = await add_site()
    await play(pool, site_id, "xxx")
    assert (await api.delete(f"/api/sites/{site_id}")).status_code == 204
    assert (await api.delete(f"/api/sites/{site_id}")).status_code == 404
    assert await pool.fetchval("SELECT count(*) FROM checks") == 0


async def test_public_page_is_escaped_and_hides_query_strings(api):
    await api.post("/api/sites", json=SITE | {"name": "<script>x</script>"})
    page = (await api.get("/status", headers={"Authorization": ""})).text
    assert "&lt;script&gt;" in page and "<script>" not in page
    assert "https://demo.example.com/health" in page and "hush" not in page
    assert "hush" not in (await api.get("/api/status")).text


async def test_uptime_windows(api, pool, add_site):
    site_id = await add_site()
    today = await pool.fetchval("SELECT (now() AT TIME ZONE 'UTC')::date")
    # (days ago, good, total): the third row is outside 7 days, the last outside 30.
    for ago, good, total in [(0, 9, 10), (6, 10, 10), (7, 0, 10), (29, 10, 10), (30, 0, 1000)]:
        await pool.execute(
            "INSERT INTO daily_stats VALUES ($1, $2, $3, $4)",
            site_id,
            today - timedelta(days=ago),
            good,
            total,
        )
    [site] = (await api.get("/api/status")).json()["sites"]
    assert site["uptime"] == {"7d": 95.0, "30d": 72.5}


def test_uptime_never_rounds_up_to_perfect():
    assert uptime_percent(99_999, 100_000) == 99.99
    assert uptime_percent(5, 5) == 100
    assert uptime_percent(0, 0) is None


async def test_page_admits_when_checks_have_stopped(api, pool, add_site):
    site_id = await add_site()
    site = await load_site(pool, site_id)
    await record(pool, site_id, site["seq"], Result(True, 5, 200), [])
    assert "All is well" in (await api.get("/status")).text
    await pool.execute("UPDATE sites SET last_checked_at = now() - interval '1 hour'")
    page = (await api.get("/status")).text
    assert "Not checked recently" in page and "All is well" not in page


@pytest.mark.parametrize(
    "histories, headline",
    [
        ([], "Nothing to watch yet."),
        (["."], "All is well."),
        ([".", ""], "Taking a first look."),
        ([".", "xxx"], "Demo is down."),
        (["xxx", "xxx"], "2 sites are down."),
    ],
)
async def test_the_page_says_one_clear_thing(api, pool, add_site, histories, headline):
    for history in histories:
        await play(pool, await add_site(), history, [])
    assert f"<h1>{headline}</h1>" in (await api.get("/status")).text


async def test_health(api, queue):
    assert (await api.get("/healthz")).status_code == 200
    assert (await api.get("/healthz/workers")).status_code == 503
    await queue.heartbeat("w")
    assert (await api.get("/healthz/workers")).json() == {"awake": 1}


async def test_admin_page_is_an_empty_locked_down_shell(api, add_site):
    await add_site("https://private.example.com/")
    response = await api.get("/admin", headers={"Authorization": ""})
    assert response.status_code == 200
    assert "private.example.com" not in response.text
    policy = response.headers["Content-Security-Policy"]
    nonce = policy.split("'nonce-")[1].split("'")[0]
    assert f'<script nonce="{nonce}">' in response.text
    assert "unsafe-inline" not in policy and "frame-ancestors 'none'" in policy
    for name in (
        "style.css",
        "live.js",
        "lane.js",
        "lane.css",
        "home.js",
        "site.js",
        "art.js",
        "how.js",
        "play.js",
    ):
        assert (await api.get(f"/static/{name}")).status_code == 200
    again = await api.get("/admin")
    assert again.headers["Content-Security-Policy"] != policy


async def test_the_demo_is_off_unless_asked_for(api):
    assert (await api.post("/demo/outage")).status_code == 404
    for page in ("/how", "/play"):
        assert (await api.get(page)).status_code == 200
    assert "Cause an outage" not in (await api.get("/")).text
