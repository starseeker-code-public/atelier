"""Phase 3 DoD: signup/login/verify/reset round-trips, rate limits,
no password in logs."""

import logging
import re
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from atelier.email.backend import ConsoleEmailBackend
from atelier.main import app
from atelier.settings import settings

from .util import seed_tenant_graph, unique_slug

PASSWORD = "correct-horse-battery"


def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def platform(c: AsyncClient) -> dict[str, str]:
    return {"host": "atelier.localhost"}


def last_email_token() -> str:
    body = ConsoleEmailBackend.outbox[-1].body
    match = re.search(r"token: (\S+)", body)
    assert match, body
    return match.group(1)


def owner_payload(slug: str) -> dict[str, str]:
    return {
        "email": f"owner-{slug}@example.com",
        "password": PASSWORD,
        "slug": slug,
        "display_name": "Test Atelier",
        "default_currency": "usd",
        "country": "us",
    }


async def test_owner_signup_verify_login_me_refresh_roundtrip() -> None:
    slug = unique_slug("own")
    async with client() as c:
        r = await c.post("/auth/owner/signup", json=owner_payload(slug), headers=platform(c))
        assert r.status_code == 201, r.text
        assert r.json()["tenant_slug"] == slug

        # verification email arrived; token verifies
        token = last_email_token()
        r = await c.post("/auth/verify", json={"token": token}, headers=platform(c))
        assert r.status_code == 204
        # token is single-use
        r = await c.post("/auth/verify", json={"token": token}, headers=platform(c))
        assert r.status_code == 400

        # login
        r = await c.post(
            "/auth/owner/login",
            json={"email": f"OWNER-{slug}@example.com", "password": PASSWORD},  # case-insensitive
            headers=platform(c),
        )
        assert r.status_code == 200, r.text
        access = r.json()["access_token"]
        assert c.cookies.get("atelier_refresh")

        r = await c.get(
            "/auth/owner/me",
            headers={**platform(c), "Authorization": f"Bearer {access}"},
        )
        assert r.status_code == 200
        assert r.json()["email"] == f"owner-{slug}@example.com"
        assert r.json()["email_verified"] is True

        # refresh mints a fresh access token
        r = await c.post("/auth/owner/refresh", headers=platform(c))
        assert r.status_code == 200
        assert r.json()["access_token"]


async def test_owner_signup_conflicts_and_validation() -> None:
    slug = unique_slug("con")
    async with client() as c:
        assert (
            await c.post("/auth/owner/signup", json=owner_payload(slug), headers=platform(c))
        ).status_code == 201
        # same slug
        r = await c.post("/auth/owner/signup", json=owner_payload(slug), headers=platform(c))
        assert r.status_code == 409
        # same owner email, new slug
        payload = owner_payload(unique_slug("con")) | {"email": f"owner-{slug}@example.com"}
        r = await c.post("/auth/owner/signup", json=payload, headers=platform(c))
        assert r.status_code == 409
        # reserved slug
        r = await c.post(
            "/auth/owner/signup",
            json=owner_payload(unique_slug("con")) | {"slug": "www"},
            headers=platform(c),
        )
        assert r.status_code == 422
        # malformed slug
        r = await c.post(
            "/auth/owner/signup",
            json=owner_payload(unique_slug("con")) | {"slug": "Bad_Slug"},
            headers=platform(c),
        )
        assert r.status_code == 422


async def test_owner_login_rate_limited_after_5_attempts() -> None:
    slug = unique_slug("rate")
    async with client() as c:
        await c.post("/auth/owner/signup", json=owner_payload(slug), headers=platform(c))
        bad = {"email": f"owner-{slug}@example.com", "password": "wrong-password"}
        statuses = []
        for _ in range(6):
            r = await c.post("/auth/owner/login", json=bad, headers=platform(c))
            statuses.append(r.status_code)
        assert statuses[:5] == [401] * 5
        assert statuses[5] == 429
        # even the right password is limited now — the bucket is (ip, email)
        r = await c.post(
            "/auth/owner/login",
            json={"email": f"owner-{slug}@example.com", "password": PASSWORD},
            headers=platform(c),
        )
        assert r.status_code == 429


async def test_signup_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "signup_rate_capacity", 3)
    async with client() as c:
        statuses = [
            (
                await c.post(
                    "/auth/owner/signup",
                    json=owner_payload(unique_slug("srl")),
                    headers=platform(c),
                )
            ).status_code
            for _ in range(4)
        ]
    assert statuses == [201, 201, 201, 429]


