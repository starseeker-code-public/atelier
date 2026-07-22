from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field

from ..deps import CurrentTenant, PlatformSessionDep, SessionDep
from ..models import User, UserRole
from ..settings import settings
from . import ratelimit, service
from .deps import CurrentCustomer, CurrentOwner
from .security import TokenError, decode_jwt, mint_jwt
from .sessions import CSRF_COOKIE, SESSION_COOKIE, create_session, destroy_session

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "atelier_refresh"

Password = Annotated[str, Field(min_length=8, max_length=1024)]


def _secure_cookies() -> bool:
    # fail toward Secure: anything that isn't explicitly local dev/test gets it
    return settings.environment not in ("development", "test")


def _client_ip(request: Request) -> str:
    # Direct client address. Proxy header handling arrives with the reverse
    # proxy config in Phase 11/12 (trusted-proxy list), not before.
    return request.client.host if request.client else "unknown"


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=settings.refresh_token_ttl_seconds,
        httponly=True,
        secure=_secure_cookies(),
        samesite="lax",
        # path="/" because browsers reach the API behind an /api prefix (Vite
        # proxy in dev, Caddy in prod) — a /auth/owner path would never match.
        path="/",
    )


def _set_session_cookie(response: Response, token: str, csrf: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.customer_session_ttl_seconds,
        httponly=True,
        secure=_secure_cookies(),
        samesite="lax",
    )
    # double-submit CSRF cookie: JS-readable on purpose (the SPA echoes it
    # in X-CSRF-Token); its value is bound to the session server-side
    response.set_cookie(
        CSRF_COOKIE,
        csrf,
        max_age=settings.customer_session_ttl_seconds,
        httponly=False,
        secure=_secure_cookies(),
        samesite="lax",
    )


# ── Owner (dashboard, platform host, JWT) ─────────────────────────────────────


class OwnerSignupIn(BaseModel):
    email: EmailStr
    password: Password
    slug: str = Field(min_length=3, max_length=63)
    display_name: str = Field(min_length=1, max_length=120)
    default_currency: str = Field(min_length=3, max_length=3)
    country: str = Field(min_length=2, max_length=2)


class OwnerSignupOut(BaseModel):
    tenant_slug: str
    user_id: UUID


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=1024)


class AccessTokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


@router.post("/owner/signup", status_code=201)
async def owner_signup(
    body: OwnerSignupIn, request: Request, session: PlatformSessionDep
) -> OwnerSignupOut:
    await ratelimit.enforce(
        f"owner_signup:{_client_ip(request)}",
        capacity=settings.signup_rate_capacity,
        period_seconds=settings.signup_rate_period_seconds,
    )
    tenant, user = await service.signup_owner(
        session,
        email=body.email,
        password=body.password,
        slug=body.slug,
        display_name=body.display_name,
        default_currency=body.default_currency,
        country=body.country,
    )
    return OwnerSignupOut(tenant_slug=tenant.slug, user_id=user.id)


@router.post("/owner/login")
async def owner_login(
    body: LoginIn, request: Request, response: Response, session: PlatformSessionDep
) -> AccessTokenOut:
    await ratelimit.enforce(
        f"login:{_client_ip(request)}:{service.normalize_email(body.email)}",
        capacity=settings.login_rate_capacity,
        period_seconds=settings.login_rate_period_seconds,
    )
    user = await service.authenticate_owner(session, email=body.email, password=body.password)
    access = mint_jwt(user_id=user.id, tenant_id=user.tenant_id, token_type="access")
    refresh = mint_jwt(user_id=user.id, tenant_id=user.tenant_id, token_type="refresh")
    _set_refresh_cookie(response, refresh)
    return AccessTokenOut(access_token=access, expires_in=settings.access_token_ttl_seconds)


@router.post("/owner/refresh")
async def owner_refresh(request: Request, session: PlatformSessionDep) -> AccessTokenOut:
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="not_authenticated")
    try:
        claims = decode_jwt(token, expected_type="refresh")
    except TokenError as exc:
        raise HTTPException(status_code=401, detail="invalid_token") from exc
    # Re-load the user: a deleted/demoted owner must not keep minting access
    # tokens for the remaining life of the refresh cookie.
    user = await session.get(User, UUID(claims["sub"]))
    if user is None or user.role != UserRole.OWNER or str(user.tenant_id) != claims["tid"]:
        raise HTTPException(status_code=401, detail="invalid_token")
    access = mint_jwt(user_id=user.id, tenant_id=user.tenant_id, token_type="access")
    return AccessTokenOut(access_token=access, expires_in=settings.access_token_ttl_seconds)


