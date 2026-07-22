from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..auth.deps import CurrentOwner, OwnerSessionDep
from ..models import Product
from .service import MarketingCopy, generate_marketing_copy

router = APIRouter(prefix="/dashboard", tags=["ai"])


class MarketingCopyOut(BaseModel):
    # "copy" would shadow BaseModel.copy(); serialize under that name anyway
    copy_: MarketingCopy = Field(serialization_alias="copy")
    cached: bool


@router.post("/products/{product_id}/marketing-copy")
async def marketing_copy(
    product_id: UUID, owner: CurrentOwner, session: OwnerSessionDep
) -> MarketingCopyOut:
    product = (await session.scalars(select(Product).where(Product.id == product_id))).first()
    if product is None:  # other tenants' products are invisible via RLS
        raise HTTPException(status_code=404, detail="product_not_found")
    generated, cached = await generate_marketing_copy(
        session, tenant_id=owner.tenant_id, product=product
    )
    return MarketingCopyOut(copy_=generated, cached=cached)
