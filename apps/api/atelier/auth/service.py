"""Auth flows. Two surfaces (brief §8.1):

- owners sign up / log in on the PLATFORM host → platform session (they
  create tenants, which the app role cannot write) + JWTs.
- customers register / log in on a TENANT host → tenant-scoped session
  (RLS applies) + opaque Redis-backed session cookie.
"""

import re
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit.service import audit_row
from ..email.backend import EmailMessage, get_email_backend
from ..email.dispatch import dispatch_welcome
from ..models import Tenant, User, UserRole
from ..redis import redis
from ..settings import settings
from ..tenants.middleware import PLATFORM_SUBDOMAINS
from .security import hash_password, random_token, verify_password
from .sessions import revoke_all_sessions

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,61}[a-z0-9])?$")
RESERVED_SLUGS = PLATFORM_SUBDOMAINS | {"atelier", "admin", "app", "mail", "smtp", "status"}

# A real Argon2id hash of an unguessable value, verified against failed
# lookups so "unknown email" and "wrong password" take the same time.
_TIMING_DUMMY_HASH = hash_password(random_token())


def normalize_email(email: str) -> str:
    return email.strip().lower()


async def _send_verification_email(user_id: UUID, email: str) -> None:
    token = random_token()
    await redis.set(f"everify:{token}", str(user_id), ex=settings.email_verify_ttl_seconds)
    await get_email_backend().send(
        EmailMessage(
            to=email,
            subject="Verify your Atelier email",
            body=f"Confirm your address by submitting this token: {token}",
        )
    )


async def signup_owner(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    slug: str,
    display_name: str,
    default_currency: str,
    country: str,
) -> tuple[Tenant, User]:
    """Create Tenant + owner User (platform session — app role can't write tenants)."""
    email = normalize_email(email)
    if not SLUG_RE.fullmatch(slug) or slug in RESERVED_SLUGS:
        raise HTTPException(status_code=422, detail="invalid_slug")
    if await session.scalar(select(Tenant.id).where(Tenant.slug == slug)):
        raise HTTPException(status_code=409, detail="slug_taken")
    owner_exists = await session.scalar(
        select(User.id).where(func.lower(User.email) == email, User.role == UserRole.OWNER)
    )
    if owner_exists:
        raise HTTPException(status_code=409, detail="email_taken")

    tenant = Tenant(
        slug=slug,
        display_name=display_name,
        default_currency=default_currency.upper(),
        country=country.upper(),
    )
    session.add(tenant)
    try:
        await session.flush()
    except IntegrityError as exc:
        # concurrent signup won the slug — same race class as the email below
        raise HTTPException(status_code=409, detail="slug_taken") from exc
    user = User(
        tenant_id=tenant.id,
        email=email,
        password_hash=hash_password(password),
        role=UserRole.OWNER,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        # concurrent signup with the same email — uq_users_owner_email
        raise HTTPException(status_code=409, detail="email_taken") from exc
    session.add(
        audit_row(
            tenant_id=tenant.id,
            actor_user_id=user.id,
            action="tenant.created",
            target_type="tenant",
            target_id=str(tenant.id),
            after={"slug": tenant.slug, "country": tenant.country},
        )
    )
    await session.flush()
    await _send_verification_email(user.id, email)
    return tenant, user


async def authenticate_owner(session: AsyncSession, *, email: str, password: str) -> User:
    """Owner by email+password or 401. Constant-time-ish on unknown email."""
    email = normalize_email(email)
    user = (
        await session.scalars(
            select(User).where(func.lower(User.email) == email, User.role == UserRole.OWNER)
        )
    ).first()
    if user is None:
        verify_password(_TIMING_DUMMY_HASH, password)
        raise HTTPException(status_code=401, detail="invalid_credentials")
    if not verify_password(user.password_hash, password):
        raise HTTPException(status_code=401, detail="invalid_credentials")
    return user


async def register_customer(
    session: AsyncSession, *, tenant: Tenant, email: str, password: str
) -> User:
    """Tenant-scoped session: RLS guarantees the uniqueness check sees only
    this tenant's users."""
    email = normalize_email(email)
    exists = await session.scalar(select(User.id).where(func.lower(User.email) == email))
    if exists:
        raise HTTPException(status_code=409, detail="email_taken")
    user = User(
        tenant_id=tenant.id,
        email=email,
        password_hash=hash_password(password),
        role=UserRole.CUSTOMER,
    )
    session.add(user)
    await session.flush()
    await _send_verification_email(user.id, email)
    return user


async def authenticate_customer(session: AsyncSession, *, email: str, password: str) -> User:
    email = normalize_email(email)
    user = (
        await session.scalars(
            select(User).where(func.lower(User.email) == email, User.role == UserRole.CUSTOMER)
        )
    ).first()
    if user is None:
        verify_password(_TIMING_DUMMY_HASH, password)
        raise HTTPException(status_code=401, detail="invalid_credentials")
    if not verify_password(user.password_hash, password):
        raise HTTPException(status_code=401, detail="invalid_credentials")
    return user


async def verify_email(session: AsyncSession, *, token: str) -> None:
    """Platform session: works for owners and customers on any host."""
    user_id = await redis.getdel(f"everify:{token}")
    if user_id is None:
        raise HTTPException(status_code=400, detail="invalid_token")
    user = await session.get(User, UUID(user_id))
    if user is None:
        raise HTTPException(status_code=400, detail="invalid_token")
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(UTC)
        await session.flush()
        tenant = await session.get(Tenant, user.tenant_id)
        await dispatch_welcome(user, tenant.display_name if tenant else "Atelier")


async def request_password_reset(session: AsyncSession, *, email: str, role: UserRole) -> None:
    """Never reveals whether the account exists (202 either way).

    ``session`` decides the scope: tenant session on storefront hosts
    (customers), platform session on the platform host (owners).
    """
    email = normalize_email(email)
    user = (
        await session.scalars(
            select(User).where(func.lower(User.email) == email, User.role == role)
        )
    ).first()
    if user is None:
        return
    token = random_token()
    await redis.set(f"pwreset:{token}", str(user.id), ex=settings.password_reset_ttl_seconds)
    await get_email_backend().send(
        EmailMessage(
            to=email,
            subject="Reset your Atelier password",
            body=f"Reset your password by submitting this token: {token}",
        )
    )


async def confirm_password_reset(session: AsyncSession, *, token: str, new_password: str) -> None:
    user_id = await redis.getdel(f"pwreset:{token}")
    if user_id is None:
        raise HTTPException(status_code=400, detail="invalid_token")
    user = await session.get(User, UUID(user_id))
    if user is None:
        raise HTTPException(status_code=400, detail="invalid_token")
    user.password_hash = hash_password(new_password)
    session.add(
        audit_row(
            tenant_id=user.tenant_id,
            actor_user_id=user.id,
            action="user.password_reset",
            target_type="user",
            target_id=str(user.id),
        )
    )
    await session.flush()
    # A password reset must invalidate every other live session (ASVS 3.3).
    # Customer sessions are server-side and revocable; owner access JWTs are
    # stateless but expire in 15 min, and the refresh path re-loads the user.
    if user.role == UserRole.CUSTOMER:
        await revoke_all_sessions(tenant_id=user.tenant_id, user_id=user.id)
