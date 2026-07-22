"""The ONLY way to change an order's state.

The guard is enforced at the DATABASE, not in Python memory: a conditional
``UPDATE orders SET state = :new WHERE id = :id AND state = :expected``.
Under READ COMMITTED, a concurrent writer blocks on the row lock and then
re-evaluates the predicate against the committed row — so two sessions that
both loaded ``paying`` can never both apply a ``paying → X`` transition.
Callers therefore run side effects (Payment rows, restock, emails) strictly
AFTER a successful transition, making them exactly-once.

Every applied transition writes the audit row in the same transaction.
"""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit.service import audit_row
from ..models import Order, OrderState, can_transition


async def try_transition(
    session: AsyncSession,
    order: Order,
    new_state: OrderState,
    *,
    actor_user_id: UUID | None = None,  # None = system (webhook, cron)
    reason: str | None = None,
) -> bool:
    """Attempt ``order.state → new_state``. False when the machine forbids it
    or another transaction moved the order first (in-memory state refreshed)."""
    expected = order.state
    if not can_transition(expected, new_state):
        return False
    result = await session.execute(
        update(Order)
        .where(Order.id == order.id, Order.state == expected)
        .values(state=new_state)
        .returning(Order.id)
    )
    if result.first() is None:
        await session.refresh(order, ["state"])  # lost the race — resync
        return False
    order.state = new_state
    session.add(
        audit_row(
            tenant_id=order.tenant_id,
            actor_user_id=actor_user_id,
            action=f"order.{new_state.value}",
            target_type="order",
            target_id=str(order.id),
            before={"state": expected.value},
            after={"state": new_state.value, **({"reason": reason} if reason else {})},
        )
    )
    await session.flush()
    return True


async def transition_order(
    session: AsyncSession,
    order: Order,
    new_state: OrderState,
    *,
    actor_user_id: UUID | None = None,
    reason: str | None = None,
) -> None:
    """Raising variant: 409 when the transition is forbidden or lost a race."""
    if not await try_transition(
        session, order, new_state, actor_user_id=actor_user_id, reason=reason
    ):
        raise HTTPException(
            status_code=409,
            detail=f"invalid_transition:{order.state.value}->{new_state.value}",
        )
