from httpx import ASGITransport, AsyncClient

from atelier.main import app

from .util import seed_tenant_graph, unique_slug


def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_tenant_subdomain_resolves() -> None:
    slug = unique_slug("potter")
    await seed_tenant_graph(slug)
    async with client() as c:
        r = await c.get("/storefront/tenant", headers={"host": f"{slug}.atelier.localhost"})
    assert r.status_code == 200
    body = r.json()
    assert body["slug"] == slug
    assert body["default_currency"] == "USD"
    assert "stripe" not in str(body).lower()  # no internal ids leak


async def test_unknown_subdomain_is_404() -> None:
    async with client() as c:
        r = await c.get("/storefront/tenant", headers={"host": "doesnotexist.atelier.localhost"})
    assert r.status_code == 404
    assert r.json()["detail"] == "tenant_not_found"


async def test_platform_hosts_have_no_tenant() -> None:
    async with client() as c:
        for host in ["atelier.localhost", "www.atelier.localhost", "api.atelier.localhost"]:
            r = await c.get("/storefront/tenant", headers={"host": host})
            assert r.status_code == 404, host


async def test_nested_subdomain_is_404() -> None:
    async with client() as c:
        r = await c.get("/storefront/tenant", headers={"host": "a.b.atelier.localhost"})
    assert r.status_code == 404


async def test_healthz_works_on_any_host() -> None:
    slug = unique_slug("weaver")
    await seed_tenant_graph(slug)
    async with client() as c:
        for host in ["atelier.localhost", f"{slug}.atelier.localhost", "localhost"]:
            r = await c.get("/healthz", headers={"host": host})
            assert r.status_code == 200, host
