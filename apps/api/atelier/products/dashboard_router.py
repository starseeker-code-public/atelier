"""Dashboard catalog management (owner JWT + RLS-scoped session).

Currency is never accepted from the client: variants inherit the tenant's
default currency (invariant #7). Stock adjustments are audited.
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from ..audit.service import audit_row
from ..auth.deps import CurrentOwner, OwnerSessionDep
from ..models import Inventory, Product, ProductStatus, Tenant, Variant

router = APIRouter(prefix="/dashboard", tags=["dashboard-catalog"])


class VariantOut(BaseModel):
    id: UUID
    sku: str
    attributes: dict[str, Any]
    price_minor: int
    currency: str
    weight_g: int | None
    stock_count: int
    stock_version: int


class ProductOut(BaseModel):
    id: UUID
    title: str
    slug: str
    description: str
    status: str
    primary_image_url: str | None
    variants: list[VariantOut]


def _variant_out(variant: Variant) -> VariantOut:
    return VariantOut(
        id=variant.id,
        sku=variant.sku,
        attributes=variant.attributes,
        price_minor=variant.price_minor,
        currency=variant.currency,
        weight_g=variant.weight_g,
        stock_count=variant.inventory.stock_count if variant.inventory else 0,
        stock_version=variant.inventory.version if variant.inventory else 0,
    )


def _product_out(product: Product) -> ProductOut:
    return ProductOut(
        id=product.id,
        title=product.title,
        slug=product.slug,
        description=product.description,
        status=product.status.value,
        primary_image_url=product.primary_image_url,
        variants=[_variant_out(v) for v in product.variants],
    )


_PRODUCT_OPTIONS = selectinload(Product.variants).selectinload(Variant.inventory)


async def _load_product(session: OwnerSessionDep, product_id: UUID) -> Product:
    product = (
        await session.scalars(
            select(Product).where(Product.id == product_id).options(_PRODUCT_OPTIONS)
        )
    ).first()
    if product is None:  # includes other tenants' products — RLS hides them
        raise HTTPException(status_code=404, detail="product_not_found")
    return product


class ProductCreateIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=200, pattern=r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")
    description: str = Field(default="", max_length=20_000)
    primary_image_url: str | None = Field(default=None, max_length=500)


class ProductUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=20_000)
    status: ProductStatus | None = None
    primary_image_url: str | None = Field(default=None, max_length=500)


@router.get("/products")
async def list_products(owner: CurrentOwner, session: OwnerSessionDep) -> list[ProductOut]:
    products = (
        await session.scalars(
            select(Product).options(_PRODUCT_OPTIONS).order_by(Product.created_at.desc())
        )
    ).all()
    return [_product_out(p) for p in products]


@router.post("/products", status_code=201)
async def create_product(
    body: ProductCreateIn, owner: CurrentOwner, session: OwnerSessionDep
) -> ProductOut:
    product = Product(
        tenant_id=owner.tenant_id,
        title=body.title,
        slug=body.slug,
        description=body.description,
        primary_image_url=body.primary_image_url,
    )
    session.add(product)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="slug_taken") from exc
    session.add(
        audit_row(
            tenant_id=owner.tenant_id,
            actor_user_id=owner.id,
            action="product.created",
            target_type="product",
            target_id=str(product.id),
            after={"title": product.title, "slug": product.slug},
        )
    )
    await session.flush()
    await session.refresh(product, ["variants"])
    return _product_out(product)


@router.get("/products/{product_id}")
async def read_product(
    product_id: UUID, owner: CurrentOwner, session: OwnerSessionDep
) -> ProductOut:
    return _product_out(await _load_product(session, product_id))


@router.patch("/products/{product_id}")
async def update_product(
    product_id: UUID, body: ProductUpdateIn, owner: CurrentOwner, session: OwnerSessionDep
) -> ProductOut:
    product = await _load_product(session, product_id)
    changes = body.model_dump(exclude_unset=True)
    before = {field: getattr(product, field) for field in changes}
    for field, value in changes.items():
        setattr(product, field, value)
    session.add(
        audit_row(
            tenant_id=owner.tenant_id,
            actor_user_id=owner.id,
            action="product.updated",
            target_type="product",
            target_id=str(product.id),
            before={k: v.value if isinstance(v, ProductStatus) else v for k, v in before.items()},
            after={k: v.value if isinstance(v, ProductStatus) else v for k, v in changes.items()},
        )
    )
    await session.flush()
    return _product_out(product)


class VariantCreateIn(BaseModel):
    sku: str = Field(min_length=1, max_length=64)
    attributes: dict[str, str] = Field(default_factory=dict)
    price_minor: Annotated[int, Field(ge=0, le=10_000_000_00)]
    weight_g: Annotated[int, Field(ge=0)] | None = None


class VariantUpdateIn(BaseModel):
    attributes: dict[str, str] | None = None
    price_minor: Annotated[int, Field(ge=0, le=10_000_000_00)] | None = None
    weight_g: Annotated[int, Field(ge=0)] | None = None


@router.post("/products/{product_id}/variants", status_code=201)
async def create_variant(
    product_id: UUID, body: VariantCreateIn, owner: CurrentOwner, session: OwnerSessionDep
) -> VariantOut:
    product = await _load_product(session, product_id)
    tenant = await session.get(Tenant, owner.tenant_id)
    assert tenant is not None  # tenants table is app-role readable
    variant = Variant(
        tenant_id=owner.tenant_id,
        product_id=product.id,
        sku=body.sku,
        attributes=dict(body.attributes),
        price_minor=body.price_minor,
        currency=tenant.default_currency,  # invariant #7 — never from the client
        weight_g=body.weight_g,
    )
    session.add(variant)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="sku_taken") from exc
    inventory = Inventory(variant_id=variant.id, tenant_id=owner.tenant_id, stock_count=0)
    session.add(inventory)
    session.add(
        audit_row(
            tenant_id=owner.tenant_id,
            actor_user_id=owner.id,
            action="variant.created",
            target_type="variant",
            target_id=str(variant.id),
            after={"sku": variant.sku, "price_minor": variant.price_minor},
        )
    )
    await session.flush()
    await session.refresh(variant, ["inventory"])
    return _variant_out(variant)


@router.patch("/variants/{variant_id}")
async def update_variant(
    variant_id: UUID, body: VariantUpdateIn, owner: CurrentOwner, session: OwnerSessionDep
) -> VariantOut:
    variant = (
        await session.scalars(
            select(Variant).where(Variant.id == variant_id).options(selectinload(Variant.inventory))
        )
    ).first()
    if variant is None:
        raise HTTPException(status_code=404, detail="variant_not_found")
    changes = body.model_dump(exclude_unset=True)
    before = {field: getattr(variant, field) for field in changes}
    for field, value in changes.items():
        setattr(variant, field, value)
    session.add(
        audit_row(
            tenant_id=owner.tenant_id,
            actor_user_id=owner.id,
            action="variant.updated",
            target_type="variant",
            target_id=str(variant.id),
            before=before,
            after=changes,
        )
    )
    await session.flush()
    return _variant_out(variant)


class StockSetIn(BaseModel):
    stock_count: Annotated[int, Field(ge=0, le=1_000_000)]


@router.put("/variants/{variant_id}/stock")
async def set_stock(
    variant_id: UUID, body: StockSetIn, owner: CurrentOwner, session: OwnerSessionDep
) -> VariantOut:
    variant = (
        await session.scalars(
            select(Variant).where(Variant.id == variant_id).options(selectinload(Variant.inventory))
        )
    ).first()
    if variant is None or variant.inventory is None:
        raise HTTPException(status_code=404, detail="variant_not_found")
    # Lock the row for the rest of the transaction, then write with a
    # server-side version bump — a plain ORM read-modify-write here would race
    # concurrent checkout reservations (resurrecting reserved stock and
    # regressing `version`).
    before = (
        await session.execute(
            text("SELECT stock_count FROM inventory WHERE variant_id = :vid FOR UPDATE"),
            {"vid": variant_id},
        )
    ).scalar_one()
    new_version = (
        await session.execute(
            text(
                "UPDATE inventory SET stock_count = :new_count, version = version + 1 "
                "WHERE variant_id = :vid RETURNING version"
            ),
            {"vid": variant_id, "new_count": body.stock_count},
        )
    ).scalar_one()
    variant.inventory.stock_count = body.stock_count
    variant.inventory.version = int(new_version)
    session.add(
        audit_row(
            tenant_id=owner.tenant_id,
            actor_user_id=owner.id,
            action="inventory.set_stock",
            target_type="variant",
            target_id=str(variant.id),
            before={"stock_count": before},
            after={"stock_count": body.stock_count},
        )
    )
    await session.flush()
    return _variant_out(variant)
