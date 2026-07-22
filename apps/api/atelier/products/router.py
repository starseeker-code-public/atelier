from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from ..deps import CurrentTenant, SessionDep
from ..models import Product, ProductStatus

router = APIRouter(tags=["products"])


class ProductPublic(BaseModel):
    id: UUID
    title: str
    slug: str
    description: str
    primary_image_url: str | None


@router.get("/storefront/products")
async def list_published_products(
    tenant: CurrentTenant, session: SessionDep
) -> list[ProductPublic]:
    # No tenant_id filter on purpose: RLS scopes the session to the current
    # tenant. Phase 6 expands this into full catalog browsing.
    result = await session.scalars(
        select(Product).where(Product.status == ProductStatus.PUBLISHED).order_by(Product.title)
    )
    return [
        ProductPublic(
            id=p.id,
            title=p.title,
            slug=p.slug,
            description=p.description,
            primary_image_url=p.primary_image_url,
        )
        for p in result
    ]
