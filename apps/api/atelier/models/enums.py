"""Domain enums and the order state machine.

The order state machine is the single source of truth for allowed transitions.
Every transition MUST go through ``atelier.orders.transitions`` (Phase 5+),
which validates against ``ORDER_STATE_TRANSITIONS`` and writes an audit row.
See docs/state-machines.md.
"""

from enum import StrEnum


class UserRole(StrEnum):
    OWNER = "owner"  # tenant owner — artisan, uses the dashboard
    CUSTOMER = "customer"  # storefront shopper, scoped to one tenant


class ProductStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class OrderState(StrEnum):
    PENDING = "pending"  # cart converted to order, not paid
    PAYING = "paying"  # payment intent in progress
    PAID = "paid"  # payment succeeded, inventory decremented
    FULFILLING = "fulfilling"  # artisan started fulfillment
    SHIPPED = "shipped"  # label created + carrier accepted
    REFUNDED = "refunded"  # full or partial refund issued
    CANCELLED = "cancelled"  # payment failed/abandoned or customer cancelled


class PaymentKind(StrEnum):
    CHARGE = "charge"
    REFUND = "refund"


class PaymentStatus(StrEnum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


# Allowed transitions. A missing key or an empty set means terminal state.
ORDER_STATE_TRANSITIONS: dict[OrderState, frozenset[OrderState]] = {
    OrderState.PENDING: frozenset({OrderState.PAYING, OrderState.CANCELLED}),
    # payment_failed may return the order to PENDING (retry) or CANCELLED (final)
    OrderState.PAYING: frozenset({OrderState.PAID, OrderState.PENDING, OrderState.CANCELLED}),
    OrderState.PAID: frozenset({OrderState.FULFILLING, OrderState.REFUNDED}),
    OrderState.FULFILLING: frozenset({OrderState.SHIPPED, OrderState.REFUNDED}),
    OrderState.SHIPPED: frozenset({OrderState.REFUNDED}),
    OrderState.REFUNDED: frozenset(),
    OrderState.CANCELLED: frozenset(),
}


def can_transition(current: OrderState, new: OrderState) -> bool:
    """True when the state machine allows moving from ``current`` to ``new``."""
    return new in ORDER_STATE_TRANSITIONS.get(current, frozenset())
