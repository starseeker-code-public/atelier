"""Shared async Redis client (rate limits, sessions, idempotency, caches)."""

from redis.asyncio import Redis

from .settings import settings

redis: "Redis[str]" = Redis.from_url(settings.redis_url, decode_responses=True)
