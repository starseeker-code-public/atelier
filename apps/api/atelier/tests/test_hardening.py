"""Phase 11 DoD: security headers on every response, CSRF double-submit on
cookie-auth'd mutations, token-endpoint rate limits."""

import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from atelier.main import app
from atelier.settings import settings

from .util import TEST_PASSWORD, make_client, seed_tenant_graph, unique_slug


def client() -> AsyncClient:
    return make_client(app)


def raw_client() -> AsyncClient:
    """No CSRF echo — behaves like a cross-site attacker's form post."""
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_security_headers_present_on_all_responses() -> None:
    async with client() as c:
        for path in ["/healthz", "/storefront/tenant", "/does-not-exist"]:
            r = await c.get(path, headers={"host": "atelier.localhost"})
            assert r.headers["x-frame-options"] == "DENY", path
            assert r.headers["x-content-type-options"] == "nosniff", path
            assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin", path
            assert "camera=()" in r.headers["permissions-policy"], path
            assert r.headers["content-security-policy"].startswith("default-src 'none'"), path
            # HSTS only in production (tests run with environment=test)
            assert "strict-transport-security" not in r.headers, path


async def test_csrf_blocks_cookie_auth_mutations_without_token() -> None:
    slug = unique_slug("csrf")
    await seed_tenant_graph(slug)
    host = {"host": f"{slug}.atelier.localhost"}
    email = f"csrf-{slug}@example.com"

    async with raw_client() as c:
        r = await c.post(
            "/auth/customer/register",  # exempt: establishes the session
            json={"email": email, "password": TEST_PASSWORD},
            headers=host,
        )
        assert r.status_code == 201
        assert c.cookies.get("atelier_csrf")  # double-submit cookie issued

        # session cookie present but no X-CSRF-Token header → blocked
        r = await c.post("/cart", headers={**host, "Idempotency-Key": uuid.uuid4().hex})
        assert r.status_code == 403
        assert r.json()["detail"] == "csrf_failed"

        # wrong token → blocked
        r = await c.post(
            "/cart",
            headers={
                **host,
                "Idempotency-Key": uuid.uuid4().hex,
                "X-CSRF-Token": "attacker-guess",
            },
        )
        assert r.status_code == 403

        # correct token → allowed
        csrf = c.cookies.get("atelier_csrf")
        assert csrf is not None
        r = await c.post(
            "/cart",
            headers={**host, "Idempotency-Key": uuid.uuid4().hex, "X-CSRF-Token": csrf},
        )
        assert r.status_code == 201

        # GETs never require it
        assert (await c.get("/auth/customer/me", headers=host)).status_code == 200


async def test_csrf_ignores_cookieless_requests() -> None:
    """Bearer-auth'd dashboard and webhook calls carry no session cookie."""
    async with raw_client() as c:
        r = await c.post("/stripe/connect", headers={"host": "atelier.localhost"})
        assert r.status_code == 401  # rejected by auth, not by CSRF


async def test_token_endpoints_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "token_rate_capacity", 3)
    async with client() as c:
        statuses = []
        for _ in range(4):
            r = await c.post(
                "/auth/verify",
                json={"token": "not-a-real-token"},
                headers={"host": "atelier.localhost"},
            )
            statuses.append(r.status_code)
    assert statuses == [400, 400, 400, 429]
