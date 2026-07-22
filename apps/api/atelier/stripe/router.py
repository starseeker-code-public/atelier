import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel

from ..audit.service import audit_row
from ..auth.deps import CurrentOwner
from ..deps import PlatformSessionDep
from ..orders import service as orders_service
from . import service
from .webhooks import claim_event, mark_event_done, release_event, verify_event

logger = logging.getLogger("atelier.stripe")

router = APIRouter(prefix="/stripe", tags=["stripe"])


class OnboardingLinkOut(BaseModel):
    url: str


class AccountStatusOut(BaseModel):
    connected: bool
    details_submitted: bool = False
    charges_enabled: bool = False
    payouts_enabled: bool = False


@router.post("/connect")
async def connect(owner: CurrentOwner, session: PlatformSessionDep) -> OnboardingLinkOut:
    """Create/reuse the Express account and hand back the hosted KYC URL."""
    url = await service.start_onboarding(
        session, tenant_id=owner.tenant_id, owner_id=owner.id, owner_email=owner.email
    )
    return OnboardingLinkOut(url=url)


@router.get("/account/status")
async def account_status(owner: CurrentOwner, session: PlatformSessionDep) -> AccountStatusOut:
    account = await service.refresh_account_status(session, tenant_id=owner.tenant_id)
    if account is None:
        return AccountStatusOut(connected=False)
    return AccountStatusOut(
        connected=True,
        details_submitted=account.details_submitted,
        charges_enabled=account.charges_enabled,
        payouts_enabled=account.payouts_enabled,
    )


class WebhookAck(BaseModel):
    status: str


@router.post("/webhook")
async def webhook(
    request: Request,
    session: PlatformSessionDep,
    stripe_signature: Annotated[str | None, Header()] = None,
) -> WebhookAck:
    payload = await request.body()
    event = verify_event(payload, stripe_signature)  # layer 1: nothing runs unverified

    claim = await claim_event(event.id)  # layer 2: exactly-once
    if claim == "done":
        return WebhookAck(status="duplicate")
    if claim == "processing":
        # another worker is on it; non-2xx → Stripe retries later
        raise HTTPException(status_code=409, detail="event_in_progress")

    try:
        tenant_id: UUID | None = None
        if event.type == "account.updated":
            tenant_id = await service.apply_account_updated(
                session, data=event.data.object.to_dict()
            )
        elif event.type == "payment_intent.succeeded":
            tenant_id = await orders_service.apply_payment_intent_succeeded(
                session, data=event.data.object.to_dict()
            )
        elif event.type == "payment_intent.payment_failed":
            tenant_id = await orders_service.apply_payment_intent_failed(
                session, data=event.data.object.to_dict()
            )
        else:
            logger.info("stripe.webhook unhandled type=%s event=%s", event.type, event.id)

        if tenant_id is not None:  # §13.2: every processed webhook is audited
            session.add(
                audit_row(
                    tenant_id=tenant_id,
                    action=f"stripe.{event.type}",
                    target_type="stripe_event",
                    target_id=event.id,
                    after={"applied": True},
                )
            )
        # Commit BEFORE promoting the claim: a crash anywhere above releases
        # the event so Stripe's retry gets processed instead of dropped.
        await session.commit()
    except BaseException:
        await release_event(event.id)
        raise
    await mark_event_done(event.id)
    logger.info(
        "stripe.webhook processed type=%s event=%s applied=%s",
        event.type,
        event.id,
        tenant_id is not None,
    )
    return WebhookAck(status="processed")
