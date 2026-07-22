"""Cart + checkout + payment lifecycle (brief §10).

The cart IS the order: ``pending`` orders are carts, line items snapshot
title+price at add-to-cart, and totals are recomputed server-side from the
item rows on every mutation — client-supplied amounts are never trusted
(invariant #2 corollary).

Concurrency model: every state change goes through a DB-level conditional
UPDATE (see transitions.py), and every side effect (stock, Payment rows,
emails) happens strictly AFTER its gating transition in the same transaction.
Cart mutations guard their totals write on ``state = 'pending'`` so a cart
cannot change under a concurrent checkout. The Stripe PaymentIntent call runs
inside the checkout transaction while holding the inventory/order row locks —
a deliberate V1 trade-off (correctness > throughput, two-figure RPS): a
failure anywhere rolls back reservation + transition with no compensation
logic to get wrong.
"""

import asyncio
import logging
from decimal import Decimal
from uuid import UUID

import stripe as stripe_lib
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..audit.service import audit_row
from ..email.dispatch import (
    dispatch_order_confirmation,
    dispatch_refund_notice,
    dispatch_shipping_update,
)
from ..models import (
    Order,
    OrderItem,
    OrderState,
    Payment,
    PaymentKind,
    PaymentStatus,
    Product,
    ProductStatus,
    ShippingLabel,
    StripeAccount,
    Tenant,
    User,
    Variant,
)
from ..settings import settings
from ..stripe import service as stripe_service
from .inventory import reserve_stock, restock
from .transitions import transition_order, try_transition

logger = logging.getLogger("atelier.orders")

MAX_LINE_QUANTITY = 100


def _application_fee_minor(total_minor: int) -> int:
    pct = Decimal(str(settings.stripe_application_fee_pct))
    return int(Decimal(total_minor) * pct)


async def _write_totals(session: AsyncSession, order: Order) -> None:
    """Recompute + persist totals, guarded on the order still being a cart.
    Losing the race against a concurrent checkout raises and rolls back the
    whole mutation (including any item row just added/removed)."""
    subtotal = sum(item.unit_price_minor * item.quantity for item in order.items)
    result = await session.execute(
        update(Order)
        .where(Order.id == order.id, Order.state == OrderState.PENDING)
        .values(subtotal_minor=subtotal, total_minor=subtotal)  # no tax/shipping in V1
        .returning(Order.id)
    )
    if result.first() is None:
        raise HTTPException(status_code=409, detail="order_not_editable")
    order.subtotal_minor = subtotal
    order.total_minor = subtotal


async def _load_owned_order(session: AsyncSession, *, order_id: UUID, customer: User) -> Order:
    order = (
        await session.scalars(
            select(Order).where(Order.id == order_id).options(selectinload(Order.items))
        )
    ).first()
    if order is None or order.customer_user_id != customer.id:
        raise HTTPException(status_code=404, detail="order_not_found")
    return order


async def create_cart(session: AsyncSession, *, tenant: Tenant, customer: User) -> Order:
    order = Order(
        tenant_id=tenant.id,
        customer_user_id=customer.id,
        currency=tenant.default_currency,  # invariant #7: never from the client
    )
    session.add(order)
    await session.flush()
    await session.refresh(order, ["items"])
    return order


