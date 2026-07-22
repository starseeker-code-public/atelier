from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Boolean, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin


class Tenant(TimestampMixin, Base):
    """The artisan account. One subdomain, one currency, one Stripe account."""

    __tablename__ = "tenants"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    slug: Mapped[str] = mapped_column(String(63), unique=True, index=True)  # subdomain label
    display_name: Mapped[str] = mapped_column(String(120))
    default_currency: Mapped[str] = mapped_column(String(3))  # ISO 4217, single per tenant (V1)
    country: Mapped[str] = mapped_column(String(2), default="US")  # ISO 3166-1 alpha-2
    branding: Mapped[dict[str, Any]] = mapped_column(default=dict)  # logo url, palette, copy
    # No stripe_account_id here on purpose: tenants is app-role-readable for
    # storefront branding, so Stripe ids live only in the RLS-guarded
    # stripe_accounts table (see review: phase 2, finding 2).

    stripe_account: Mapped["StripeAccount | None"] = relationship(back_populates="tenant")


class StripeAccount(TimestampMixin, Base):
    """Stripe Connect Express account state, refreshed from `account.updated` webhooks."""

    __tablename__ = "stripe_accounts"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"), unique=True, index=True)
    stripe_account_id: Mapped[str] = mapped_column(String(255), unique=True)
    details_submitted: Mapped[bool] = mapped_column(Boolean, default=False)
    charges_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    payouts_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    country: Mapped[str] = mapped_column(String(2))

    tenant: Mapped[Tenant] = relationship(back_populates="stripe_account")