async def test_customer_register_login_logout_me() -> None:
    slug = unique_slug("cust")
    await seed_tenant_graph(slug)
    host = {"host": f"{slug}.atelier.localhost"}
    email = f"buyer-{slug}@example.com"

    async with client() as c:
        r = await c.post(
            "/auth/customer/register", json={"email": email, "password": PASSWORD}, headers=host
        )
        assert r.status_code == 201, r.text
        assert c.cookies.get("atelier_session")

        r = await c.get("/auth/customer/me", headers=host)
        assert r.status_code == 200
        assert r.json() == {"email": email, "email_verified": False}

        # duplicate email in the same tenant
        r = await c.post(
            "/auth/customer/register", json={"email": email, "password": PASSWORD}, headers=host
        )
        assert r.status_code == 409

        r = await c.post("/auth/customer/logout", headers=host)
        assert r.status_code == 204
        c.cookies.delete("atelier_session")
        assert (await c.get("/auth/customer/me", headers=host)).status_code == 401

        r = await c.post(
            "/auth/customer/login", json={"email": email, "password": PASSWORD}, headers=host
        )
        assert r.status_code == 200
        assert (await c.get("/auth/customer/me", headers=host)).status_code == 200


async def test_same_customer_email_allowed_on_two_tenants() -> None:
    slug_a, slug_b = unique_slug("dupa"), unique_slug("dupb")
    await seed_tenant_graph(slug_a)
    await seed_tenant_graph(slug_b)
    email = f"shared-{uuid.uuid4().hex[:8]}@example.com"
    async with client() as c:
        for slug in (slug_a, slug_b):
            r = await c.post(
                "/auth/customer/register",
                json={"email": email, "password": PASSWORD},
                headers={"host": f"{slug}.atelier.localhost"},
            )
            assert r.status_code == 201, r.text


async def test_customer_session_does_not_work_on_other_tenant() -> None:
    slug_a, slug_b = unique_slug("sessa"), unique_slug("sessb")
    await seed_tenant_graph(slug_a)
    await seed_tenant_graph(slug_b)
    async with client() as c:
        await c.post(
            "/auth/customer/register",
            json={"email": f"x-{slug_a}@example.com", "password": PASSWORD},
            headers={"host": f"{slug_a}.atelier.localhost"},
        )
        # same cookie jar, other tenant's host
        r = await c.get("/auth/customer/me", headers={"host": f"{slug_b}.atelier.localhost"})
        assert r.status_code == 401


async def test_customer_endpoints_require_tenant_host() -> None:
    async with client() as c:
        r = await c.post(
            "/auth/customer/register",
            json={"email": "nobody@example.com", "password": PASSWORD},
            headers=platform(c),
        )
    assert r.status_code == 404


async def test_password_reset_roundtrip_customer() -> None:
    slug = unique_slug("rst")
    await seed_tenant_graph(slug)
    host = {"host": f"{slug}.atelier.localhost"}
    email = f"resetme-{slug}@example.com"
    new_password = "brand-new-password-1"

    async with client() as c:
        await c.post(
            "/auth/customer/register", json={"email": email, "password": PASSWORD}, headers=host
        )
        r = await c.post("/auth/password-reset/request", json={"email": email}, headers=host)
        assert r.status_code == 202
        token = last_email_token()

        # unknown email is indistinguishable (202, no email sent)
        outbox_len = len(ConsoleEmailBackend.outbox)
        r = await c.post(
            "/auth/password-reset/request",
            json={"email": f"ghost-{slug}@example.com"},
            headers=host,
        )
        assert r.status_code == 202
        assert len(ConsoleEmailBackend.outbox) == outbox_len

        r = await c.post(
            "/auth/password-reset/confirm",
            json={"token": token, "new_password": new_password},
            headers=host,
        )
        assert r.status_code == 204
        # token single-use
        r = await c.post(
            "/auth/password-reset/confirm",
            json={"token": token, "new_password": "another-password-2"},
            headers=host,
        )
        assert r.status_code == 400

        assert (
            await c.post(
                "/auth/customer/login",
                json={"email": email, "password": PASSWORD},
                headers=host,
            )
        ).status_code == 401
        assert (
            await c.post(
                "/auth/customer/login",
                json={"email": email, "password": new_password},
                headers=host,
            )
        ).status_code == 200


async def test_password_never_appears_in_logs(caplog: pytest.LogCaptureFixture) -> None:
    slug = unique_slug("log")
    await seed_tenant_graph(slug)
    host = {"host": f"{slug}.atelier.localhost"}
    secret = f"super-secret-{uuid.uuid4().hex}"

    with caplog.at_level(logging.DEBUG):
        async with client() as c:
            await c.post(
                "/auth/customer/register",
                json={"email": f"leak-{slug}@example.com", "password": secret},
                headers=host,
            )
            await c.post(
                "/auth/customer/login",
                json={"email": f"leak-{slug}@example.com", "password": secret},
                headers=host,
            )
            await c.post(
                "/auth/customer/login",
                json={"email": f"leak-{slug}@example.com", "password": "wrong-" + secret},
                headers=host,
            )

    all_log_text = "\n".join(r.getMessage() for r in caplog.records)
    assert secret not in all_log_text
    # and no email ever carries the password either
    assert all(secret not in (m.body + m.subject + m.to) for m in ConsoleEmailBackend.outbox)


