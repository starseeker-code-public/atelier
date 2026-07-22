"""Stock reservation (invariant #3, docs/invariants.md).

Reservation happens at checkout (pending → paying), BEFORE any money moves:
a single conditional UPDATE per line is atomic under concurrency — two
simultaneous checkouts can never take the same last unit. Stock returns on
cancellation (paying → cancelled), which is also where final payment failures
land in V1. ``version`` is bumped on every write for external observers
(dashboards, reconciliation) — the guard itself is the ``stock_count >= qty``
predicate, not a read-modify-write cycle.
"""

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Order

_RESERVE = text(
    "UPDATE inventory SET stock_count = stock_count - :qty, version = version + 1 "
    "WHERE variant_id = :variant_id AND stock_count >= :qty "
    "RETURNING variant_id"
)

_RESTOCK = text(
    "UPDATE inventory SET stock_count = stock_count + :qty, version = version + 1 "
    "WHERE variant_id = :variant_id "
    "RETURNING variant_id"
)


async def reserve_stock(session: AsyncSession, order: Order) -> None:
    """All-or-nothing: raising rolls back the whole checkout transaction,
    including any lines already decremented."""
    for item in order.items:
        row = await session.execute(
            _RESERVE, {"qty": item.quantity, "variant_id": item.variant_id}
        )
        if row.first() is None:
            raise HTTPException(status_code=409, detail="out_of_stock")


async def restock(session: AsyncSession, order: Order) -> None:
    for item in order.items:
        await session.execute(_RESTOCK, {"qty": item.quantity, "variant_id": item.variant_id})
