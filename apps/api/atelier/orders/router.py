from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from ..auth.deps import CurrentCustomer, CurrentOwner, OwnerSessionDep
from ..deps import CurrentTenant, PlatformSessionDep, SessionDep
from ..idempotency import IdempotencyKey, idempotent_operation
from ..models import Order
from . import service

router = APIRouter(tags=["orders"])


class OrderItemOut(BaseModel):
    id: UUID
    variant_id: UUID
    quantity: int
    unit_price_minor: int
    title: str


class OrderOut(BaseModel):
    id: UUID
    state: str
    currency: str
    subtotal_minor: int
    total_minor: int
    items: list[OrderItemOut]


class CheckoutOut(BaseModel):
    order: OrderOut
    client_secret: str


def order_out(order: Order) -> OrderOut:
    return OrderOut(
        id=order.id,
        state=order.state.value,
        currency=order.currency,
        subtotal_minor=order.subtotal_minor,
        total_minor=order.total_minor,
        items=[
            OrderItemOut(
                id=i.id,
                variant_id=i.variant_id,
                quantity=i.quantity,
                unit_price_minor=i.unit_price_minor,
                title=i.title_snapshot,
            )
            for i in order.items
        ],
    )


@router.post("/cart", status_code=201)
async def create_cart(
    request: Request,
    idempotency_key: IdempotencyKey,
    tenant: CurrentTenant,
    customer: CurrentCustomer,
    session: SessionDep,
) -> OrderOut:
    scope = f"{tenant.id}:{customer.id}:cart"
    async with idempotent_operation(
        session, scope=scope, key=idempotency_key, body=await request.body()
    ) as idem:
        if idem.replayed:
            return OrderOut.model_validate(idem.response)
        order = await service.create_cart(session, tenant=tenant, customer=customer)
        out = order_out(order)
        idem.response = out.model_dump(mode="json")
    return out


class AddItemIn(BaseModel):
    order_id: UUID
    variant_id: UUID
    quantity: Annotated[int, Field(ge=1, le=100)]


@router.post("/cart/items")
async def add_item(
    body: AddItemIn,
    request: Request,
    idempotency_key: IdempotencyKey,
    tenant: CurrentTenant,
    customer: CurrentCustomer,
    session: SessionDep,
) -> OrderOut:
    scope = f"{tenant.id}:{customer.id}:cart_items"
    async with idempotent_operation(
        session, scope=scope, key=idempotency_key, body=await request.body()
    ) as idem:
        if idem.replayed:
            return OrderOut.model_validate(idem.response)
        order = await service.add_item(
            session,
            customer=customer,
            order_id=body.order_id,
            variant_id=body.variant_id,
            quantity=body.quantity,
        )
        out = order_out(order)
        idem.response = out.model_dump(mode="json")
    return out


@router.delete("/cart/items/{item_id}")
async def remove_item(
    item_id: UUID,
    tenant: CurrentTenant,
    customer: CurrentCustomer,
    session: SessionDep,
) -> OrderOut:
    # DELETE is naturally idempotent: removing an already-removed item is 404,
    # with no side effects — no Idempotency-Key needed.
    order = await service.remove_item(session, customer=customer, item_id=item_id)
    return order_out(order)


class CheckoutIn(BaseModel):
    order_id: UUID


@router.post("/checkout")
async def checkout(
    body: CheckoutIn,
    request: Request,
    idempotency_key: IdempotencyKey,
    tenant: CurrentTenant,
    customer: CurrentCustomer,
    session: SessionDep,
) -> CheckoutOut:
    scope = f"{tenant.id}:{customer.id}:checkout"
    async with idempotent_operation(
        session, scope=scope, key=idempotency_key, body=await request.body()
    ) as idem:
        if idem.replayed:
            return CheckoutOut.model_validate(idem.response)
        order, client_secret = await service.checkout(
            session, tenant=tenant, customer=customer, order_id=body.order_id
        )
        out = CheckoutOut(order=order_out(order), client_secret=client_secret)
        idem.response = out.model_dump(mode="json")
    return out


