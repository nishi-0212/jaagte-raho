import socket

import httpx
import pytest

from jaagte import guard, visitors
from jaagte.api import create_app
from jaagte.checker import check, make_client
from jaagte.guard import GuardedTransport, is_public
from jaagte.store import forget_expired, next_check_in

from .test_store import alerts, play


@pytest.fixture
def names(monkeypatch):
    """Pretend DNS: every name is public unless listed here."""
    table = {}

    async def look_up(host, port):
        address = table.get(host, "93.184.215.14")
        if address is None:
            raise socket.gaierror("no such name")
        if not is_public(address):
            raise guard.NotAllowed(host)
        return address

    monkeypatch.setattr(visitors, "public_address", look_up)
    return table


@pytest.fixture
async def people(pool, settings, queue_prefix, names):
    settings.visitor_sites = True
    settings.render_external_hostname = "watch.example.net"
    app = create_app(settings, queue_prefix)

    def person():
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async with app.router.lifespan_context(app), person() as asha, person() as ravi:
        yield asha, ravi


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "192.168.0.1",
        "172.16.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "224.0.0.1",
        "::1",
        "fe80::1%eth0",
        "fd00::1",
        "::ffff:127.0.0.1",
        "64:ff9b::7f00:1",
        "2002:7f00:1::",
    ],
)
def test_private_addresses_are_not_public(address):
    assert not is_public(address)


def test_ordinary_addresses_are_public():
    assert is_public("93.184.215.14") and is_public("2606:4700::1111")


async def test_the_guard_acts_when_connecting(fake, monkeypatch):
    """Not only when a site is added: names can change, and sites can redirect."""
    async with make_client(5, GuardedTransport(5, {"own.example.net"})) as client:
        assert (await check(client, "http://localhost/", 2)).error == "could not connect"
        assert (await check(client, fake.url, 2)).error == "could not connect"

        connected = []

        async def look_up(host, port):
            connected.append(host)
            raise guard.NotAllowed(host)

        monkeypatch.setattr(guard, "public_address", look_up)
        await check(client, "http://a.example.net/", 2)
        await check(client, "http://a.example.net:8080/", 2)
        await check(client, "http://own.example.net/", 2)
    assert fake.hits == 0 and connected == ["a.example.net"]


async def test_a_list_belongs_to_one_visitor(people, pool):
    asha, ravi = people
    added = await asha.post("/watch", json={"url": "www.mine.example.com"})
    assert added.status_code == 201
    assert "HttpOnly" in added.headers["set-cookie"] and "lax" in added.headers["set-cookie"]
    assert "mine.example.com" in (await asha.get("/")).text
    for page in ("/", "/status", "/api/status"):
        assert "mine.example.com" not in (await ravi.get(page)).text

    site_id = added.json()["id"]
    assert (await ravi.delete(f"/watch/{site_id}")).status_code == 404
    assert (await asha.post("/watch", json={"url": "www.mine.example.com"})).json()["id"] == site_id
    assert (await asha.delete(f"/watch/{site_id}")).status_code == 204
    assert await pool.fetchval("SELECT count(*) FROM sites") == 0


async def test_the_lane_shows_the_owners_sites_to_everyone(people, add_site):
    await add_site()
    await people[0].post("/watch", json={"url": "mine.example.com"})
    assert 'data-name="Demo"' in (await people[1].get("/")).text
    assert 'data-name="mine.example.com"' in (await people[0].get("/")).text
    assert 'data-name="mine.example.com"' not in (await people[1].get("/")).text


async def test_visitors_cannot_touch_the_owners_sites(people, add_site):
    asha, _ = people
    site_id = await add_site()
    assert (await asha.delete(f"/watch/{site_id}")).status_code == 404
    await asha.post("/watch", json={"url": "a.example.com"})
    assert (await asha.delete(f"/watch/{site_id}")).status_code == 404


@pytest.mark.parametrize(
    "typed, answer",
    [
        ("hello world", "does not look like"),
        ("localhost", "does not look like"),
        ("ftp://a.example.com", "does not look like"),
        ("javascript:alert(1)", "does not look like"),
        ("https://u:p@a.example.com", "username"),
        ("a.example.com:8080", "ordinary web"),
        ("inside.example.com", "public websites"),
        ("typo.example.com", "could not find"),
        ("https://watch.example.net/", "watch himself"),
    ],
)
async def test_bad_addresses_get_a_plain_answer(people, names, typed, answer):
    names |= {"inside.example.com": "10.0.0.5", "typo.example.com": None}
    response = await people[0].post("/watch", json={"url": typed})
    assert response.status_code == 400 and answer in response.json()["detail"]


async def test_limits(people, monkeypatch):
    asha, ravi = people
    for n in range(visitors.SITES_PER_VISITOR):
        assert (await asha.post("/watch", json={"url": f"s{n}.example.com"})).status_code == 201
    full = await asha.post("/watch", json={"url": "more.example.com"})
    assert full.status_code == 400 and "Remove one" in full.json()["detail"]
    monkeypatch.setattr(visitors, "SITES_IN_TOTAL", visitors.SITES_PER_VISITOR)
    assert "hands full" in (await ravi.post("/watch", json={"url": "x.example.com"})).text


def test_rate_limit():
    limit = visitors.RateLimit(3)
    assert [limit.allow("a") for _ in range(4)] == [True, True, True, False]
    assert limit.allow("b")
    assert sum(limit.allow(str(n)) for n in range(50)) == 26  # 30 for everyone together


async def test_a_visitors_outage_is_shown_but_wakes_nobody(people, pool):
    asha, _ = people
    site_id = (await asha.post("/watch", json={"url": "a.example.com"})).json()["id"]
    await play(pool, site_id, "x")
    assert "looking again shortly" in (await asha.get("/")).text
    assert await next_check_in(pool, site_id) == 60
    await play(pool, site_id, "xx")
    assert "Down (HTTP 500)" in (await asha.get("/")).text
    assert await alerts(pool) == []
    await play(pool, site_id, "..")
    assert await next_check_in(pool, site_id) == visitors.INTERVAL_SECONDS


async def test_lists_are_forgotten_unless_visited(people, pool):
    asha, ravi = people
    await asha.post("/watch", json={"url": "a.example.com"})
    await ravi.post("/watch", json={"url": "b.example.com"})
    await pool.execute("UPDATE sites SET expires_at = now() + interval '1 second'")
    await asha.get("/")
    await pool.execute("UPDATE sites SET expires_at = expires_at - interval '1 day'")
    await forget_expired(pool)
    assert [r["name"] for r in await pool.fetch("SELECT name FROM sites")] == ["a.example.com"]


async def test_it_is_off_unless_asked_for(pool, settings, queue_prefix):
    app = create_app(settings, queue_prefix)
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        assert (await client.post("/watch", json={"url": "a.example.com"})).status_code == 404
        assert 'id="add"' not in (await client.get("/")).text
