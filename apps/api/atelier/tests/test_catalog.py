"""Phase 6 DoD: variants render on storefront + dashboard, SKU unique per
tenant, and concurrent checkouts cannot oversell."""

import asyncio
import uuid
from typing import Any

from httpx import ASGITransport, AsyncClient

from atelier.main import app

from .test_checkout import setup_shop, stock_of
from .util import PLATFORM_HOST, signup_owner_and_login, unique_slug


def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def idem() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


async def create_product_with_variant(
    c: AsyncClient, auth: dict[str, str], *, sku: str, stock: int = 5
) -> tuple[dict[str, Any], dict[str, Any]]:
    r = await c.post(
        "/dashboard/products",
        json={"title": "Walnut Board", "slug": f"board-{sku.lower()}", "description": "Hand cut."},
        headers=auth,
    )
    assert r.status_code == 201, r.text
    product = r.json()
    r = await c.post(
        f"/dashboard/products/{product['id']}/variants",
        json={"sku": sku, "attributes": {"finish": "oiled"}, "price_minor": 12_000},
        headers=auth,
    )
    assert r.status_code == 201, r.text
    variant = r.json()
    r = await c.put(
        f"/dashboard/variants/{variant['id']}/stock", json={"stock_count": stock}, headers=auth
    )
    assert r.status_code == 200, r.text
    return product, r.json()


async def test_dashboard_catalog_crud_and_storefront_detail() -> None:
    slug = unique_slug("cat")
    async with client() as c:
        token = await signup_owner_and_login(c, slug)
        auth = {**PLATFORM_HOST, "Authorization": f"Bearer {token}"}

        product, variant = await create_product_with_variant(c, auth, sku="WB-001", stock=5)
        assert variant["currency"] == "USD"  # forced from tenant, not client input
        assert variant["stock_count"] == 5

        # dashboard list shows drafts
        r = await c.get("/dashboard/products", headers=auth)
        assert [p["id"] for p in r.json()] == [product["id"]]
        assert r.json()[0]["status"] == "draft"

        # draft is invisible on the storefront
        host = {"host": f"{slug}.atelier.localhost"}
        r = await c.get(f"/storefront/products/{product['slug']}", headers=host)
        assert r.status_code == 404
        r = await c.get("/storefront/products", headers=host)
        assert r.json() == []

        # publish → storefront shows detail incl. variants and live stock
        r = await c.patch(
            f"/dashboard/products/{product['id']}", json={"status": "published"}, headers=auth
        )
        assert r.status_code == 200 and r.json()["status"] == "published"
        r = await c.get(f"/storefront/products/{product['slug']}", headers=host)
        assert r.status_code == 200
        detail = r.json()
        assert detail["variants"][0]["sku"] == "WB-001"
        assert detail["variants"][0]["stock_count"] == 5
        assert detail["variants"][0]["price_minor"] == 12_000

        # price update reflects on the storefront
        r = await c.patch(
            f"/dashboard/variants/{variant['id']}", json={"price_minor": 15_000}, headers=auth
        )
        assert r.status_code == 200
        r = await c.get(f"/storefront/products/{product['slug']}", headers=host)
        assert r.json()["variants"][0]["price_minor"] == 15_000


async def test_sku_unique_per_tenant_but_not_globally() -> None:
    slug_a, slug_b = unique_slug("ska"), unique_slug("skb")
    async with client() as c:
        token_a = await signup_owner_and_login(c, slug_a)
        token_b = await signup_owner_and_login(c, slug_b)
        auth_a = {**PLATFORM_HOST, "Authorization": f"Bearer {token_a}"}
        auth_b = {**PLATFORM_HOST, "Authorization": f"Bearer {token_b}"}

        product_a, _ = await create_product_with_variant(c, auth_a, sku="DUP-1")
        # same SKU again in tenant A → 409
        r = await c.post(
            f"/dashboard/products/{product_a['id']}/variants",
            json={"sku": "DUP-1", "price_minor": 100},
            headers=auth_a,
        )
        assert r.status_code == 409
        # same SKU in tenant B → fine
        await create_product_with_variant(c, auth_b, sku="DUP-1")


async def test_owner_cannot_touch_other_tenants_catalog() -> None:
    slug_a, slug_b = unique_slug("oca"), unique_slug("ocb")
    async with client() as c:
        token_a = await signup_owner_and_login(c, slug_a)
        token_b = await signup_owner_and_login(c, slug_b)
        auth_a = {**PLATFORM_HOST, "Authorization": f"Bearer {token_a}"}
        auth_b = {**PLATFORM_HOST, "Authorization": f"Bearer {token_b}"}

        product_a, variant_a = await create_product_with_variant(c, auth_a, sku="ISO-1")

        # owner B sees nothing of A's — reads, writes, stock: all 404 via RLS
        r = await c.get(f"/dashboard/products/{product_a['id']}", headers=auth_b)
        assert r.status_code == 404
        r = await c.patch(
            f"/dashboard/products/{product_a['id']}", json={"title": "Hacked"}, headers=auth_b
        )
        assert r.status_code == 404
        r = await c.put(
            f"/dashboard/variants/{variant_a['id']}/stock",
            json={"stock_count": 999},
            headers=auth_b,
        )
        assert r.status_code == 404
        r = await c.get("/dashboard/products", headers=auth_b)
        assert r.json() == []


async def test_concurrent_checkouts_cannot_oversell(fake_payments: dict[str, int]) -> None:
    """Brief §11.3: 10 simultaneous checkouts against stock of 3 → exactly 3 succeed."""
    async with client() as c:
        shop = await setup_shop(c, stock=3)

        async def one_checkout() -> int:
            r = await c.post("/cart", headers={**shop.host, **idem()})
            order_id = r.json()["id"]
            r = await c.post(
                "/cart/items",
                json={"order_id": order_id, "variant_id": str(shop.variant_id), "quantity": 1},
                headers={**shop.host, **idem()},
            )
            assert r.status_code == 200, r.text
            r = await c.post(
                "/checkout", json={"order_id": order_id}, headers={**shop.host, **idem()}
            )
            return r.status_code

        results = await asyncio.gather(*[one_checkout() for _ in range(10)])

    assert sorted(results) == [200, 200, 200, 409, 409, 409, 409, 409, 409, 409]
    assert await stock_of(shop.variant_id) == 0
    assert fake_payments["create_pi"] == 3  # money only ever moved for secured stock
