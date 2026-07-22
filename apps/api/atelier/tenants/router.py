from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from ..deps import CurrentTenant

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
