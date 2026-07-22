"""Phase 9 DoD: Postmark delivery with retries, Celery/RabbitMQ config,
Beat jobs, fulfillment emails. Broker-less: task bodies and cron logic are
exercised directly; queue wiring is asserted on the Celery app config."""

import asyncio
import uuid

import httpx
import pytest
import respx
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text

from atelier.celery_app import celery_app
from atelier.cron.tasks import expire_stale_pending_orders, reconcile_inventory_counts
from atelier.db import PlatformSessionLocal
from atelier.email import tasks as email_tasks
from atelier.email.backend import ConsoleEmailBackend, EmailMessage
from atelier.email.postmark import POSTMARK_API, send_via_postmark_sync
from atelier.main import app
from atelier.models import Order, OrderState, Product, ProductStatus, Tenant, Variant
from atelier.settings import settings

from .test_checkout import cart_with_items, deliver, pi_event, setup_shop
from .util import PLATFORM_HOST, unique_slug

pytestmark = pytest.mark.usefixtures("_postmark_token")


@pytest.fixture
def _postmark_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "postmark_server_token", "pm-test-token")


def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def idem() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


# ── Postmark backend ──────────────────────────────────────────────────────────


@respx.mock
def test_postmark_send_success() -> None:
    route = respx.post(POSTMARK_API).mock(
        return_value=httpx.Response(200, json={"MessageID": "pm-123", "ErrorCode": 0})
    )
    message_id = send_via_postmark_sync(
        EmailMessage(to="artisan@example.com", subject="Hi", body="Hello")
    )
    assert message_id == "pm-123"
    request = route.calls.last.request
    assert request.headers["X-Postmark-Server-Token"] == "pm-test-token"
    import json

    payload = json.loads(request.content)
    assert payload["To"] == "artisan@example.com"
    assert payload["From"] == settings.postmark_from_email
    assert payload["TextBody"] == "Hello"


@respx.mock
def test_postmark_send_failure_raises() -> None:
    respx.post(POSTMARK_API).mock(return_value=httpx.Response(500, json={"ErrorCode": 500}))
    with pytest.raises(httpx.HTTPStatusError):
        send_via_postmark_sync(EmailMessage(to="a@example.com", subject="s", body="b"))


def test_postmark_unconfigured_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "postmark_server_token", "")
    with pytest.raises(RuntimeError, match="postmark_not_configured"):
        send_via_postmark_sync(EmailMessage(to="a@example.com", subject="s", body="b"))


# ── Celery wiring (brief §14.1) ───────────────────────────────────────────────


def test_celery_configuration() -> None:
    conf = celery_app.conf
    assert conf.task_acks_late is True
    assert conf.task_reject_on_worker_lost is True
    assert conf.worker_prefetch_multiplier == 1
    assert conf.task_routes["atelier.email.*"] == {"queue": "email"}
    assert conf.task_routes["atelier.stripe.*"] == {"queue": "stripe"}
    assert set(conf.beat_schedule) == {"expire-pending-orders", "reconcile-inventory"}
    # retry policy on every email task: exponential backoff, 5 attempts
    for name, task in celery_app.tasks.items():
        if name.startswith("atelier.email."):
            assert task.max_retries == 5, name
            assert task.retry_backoff is True, name


# ── Task bodies end-to-end (worker-local engine + Postmark) ───────────────────


async def test_send_order_confirmation_task_body(fake_payments: dict[str, int]) -> None:
    async with client() as c:
        shop = await setup_shop(c)
        order = await cart_with_items(c, shop, quantity=2)

    with respx.mock:
        route = respx.post(POSTMARK_API).mock(
            return_value=httpx.Response(200, json={"MessageID": "pm-task-1"})
        )
        # task bodies use asyncio.run — run them off the test loop
        await asyncio.to_thread(email_tasks.send_order_confirmation.run, order["id"])

    import json

    payload = json.loads(route.calls.last.request.content)
    assert payload["To"] == shop.customer_email
    assert "Raku Bowl" in payload["TextBody"]
    assert "100.00 USD" in payload["TextBody"]  # 2 x 5000 minor


# ── Lifecycle emails through the API (console backend) ───────────────────────


async def test_fulfillment_flow_sends_shipping_email(
    fake_payments: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "postmark_server_token", "")  # console path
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

        r = await c.post(f"/dashboard/orders/{order['id']}/fulfill", headers=auth)
        assert r.status_code == 200, r.text
        assert r.json()["state"] == "fulfilling"
        # repeat fulfill → 409 (state machine)
        assert (
            await c.post(f"/dashboard/orders/{order['id']}/fulfill", headers=auth)
        ).status_code == 409

        r = await c.post(
            f"/dashboard/orders/{order['id']}/ship",
            json={"carrier": "usps", "tracking_number": "9400-1234-5678"},
            headers=auth,
        )
        assert r.status_code == 200, r.text
        assert r.json()["state"] == "shipped"

    shipping = [m for m in ConsoleEmailBackend.outbox if "shipped" in m.subject]
    assert len(shipping) == 1
    assert shipping[0].to == shop.customer_email
    assert "9400-1234-5678" in shipping[0].body

    # refund after shipping → refund email
    async with client() as c:
        r = await c.post(
            f"/orders/{order['id']}/refund",
            headers={**PLATFORM_HOST, **idem(), "Authorization": f"Bearer {shop.owner_token}"},
        )
        assert r.status_code == 200
    refunds = [m for m in ConsoleEmailBackend.outbox if "refund" in m.subject.lower()]
    assert len(refunds) == 1
    assert "50.00 USD" in refunds[0].body


# ── Beat jobs ─────────────────────────────────────────────────────────────────


async def test_expire_stale_pending_orders(fake_payments: dict[str, int]) -> None:
    async with client() as c:
        shop = await setup_shop(c)
        stale = await cart_with_items(c, shop, quantity=1)
        fresh = await cart_with_items(c, shop, quantity=1)

    async with PlatformSessionLocal() as s, s.begin():
        await s.execute(
            text("UPDATE orders SET created_at = now() - interval '25 hours' WHERE id = :oid"),
            {"oid": stale["id"]},
        )

    async with PlatformSessionLocal() as s:
        expired = await expire_stale_pending_orders(s)
        await s.commit()
    assert expired >= 1

    async with PlatformSessionLocal() as s:
        stale_state = (await s.scalars(select(Order.state).where(Order.id == stale["id"]))).one()
        fresh_state = (await s.scalars(select(Order.state).where(Order.id == fresh["id"]))).one()
    assert stale_state == OrderState.CANCELLED
    assert fresh_state == OrderState.PENDING


async def test_reconcile_inventory_counts() -> None:
    slug = unique_slug("rec")
    async with PlatformSessionLocal() as s, s.begin():
        tenant = Tenant(slug=slug, display_name="R", default_currency="USD", country="US")
        s.add(tenant)
        await s.flush()
        product = Product(
            tenant_id=tenant.id, title="Lone", slug="lone", status=ProductStatus.PUBLISHED
        )
        s.add(product)
        await s.flush()
        # variant WITHOUT an inventory row — the anomaly the sweep must find
        s.add(
            Variant(
                tenant_id=tenant.id,
                product_id=product.id,
                sku=f"LONE-{slug}",
                price_minor=100,
                currency="USD",
            )
        )

    async with PlatformSessionLocal() as s:
        summary = await reconcile_inventory_counts(s)
    assert summary["variants_missing_inventory"] >= 1
    assert summary["negative_stock_rows"] == 0
