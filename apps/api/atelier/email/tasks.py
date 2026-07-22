"""Celery email tasks (brief §14.2). Each task re-fetches fresh data by id —
payloads carry identifiers, never rendered content, so a retried task sends
current truth. Failures retry with exponential backoff, 5 attempts max.
"""

import asyncio
from collections.abc import Awaitable, Callable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import selectinload
from sqlalchemy.pool import NullPool

from ..celery_app import celery_app
from ..models import Order, ShippingLabel, Tenant, User
from ..settings import settings
from . import messages
from .backend import EmailMessage
from .postmark import send_via_postmark_sync

TASK_OPTS = {
    "autoretry_for": (Exception,),
    "retry_backoff": True,  # 1s, 2s, 4s, ... capped below
    "retry_backoff_max": 600,
    "retry_jitter": True,
    "max_retries": 5,
}


def _run_db[T](fn: Callable[[AsyncSession], Awaitable[T]]) -> T:
    """Run an async DB fetch from a sync Celery worker with a task-local
    engine (module-level engines are bound to the API's event loop)."""

    async def runner() -> T:
        engine = create_async_engine(settings.database_admin_url, poolclass=NullPool)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                return await fn(session)
        finally:
            await engine.dispose()

    return asyncio.run(runner())


async def _order_and_customer(session: AsyncSession, order_id: UUID) -> tuple[Order, User]:
    order = (
        await session.scalars(
            select(Order).where(Order.id == order_id).options(selectinload(Order.items))
        )
    ).one()
    user = (await session.scalars(select(User).where(User.id == order.customer_user_id))).one()
    return order, user


@celery_app.task(name="atelier.email.send_raw", **TASK_OPTS)
def send_raw(to: str, subject: str, body: str) -> None:
    """Content-carrying mail (verification/reset tokens) — see CeleryEmailBackend."""
    send_via_postmark_sync(EmailMessage(to=to, subject=subject, body=body))


@celery_app.task(name="atelier.email.send_welcome", **TASK_OPTS)
def send_welcome(user_id: str) -> None:
    async def fetch(session: AsyncSession) -> EmailMessage:
        user = (await session.scalars(select(User).where(User.id == UUID(user_id)))).one()
        tenant = (await session.scalars(select(Tenant).where(Tenant.id == user.tenant_id))).one()
        return messages.welcome(user, tenant.display_name)

    send_via_postmark_sync(_run_db(fetch))


@celery_app.task(name="atelier.email.send_order_confirmation", **TASK_OPTS)
def send_order_confirmation(order_id: str) -> None:
    async def fetch(session: AsyncSession) -> EmailMessage:
        order, user = await _order_and_customer(session, UUID(order_id))
        return messages.order_confirmation(order, user)

    send_via_postmark_sync(_run_db(fetch))


@celery_app.task(name="atelier.email.send_shipping_update", **TASK_OPTS)
def send_shipping_update(order_id: str, shipping_label_id: str) -> None:
    async def fetch(session: AsyncSession) -> EmailMessage:
        order, user = await _order_and_customer(session, UUID(order_id))
        label = (
            await session.scalars(
                select(ShippingLabel).where(ShippingLabel.id == UUID(shipping_label_id))
            )
        ).one()
        return messages.shipping_update(order, user, label)

    send_via_postmark_sync(_run_db(fetch))


@celery_app.task(name="atelier.email.send_refund", **TASK_OPTS)
def send_refund(order_id: str, amount_minor: int) -> None:
    async def fetch(session: AsyncSession) -> EmailMessage:
        order, user = await _order_and_customer(session, UUID(order_id))
        return messages.refund_notice(order, user, amount_minor)

    send_via_postmark_sync(_run_db(fetch))