async def add_item(
    session: AsyncSession,
    *,
    customer: User,
    order_id: UUID,
    variant_id: UUID,
    quantity: int,
) -> Order:
    order = await _load_owned_order(session, order_id=order_id, customer=customer)
    if order.state != OrderState.PENDING:
        raise HTTPException(status_code=409, detail="order_not_editable")

    row = (
        await session.execute(
            select(Variant, Product)
            .join(Product, Variant.product_id == Product.id)
            .where(Variant.id == variant_id, Product.status == ProductStatus.PUBLISHED)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="variant_not_found")
    variant, product = row
    if variant.currency != order.currency:  # cannot happen via our own writes; fail loud
        raise HTTPException(status_code=409, detail="currency_mismatch")

    existing = next((i for i in order.items if i.variant_id == variant.id), None)
    if existing is not None:
        if existing.quantity + quantity > MAX_LINE_QUANTITY:
            raise HTTPException(status_code=422, detail="quantity_limit_exceeded")
        existing.quantity += quantity
    else:
        attrs = ", ".join(f"{k}={v}" for k, v in sorted(variant.attributes.items()))
        session.add(
            OrderItem(
                tenant_id=order.tenant_id,
                order_id=order.id,
                variant_id=variant.id,
                quantity=quantity,
                unit_price_minor=variant.price_minor,  # snapshot, never re-read
                title_snapshot=f"{product.title}" + (f" ({attrs})" if attrs else ""),
            )
        )
    await session.flush()
    await session.refresh(order, ["items"])
    await _write_totals(session, order)  # 409 + rollback if checkout won the race
    return order


async def remove_item(session: AsyncSession, *, customer: User, item_id: UUID) -> Order:
    item = (await session.scalars(select(OrderItem).where(OrderItem.id == item_id))).first()
    if item is None:
        raise HTTPException(status_code=404, detail="item_not_found")
    order = await _load_owned_order(session, order_id=item.order_id, customer=customer)
    if order.state != OrderState.PENDING:
        raise HTTPException(status_code=409, detail="order_not_editable")
    await session.delete(item)
    await session.flush()
    await session.refresh(order, ["items"])
    await _write_totals(session, order)
    return order


async def checkout(
    session: AsyncSession, *, tenant: Tenant, customer: User, order_id: UUID
) -> tuple[Order, str]:
    """pending → paying: write totals, reserve stock, flip state, create the
    PaymentIntent — in that order, so any failure (including losing a race)
    rolls back everything and no money ever moves for unsecured stock."""
    order = await _load_owned_order(session, order_id=order_id, customer=customer)
    if order.state != OrderState.PENDING:
        raise HTTPException(status_code=409, detail="order_not_pending")
    if not order.items:
        raise HTTPException(status_code=422, detail="cart_empty")

    account = (
        await session.scalars(select(StripeAccount).where(StripeAccount.tenant_id == tenant.id))
    ).first()
    if account is None or not account.charges_enabled:
        raise HTTPException(status_code=409, detail="payments_not_enabled")

    await _write_totals(session, order)  # also locks the order row vs cart mutations
    await reserve_stock(session, order)  # 409 out_of_stock rolls everything back

    if not await try_transition(session, order, OrderState.PAYING, actor_user_id=customer.id):
        raise HTTPException(status_code=409, detail="order_not_pending")

    intent = await asyncio.to_thread(
        stripe_service._create_payment_intent_sync,
        amount_minor=order.total_minor,
        currency=order.currency,
        application_fee_minor=_application_fee_minor(order.total_minor),
        destination_account_id=account.stripe_account_id,
        order_id=str(order.id),
        tenant_id=str(order.tenant_id),
    )
    order.payment_intent_id = intent.payment_intent_id
    await session.flush()
    return order, intent.client_secret


async def cancel_order(session: AsyncSession, *, customer: User, order_id: UUID) -> Order:
    """Customer cancels pre-payment (pending or paying).

    For a ``paying`` order the Stripe PI cancel is a mandatory precondition:
    if Stripe rejects it (e.g. the payment just succeeded) we must NOT cancel
    the order — the webhook will land shortly and move it to paid.
    """
    order = await _load_owned_order(session, order_id=order_id, customer=customer)

    for _ in range(2):  # one retry if the state moved under us
        if order.state == OrderState.PENDING:
            if await try_transition(
                session,
                order,
                OrderState.CANCELLED,
                actor_user_id=customer.id,
                reason="customer_cancel",
            ):
                return order
        elif order.state == OrderState.PAYING:
            if order.payment_intent_id:
                try:
                    await asyncio.to_thread(
                        stripe_service._cancel_payment_intent_sync, order.payment_intent_id
                    )
                except stripe_lib.InvalidRequestError as exc:
                    # already succeeded/processing — let the webhook decide
                    raise HTTPException(status_code=409, detail="payment_in_progress") from exc
            if await try_transition(
                session,
                order,
                OrderState.CANCELLED,
                actor_user_id=customer.id,
                reason="customer_cancel",
            ):
                await restock(session, order)  # exactly-once: gated by the transition
                return order
        else:
            break
    raise HTTPException(status_code=409, detail="order_not_cancellable")


async def get_order(session: AsyncSession, *, customer: User, order_id: UUID) -> Order:
    return await _load_owned_order(session, order_id=order_id, customer=customer)


async def list_customer_orders(
    session: AsyncSession, *, customer: User, limit: int = 50, offset: int = 0
) -> list[Order]:
    return list(
        (
            await session.scalars(
                select(Order)
                .where(Order.customer_user_id == customer.id)
                .options(selectinload(Order.items))
                .order_by(Order.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )


async def list_tenant_orders(
    session: AsyncSession, *, state: str | None = None, limit: int = 100, offset: int = 0
) -> list[Order]:
    """Dashboard list — RLS scopes to the owner's tenant."""
    query = (
        select(Order)
        .options(selectinload(Order.items))
        .order_by(Order.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if state:
        try:
            query = query.where(Order.state == OrderState(state))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="invalid_state") from exc
    return list((await session.scalars(query)).all())


# ── Owner action ──────────────────────────────────────────────────────────────


async def refund_order(session: AsyncSession, *, owner: User, order_id: UUID) -> Order:
    """Full refund (V1). Platform session — scope to the owner's tenant explicitly."""
    order = (
        await session.scalars(
            select(Order)
            .where(Order.id == order_id, Order.tenant_id == owner.tenant_id)
            .options(selectinload(Order.items))
        )
    ).first()
    if order is None:
        raise HTTPException(status_code=404, detail="order_not_found")
    if order.state not in (OrderState.PAID, OrderState.FULFILLING, OrderState.SHIPPED):
        raise HTTPException(status_code=409, detail="order_not_refundable")
    if not order.payment_intent_id:
        raise HTTPException(status_code=409, detail="order_has_no_payment")

    # Transition first (the exactly-once gate), then move money: if Stripe
    # fails, everything rolls back and the refund is cleanly retryable.
    await transition_order(session, order, OrderState.REFUNDED, actor_user_id=owner.id)
    refund_id = await asyncio.to_thread(
        stripe_service._create_refund_sync,
        payment_intent_id=order.payment_intent_id,
        order_id=str(order.id),
    )
    session.add(
        Payment(
            tenant_id=order.tenant_id,
            order_id=order.id,
            kind=PaymentKind.REFUND,
            status=PaymentStatus.SUCCEEDED,
            amount_minor=order.total_minor,
            currency=order.currency,
            # Full refund reverses the transfer AND returns the application fee
            # (see _create_refund_sync); record the returned fee as negative so
            # charge fee + refund fee net to zero in the ledger.
            application_fee_minor=-_application_fee_minor(order.total_minor),
            stripe_payment_intent_id=order.payment_intent_id,
            stripe_refund_id=refund_id,
        )
    )
    await session.flush()
    customer = await session.get(User, order.customer_user_id)
    if customer is not None:
        await dispatch_refund_notice(order, customer, order.total_minor)
    return order


# ── Fulfillment (owner dashboard, RLS-scoped session) ────────────────────────


async def _load_tenant_order(session: AsyncSession, order_id: UUID) -> Order:
    order = (
        await session.scalars(
            select(Order).where(Order.id == order_id).options(selectinload(Order.items))
        )
    ).first()
    if order is None:  # other tenants' orders are invisible via RLS
        raise HTTPException(status_code=404, detail="order_not_found")
    return order


async def start_fulfillment(session: AsyncSession, *, owner: User, order_id: UUID) -> Order:
    order = await _load_tenant_order(session, order_id)
    await transition_order(session, order, OrderState.FULFILLING, actor_user_id=owner.id)
    return order


async def ship_order(
    session: AsyncSession,
    *,
    owner: User,
    order_id: UUID,
    carrier: str,
    tracking_number: str,
    cost_minor: int,
) -> tuple[Order, ShippingLabel]:
    """fulfilling → shipped: label first, transition gates the email."""
    order = await _load_tenant_order(session, order_id)
    label = ShippingLabel(
        tenant_id=order.tenant_id,
        order_id=order.id,
        carrier=carrier,
        tracking_number=tracking_number,
        cost_minor=cost_minor,
    )
    session.add(label)
    await transition_order(session, order, OrderState.SHIPPED, actor_user_id=owner.id)
    customer = await session.get(User, order.customer_user_id)
    if customer is not None:
        await dispatch_shipping_update(order, customer, label)
    return order, label


# ── Webhook appliers (platform session; system actor) ────────────────────────


async def apply_payment_intent_succeeded(
    session: AsyncSession, *, data: dict[str, object]
) -> UUID | None:
    """paying → paid, exactly once (gated by the conditional transition).
    Returns the tenant id when applied, None when skipped — always ack."""
    order = await _order_from_intent(session, data)
    if order is None:
        return None

    if order.state in (OrderState.CANCELLED, OrderState.REFUNDED):
        # Money arrived for an order we no longer honor (failed-then-retried
        # card, cancel racing the charge). Record it loudly for manual
        # reconciliation — never move money automatically (brief §2).
        await _record_orphaned_success(session, order, data)
        return order.tenant_id

    if not await try_transition(session, order, OrderState.PAID, reason="payment_intent.succeeded"):
        return None  # duplicate delivery or lost race — already handled

    amount = data.get("amount_received")
    amount_minor = int(amount) if isinstance(amount, int) else order.total_minor
    if amount_minor != order.total_minor:
        session.add(
            audit_row(
                tenant_id=order.tenant_id,
                action="payment.amount_mismatch",
                target_type="order",
                target_id=str(order.id),
                after={"charged_minor": amount_minor, "order_total_minor": order.total_minor},
            )
        )
        logger.critical(
            "payment amount mismatch order=%s charged=%s total=%s",
            order.id,
            amount_minor,
            order.total_minor,
        )
    charge_id = data.get("latest_charge")
    session.add(
        Payment(
            tenant_id=order.tenant_id,
            order_id=order.id,
            kind=PaymentKind.CHARGE,
            status=PaymentStatus.SUCCEEDED,
            amount_minor=amount_minor,  # what Stripe says actually moved
            currency=order.currency,
            application_fee_minor=_application_fee_minor(amount_minor),
            stripe_payment_intent_id=order.payment_intent_id,
            stripe_charge_id=charge_id if isinstance(charge_id, str) else None,
        )
    )
    await session.flush()

    customer = await session.get(User, order.customer_user_id)
    if customer is not None:
        await dispatch_order_confirmation(order, customer)
    return order.tenant_id


async def apply_payment_intent_failed(
    session: AsyncSession, *, data: dict[str, object]
) -> UUID | None:
    """paying → cancelled (V1 treats failures as final) + release the holds.
    The PI is cancelled at Stripe so a later retry on the same Elements
    session cannot succeed against an order we already gave up on."""
    order = await _order_from_intent(session, data)
    if order is None or order.state != OrderState.PAYING:
        return None
    if not await try_transition(
        session, order, OrderState.CANCELLED, reason="payment_intent.payment_failed"
    ):
        return None
    await restock(session, order)  # exactly-once: gated by the transition
    if order.payment_intent_id:
        try:
            await asyncio.to_thread(
                stripe_service._cancel_payment_intent_sync, order.payment_intent_id
            )
        except Exception as exc:  # noqa: BLE001 — best effort; orphaned success is recorded
            logger.warning("pi_cancel_failed order=%s: %s", order.id, exc)
    return order.tenant_id


async def _record_orphaned_success(
    session: AsyncSession, order: Order, data: dict[str, object]
) -> None:
    amount = data.get("amount_received")
    charge_id = data.get("latest_charge")
    session.add(
        Payment(
            tenant_id=order.tenant_id,
            order_id=order.id,
            kind=PaymentKind.CHARGE,
            status=PaymentStatus.SUCCEEDED,
            amount_minor=int(amount) if isinstance(amount, int) else order.total_minor,
            currency=order.currency,
            stripe_payment_intent_id=order.payment_intent_id,
            stripe_charge_id=charge_id if isinstance(charge_id, str) else None,
        )
    )
    session.add(
        audit_row(
            tenant_id=order.tenant_id,
            action="payment.orphaned_success",
            target_type="order",
            target_id=str(order.id),
            after={
                "state": order.state.value,
                "payment_intent_id": order.payment_intent_id,
                "note": "charge succeeded on a non-live order; manual refund required",
            },
        )
    )
    await session.flush()
    logger.critical(
        "orphaned successful charge: order=%s state=%s pi=%s — manual refund required",
        order.id,
        order.state.value,
        order.payment_intent_id,
    )


async def _order_from_intent(session: AsyncSession, data: dict[str, object]) -> Order | None:
    metadata = data.get("metadata")
    if not isinstance(metadata, dict):
        return None
    raw_order_id = metadata.get("order_id")
    try:
        order_id = UUID(str(raw_order_id))
    except ValueError:
        return None
    order = (
        await session.scalars(
            select(Order).where(Order.id == order_id).options(selectinload(Order.items))
        )
    ).first()
    if order is None:
        return None
    if order.payment_intent_id != str(data.get("id")):
        return None  # intent does not match the order's — ignore
    return order
