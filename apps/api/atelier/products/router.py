from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..deps import CurrentTenant, SessionDep
from ..models import Product, ProductStatus, Variant

router = APIRouter(tags=["products"])


class ProductPublic(BaseModel):
    id: UUID
    title: str
    slug: str
    description: str
    primary_image_url: str | None


class VariantPublic(BaseModel):
    id: UUID
    sku: str
    attributes: dict[str, Any]
    price_minor: int
    currency: str
    stock_count: int  # artisans sell one-offs: "only 2 left" is a feature


class ProductDetailPublic(ProductPublic):
    variants: list[VariantPublic]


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


@router.get("/storefront/products/{slug}")
async def read_published_product(
    slug: str, tenant: CurrentTenant, session: SessionDep
) -> ProductDetailPublic:
    product = (
        await session.scalars(
            select(Product)
            .where(Product.slug == slug, Product.status == ProductStatus.PUBLISHED)
            .options(selectinload(Product.variants).selectinload(Variant.inventory))
        )
    ).first()
    if product is None:
        raise HTTPException(status_code=404, detail="product_not_found")
    return ProductDetailPublic(
        id=product.id,
        title=product.title,
        slug=product.slug,
        description=product.description,
        primary_image_url=product.primary_image_url,
        variants=[
            VariantPublic(
                id=v.id,
                sku=v.sku,
                attributes=v.attributes,
                price_minor=v.price_minor,
                currency=v.currency,
                stock_count=v.inventory.stock_count if v.inventory else 0,
            )
            for v in product.variants
        ],
    )
