from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin, str_enum
from .enums import OrderState, PaymentKind, PaymentStatus


class Order(TimestampMixin, Base):
    """A customer's intent to buy. State machine in docs/state-machines.md.

    Totals are denormalized and become immutable once the order is `paid`
    (invariant #2). The server recomputes totals from items at every step
    before payment — client-supplied prices are never trusted.
    """

    __tablename__ = "orders"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    customer_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    state: Mapped[OrderState] = mapped_column(
        str_enum(OrderState), default=OrderState.PENDING, index=True
    )
    currency: Mapped[str] = mapped_column(String(3))  # equals tenant.default_currency
    subtotal_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    total_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    payment_intent_id: Mapped[str | None] = mapped_column(String(255), index=True)

    items: Mapped[list["OrderItem"]] = relationship(back_populates="order")
    payments: Mapped[list["Payment"]] = relationship(back_populates="order")
    shipping_labels: Mapped[list["ShippingLabel"]] = relationship(back_populates="order")

    __table_args__ = (
        CheckConstraint("total_minor >= 0", name="total_minor_non_negative"),
        CheckConstraint("subtotal_minor >= 0", name="subtotal_minor_non_negative"),
    )


class OrderItem(TimestampMixin, Base):
    """Line item. Title and unit price are snapshots — edits to the product later
    must not change what the customer bought (invariant #2)."""

    __tablename__ = "order_items"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    variant_id: Mapped[UUID] = mapped_column(ForeignKey("variants.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price_minor: Mapped[int] = mapped_column(BigInteger)  # snapshot at add-to-cart
    title_snapshot: Mapped[str] = mapped_column(String(220))  # product title + variant attrs

    order: Mapped[Order] = relationship(back_populates="items")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price_minor >= 0", name="unit_price_minor_non_negative"),
    )


class Payment(TimestampMixin, Base):
    """One money movement. Refunds are separate rows, never edits (invariant #2)."""

    __tablename__ = "payments"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    kind: Mapped[PaymentKind] = mapped_column(str_enum(PaymentKind))
    status: Mapped[PaymentStatus] = mapped_column(
        str_enum(PaymentStatus), default=PaymentStatus.PENDING
    )
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    application_fee_minor: Mapped[int] = mapped_column(BigInteger, default=0)  # Atelier's cut
    stripe_payment_intent_id: Mapped[str | None] = mapped_column(String(255), index=True)
    stripe_charge_id: Mapped[str | None] = mapped_column(String(255))
    stripe_refund_id: Mapped[str | None] = mapped_column(String(255))

    order: Mapped[Order] = relationship(back_populates="payments")

    __table_args__ = (CheckConstraint("amount_minor >= 0", name="amount_minor_non_negative"),)


class ShippingLabel(TimestampMixin, Base):
    """Fulfillment artifact. Creating one (with carrier acceptance) moves the
    order fulfilling -> shipped."""

    __tablename__ = "shipping_labels"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    carrier: Mapped[str] = mapped_column(String(50))
    tracking_number: Mapped[str] = mapped_column(String(100))
    cost_minor: Mapped[int] = mapped_column(BigInteger, default=0)

    order: Mapped[Order] = relationship(back_populates="shipping_labels")

    __table_args__ = (
        Index("ix_shipping_labels_tracking", "carrier", "tracking_number"),
        CheckConstraint("cost_minor >= 0", name="cost_minor_non_negative"),
    )
