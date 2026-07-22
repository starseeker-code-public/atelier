"""Idempotency for money-touching POSTs (invariant #5).

Contract (brief §10.2):
- header ``Idempotency-Key`` required → 422 when missing
- first request claims ``idem:<scope>:<key>`` with the body hash (SET NX, 24 h)
- replay with the same key + same body → the cached response, no side effects
- same key + different body → 409
- same key while the first attempt is still in flight → 409 (client retries)

Keys are scoped per (tenant, user, route) so one user's key can never replay
another user's response.

Usage::

    async with idempotent_operation(session, scope=..., key=..., body=...) as idem:
        if idem.replayed:
            return CartOut.model_validate(idem.response)
        ...do the work...
        idem.response = out.model_dump(mode="json")
    return out

On clean exit the helper COMMITS the DB session first and only then caches
the response — a cached response therefore always refers to committed state.
On exception the claim is released so the client can retry.
"""

import hashlib
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .redis import redis

IDEMPOTENCY_TTL_SECONDS = 86_400

IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=1,
        max_length=128,
        description="Client-generated unique key; required on money-touching POSTs",
    ),
]


class IdempotentOperation:
    def __init__(self, replayed: bool, response: dict[str, Any] | None) -> None:
        self.replayed = replayed
        self.response = response


@asynccontextmanager
async def idempotent_operation(
    session: AsyncSession, *, scope: str, key: str, body: bytes
) -> AsyncGenerator[IdempotentOperation, None]:
    body_hash = hashlib.sha256(body).hexdigest()
    claim_key = f"idem:{scope}:{key}"
    response_key = f"idemresp:{scope}:{key}"

    claimed = await redis.set(claim_key, body_hash, nx=True, ex=IDEMPOTENCY_TTL_SECONDS)
    if not claimed:
        stored_hash = await redis.get(claim_key)
        if stored_hash != body_hash:
            raise HTTPException(status_code=409, detail="idempotency_key_reused")
        cached = await redis.get(response_key)
        if cached is None:
            # first attempt is still running (or died before caching) — retry later
            raise HTTPException(status_code=409, detail="idempotent_request_in_flight")
        yield IdempotentOperation(replayed=True, response=json.loads(cached))
        return

    op = IdempotentOperation(replayed=False, response=None)
    try:
        yield op
    except BaseException:
        await redis.delete(claim_key)  # release so the client can retry
        raise
    # Commit BEFORE caching: a cached response must describe durable state.
    # This must be the handler's final DB interaction (see deps.get_session).
    await session.commit()
    if op.response is not None:
        await redis.set(
            response_key, json.dumps(op.response), ex=IDEMPOTENCY_TTL_SECONDS
        )
