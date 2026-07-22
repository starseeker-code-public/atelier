"""Celery Beat jobs (brief §14.3). The async logic lives in importable
functions so tests exercise it directly without a broker."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import selectinload
from sqlalchemy.pool import NullPool

from ..celery_app import celery_app
from ..models import Inventory, Order, OrderState, Variant
from ..orders.transitions import try_transition
from ..settings import settings

logger = logging.getLogger("atelier.cron")


def _run_db[T](fn: Callable[[AsyncSession], Awaitable[T]]) -> T:
    async def runner() -> T:
        engine = create_async_engine(settings.database_admin_url, poolclass=NullPool)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                result = await fn(session)
                await session.commit()
                return result
        finally:
            await engine.dispose()

    return asyncio.run(runner())


async def expire_stale_pending_orders(session: AsyncSession) -> int:
    """Cancel carts older than the TTL. Pending orders hold no stock, so
    there is nothing to restock; the conditional transition makes each
    cancellation exactly-once even if two beats overlap."""
    cutoff = datetime.now(UTC) - timedelta(hours=settings.pending_order_ttl_hours)
    stale = (
        await session.scalars(
            select(Order)
            .where(Order.state == OrderState.PENDING, Order.created_at < cutoff)
            .options(selectinload(Order.items))
            .limit(500)
        )
    ).all()
    expired = 0
    for order in stale:
        if await try_transition(session, order, OrderState.CANCELLED, reason="expired"):
            expired += 1
    if expired:
        logger.info("cron.expire_pending_orders expired=%d", expired)
    return expired


async def expire_stale_paying_orders(session: AsyncSession) -> int:
    """Release orders stuck in `paying` (customer refreshed away, PI never
    completed). The Stripe PI cancel is a mandatory precondition — if Stripe
    refuses (payment just succeeded / in flight), leave the order for the
    webhook. Restock is gated by the conditional transition: exactly-once."""
    import asyncio

    import stripe as stripe_lib

    from ..orders.inventory import restock
    from ..stripe import service as stripe_service

    cutoff = datetime.now(UTC) - timedelta(hours=settings.paying_order_ttl_hours)
    stale = (
        await session.scalars(
            select(Order)
            .where(Order.state == OrderState.PAYING, Order.updated_at < cutoff)
            .options(selectinload(Order.items))
            .limit(200)
        )
    ).all()
    expired = 0
    for order in stale:
        if order.payment_intent_id:
            try:
                await asyncio.to_thread(
                    stripe_service._cancel_payment_intent_sync, order.payment_intent_id
                )
            except stripe_lib.InvalidRequestError:
                continue  # succeeded or in flight — the webhook decides
            except Exception as exc:  # noqa: BLE001 — transient; retry next run
                logger.warning("cron.paying_reaper pi_cancel_failed order=%s: %s", order.id, exc)
                continue
        if await try_transition(session, order, OrderState.CANCELLED, reason="paying_expired"):
            await restock(session, order)
            expired += 1
    if expired:
        logger.info("cron.expire_paying_orders expired=%d", expired)
    return expired


async def reconcile_inventory_counts(session: AsyncSession) -> dict[str, int]:
    """Daily sanity sweep: variants without inventory rows and any negative
    stock (impossible via the CHECK constraint — belt and suspenders)."""
    missing = (
        await session.scalar(
            select(func.count())
            .select_from(Variant)
            .outerjoin(Inventory, Inventory.variant_id == Variant.id)
            .where(Inventory.variant_id.is_(None))
        )
        or 0
    )
    negative = (
        await session.scalar(
            select(func.count()).select_from(Inventory).where(Inventory.stock_count < 0)
        )
        or 0
    )
    summary = {"variants_missing_inventory": missing, "negative_stock_rows": negative}
    level = logging.WARNING if (missing or negative) else logging.INFO
    logger.log(level, "cron.reconcile_inventory %s", summary)
    return summary


@celery_app.task(name="atelier.cron.expire_pending_orders")
def expire_pending_orders() -> int:
    stale_carts = _run_db(expire_stale_pending_orders)
    stale_paying = _run_db(expire_stale_paying_orders)
    return stale_carts + stale_paying


@celery_app.task(name="atelier.cron.reconcile_inventory")
def reconcile_inventory() -> dict[str, int]:
    return _run_db(reconcile_inventory_counts)