@router.post("/owner/logout", status_code=204)
async def owner_logout(response: Response) -> None:
    """Clears the refresh cookie so a shared browser cannot silently
    re-authenticate. (Refresh JWTs are stateless — the cookie is the only
    copy a browser holds; access tokens die within 15 minutes.)"""
    response.delete_cookie(REFRESH_COOKIE, path="/")


class OwnerMeOut(BaseModel):
    user_id: UUID
    email: str
    tenant_id: UUID
    email_verified: bool


@router.get("/owner/me")
async def owner_me(owner: CurrentOwner) -> OwnerMeOut:
    return OwnerMeOut(
        user_id=owner.id,
        email=owner.email,
        tenant_id=owner.tenant_id,
        email_verified=owner.email_verified_at is not None,
    )


# ── Customer (storefront, tenant host, session cookie) ────────────────────────


class CustomerRegisterIn(BaseModel):
    email: EmailStr
    password: Password


class CustomerMeOut(BaseModel):
    email: str
    email_verified: bool


@router.post("/customer/register", status_code=201)
async def customer_register(
    body: CustomerRegisterIn,
    request: Request,
    response: Response,
    tenant: CurrentTenant,
    session: SessionDep,
) -> CustomerMeOut:
    await ratelimit.enforce(
        f"customer_signup:{_client_ip(request)}",
        capacity=settings.signup_rate_capacity,
        period_seconds=settings.signup_rate_period_seconds,
    )
    user = await service.register_customer(
        session, tenant=tenant, email=body.email, password=body.password
    )
    token, csrf = await create_session(tenant_id=tenant.id, user_id=user.id)
    _set_session_cookie(response, token, csrf)
    return CustomerMeOut(email=user.email, email_verified=False)


@router.post("/customer/login")
async def customer_login(
    body: LoginIn,
    request: Request,
    response: Response,
    tenant: CurrentTenant,
    session: SessionDep,
) -> CustomerMeOut:
    await ratelimit.enforce(
        f"login:{_client_ip(request)}:{service.normalize_email(body.email)}",
        capacity=settings.login_rate_capacity,
        period_seconds=settings.login_rate_period_seconds,
    )
    user = await service.authenticate_customer(session, email=body.email, password=body.password)
    token, csrf = await create_session(tenant_id=tenant.id, user_id=user.id)
    _set_session_cookie(response, token, csrf)
    return CustomerMeOut(email=user.email, email_verified=user.email_verified_at is not None)


@router.post("/customer/logout", status_code=204)
async def customer_logout(request: Request, response: Response) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await destroy_session(token)
    response.delete_cookie(SESSION_COOKIE)
    response.delete_cookie(CSRF_COOKIE)


@router.get("/customer/me")
async def customer_me(customer: CurrentCustomer) -> CustomerMeOut:
    return CustomerMeOut(
        email=customer.email, email_verified=customer.email_verified_at is not None
    )


# ── Shared: email verification + password reset ──────────────────────────────


class TokenIn(BaseModel):
    token: str = Field(min_length=1, max_length=128)


@router.post("/verify", status_code=204)
async def verify_email(body: TokenIn, request: Request, session: PlatformSessionDep) -> None:
    await ratelimit.enforce(
        f"tokens:{_client_ip(request)}",
        capacity=settings.token_rate_capacity,
        period_seconds=settings.token_rate_period_seconds,
    )
    await service.verify_email(session, token=body.token)


class PasswordResetRequestIn(BaseModel):
    email: EmailStr


@router.post("/password-reset/request", status_code=202)
async def password_reset_request(
    body: PasswordResetRequestIn,
    request: Request,
    platform_session: PlatformSessionDep,
    session: SessionDep,
) -> None:
    await ratelimit.enforce(
        f"pwreset:{_client_ip(request)}",
        capacity=settings.signup_rate_capacity,
        period_seconds=settings.signup_rate_period_seconds,
    )
    tenant = getattr(request.state, "tenant", None)
    if tenant is None:
        # platform host → owner reset (platform session sees all users)
        await service.request_password_reset(
            platform_session, email=body.email, role=UserRole.OWNER
        )
    else:
        # tenant host → customer reset (RLS scopes to this tenant)
        await service.request_password_reset(session, email=body.email, role=UserRole.CUSTOMER)


class PasswordResetConfirmIn(BaseModel):
    token: str = Field(min_length=1, max_length=128)
    new_password: Password


@router.post("/password-reset/confirm", status_code=204)
async def password_reset_confirm(
    body: PasswordResetConfirmIn, request: Request, session: PlatformSessionDep
) -> None:
    await ratelimit.enforce(
        f"tokens:{_client_ip(request)}",
        capacity=settings.token_rate_capacity,
        period_seconds=settings.token_rate_period_seconds,
    )
    await service.confirm_password_reset(session, token=body.token, new_password=body.new_password)
