"""The due queue: which site should be checked next, kept in Redis.

One sorted set, scored by due time. Claiming a site pushes its score forward by a
lease, so other workers skip it, and a crashed worker's sites come back by themselves.
Redis's own clock is used throughout, so worker clocks do not need to agree.

This keeps two workers from doing the same work. It is NOT what prevents duplicate
alerts; Postgres does that (see docs/no-duplicate-alerts.md). Losing Redis loses
nothing that `reconcile` cannot rebuild.
"""

from dataclasses import dataclass

from redis.asyncio import Redis

NOW = "local t = redis.call('TIME'); local now = t[1] + t[2] / 1000000; "

CLAIM = (
    NOW
    + """
local due = redis.call('ZRANGEBYSCORE', KEYS[1], '-inf', now, 'WITHSCORES', 'LIMIT', 0, ARGV[1])
local lease = string.format('%.6f', now + ARGV[2])
local out = {}
for i = 1, #due, 2 do
    redis.call('ZADD', KEYS[1], lease, due[i])
    out[#out + 1] = due[i]
    out[#out + 1] = due[i + 1]
    out[#out + 1] = lease
end
return out
"""
)

# Only the holder of the current lease may set the next due time. Keeps to the original
# rhythm (due + interval) so checks do not drift, unless we have already fallen behind.
DONE = (
    NOW
    + """
local score = redis.call('ZSCORE', KEYS[1], ARGV[1])
if not score or math.abs(score - ARGV[2]) > 0.00001 then return 0 end
local next = ARGV[3] + ARGV[4]
if next <= now then next = now + ARGV[4] end
redis.call('ZADD', KEYS[1], string.format('%.6f', next), ARGV[1])
return 1
"""
)

ADD_IN = (
    NOW
    + """
for i = 2, #ARGV, 2 do
    local score = string.format('%.6f', now + ARGV[i + 1])
    if ARGV[1] == 'NX' then redis.call('ZADD', KEYS[1], 'NX', score, ARGV[i])
    else redis.call('ZADD', KEYS[1], score, ARGV[i]) end
end
return 1
"""
)

HEARTBEAT = (
    NOW
    + """
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - ARGV[2])
if ARGV[1] ~= '' then redis.call('ZADD', KEYS[1], now, ARGV[1]) end
return redis.call('ZCARD', KEYS[1])
"""
)

WORKER_TTL_SECONDS = 30


@dataclass(frozen=True)
class Claim:
    site_id: int
    due: str
    lease: str


class DueQueue:
    def __init__(self, redis: Redis, prefix: str = "jaagte") -> None:
        self._redis = redis
        self._due = f"{prefix}:due"
        self._workers = f"{prefix}:workers"

    async def claim(self, limit: int, lease_seconds: float) -> list[Claim]:
        flat = await self._redis.eval(CLAIM, 1, self._due, limit, lease_seconds)
        return [Claim(int(flat[i]), flat[i + 1], flat[i + 2]) for i in range(0, len(flat), 3)]

    async def done(self, claim: Claim, interval_seconds: int) -> None:
        await self._redis.eval(
            DONE, 1, self._due, claim.site_id, claim.lease, claim.due, interval_seconds
        )

    async def check_now(self, site_id: int) -> None:
        await self._redis.eval(ADD_IN, 1, self._due, "", site_id, 0)

    async def add_missing(self, due_in_seconds: dict[int, float]) -> None:
        """Queue sites Redis has forgotten, leaving the ones it knows alone."""
        if due_in_seconds:
            flat = [x for item in due_in_seconds.items() for x in item]
            await self._redis.eval(ADD_IN, 1, self._due, "NX", *flat)

    async def remove(self, site_id: int) -> None:
        await self._redis.zrem(self._due, site_id)

    async def heartbeat(self, worker: str) -> None:
        await self._redis.eval(HEARTBEAT, 1, self._workers, worker, WORKER_TTL_SECONDS)

    async def sign_off(self, worker: str) -> None:
        await self._redis.zrem(self._workers, worker)

    async def workers_awake(self) -> int:
        return await self._redis.eval(HEARTBEAT, 1, self._workers, "", WORKER_TTL_SECONDS)
