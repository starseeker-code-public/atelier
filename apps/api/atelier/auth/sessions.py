"""Storefront customer sessions: opaque token in an httpOnly cookie,
state in Redis with a sliding TTL. Key: sess:<token> → "<tenant_id>:<user_id>"."""

from uuid import UUID

from ..redis import redis
from ..settings import settings
from .security import random_token

SESSION_COOKIE = "atelier_session"


def _user_sessions_key(tenant_id: UUID, user_id: UUID) -> str:
    return f"usersess:{tenant_id}:{user_id}"


async def create_session(*, tenant_id: UUID, user_id: UUID) -> str:
    token = random_token()
    ttl = settings.customer_session_ttl_seconds
    index_key = _user_sessions_key(tenant_id, user_id)
    async with redis.pipeline(transaction=True) as pipe:
        pipe.set(f"sess:{token}", f"{tenant_id}:{user_id}", ex=ttl)
        # per-user index so password reset can revoke everything (OWASP ASVS 3.3)
        pipe.sadd(index_key, token)
        pipe.expire(index_key, ttl)
        await pipe.execute()
    return token


async def resolve_session(token: str, *, tenant_id: UUID) -> UUID | None:
    """User id for a valid token belonging to this tenant; refreshes the TTL."""
    raw = await redis.get(f"sess:{token}")
    if raw is None:
        return None
    stored_tenant, _, stored_user = raw.partition(":")
    if stored_tenant != str(tenant_id):
        return None  # session minted on another tenant's storefront
    await redis.expire(f"sess:{token}", settings.customer_session_ttl_seconds)
    return UUID(stored_user)


async def destroy_session(token: str) -> None:
    await redis.delete(f"sess:{token}")


async def revoke_all_sessions(*, tenant_id: UUID, user_id: UUID) -> None:
    """Kill every live session of a user (called on password reset)."""
    index_key = _user_sessions_key(tenant_id, user_id)
    tokens = await redis.smembers(index_key)
    keys = [f"sess:{t}" for t in tokens] + [index_key]
    await redis.delete(*keys)
