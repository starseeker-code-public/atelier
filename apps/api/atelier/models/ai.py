from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class AICall(Base):
    """Cost log for every model call (brief §12.2 — same shape as P2 Journal).
    Append-shaped: rows are written once, never updated."""

    __tablename__ = "ai_calls"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    product_id: Mapped[UUID | None] = mapped_column(ForeignKey("products.id"))
    purpose: Mapped[str] = mapped_column(String(50))  # e.g. "marketing_copy"
    model: Mapped[str] = mapped_column(String(100))
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    cost_usd_micros: Mapped[int] = mapped_column(BigInteger)  # 1e-6 USD units
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (Index("ix_ai_calls_tenant_created", "tenant_id", "created_at"),)
