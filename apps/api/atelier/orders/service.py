"""Cart + checkout + payment lifecycle (brief §10).

The cart IS the order: ``pending`` orders are carts, line items snapshot
title+price at add-to-cart, and totals are recomputed server-side from the
item rows on every mutation — client-supplied amounts are never trusted
(invariant #2 corollary).
"""

import asyncio
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..email.backend import EmailMessage, get_email_backend
from ..models import (
    Order,
    OrderItem,
    OrderState,
    Payment,
    PaymentKind,
    PaymentStatus,
    Product,
    ProductStatus,
    StripeAccount,
    Tenant,
    User,
    Variant,
)
from ..settings import settings
from ..stripe import service as stripe_service
from .inventory import reserve_stock, restock
from .transitions import transition_order


def _recompute_totals(order: Order) -> None:
    subtotal = sum(item.unit_price_minor * item.quantity for item in order.items)
    order.subtotal_minor = subtotal
    order.total_minor = subtotal  # no tax/shipping in V1 (one option per tenant)


def _application_fee_minor(total_minor: int) -> int:
    pct = Decimal(str(settings.stripe_application_fee_pct))
    return int(Decimal(total_minor) * pct)


async def _load_owned_order(
    session: AsyncSession, *, order_id: UUID, customer: User
) -> Order:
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

    existing = next((i for i in order.items if i.variant_id == variant.id), None)
    if existing is not None:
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
    _recompute_totals(order)
    await session.flush()
    return order


async def remove_item(session: AsyncSession, *, customer: User, item_id: UUID) -> Order:
    item = (
        await session.scalars(select(OrderItem).where(OrderItem.id == item_id))
    ).first()
    if item is None:
        raise HTTPException(status_code=404, detail="item_not_found")
    order = await _load_owned_order(session, order_id=item.order_id, customer=customer)
    if order.state != OrderState.PENDING:
        raise HTTPException(status_code=409, detail="order_not_editable")
    await session.delete(item)
    await session.flush()
    await session.refresh(order, ["items"])
    _recompute_totals(order)
    await session.flush()
    return order


async def checkout(
    session: AsyncSession, *, tenant: Tenant, customer: User, order_id: UUID
) -> tuple[Order, str]:
    """pending → paying: recompute totals, reserve stock, create the
    PaymentIntent. Any failure rolls back everything, including the holds."""
    order = await _load_owned_order(session, order_id=order_id, customer=customer)
    if order.state != OrderState.PENDING:
        raise HTTPException(status_code=409, detail="order_not_pending")
    if not order.items:
        raise HTTPException(status_code=422, detail="cart_empty")

    account = (
        await session.scalars(
            select(StripeAccount).where(StripeAccount.tenant_id == tenant.id)
        )
    ).first()
    if account is None or not account.charges_enabled:
        raise HTTPException(status_code=409, detail="payments_not_enabled")

    _recompute_totals(order)
    await reserve_stock(session, order)  # 409 out_of_stock rolls everything back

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
    await transition_order(session, order, OrderState.PAYING, actor_user_id=customer.id)
    return order, intent.client_secret


async def cancel_order(session: AsyncSession, *, customer: User, order_id: UUID) -> Order:
    """Customer cancels pre-payment (pending or paying)."""
    order = await _load_owned_order(session, order_id=order_id, customer=customer)
    if order.state == OrderState.PAYING:
        await restock(session, order)
        if order.payment_intent_id:
            try:
                await asyncio.to_thread(
                    stripe_service._cancel_payment_intent_sync, order.payment_intent_id
                )
            except Exception as exc:  # noqa: BLE001 — best effort; PI expires on its own
                import logging

                logging.getLogger("atelier.orders").warning(
                    "pi_cancel_failed order=%s: %s", order.id, exc
                )
    await transition_order(
        session, order, OrderState.CANCELLED, actor_user_id=customer.id, reason="customer_cancel"
    )
    return order


async def get_order(session: AsyncSession, *, customer: User, order_id: UUID) -> Order:
    return await _load_owned_order(session, order_id=order_id, customer=customer)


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
            stripe_payment_intent_id=order.payment_intent_id,
            stripe_refund_id=refund_id,
        )
    )
    await transition_order(session, order, OrderState.REFUNDED, actor_user_id=owner.id)
    return order


# ── Webhook appliers (platform session; system actor) ────────────────────────


async def apply_payment_intent_succeeded(
    session: AsyncSession, *, data: dict[str, object]
) -> bool:
    """paying → paid, exactly once. Returns False when skipped (already
    processed, unknown order, mismatched intent) — always ack to Stripe."""
    order = await _order_from_intent(session, data)
    if order is None or order.state != OrderState.PAYING:
        return False

    charge_id: str | None = None
    latest_charge = data.get("latest_charge")
    if isinstance(latest_charge, str):
        charge_id = latest_charge

    session.add(
        Payment(
            tenant_id=order.tenant_id,
            order_id=order.id,
            kind=PaymentKind.CHARGE,
            status=PaymentStatus.SUCCEEDED,
            amount_minor=order.total_minor,  # authoritative server-side amount
            currency=order.currency,
            application_fee_minor=_application_fee_minor(order.total_minor),
            stripe_payment_intent_id=order.payment_intent_id,
            stripe_charge_id=charge_id,
        )
    )
    await transition_order(session, order, OrderState.PAID, reason="payment_intent.succeeded")

    customer = await session.get(User, order.customer_user_id)
    if customer is not None:
        # Phase 9 moves this behind Celery; console/dev path sends inline.
        await get_email_backend().send(
            EmailMessage(
                to=customer.email,
                subject="Your order is confirmed",
                body=(
                    f"Order {order.id} is confirmed. "
                    f"Total: {order.total_minor / 100:.2f} {order.currency}."
                ),
            )
        )
    return True


async def apply_payment_intent_failed(session: AsyncSession, *, data: dict[str, object]) -> bool:
    """paying → cancelled (V1 treats failures as final) + release the holds."""
    order = await _order_from_intent(session, data)
    if order is None or order.state != OrderState.PAYING:
        return False
    await restock(session, order)
    await transition_order(
        session, order, OrderState.CANCELLED, reason="payment_intent.payment_failed"
    )
    return True


async def _order_from_intent(
    session: AsyncSession, data: dict[str, object]
) -> Order | None:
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