async def test_customer_email_verification_roundtrip() -> None:
    slug = unique_slug("ver")
    await seed_tenant_graph(slug)
    host = {"host": f"{slug}.atelier.localhost"}
    email = f"verifyme-{slug}@example.com"
    async with client() as c:
        await c.post(
            "/auth/customer/register", json={"email": email, "password": PASSWORD}, headers=host
        )
        assert (await c.get("/auth/customer/me", headers=host)).json()["email_verified"] is False
        token = last_email_token()
        r = await c.post("/auth/verify", json={"token": token}, headers=host)
        assert r.status_code == 204
        assert (await c.get("/auth/customer/me", headers=host)).json()["email_verified"] is True


async def test_password_reset_roundtrip_owner() -> None:
    slug = unique_slug("orst")
    new_password = "owner-new-password-9"
    async with client() as c:
        await c.post("/auth/owner/signup", json=owner_payload(slug), headers=platform(c))
        email = f"owner-{slug}@example.com"
        r = await c.post("/auth/password-reset/request", json={"email": email}, headers=platform(c))
        assert r.status_code == 202
        token = last_email_token()
        r = await c.post(
            "/auth/password-reset/confirm",
            json={"token": token, "new_password": new_password},
            headers=platform(c),
        )
        assert r.status_code == 204
        assert (
            await c.post(
                "/auth/owner/login",
                json={"email": email, "password": PASSWORD},
                headers=platform(c),
            )
        ).status_code == 401
        assert (
            await c.post(
                "/auth/owner/login",
                json={"email": email, "password": new_password},
                headers=platform(c),
            )
        ).status_code == 200


async def test_password_reset_revokes_customer_sessions() -> None:
    slug = unique_slug("rvk")
    await seed_tenant_graph(slug)
    host = {"host": f"{slug}.atelier.localhost"}
    email = f"victim-{slug}@example.com"

    async with client() as attacker, client() as owner_of_account:
        r = await attacker.post(
            "/auth/customer/register", json={"email": email, "password": PASSWORD}, headers=host
        )
        assert r.status_code == 201  # "attacker" holds a live session cookie

        # the legitimate account holder resets the password from another client
        r = await owner_of_account.post(
            "/auth/password-reset/request", json={"email": email}, headers=host
        )
        assert r.status_code == 202
        token = last_email_token()
        r = await owner_of_account.post(
            "/auth/password-reset/confirm",
            json={"token": token, "new_password": "totally-new-password"},
            headers=host,
        )
        assert r.status_code == 204

        # the hijacked session is dead
        assert (await attacker.get("/auth/customer/me", headers=host)).status_code == 401


async def test_owner_refresh_reloads_user_from_db() -> None:
    from sqlalchemy import delete as sa_delete

    from atelier.db import PlatformSessionLocal
    from atelier.models import AuditLog, User

    slug = unique_slug("del")
    async with client() as c:
        await c.post("/auth/owner/signup", json=owner_payload(slug), headers=platform(c))
        r = await c.post(
            "/auth/owner/login",
            json={"email": f"owner-{slug}@example.com", "password": PASSWORD},
            headers=platform(c),
        )
        assert r.status_code == 200
        assert (await c.post("/auth/owner/refresh", headers=platform(c))).status_code == 200

        # owner account disappears (e.g. offboarding in a later phase)
        async with PlatformSessionLocal() as s, s.begin():
            user_id = (
                await s.scalars(
                    select(User.id).where(func.lower(User.email) == f"owner-{slug}@example.com")
                )
            ).one()
            await s.execute(sa_delete(AuditLog).where(AuditLog.actor_user_id == user_id))
            await s.execute(sa_delete(User).where(User.id == user_id))

        assert (await c.post("/auth/owner/refresh", headers=platform(c))).status_code == 401


async def test_invalid_bearer_tokens_rejected() -> None:
    async with client() as c:
        r = await c.get("/auth/owner/me", headers=platform(c))
        assert r.status_code == 401
        r = await c.get(
            "/auth/owner/me", headers={**platform(c), "Authorization": "Bearer garbage"}
        )
        assert r.status_code == 401
        # a refresh token must not pass as an access token
        slug = unique_slug("typ")
        await c.post("/auth/owner/signup", json=owner_payload(slug), headers=platform(c))
        await c.post(
            "/auth/owner/login",
            json={"email": f"owner-{slug}@example.com", "password": PASSWORD},
            headers=platform(c),
        )
        refresh = c.cookies.get("atelier_refresh")
        r = await c.get(
            "/auth/owner/me", headers={**platform(c), "Authorization": f"Bearer {refresh}"}
        )
        assert r.status_code == 401
