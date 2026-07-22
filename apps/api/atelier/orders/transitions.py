"""The ONLY way to change an order's state. Validates against the state
machine and writes the audit row in the same transaction (docs/state-machines.md)."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import AuditLog, Order, OrderState, can_transition


async def transition_order(
    session: AsyncSession,
    order: Order,
    new_state: OrderState,
    *,
    actor_user_id: UUID | None = None,  # None = system (webhook, cron)
    reason: str | None = None,
) -> None:
    if not can_transition(order.state, new_state):
        raise HTTPException(
            status_code=409,
            detail=f"invalid_transition:{order.state.value}->{new_state.value}",
        )
    before = order.state
    order.state = new_state
    session.add(
        AuditLog(
            tenant_id=order.tenant_id,
            actor_user_id=actor_user_id,
            action=f"order.{new_state.value}",
            target_type="order",
            target_id=str(order.id),
            before={"state": before.value},
            after={"state": new_state.value, **({"reason": reason} if reason else {})},
        )
    )
    await session.flush()
