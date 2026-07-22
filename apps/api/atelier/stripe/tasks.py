"""Celery task for re-applying a Stripe event whose downstream processing
failed (brief §14.2).

Primary recovery is Stripe's own retry loop — the webhook route releases its
claim on failure, so redelivery just works. This task is the manual/ops lever
for events past Stripe's retry window: it re-runs the same appliers against a
stored payload (already signature-verified at intake)."""

import asyncio
import json
import logging

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from ..celery_app import celery_app
from ..orders import service as orders_service
from ..settings import settings
from . import service

logger = logging.getLogger("atelier.stripe")


async def _apply(session: AsyncSession, event_type: str, data: dict[str, object]) -> bool:
    if event_type == "account.updated":
        return await service.apply_account_updated(session, data=data) is not None
    if event_type == "payment_intent.succeeded":
        return await orders_service.apply_payment_intent_succeeded(session, data=data) is not None
    if event_type == "payment_intent.payment_failed":
        return await orders_service.apply_payment_intent_failed(session, data=data) is not None
    return False


@celery_app.task(
    name="atelier.stripe.retry_webhook_processing",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    max_retries=5,
)
def retry_webhook_processing(event_id: str, event_type: str, data_json: str) -> bool:
    async def runner() -> bool:
        engine = create_async_engine(settings.database_admin_url, poolclass=NullPool)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                applied = await _apply(session, event_type, json.loads(data_json))
                await session.commit()
                return applied
        finally:
            await engine.dispose()

    applied = asyncio.run(runner())
    logger.info("stripe.retry_webhook event=%s type=%s applied=%s", event_id, event_type, applied)
    return applied
