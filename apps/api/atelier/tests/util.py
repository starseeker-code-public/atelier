"""Shared test helpers: tenant-scoped sessions and object-graph seeding."""

import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING
from uuid import UUID

import httpx
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atelier.db import PlatformSessionLocal, SessionLocal
from atelier.models import (
    AuditLog,
    Inventory,
    Order,
    OrderItem,
    Payment,
    PaymentKind,
    Product,
    ProductStatus,
    ShippingLabel,
    StripeAccount,
    Tenant,
    User,
    UserRole,
    Variant,
)

if TYPE_CHECKING:
    from fastapi import FastAPI


def make_client(app: "FastAPI") -> AsyncClient:
    """Test client that echoes the double-submit CSRF cookie on mutating
    requests — exactly what the storefront SPA does."""
    client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")

    async def _add_csrf(request: httpx.Request) -> None:
        if (
            request.method in {"POST", "PUT", "PATCH", "DELETE"}
            and "x-csrf-token" not in request.headers
        ):
            csrf = client.cookies.get("atelier_csrf")
            if csrf:
                request.headers["X-CSRF-Token"] = csrf

    client.event_hooks = {"request": [_add_csrf]}
    return client


# Every table that carries tenant_id — must stay in sync with the RLS migration.
TENANT_TABLES = [
    "users",
    "stripe_accounts",
    "products",
    "variants",
    "inventory",
    "orders",
    "order_items",
    "payments",
    "shipping_labels",
    "audit_logs",
]


@asynccontextmanager
async def tenant_session(tenant_id: UUID | None) -> AsyncGenerator[AsyncSession, None]:
    """App-role session exactly as `deps.get_session` builds it."""
    async with SessionLocal() as session, session.begin():
        if tenant_id is not None:
            await session.execute(
                text("SELECT set_config('app.tenant_id', :tid, true)"),
                {"tid": str(tenant_id)},
            )
        yield session


def unique_slug(prefix: str = "shop") -> str:
    return f"{prefix}{uuid.uuid4().hex[:10]}"


TEST_PASSWORD = "correct-horse-battery"
PLATFORM_HOST = {"host": "atelier.localhost"}


async def signup_owner_and_login(client: "AsyncClient", slug: str) -> str:
    """Owner signup + login via the API. Returns a bearer access token."""
    r = await client.post(
        "/auth/owner/signup",
        json={
            "email": f"owner-{slug}@example.com",
            "password": TEST_PASSWORD,
            "slug": slug,
            "display_name": "Test Atelier",
            "default_currency": "USD",
            "country": "US",
        },
        headers=PLATFORM_HOST,
    )
    assert r.status_code == 201, r.text
    r = await client.post(
        "/auth/owner/login",
        json={"email": f"owner-{slug}@example.com", "password": TEST_PASSWORD},
        headers=PLATFORM_HOST,
    )
    assert r.status_code == 200, r.text
    token: str = r.json()["access_token"]
    return token


def stripe_signature(payload: bytes, secret: str) -> str:
    """A genuine Stripe-scheme signature header for `payload`."""
    import hashlib
    import hmac
    import time

    t = int(time.time())
    mac = hmac.new(secret.encode(), f"{t}.{payload.decode()}".encode(), hashlib.sha256)
    return f"t={t},v1={mac.hexdigest()}"


async def seed_tenant_graph(slug: str) -> UUID:
    """One row in every business table for a fresh tenant. Returns tenant id."""
    async with PlatformSessionLocal() as s, s.begin():
        t = Tenant(slug=slug, display_name=slug.title(), default_currency="USD", country="US")
        s.add(t)
        await s.flush()
        owner = User(
            tenant_id=t.id,
            email=f"owner@{slug}.example",
            password_hash="not-a-real-hash",
            role=UserRole.OWNER,
        )
        s.add_all(
            [
                owner,
                StripeAccount(tenant_id=t.id, stripe_account_id=f"acct_{slug}", country="US"),
            ]
        )
        p = Product(
            tenant_id=t.id, title=f"Bowl {slug}", slug="bowl", status=ProductStatus.PUBLISHED
        )
        s.add(p)
        await s.flush()
        v = Variant(
            tenant_id=t.id, product_id=p.id, sku=f"SKU-{slug}", price_minor=5000, currency="USD"
        )
        s.add(v)
        await s.flush()
        o = Order(
            tenant_id=t.id,
            customer_user_id=owner.id,
            currency="USD",
            subtotal_minor=5000,
            total_minor=5000,
        )
        s.add_all([o, Inventory(variant_id=v.id, tenant_id=t.id, stock_count=3)])
        await s.flush()
        s.add_all(
            [
                OrderItem(
                    tenant_id=t.id,
                    order_id=o.id,
                    variant_id=v.id,
                    quantity=1,
                    unit_price_minor=5000,
                    title_snapshot="Bowl",
                ),
                Payment(
                    tenant_id=t.id,
                    order_id=o.id,
                    kind=PaymentKind.CHARGE,
                    amount_minor=5000,
                    currency="USD",
                ),
                ShippingLabel(
                    tenant_id=t.id, order_id=o.id, carrier="usps", tracking_number=f"TRK-{slug}"
                ),
                AuditLog(
                    tenant_id=t.id,
                    action="order.created",
                    target_type="order",
                    target_id=str(o.id),
                ),
            ]
        )
        return t.id
