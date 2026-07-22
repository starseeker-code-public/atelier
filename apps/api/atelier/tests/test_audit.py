"""Phase 8 DoD: dashboard audit view with filters; request metadata captured;
webhooks audited. (DB-level append-only guard is covered in test_rls.py.)"""

import uuid
from typing import Any

from httpx import ASGITransport, AsyncClient

from atelier.main import app

from .test_catalog import create_product_with_variant
from .test_checkout import cart_with_items, deliver, pi_event, setup_shop
from .util import PLATFORM_HOST, signup_owner_and_login, unique_slug


def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def idem() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


async def fetch_audit(
    c: AsyncClient, auth: dict[str, str], **params: str | int
) -> list[dict[str, Any]]:
    r = await c.get("/dashboard/audit", headers=auth, params=params)
    assert r.status_code == 200, r.text
    entries: list[dict[str, Any]] = r.json()
    return entries


async def test_dashboard_writes_are_audited_with_request_meta() -> None:
    slug = unique_slug("audm")
    async with client() as c:
        token = await signup_owner_and_login(c, slug)
        auth = {**PLATFORM_HOST, "Authorization": f"Bearer {token}"}
        product, variant = await create_product_with_variant(c, auth, sku="AUD-1", stock=4)
        await c.patch(
            f"/dashboard/products/{product['id']}", json={"status": "published"}, headers=auth
        )

        entries = await fetch_audit(c, auth)
        actions = [e["action"] for e in entries]
        for expected in (
            "tenant.created",
            "product.created",
            "variant.created",
            "inventory.set_stock",
            "product.updated",
        ):
            assert expected in actions, actions

        stock_entry = next(e for e in entries if e["action"] == "inventory.set_stock")
        assert stock_entry["before"] == {"stock_count": 0}
        assert stock_entry["after"] == {"stock_count": 4}
        assert stock_entry["actor_user_id"] is not None
        assert stock_entry["ip"]  # request meta captured
        assert stock_entry["request_id"]

        # filters
        only_stock = await fetch_audit(c, auth, action="inventory.set_stock")
        assert {e["action"] for e in only_stock} == {"inventory.set_stock"}
        none_future = await fetch_audit(c, auth, created_after="2099-01-01T00:00:00Z")
        assert none_future == []


async def test_webhooks_and_transitions_are_audited(fake_payments: dict[str, int]) -> None:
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

        auth = {**PLATFORM_HOST, "Authorization": f"Bearer {shop.owner_token}"}
        entries = await fetch_audit(c, auth, limit=100)
        actions = [e["action"] for e in entries]
        assert "order.paying" in actions
        assert "order.paid" in actions
        assert "stripe.payment_intent.succeeded" in actions

        paying = next(e for e in entries if e["action"] == "order.paying")
        assert paying["actor_user_id"] is not None  # the customer
        paid = next(e for e in entries if e["action"] == "order.paid")
        assert paid["actor_user_id"] is None  # system (webhook)


async def test_audit_view_is_tenant_scoped() -> None:
    slug_a, slug_b = unique_slug("audx"), unique_slug("audy")
    async with client() as c:
        token_a = await signup_owner_and_login(c, slug_a)
        token_b = await signup_owner_and_login(c, slug_b)
        auth_a = {**PLATFORM_HOST, "Authorization": f"Bearer {token_a}"}
        auth_b = {**PLATFORM_HOST, "Authorization": f"Bearer {token_b}"}
        await create_product_with_variant(c, auth_a, sku="AUD-A")

        entries_b = await fetch_audit(c, auth_b, limit=500)
        target_ids = {e["target_id"] for e in entries_b}
        entries_a = await fetch_audit(c, auth_a, action="product.created")
        assert entries_a, "tenant A should see its own product.created"
        assert entries_a[0]["target_id"] not in target_ids
