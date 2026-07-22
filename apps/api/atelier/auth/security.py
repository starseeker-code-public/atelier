"""Password hashing (Argon2id) and JWTs (dashboard) — docs: p03 brief §8.

Two auth shapes by design:
- storefront customers: opaque session token in an httpOnly cookie, state in Redis
- dashboard owners: stateless JWT bearer (15 min) + refresh token cookie (30 d)
"""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError

from ..settings import settings

# Brief §8.3: time_cost=3, memory_cost=64 MiB, parallelism=4.
_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=4)

# Key map for rotation: mint with ACTIVE_KID, verify with any listed key.
ACTIVE_KID = "v1"
_KEYS: dict[str, str] = {"v1": settings.secret_key}

TokenType = Literal["access", "refresh"]


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, candidate: str) -> bool:
    try:
        return _hasher.verify(password_hash, candidate)
    except (VerifyMismatchError, VerificationError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


class TokenError(Exception):
    """Invalid, expired, or wrong-type token."""


def mint_jwt(*, user_id: UUID, tenant_id: UUID, token_type: TokenType) -> str:
    ttl = (
        settings.access_token_ttl_seconds
        if token_type == "access"
        else settings.refresh_token_ttl_seconds
    )
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "tid": str(tenant_id),
        "type": token_type,
        "iat": now,
        "exp": now + timedelta(seconds=ttl),
    }
    return jwt.encode(payload, _KEYS[ACTIVE_KID], algorithm="HS256", headers={"kid": ACTIVE_KID})


def decode_jwt(token: str, *, expected_type: TokenType) -> dict[str, str]:
    """Returns {"sub": ..., "tid": ...} or raises TokenError."""
    try:
        kid = jwt.get_unverified_header(token).get("kid", ACTIVE_KID)
        key = _KEYS.get(kid)
        if key is None:
            raise TokenError("unknown key id")
        payload = jwt.decode(token, key, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise TokenError(str(exc)) from exc
    if payload.get("type") != expected_type:
        raise TokenError("wrong token type")
    return {"sub": str(payload["sub"]), "tid": str(payload["tid"])}


def random_token() -> str:
    """32-byte URL-safe token for sessions, email verification, password reset."""
    return secrets.token_urlsafe(32)
