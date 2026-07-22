"""Redis token-bucket rate limiter (brief §8.3).

Atomic via a Lua script: refill by elapsed time, then try to take one token.
Bucket state lives in a Redis hash with a TTL so idle buckets evaporate.
"""

from fastapi import HTTPException

from ..redis import redis

_TAKE = """
local key      = KEYS[1]
local capacity = tonumber(ARGV[1])
local period   = tonumber(ARGV[2])   -- seconds to refill the full bucket
local now      = tonumber(ARGV[3])

local rate = capacity / period
local b = redis.call('HMGET', key, 'tokens', 'ts')
local tokens = tonumber(b[1])
local ts     = tonumber(b[2])
if tokens == nil then tokens = capacity; ts = now end

tokens = math.min(capacity, tokens + (now - ts) * rate)
local allowed = 0
if tokens >= 1 then tokens = tokens - 1; allowed = 1 end

redis.call('HSET', key, 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', key, math.ceil(period * 2))
return allowed
"""


async def take(bucket: str, *, capacity: int, period_seconds: int) -> bool:
    """True if a token was available for `bucket` (i.e. the call is allowed)."""
    now = await redis.time()  # server clock: immune to app-host clock skew
    allowed = await redis.eval(  # type: ignore[no-untyped-call]  # redis-py eval is untyped
        _TAKE, 1, f"rl:{bucket}", capacity, period_seconds, now[0]
    )
    return bool(allowed)


async def enforce(bucket: str, *, capacity: int, period_seconds: int) -> None:
    """Raise 429 when the bucket is empty."""
    if not await take(bucket, capacity=capacity, period_seconds=period_seconds):
        raise HTTPException(status_code=429, detail="rate_limited")
