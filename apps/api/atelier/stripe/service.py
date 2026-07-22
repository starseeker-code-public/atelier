"""Stripe Connect Express onboarding (brief §9).

The Stripe SDK is sync; calls run in a thread. The three raw API calls are
kept as small module-level seams so tests can monkeypatch them without
touching the flow logic. NEVER call these seams with live keys in tests.
"""

import asyncio
from dataclasses import dataclass
from uuid import UUID, uuid4

import stripe
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit.service import audit_row
from ..models import StripeAccount, Tenant
from ..settings import settings


def _client() -> stripe.StripeClient:
    if not settings.stripe_secret_key:
        raise HTTPException(status_code=503, detail="stripe_not_configured")
    return stripe.StripeClient(settings.stripe_secret_key)


def _fake_mode() -> bool:
    """STRIPE_FAKE=true short-circuits the seams with deterministic fakes so
    local dev / Playwright e2e run the full money flow without Stripe. Hard
    refusal in production — this must never be a live-mode footgun."""
    if not settings.stripe_fake:
        return False
    if settings.environment == "production":
        raise RuntimeError("STRIPE_FAKE must never be enabled in production")
    return True


def fake_payment_intent_id(order_id: str) -> str:
    """Deterministic so e2e can construct matching webhook events."""
    return f"pi_fake_{order_id.replace('-', '')[:24]}"


@dataclass(frozen=True)
class AccountStatus:
    stripe_account_id: str
    details_submitted: bool
    charges_enabled: bool
    payouts_enabled: bool


def _create_express_account_sync(*, country: str, email: str) -> str:
    if _fake_mode():
        return f"acct_fake_{uuid4().hex[:16]}"
    account = _client().accounts.create(
        params={
            "type": "express",
            "country": country,
            "email": email,
            "capabilities": {
                "card_payments": {"requested": True},
                "transfers": {"requested": True},
            },
        }
    )
    return str(account.id)


def _create_account_link_sync(*, account_id: str) -> str:
    # /stripe is the dashboard's connect-status page; it refreshes on mount
    dashboard = f"https://dashboard.{settings.base_domain}"
    if _fake_mode():
        return f"{dashboard}/stripe?fake_onboarding={account_id}"
    link = _client().account_links.create(
        params={
            "account": account_id,
            "refresh_url": f"{dashboard}/stripe?refresh=1",
            "return_url": f"{dashboard}/stripe?return=1",
            "type": "account_onboarding",
        }
    )
    return str(link.url)


@dataclass(frozen=True)
class PaymentIntentRef:
    payment_intent_id: str
    client_secret: str


def _create_payment_intent_sync(
    *,
    amount_minor: int,
    currency: str,
    application_fee_minor: int,
    destination_account_id: str,
    order_id: str,
    tenant_id: str,
) -> PaymentIntentRef:
    """Destination charge with an application fee (brief §10.3). The Stripe-side
    idempotency key includes the amount: identical retries reuse the same PI
    (no double-charge), while a re-checkout after a cart edit gets a fresh PI
    instead of Stripe's idempotency_error (the stale PI simply expires)."""
    if _fake_mode():
        return PaymentIntentRef(
            payment_intent_id=fake_payment_intent_id(order_id),
            client_secret=f"cs_fake_{uuid4().hex}",
        )
    intent = _client().payment_intents.create(
        params={
            "amount": amount_minor,
            "currency": currency.lower(),
            "automatic_payment_methods": {"enabled": True},
            "application_fee_amount": application_fee_minor,
            "transfer_data": {"destination": destination_account_id},
            "metadata": {"order_id": order_id, "tenant_id": tenant_id},
        },
        options={"idempotency_key": f"pi:{order_id}:{amount_minor}"},
    )
    return PaymentIntentRef(
        payment_intent_id=str(intent.id), client_secret=str(intent.client_secret)
    )


def _cancel_payment_intent_sync(payment_intent_id: str) -> None:
    if _fake_mode():
        return
    _client().payment_intents.cancel(payment_intent_id)


def _create_refund_sync(*, payment_intent_id: str, order_id: str) -> str:
    """Full refund of a Connect DESTINATION charge (brief §10.3).

    reverse_transfer + refund_application_fee are mandatory here: without them
    Stripe refunds the customer from the PLATFORM balance while the artisan
    keeps the transferred funds and the platform keeps a fee it's returning —
    i.e. the platform eats ~95% of every refund. With them, the transfer to
    the connected account is clawed back and the application fee is returned,
    so a full refund is net-zero for the platform.
    """
    if _fake_mode():
        return f"re_fake_{uuid4().hex[:16]}"
    refund = _client().refunds.create(
        params={
            "payment_intent": payment_intent_id,
            "reverse_transfer": True,
            "refund_application_fee": True,
        },
        options={"idempotency_key": f"refund:{order_id}"},
    )
    return str(refund.id)


def _retrieve_account_sync(account_id: str) -> AccountStatus:
    if _fake_mode():
        return AccountStatus(
            stripe_account_id=account_id,
            details_submitted=True,
            charges_enabled=True,
            payouts_enabled=True,
        )
    account = _client().accounts.retrieve(account_id)
    return AccountStatus(
        stripe_account_id=account.id,
        details_submitted=bool(account.details_submitted),
        charges_enabled=bool(account.charges_enabled),
        payouts_enabled=bool(account.payouts_enabled),
    )


async def start_onboarding(
    session: AsyncSession, *, tenant_id: UUID, owner_id: UUID, owner_email: str
) -> str:
    """Create (or reuse) the Express account and return the hosted KYC URL."""
    tenant = await session.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="tenant_not_found")

    account = (
        await session.scalars(select(StripeAccount).where(StripeAccount.tenant_id == tenant_id))
    ).first()
    if account is None:
        account_id = await asyncio.to_thread(
            _create_express_account_sync, country=tenant.country, email=owner_email
        )
        account = StripeAccount(
            tenant_id=tenant_id,
            stripe_account_id=account_id,
            country=tenant.country,
        )
        session.add(account)
        session.add(
            audit_row(
                tenant_id=tenant_id,
                actor_user_id=owner_id,
                action="stripe.onboarding_started",
                target_type="stripe_account",
                target_id=account_id,
            )
        )
        await session.flush()

    return await asyncio.to_thread(_create_account_link_sync, account_id=account.stripe_account_id)


async def refresh_account_status(session: AsyncSession, *, tenant_id: UUID) -> StripeAccount | None:
    """Pull live status from Stripe and persist it (used on return from KYC)."""
    account = (
        await session.scalars(select(StripeAccount).where(StripeAccount.tenant_id == tenant_id))
    ).first()
    if account is None:
        return None
    status = await asyncio.to_thread(_retrieve_account_sync, account.stripe_account_id)
    account.details_submitted = status.details_submitted
    account.charges_enabled = status.charges_enabled
    account.payouts_enabled = status.payouts_enabled
    await session.flush()
    return account


async def apply_account_updated(session: AsyncSession, *, data: dict[str, object]) -> UUID | None:
    """`account.updated` webhook: refresh capability flags.
    Returns the tenant id when applied, None when not one of ours."""
    account_id = data.get("id")
    account = (
        await session.scalars(
            select(StripeAccount).where(StripeAccount.stripe_account_id == str(account_id))
        )
    ).first()
    if account is None:
        return None  # not one of ours (e.g. test-mode noise) — ack anyway
    account.details_submitted = bool(data.get("details_submitted"))
    account.charges_enabled = bool(data.get("charges_enabled"))
    account.payouts_enabled = bool(data.get("payouts_enabled"))
    await session.flush()
    return account.tenant_id
