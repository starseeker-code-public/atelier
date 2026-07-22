from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..audit.service import audit_row
from ..auth.deps import CurrentOwner
from ..deps import CurrentTenant, PlatformSessionDep
from ..models import Tenant
from ..settings import settings

router = APIRouter(tags=["tenants"])


class TenantPublic(BaseModel):
    """What the storefront may know about its tenant — no Stripe ids, no internals."""

    slug: str
    display_name: str
    default_currency: str
    branding: dict[str, Any]


@router.get("/storefront/tenant")
async def read_current_tenant(tenant: CurrentTenant) -> TenantPublic:
    return TenantPublic(
        slug=tenant.slug,
        display_name=tenant.display_name,
        default_currency=tenant.default_currency,
        branding=tenant.branding,
    )


class StorefrontConfig(BaseModel):
    stripe_publishable_key: str


@router.get("/storefront/config")
async def storefront_config() -> StorefrontConfig:
    return StorefrontConfig(stripe_publishable_key=settings.stripe_publishable_key)


# ── Dashboard tenant settings (owner; platform session — tenants table is
#    app-role read-only, so writes go through the owner role with an explicit
#    id filter) ────────────────────────────────────────────────────────────────


class TenantSettingsOut(BaseModel):
    slug: str
    display_name: str
    default_currency: str
    country: str
    branding: dict[str, Any]


class TenantSettingsIn(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    branding: dict[str, str] | None = None


async def _load_own_tenant(session: PlatformSessionDep, owner: CurrentOwner) -> Tenant:
    tenant = await session.get(Tenant, owner.tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="tenant_not_found")
    return tenant


@router.get("/dashboard/tenant")
async def read_tenant_settings(
    owner: CurrentOwner, session: PlatformSessionDep
) -> TenantSettingsOut:
    tenant = await _load_own_tenant(session, owner)
    return TenantSettingsOut(
        slug=tenant.slug,
        display_name=tenant.display_name,
        default_currency=tenant.default_currency,
        country=tenant.country,
        branding=tenant.branding,
    )


@router.patch("/dashboard/tenant")
async def update_tenant_settings(
    body: TenantSettingsIn, owner: CurrentOwner, session: PlatformSessionDep
) -> TenantSettingsOut:
    tenant = await _load_own_tenant(session, owner)
    changes = body.model_dump(exclude_unset=True)
    before = {field: getattr(tenant, field) for field in changes}
    for field, value in changes.items():
        setattr(tenant, field, value)
    session.add(
        audit_row(
            tenant_id=tenant.id,
            actor_user_id=owner.id,
            action="tenant.settings_updated",
            target_type="tenant",
            target_id=str(tenant.id),
            before=before,
            after=changes,
        )
    )
    await session.flush()
    return TenantSettingsOut(
        slug=tenant.slug,
        display_name=tenant.display_name,
        default_currency=tenant.default_currency,
        country=tenant.country,
        branding=tenant.branding,
    )