@router.get("/orders")
async def list_my_orders(
    tenant: CurrentTenant,
    customer: CurrentCustomer,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> list[OrderOut]:
    orders = await service.list_customer_orders(
        session, customer=customer, limit=limit, offset=offset
    )
    return [order_out(o) for o in orders]


@router.get("/orders/{order_id}")
async def read_order(
    order_id: UUID,
    tenant: CurrentTenant,
    customer: CurrentCustomer,
    session: SessionDep,
) -> OrderOut:
    order = await service.get_order(session, customer=customer, order_id=order_id)
    return order_out(order)


@router.get("/dashboard/orders")
async def list_tenant_orders(
    owner: CurrentOwner,
    session: OwnerSessionDep,
    state: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> list[OrderOut]:
    orders = await service.list_tenant_orders(session, state=state, limit=limit, offset=offset)
    return [order_out(o) for o in orders]


@router.get("/dashboard/orders/{order_id}")
async def read_tenant_order(
    order_id: UUID, owner: CurrentOwner, session: OwnerSessionDep
) -> OrderOut:
    order = await service._load_tenant_order(session, order_id)
    return order_out(order)


@router.post("/orders/{order_id}/cancel")
async def cancel_order(
    order_id: UUID,
    request: Request,
    idempotency_key: IdempotencyKey,
    tenant: CurrentTenant,
    customer: CurrentCustomer,
    session: SessionDep,
) -> OrderOut:
    scope = f"{tenant.id}:{customer.id}:cancel:{order_id}"
    async with idempotent_operation(
        session, scope=scope, key=idempotency_key, body=await request.body()
    ) as idem:
        if idem.replayed:
            return OrderOut.model_validate(idem.response)
        order = await service.cancel_order(session, customer=customer, order_id=order_id)
        out = order_out(order)
        idem.response = out.model_dump(mode="json")
    return out


@router.post("/dashboard/orders/{order_id}/fulfill")
async def start_fulfillment(
    order_id: UUID, owner: CurrentOwner, session: OwnerSessionDep
) -> OrderOut:
    """paid → fulfilling. Plain state change: naturally idempotent via the
    state machine (repeat → 409), no Idempotency-Key needed."""
    order = await service.start_fulfillment(session, owner=owner, order_id=order_id)
    return order_out(order)


class ShipIn(BaseModel):
    carrier: str = Field(min_length=1, max_length=50)
    tracking_number: str = Field(min_length=1, max_length=100)
    cost_minor: Annotated[int, Field(ge=0)] = 0


@router.post("/dashboard/orders/{order_id}/ship")
async def ship_order(
    order_id: UUID, body: ShipIn, owner: CurrentOwner, session: OwnerSessionDep
) -> OrderOut:
    """fulfilling → shipped: creates the shipping label + notifies the customer."""
    order, _ = await service.ship_order(
        session,
        owner=owner,
        order_id=order_id,
        carrier=body.carrier,
        tracking_number=body.tracking_number,
        cost_minor=body.cost_minor,
    )
    return order_out(order)


@router.post("/orders/{order_id}/refund")
async def refund_order(
    order_id: UUID,
    request: Request,
    idempotency_key: IdempotencyKey,
    owner: CurrentOwner,
    session: PlatformSessionDep,
) -> OrderOut:
    """Dashboard action: full refund of a paid/fulfilling/shipped order."""
    scope = f"{owner.tenant_id}:{owner.id}:refund:{order_id}"
    async with idempotent_operation(
        session, scope=scope, key=idempotency_key, body=await request.body()
    ) as idem:
        if idem.replayed:
            return OrderOut.model_validate(idem.response)
        order = await service.refund_order(session, owner=owner, order_id=order_id)
        out = order_out(order)
        idem.response = out.model_dump(mode="json")
    return out
