from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin, str_enum
from .enums import ProductStatus


class Product(TimestampMixin, Base):
    """A sellable item. Made-to-order and one-of-a-kind goods; low SKU counts."""

    __tablename__ = "products"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    # no separate tenant_id index: ix_products_tenant_slug leads with tenant_id
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    title: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[ProductStatus] = mapped_column(
        str_enum(ProductStatus), default=ProductStatus.DRAFT
    )
    primary_image_url: Mapped[str | None] = mapped_column(String(500))

    variants: Mapped[list["Variant"]] = relationship(back_populates="product")

    __table_args__ = (Index("ix_products_tenant_slug", "tenant_id", "slug", unique=True),)


class Variant(TimestampMixin, Base):
    """A configurable option of a product (size, color, custom spec). Owns the price."""

    __tablename__ = "variants"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    # no separate tenant_id index: ix_variants_tenant_sku leads with tenant_id
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    product_id: Mapped[UUID] = mapped_column(ForeignKey("products.id"), index=True)
    sku: Mapped[str] = mapped_column(String(64))
    attributes: Mapped[dict[str, Any]] = mapped_column(default=dict)  # {"size": "M", ...}
    price_minor: Mapped[int] = mapped_column(BigInteger)  # minor units (cents)
    currency: Mapped[str] = mapped_column(String(3))  # must match tenant.default_currency
    weight_g: Mapped[int | None] = mapped_column(Integer)

    product: Mapped[Product] = relationship(back_populates="variants")
    inventory: Mapped["Inventory | None"] = relationship(back_populates="variant")

    __table_args__ = (
        Index("ix_variants_tenant_sku", "tenant_id", "sku", unique=True),
        CheckConstraint("price_minor >= 0", name="price_minor_non_negative"),
    )


class Inventory(TimestampMixin, Base):
    """Stock per variant, guarded by optimistic concurrency (see docs/invariants.md #3)."""

    __tablename__ = "inventory"

    variant_id: Mapped[UUID] = mapped_column(ForeignKey("variants.id"), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    stock_count: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=0)  # bumped on every stock write

    variant: Mapped[Variant] = relationship(back_populates="inventory")

    __table_args__ = (CheckConstraint("stock_count >= 0", name="stock_count_non_negative"),)
