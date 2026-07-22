"""Phase 5 DoD: cart → checkout → paid via webhooks, idempotency, refunds."""

import json
import uuid
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from atelier.db import PlatformSessionLocal
from atelier.main import app
from atelier.models import (
    Inventory,
    Payment,
    Product,
    ProductStatus,
    StripeAccount,
    Tenant,
    Variant,
)
from atelier.settings import settings

from .util import (
    PLATFORM_HOST,
    TEST_PASSWORD,
    make_client,
    signup_owner_and_login,
    stripe_signature,
    unique_slug,
)


def client() -> AsyncClient:
    return make_client(app)


def idem() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


@dataclass
class Shop:
    slug: str
    host: dict[str, str]
    tenant_id: UUID
    variant_id: UUID
    owner_token: str
    customer_email: str


async def setup_shop(c: AsyncClient, *, stock: int = 3, price_minor: int = 5000) -> Shop:
    """Owner signup via API, then seed catalog + a charges-enabled Stripe account."""
    slug = unique_slug("shop")
    owner_token = await signup_owner_and_login(c, slug)

    async with PlatformSessionLocal() as s, s.begin():
        tenant = (await s.scalars(select(Tenant).where(Tenant.slug == slug))).one()
        s.add(
            StripeAccount(
                tenant_id=tenant.id,
                stripe_account_id=f"acct_{slug}",
                country="US",
                details_submitted=True,
                charges_enabled=True,
                payouts_enabled=True,
            )
        )
        product = Product(
            tenant_id=tenant.id, title="Raku Bowl", slug="raku-bowl", status=ProductStatus.PUBLISHED
        )
        s.add(product)
        await s.flush()
        variant = Variant(
            tenant_id=tenant.id,
            product_id=product.id,
            sku=f"SKU-{slug}",
            attributes={"size": "M"},
            price_minor=price_minor,
            currency="USD",
        )
        s.add(variant)
        await s.flush()
        s.add(Inventory(variant_id=variant.id, tenant_id=tenant.id, stock_count=stock))
        tenant_id, variant_id = tenant.id, variant.id

    host = {"host": f"{slug}.atelier.localhost"}
    email = f"buyer-{slug}@example.com"
    r = await c.post(
        "/auth/customer/register", json={"email": email, "password": TEST_PASSWORD}, headers=host
    )
    assert r.status_code == 201, r.text
    return Shop(
        slug=slug,
        host=host,
        tenant_id=tenant_id,
        variant_id=variant_id,
        owner_token=owner_token,
        customer_email=email,
    )


async def stock_of(variant_id: UUID) -> int:
    async with PlatformSessionLocal() as s:
        inv = await s.get(Inventory, variant_id)
        assert inv is not None
        return inv.stock_count


async def cart_with_items(c: AsyncClient, shop: Shop, quantity: int = 2) -> dict[str, Any]:
    r = await c.post("/cart", headers={**shop.host, **idem()})
    assert r.status_code == 201, r.text
    order = r.json()
    r = await c.post(
        "/cart/items",
        json={"order_id": order["id"], "variant_id": str(shop.variant_id), "quantity": quantity},
        headers={**shop.host, **idem()},
    )
    assert r.status_code == 200, r.text
    result: dict[str, Any] = r.json()
    return result


def pi_event(event_type: str, *, payment_intent_id: str, order_id: str, tenant_id: str) -> bytes:
    return json.dumps(
        {
            "id": f"evt_{uuid.uuid4().hex}",
            "object": "event",
            "api_version": "2024-06-20",
            "created": 1_700_000_000,
            "type": event_type,
            "data": {
                "object": {
                    "id": payment_intent_id,
                    "object": "payment_intent",
                    "latest_charge": f"ch_{uuid.uuid4().hex[:16]}",
                    "metadata": {"order_id": order_id, "tenant_id": tenant_id},
                }
            },
        }
    ).encode()


async def deliver(c: AsyncClient, shop: Shop, payload: bytes) -> str:
    r = await c.post(
        "/stripe/webhook",
        content=payload,
        headers={
            **PLATFORM_HOST,
            "Content-Type": "application/json",
            "Stripe-Signature": stripe_signature(payload, settings.stripe_webhook_signing_secret),
        },
    )
    assert r.status_code == 200, r.text
    status: str = r.json()["status"]
    return status


