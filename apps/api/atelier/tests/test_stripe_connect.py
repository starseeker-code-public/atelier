"""Phase 4 DoD: onboarding flow, webhook signature rejection, event dedupe."""

import json
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from atelier.db import PlatformSessionLocal
from atelier.main import app
from atelier.models import StripeAccount, Tenant
from atelier.settings import settings
from atelier.stripe import service
from atelier.stripe.service import AccountStatus

from .util import PLATFORM_HOST, signup_owner_and_login, stripe_signature, unique_slug


def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture
def fake_stripe(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """Replace the three SDK seams; count calls."""
    calls = {"create": 0, "link": 0, "retrieve": 0}

    def fake_create(*, country: str, email: str) -> str:
        calls["create"] += 1
        return f"acct_test{uuid.uuid4().hex[:12]}"

    def fake_link(*, account_id: str) -> str:
        calls["link"] += 1
        return f"https://connect.stripe.com/setup/s/{account_id}"

    def fake_retrieve(account_id: str) -> AccountStatus:
        calls["retrieve"] += 1
        return AccountStatus(
            stripe_account_id=account_id,
            details_submitted=True,
            charges_enabled=True,
            payouts_enabled=False,
        )

    monkeypatch.setattr(service, "_create_express_account_sync", fake_create)
    monkeypatch.setattr(service, "_create_account_link_sync", fake_link)
    monkeypatch.setattr(service, "_retrieve_account_sync", fake_retrieve)
    return calls


def account_updated_event(account_id: str, **flags: bool) -> bytes:
    return json.dumps(
        {
            "id": f"evt_{uuid.uuid4().hex}",
            "object": "event",
            "api_version": "2024-06-20",
            "created": 1_700_000_000,
            "type": "account.updated",
            "data": {
                "object": {
                    "id": account_id,
                    "object": "account",
                    "details_submitted": flags.get("details_submitted", True),
                    "charges_enabled": flags.get("charges_enabled", True),
                    "payouts_enabled": flags.get("payouts_enabled", True),
                }
            },
        }
    ).encode()


async def stored_account(slug: str) -> StripeAccount | None:
    async with PlatformSessionLocal() as s:
        tenant = (await s.scalars(select(Tenant).where(Tenant.slug == slug))).first()
        assert tenant is not None
        return (
            await s.scalars(select(StripeAccount).where(StripeAccount.tenant_id == tenant.id))
        ).first()


async def test_connect_creates_account_once_and_returns_kyc_url(
    fake_stripe: dict[str, int],
) -> None:
    slug = unique_slug("stc")
    async with client() as c:
        token = await signup_owner_and_login(c, slug)
        auth = {**PLATFORM_HOST, "Authorization": f"Bearer {token}"}

        r = await c.post("/stripe/connect", headers=auth)
        assert r.status_code == 200, r.text
        assert r.json()["url"].startswith("https://connect.stripe.com/")

        # second click reuses the account, mints a fresh link
        r = await c.post("/stripe/connect", headers=auth)
        assert r.status_code == 200

    assert fake_stripe["create"] == 1
    assert fake_stripe["link"] == 2
    account = await stored_account(slug)
    assert account is not None
    assert account.stripe_account_id.startswith("acct_test")


async def test_account_status_before_and_after_connect(fake_stripe: dict[str, int]) -> None:
    slug = unique_slug("sts")
    async with client() as c:
        token = await signup_owner_and_login(c, slug)
        auth = {**PLATFORM_HOST, "Authorization": f"Bearer {token}"}

        r = await c.get("/stripe/account/status", headers=auth)
        assert r.status_code == 200
        assert r.json() == {
            "connected": False,
            "details_submitted": False,
            "charges_enabled": False,
            "payouts_enabled": False,
        }

        await c.post("/stripe/connect", headers=auth)
        r = await c.get("/stripe/account/status", headers=auth)
        assert r.json() == {
            "connected": True,
            "details_submitted": True,
            "charges_enabled": True,
            "payouts_enabled": False,  # fake_retrieve reports payouts pending
        }


async def test_connect_requires_auth() -> None:
    async with client() as c:
        assert (await c.post("/stripe/connect", headers=PLATFORM_HOST)).status_code == 401


async def test_connect_without_stripe_key_is_503() -> None:
    # no seams patched; settings.stripe_secret_key is empty in tests
    slug = unique_slug("nok")
    async with client() as c:
        token = await signup_owner_and_login(c, slug)
        r = await c.post(
            "/stripe/connect", headers={**PLATFORM_HOST, "Authorization": f"Bearer {token}"}
        )
    assert r.status_code == 503


async def test_webhook_account_updated_applies_flags(fake_stripe: dict[str, int]) -> None:
    slug = unique_slug("wha")
    async with client() as c:
        token = await signup_owner_and_login(c, slug)
        auth = {**PLATFORM_HOST, "Authorization": f"Bearer {token}"}
        await c.post("/stripe/connect", headers=auth)
        account = await stored_account(slug)
        assert account is not None

        payload = account_updated_event(account.stripe_account_id, payouts_enabled=True)
        r = await c.post(
            "/stripe/webhook",
            content=payload,
            headers={
                **PLATFORM_HOST,
                "Stripe-Signature": stripe_signature(
                    payload, settings.stripe_webhook_signing_secret
                ),
                "Content-Type": "application/json",
            },
        )
    assert r.status_code == 200, r.text
    assert r.json() == {"status": "processed"}
    refreshed = await stored_account(slug)
    assert refreshed is not None
    assert refreshed.payouts_enabled is True
    assert refreshed.charges_enabled is True


async def test_webhook_rejects_forged_signature(fake_stripe: dict[str, int]) -> None:
    slug = unique_slug("whf")
    async with client() as c:
        token = await signup_owner_and_login(c, slug)
        await c.post(
            "/stripe/connect", headers={**PLATFORM_HOST, "Authorization": f"Bearer {token}"}
        )
        account = await stored_account(slug)
        assert account is not None

        payload = account_updated_event(account.stripe_account_id)
        for headers in [
            {},  # missing signature
            {"Stripe-Signature": "t=1,v1=deadbeef"},  # forged
            {"Stripe-Signature": stripe_signature(payload, "whsec_wrong_secret")},
        ]:
            r = await c.post(
                "/stripe/webhook",
                content=payload,
                headers={**PLATFORM_HOST, "Content-Type": "application/json", **headers},
            )
            assert r.status_code == 400, headers

    refreshed = await stored_account(slug)
    assert refreshed is not None
    assert refreshed.details_submitted is False  # nothing was applied


async def test_webhook_dedupes_replayed_events(fake_stripe: dict[str, int]) -> None:
    slug = unique_slug("whd")
    async with client() as c:
        token = await signup_owner_and_login(c, slug)
        await c.post(
            "/stripe/connect", headers={**PLATFORM_HOST, "Authorization": f"Bearer {token}"}
        )
        account = await stored_account(slug)
        assert account is not None

        payload = account_updated_event(account.stripe_account_id)
        headers = {
            **PLATFORM_HOST,
            "Content-Type": "application/json",
            "Stripe-Signature": stripe_signature(payload, settings.stripe_webhook_signing_secret),
        }
        statuses = []
        for _ in range(5):
            r = await c.post("/stripe/webhook", content=payload, headers=headers)
            statuses.append(r.json()["status"])
    assert statuses == ["processed", "duplicate", "duplicate", "duplicate", "duplicate"]
