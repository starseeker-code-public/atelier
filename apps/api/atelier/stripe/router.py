import logging
from typing import Annotated

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel

from ..auth.deps import CurrentOwner
from ..deps import PlatformSessionDep
from ..orders import service as orders_service
from . import service
from .webhooks import claim_event, verify_event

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
        session, tenant_id=owner.tenant_id, owner_email=owner.email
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

    if not await claim_event(event.id):  # layer 2: at-most-once
        return WebhookAck(status="duplicate")

    if event.type == "account.updated":
        applied = await service.apply_account_updated(session, data=event.data.object.to_dict())
        logger.info("stripe.webhook account.updated applied=%s event=%s", applied, event.id)
    elif event.type == "payment_intent.succeeded":
        applied = await orders_service.apply_payment_intent_succeeded(
            session, data=event.data.object.to_dict()
        )
        logger.info("stripe.webhook pi.succeeded applied=%s event=%s", applied, event.id)
    elif event.type == "payment_intent.payment_failed":
        applied = await orders_service.apply_payment_intent_failed(
            session, data=event.data.object.to_dict()
        )
        logger.info("stripe.webhook pi.failed applied=%s event=%s", applied, event.id)
    else:
        logger.info("stripe.webhook unhandled type=%s event=%s", event.type, event.id)

    return WebhookAck(status="processed")
