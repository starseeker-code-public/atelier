from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, TimestampMixin, str_enum
from .enums import UserRole


class User(TimestampMixin, Base):
    """A human: either the tenant owner (artisan) or a storefront customer.

    Customers are scoped to a single tenant — the same email may exist as a
    customer of several tenants (hence the composite unique, not global).
    """

    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    email: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255))  # Argon2id, never logged
    role: Mapped[UserRole] = mapped_column(str_enum(UserRole))
    email_verified_at: Mapped[datetime | None] = mapped_column()

    __table_args__ = (Index("ix_users_tenant_email", "tenant_id", "email", unique=True),)
