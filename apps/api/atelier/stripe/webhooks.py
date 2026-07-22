"""Stripe webhook intake (invariant #6).

Three layers, in order, before any state change:
1. signature verification with the signing secret → 400, nothing else runs
2. event-id dedupe in Redis (SET NX, 7-day TTL) → replays ack 200, change nothing
3. per-event state guards (e.g. order state machine, Phase 5)

Handlers must stay fast (<200 ms budget): DB writes only. Heavier work moves
to Celery in Phase 9 — the intake contract (verify + dedupe + ack) is stable.
"""

import stripe
from fastapi import HTTPException

from ..redis import redis
from ..settings import settings

EVENT_DEDUPE_TTL_SECONDS = 7 * 24 * 3600


def verify_event(payload: bytes, signature_header: str | None) -> stripe.Event:
    if not settings.stripe_webhook_signing_secret:
        raise HTTPException(status_code=503, detail="stripe_not_configured")
    if not signature_header:
        raise HTTPException(status_code=400, detail="missing_signature")
    try:
        event: stripe.Event = stripe.Webhook.construct_event(  # type: ignore[no-untyped-call]
            payload, signature_header, settings.stripe_webhook_signing_secret
        )
    except (stripe.SignatureVerificationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="invalid_signature") from exc
    return event


# Short lease on the in-flight state: a worker killed mid-processing (SIGKILL,
# OOM) can't release its claim, so the lease must expire fast enough for
# Stripe's retry schedule to reclaim the event. Processing is DB writes plus
# at most one Stripe call — two minutes is generous.
PROCESSING_LEASE_SECONDS = 120


async def claim_event(event_id: str) -> str:
    """Atomically claim an event id. Returns:

    - "claimed"    — we own it; process, then mark_event_done / release_event
    - "done"       — fully processed earlier → ack as duplicate
    - "processing" — another worker holds the lease right now → non-2xx so
                     Stripe retries (and can reclaim once the lease expires)

    The claim is only promoted to "done" (7-day TTL) AFTER the DB commit — a
    handler crash releases it, a dead worker's lease lapses; either way
    Stripe's retry gets processed, not dropped. If a lease ever lapses
    mid-flight, the conditional state transitions make the replay a no-op.
    """
    key = f"stripe:evt:{event_id}"
    if await redis.set(key, "processing", nx=True, ex=PROCESSING_LEASE_SECONDS):
        return "claimed"
    return "done" if await redis.get(key) == "done" else "processing"


async def mark_event_done(event_id: str) -> None:
    await redis.set(f"stripe:evt:{event_id}", "done", ex=EVENT_DEDUPE_TTL_SECONDS)


async def release_event(event_id: str) -> None:
    await redis.delete(f"stripe:evt:{event_id}")
