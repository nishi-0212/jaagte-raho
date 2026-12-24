import asyncio


async def test_two_workers_never_hold_the_same_site(queue):
    await queue.add_missing({i: 0 for i in range(200)})
    batches = await asyncio.gather(*(queue.claim(30, 60) for _ in range(10)))
    ids = [c.site_id for batch in batches for c in batch]
    assert sorted(ids) == list(range(200))


async def test_site_returns_after_its_interval(queue):
    await queue.check_now(1)
    [claim] = await queue.claim(10, 60)
    await queue.done(claim, 1)
    assert await queue.claim(10, 60) == []
    await asyncio.sleep(1.05)
    assert [c.site_id for c in await queue.claim(10, 60)] == [1]


async def test_a_dead_workers_site_comes_back_and_its_late_answer_is_ignored(queue):
    await queue.check_now(1)
    [dead] = await queue.claim(10, 0.1)
    await asyncio.sleep(0.15)
    [alive] = await queue.claim(10, 0.1)
    await queue.done(dead, 3600)  # must not touch the new holder's claim
    await asyncio.sleep(0.15)
    assert [c.site_id for c in await queue.claim(10, 60)] == [alive.site_id]


async def test_add_missing_leaves_known_sites_alone(queue):
    await queue.add_missing({1: 3600})
    await queue.add_missing({1: 0, 2: 0})
    assert [c.site_id for c in await queue.claim(10, 60)] == [2]


async def test_workers_awake(queue):
    assert await queue.workers_awake() == 0
    await queue.heartbeat("a")
    await queue.heartbeat("b")
    assert await queue.workers_awake() == 2
    await queue.sign_off("a")
    assert await queue.workers_awake() == 1
