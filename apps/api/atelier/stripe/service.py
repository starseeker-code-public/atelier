"""Stripe Connect Express onboarding (brief §9).

The Stripe SDK is sync; calls run in a thread. The three raw API calls are
kept as small module-level seams so tests can monkeypatch them without
touching the flow logic. NEVER call these seams with live keys in tests.
"""

import asyncio
from dataclasses import dataclass
from uuid import UUID

import stripe
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import StripeAccount, Tenant
from ..settings import settings


def _client() -> stripe.StripeClient:
    if not settings.stripe_secret_key:
        raise HTTPException(status_code=503, detail="stripe_not_configured")
    return stripe.StripeClient(settings.stripe_secret_key)


@dataclass(frozen=True)
class AccountStatus:
    stripe_account_id: str
    details_submitted: bool
    charges_enabled: bool
    payouts_enabled: bool


def _create_express_account_sync(*, country: str, email: str) -> str:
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
    dashboard = f"https://dashboard.{settings.base_domain}"
    link = _client().account_links.create(
        params={
            "account": account_id,
            "refresh_url": f"{dashboard}/settings/payments?refresh=1",
            "return_url": f"{dashboard}/settings/payments?return=1",
            "type": "account_onboarding",
        }
    )
    return str(link.url)


def _retrieve_account_sync(account_id: str) -> AccountStatus:
    account = _client().accounts.retrieve(account_id)
    return AccountStatus(
        stripe_account_id=account.id,
        details_submitted=bool(account.details_submitted),
        charges_enabled=bool(account.charges_enabled),
        payouts_enabled=bool(account.payouts_enabled),
    )


async def start_onboarding(session: AsyncSession, *, tenant_id: UUID, owner_email: str) -> str:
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


async def apply_account_updated(session: AsyncSession, *, data: dict[str, object]) -> bool:
    """`account.updated` webhook: refresh capability flags. True if applied."""
    account_id = data.get("id")
    account = (
        await session.scalars(
            select(StripeAccount).where(StripeAccount.stripe_account_id == str(account_id))
        )
    ).first()
    if account is None:
        return False  # not one of ours (e.g. test-mode noise) — ack anyway
    account.details_submitted = bool(data.get("details_submitted"))
    account.charges_enabled = bool(data.get("charges_enabled"))
    account.payouts_enabled = bool(data.get("payouts_enabled"))
    await session.flush()
    return True