async def test_full_purchase_flow(fake_payments: dict[str, int]) -> None:
    from atelier.email.backend import ConsoleEmailBackend

    async with client() as c:
        shop = await setup_shop(c)
        order = await cart_with_items(c, shop, quantity=2)
        assert order["total_minor"] == 10_000
        assert order["subtotal_minor"] == 10_000

        r = await c.post(
            "/checkout", json={"order_id": order["id"]}, headers={**shop.host, **idem()}
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["client_secret"].startswith("cs_test_")
        assert body["order"]["state"] == "paying"
        assert await stock_of(shop.variant_id) == 1  # reserved at checkout

        pi_id = f"pi_{order['id'].replace('-', '')[:20]}"
        payload = pi_event(
            "payment_intent.succeeded",
            payment_intent_id=pi_id,
            order_id=order["id"],
            tenant_id=str(shop.tenant_id),
        )
        assert await deliver(c, shop, payload) == "processed"

        r = await c.get(f"/orders/{order['id']}", headers=shop.host)
        assert r.json()["state"] == "paid"
        assert await stock_of(shop.variant_id) == 1  # unchanged at paid

        # replaying the same event 4 more times changes nothing
        for _ in range(4):
            assert await deliver(c, shop, payload) == "duplicate"
        # a NEW event id for the same intent is also skipped (state guard)
        payload2 = pi_event(
            "payment_intent.succeeded",
            payment_intent_id=pi_id,
            order_id=order["id"],
            tenant_id=str(shop.tenant_id),
        )
        assert await deliver(c, shop, payload2) == "processed"  # acked, but skipped

    async with PlatformSessionLocal() as s:
        payments = (
            await s.scalars(select(Payment).where(Payment.order_id == UUID(order["id"])))
        ).all()
    assert len(payments) == 1  # exactly one charge row despite 6 deliveries
    assert payments[0].amount_minor == 10_000
    assert payments[0].application_fee_minor == 500  # 5%

    confirmations = [m for m in ConsoleEmailBackend.outbox if "confirmed" in m.subject]
    assert len(confirmations) == 1
    assert confirmations[0].to == shop.customer_email


async def test_idempotency_replay_conflict_and_missing_key(
    fake_payments: dict[str, int],
) -> None:
    async with client() as c:
        shop = await setup_shop(c)

        # replay: same key returns the same cart, creates only one order
        key = {"Idempotency-Key": uuid.uuid4().hex}
        r1 = await c.post("/cart", headers={**shop.host, **key})
        r2 = await c.post("/cart", headers={**shop.host, **key})
        assert r1.status_code == 201 and r2.status_code == 201
        assert r1.json()["id"] == r2.json()["id"]

        # same key, different body → 409
        order = await cart_with_items(c, shop, quantity=1)
        key2 = {"Idempotency-Key": uuid.uuid4().hex}
        item_req = {"order_id": order["id"], "variant_id": str(shop.variant_id)}
        r = await c.post(
            "/cart/items", json={**item_req, "quantity": 1}, headers={**shop.host, **key2}
        )
        assert r.status_code == 200
        r = await c.post(
            "/cart/items", json={**item_req, "quantity": 2}, headers={**shop.host, **key2}
        )
        assert r.status_code == 409

        # missing key on money-touching POSTs → 422
        for path, body in [
            ("/cart", None),
            ("/cart/items", {**item_req, "quantity": 1}),
            ("/checkout", {"order_id": order["id"]}),
            (f"/orders/{order['id']}/cancel", None),
        ]:
            r = await c.post(path, json=body, headers=shop.host)
            assert r.status_code == 422, path

        # checkout replay: stripe called once, same client_secret
        key3 = {"Idempotency-Key": uuid.uuid4().hex}
        r1 = await c.post(
            "/checkout", json={"order_id": order["id"]}, headers={**shop.host, **key3}
        )
        r2 = await c.post(
            "/checkout", json={"order_id": order["id"]}, headers={**shop.host, **key3}
        )
        assert r1.status_code == r2.status_code == 200
        assert r1.json()["client_secret"] == r2.json()["client_secret"]
        assert fake_payments["create_pi"] == 1
        # cart holds qty 2 (1 + merged 1); reserved exactly once → 3 - 2 = 1
        assert await stock_of(shop.variant_id) == 1


async def test_checkout_insufficient_stock_rolls_back(fake_payments: dict[str, int]) -> None:
    async with client() as c:
        shop = await setup_shop(c, stock=3)
        order = await cart_with_items(c, shop, quantity=10)
        r = await c.post(
            "/checkout", json={"order_id": order["id"]}, headers={**shop.host, **idem()}
        )
        assert r.status_code == 409
        assert r.json()["detail"] == "out_of_stock"
        assert await stock_of(shop.variant_id) == 3  # untouched
        assert fake_payments["create_pi"] == 0  # no money moved
        r = await c.get(f"/orders/{order['id']}", headers=shop.host)
        assert r.json()["state"] == "pending"  # still a cart; customer can fix it


async def test_checkout_requires_charges_enabled(fake_payments: dict[str, int]) -> None:
    async with client() as c:
        shop = await setup_shop(c)
        async with PlatformSessionLocal() as s, s.begin():
            account = (
                await s.scalars(
                    select(StripeAccount).where(StripeAccount.tenant_id == shop.tenant_id)
                )
            ).one()
            account.charges_enabled = False
        order = await cart_with_items(c, shop)
        r = await c.post(
            "/checkout", json={"order_id": order["id"]}, headers={**shop.host, **idem()}
        )
        assert r.status_code == 409
        assert r.json()["detail"] == "payments_not_enabled"


async def test_cancel_paying_order_restocks_and_cancels_intent(
    fake_payments: dict[str, int],
) -> None:
    async with client() as c:
        shop = await setup_shop(c)
        order = await cart_with_items(c, shop, quantity=2)
        await c.post("/checkout", json={"order_id": order["id"]}, headers={**shop.host, **idem()})
        assert await stock_of(shop.variant_id) == 1

        r = await c.post(f"/orders/{order['id']}/cancel", headers={**shop.host, **idem()})
        assert r.status_code == 200
        assert r.json()["state"] == "cancelled"
        assert await stock_of(shop.variant_id) == 3  # restocked
        assert fake_payments["cancel_pi"] == 1


async def test_payment_failed_webhook_cancels_and_restocks(
    fake_payments: dict[str, int],
) -> None:
    async with client() as c:
        shop = await setup_shop(c)
        order = await cart_with_items(c, shop, quantity=3)
        await c.post("/checkout", json={"order_id": order["id"]}, headers={**shop.host, **idem()})
        assert await stock_of(shop.variant_id) == 0

        pi_id = f"pi_{order['id'].replace('-', '')[:20]}"
        payload = pi_event(
            "payment_intent.payment_failed",
            payment_intent_id=pi_id,
            order_id=order["id"],
            tenant_id=str(shop.tenant_id),
        )
        assert await deliver(c, shop, payload) == "processed"
        r = await c.get(f"/orders/{order['id']}", headers=shop.host)
        assert r.json()["state"] == "cancelled"
        assert await stock_of(shop.variant_id) == 3


async def test_refund_paid_order(fake_payments: dict[str, int]) -> None:
    async with client() as c:
        shop = await setup_shop(c)
        order = await cart_with_items(c, shop, quantity=1)
        await c.post("/checkout", json={"order_id": order["id"]}, headers={**shop.host, **idem()})
        pi_id = f"pi_{order['id'].replace('-', '')[:20]}"
        await deliver(
            c,
            shop,
            pi_event(
                "payment_intent.succeeded",
                payment_intent_id=pi_id,
                order_id=order["id"],
                tenant_id=str(shop.tenant_id),
            ),
        )

        # customer cannot refund; owner can
        r = await c.post(f"/orders/{order['id']}/refund", headers={**shop.host, **idem()})
        assert r.status_code == 401
        r = await c.post(
            f"/orders/{order['id']}/refund",
            headers={
                **PLATFORM_HOST,
                **idem(),
                "Authorization": f"Bearer {shop.owner_token}",
            },
        )
        assert r.status_code == 200, r.text
        assert r.json()["state"] == "refunded"
        assert fake_payments["refund"] == 1

    async with PlatformSessionLocal() as s:
        payments = (
            await s.scalars(select(Payment).where(Payment.order_id == UUID(order["id"])))
        ).all()
    by_kind = {p.kind.value: p for p in payments}
    assert sorted(by_kind) == ["charge", "refund"]
    # charge fee + refund fee net to zero: the full refund returns the fee
    assert by_kind["charge"].application_fee_minor == 250  # 5% of 5000
    assert by_kind["refund"].application_fee_minor == -250
    assert sum(p.application_fee_minor for p in payments) == 0


def test_refund_reverses_transfer_and_application_fee(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real Connect refund MUST reverse the transfer and return the fee,
    or the platform eats ~95% of every refund (destination-charge semantics)."""
    import stripe

    from atelier.settings import settings
    from atelier.stripe import service as stripe_service

    captured: dict[str, object] = {}

    class FakeRefunds:
        def create(self, *, params: dict[str, object], options: dict[str, object]) -> object:
            captured.update(params)
            return type("R", (), {"id": "re_test_123"})()

    class FakeClient:
        refunds = FakeRefunds()

    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_dummy")
    monkeypatch.setattr(stripe, "StripeClient", lambda *a, **k: FakeClient())

    refund_id = stripe_service._create_refund_sync(payment_intent_id="pi_test", order_id="ord_test")

    assert refund_id == "re_test_123"
    assert captured["reverse_transfer"] is True
    assert captured["refund_application_fee"] is True


async def test_paid_order_is_immutable(fake_payments: dict[str, int]) -> None:
    async with client() as c:
        shop = await setup_shop(c)
        order = await cart_with_items(c, shop, quantity=1)
        await c.post("/checkout", json={"order_id": order["id"]}, headers={**shop.host, **idem()})
        pi_id = f"pi_{order['id'].replace('-', '')[:20]}"
        await deliver(
            c,
            shop,
            pi_event(
                "payment_intent.succeeded",
                payment_intent_id=pi_id,
                order_id=order["id"],
                tenant_id=str(shop.tenant_id),
            ),
        )
        r = await c.post(
            "/cart/items",
            json={"order_id": order["id"], "variant_id": str(shop.variant_id), "quantity": 1},
            headers={**shop.host, **idem()},
        )
        assert r.status_code == 409
        item_id = order["items"][0]["id"]
        r = await c.delete(f"/cart/items/{item_id}", headers=shop.host)
        assert r.status_code == 409


async def test_webhook_failure_releases_claim_for_retry(
    fake_payments: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A crash mid-processing must not eat the event: the claim is released and
    Stripe's retry (same event id) gets processed."""
    from atelier.orders import service as orders_service_module

    async with client() as c:
        shop = await setup_shop(c)
        order = await cart_with_items(c, shop, quantity=1)
        await c.post("/checkout", json={"order_id": order["id"]}, headers={**shop.host, **idem()})
        pi_id = f"pi_{order['id'].replace('-', '')[:20]}"
        payload = pi_event(
            "payment_intent.succeeded",
            payment_intent_id=pi_id,
            order_id=order["id"],
            tenant_id=str(shop.tenant_id),
        )
        headers = {
            **PLATFORM_HOST,
            "Content-Type": "application/json",
            "Stripe-Signature": stripe_signature(payload, settings.stripe_webhook_signing_secret),
        }

        real_applier = orders_service_module.apply_payment_intent_succeeded
        boom = {"armed": True}

        async def flaky_applier(session: object, **kwargs: object) -> object:
            if boom["armed"]:
                boom["armed"] = False
                raise RuntimeError("transient db blip")
            return await real_applier(session, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(orders_service_module, "apply_payment_intent_succeeded", flaky_applier)

        # first delivery crashes (ASGITransport propagates the 500's exception)
        with pytest.raises(RuntimeError, match="transient db blip"):
            await c.post("/stripe/webhook", content=payload, headers=headers)

        r = await c.post("/stripe/webhook", content=payload, headers=headers)
        assert r.status_code == 200
        assert r.json()["status"] == "processed"  # retry actually processed
        r = await c.get(f"/orders/{order['id']}", headers=shop.host)
        assert r.json()["state"] == "paid"


async def test_cancel_paying_aborts_when_stripe_rejects_pi_cancel(
    fake_payments: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """If the PI can't be cancelled (payment just went through), the order must
    stay paying and let the webhook decide — never cancel + restock anyway."""
    import stripe as stripe_lib

    from atelier.stripe import service as stripe_service_module

    def rejecting_cancel(payment_intent_id: str) -> None:
        raise stripe_lib.InvalidRequestError(  # type: ignore[no-untyped-call]
            "PaymentIntent already succeeded", param="payment_intent"
        )

    async with client() as c:
        shop = await setup_shop(c)
        order = await cart_with_items(c, shop, quantity=2)
        await c.post("/checkout", json={"order_id": order["id"]}, headers={**shop.host, **idem()})
        monkeypatch.setattr(stripe_service_module, "_cancel_payment_intent_sync", rejecting_cancel)
        r = await c.post(f"/orders/{order['id']}/cancel", headers={**shop.host, **idem()})
        assert r.status_code == 409
        assert r.json()["detail"] == "payment_in_progress"
        r = await c.get(f"/orders/{order['id']}", headers=shop.host)
        assert r.json()["state"] == "paying"
        assert await stock_of(shop.variant_id) == 1  # hold NOT released


async def test_refund_requires_idempotency_key(fake_payments: dict[str, int]) -> None:
    async with client() as c:
        shop = await setup_shop(c)
        order = await cart_with_items(c, shop, quantity=1)
        r = await c.post(
            f"/orders/{order['id']}/refund",
            headers={**PLATFORM_HOST, "Authorization": f"Bearer {shop.owner_token}"},
        )
    assert r.status_code == 422


async def test_stripe_fake_mode_full_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    """STRIPE_FAKE=true runs checkout → webhook → paid with zero Stripe calls
    (used by local dev and Playwright e2e). No fake_payments fixture here —
    the seams themselves short-circuit."""
    from atelier.stripe.service import fake_payment_intent_id

    monkeypatch.setattr(settings, "stripe_fake", True)
    async with client() as c:
        shop = await setup_shop(c)
        order = await cart_with_items(c, shop, quantity=1)
        r = await c.post(
            "/checkout", json={"order_id": order["id"]}, headers={**shop.host, **idem()}
        )
        assert r.status_code == 200, r.text
        assert r.json()["client_secret"].startswith("cs_fake_")

        payload = pi_event(
            "payment_intent.succeeded",
            payment_intent_id=fake_payment_intent_id(order["id"]),
            order_id=order["id"],
            tenant_id=str(shop.tenant_id),
        )
        assert await deliver(c, shop, payload) == "processed"
        r = await c.get(f"/orders/{order['id']}", headers=shop.host)
        assert r.json()["state"] == "paid"


def test_stripe_fake_mode_refused_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    from atelier.stripe import service as stripe_service_module

    monkeypatch.setattr(settings, "stripe_fake", True)
    monkeypatch.setattr(settings, "environment", "production")
    with pytest.raises(RuntimeError, match="never be enabled in production"):
        stripe_service_module._fake_mode()


async def test_customers_cannot_see_each_others_orders(fake_payments: dict[str, int]) -> None:
    async with client() as c:
        shop = await setup_shop(c)
        order = await cart_with_items(c, shop, quantity=1)

    # a different customer of the SAME tenant
    async with client() as c2:
        r = await c2.post(
            "/auth/customer/register",
            json={"email": f"other-{shop.slug}@example.com", "password": TEST_PASSWORD},
            headers=shop.host,
        )
        assert r.status_code == 201
        r = await c2.get(f"/orders/{order['id']}", headers=shop.host)
        assert r.status_code == 404
        r = await c2.post(f"/orders/{order['id']}/cancel", headers={**shop.host, **idem()})
        assert r.status_code == 404


async def test_state_transitions_audited(fake_payments: dict[str, int]) -> None:
    async with client() as c:
        shop = await setup_shop(c)
        order = await cart_with_items(c, shop, quantity=1)
        await c.post("/checkout", json={"order_id": order["id"]}, headers={**shop.host, **idem()})
        pi_id = f"pi_{order['id'].replace('-', '')[:20]}"
        await deliver(
            c,
            shop,
            pi_event(
                "payment_intent.succeeded",
                payment_intent_id=pi_id,
                order_id=order["id"],
                tenant_id=str(shop.tenant_id),
            ),
        )

    async with PlatformSessionLocal() as s:
        from atelier.models import AuditLog

        actions = (
            await s.scalars(
                select(AuditLog.action)
                .where(AuditLog.target_id == order["id"])
                .order_by(AuditLog.created_at)
            )
        ).all()
    assert actions == ["order.paying", "order.paid"]
