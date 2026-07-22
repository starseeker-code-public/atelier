"""End-to-end coverage of deps.get_session — the real RLS request path:
middleware resolves the tenant, the dependency sets the GUC, RLS scopes rows."""

from httpx import ASGITransport, AsyncClient

from atelier.main import app

from .util import seed_tenant_graph, unique_slug


def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_storefront_products_are_tenant_scoped() -> None:
    slug_a = unique_slug("mua")
    slug_b = unique_slug("mub")
    await seed_tenant_graph(slug_a)
    await seed_tenant_graph(slug_b)

    async with client() as c:
        ra = await c.get("/storefront/products", headers={"host": f"{slug_a}.atelier.localhost"})
        rb = await c.get("/storefront/products", headers={"host": f"{slug_b}.atelier.localhost"})

    assert ra.status_code == 200 and rb.status_code == 200
    titles_a = {p["title"] for p in ra.json()}
    titles_b = {p["title"] for p in rb.json()}
    assert titles_a == {f"Bowl {slug_a}"}
    assert titles_b == {f"Bowl {slug_b}"}


async def test_no_guc_leak_across_pooled_connections() -> None:
    """Sequential requests A → platform → B on the same pool must never
    see each other's rows (session-level GUC would leak here)."""
    slug_a = unique_slug("leaka")
    slug_b = unique_slug("leakb")
    await seed_tenant_graph(slug_a)
    await seed_tenant_graph(slug_b)

    async with client() as c:
        for _ in range(3):
            ra = await c.get(
                "/storefront/products", headers={"host": f"{slug_a}.atelier.localhost"}
            )
            assert {p["title"] for p in ra.json()} == {f"Bowl {slug_a}"}
            rb = await c.get(
                "/storefront/products", headers={"host": f"{slug_b}.atelier.localhost"}
            )
            assert {p["title"] for p in rb.json()} == {f"Bowl {slug_b}"}


async def test_trailing_dot_fqdn_host_resolves() -> None:
    slug = unique_slug("fqdn")
    await seed_tenant_graph(slug)
    async with client() as c:
        r = await c.get("/storefront/tenant", headers={"host": f"{slug}.atelier.localhost.:8000"})
    assert r.status_code == 200
    assert r.json()["slug"] == slug
