"""Dashboard audit view (brief §13.3): filter by date / actor / action."""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import select

from ..auth.deps import CurrentOwner, OwnerSessionDep
from ..models import AuditLog

router = APIRouter(prefix="/dashboard", tags=["audit"])


class AuditEntryOut(BaseModel):
    id: UUID
    actor_user_id: UUID | None
    action: str
    target_type: str
    target_id: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    ip: str | None
    request_id: str | None
    created_at: datetime


@router.get("/audit")
async def list_audit_entries(
    owner: CurrentOwner,
    session: OwnerSessionDep,
    action: Annotated[str | None, Query(max_length=100)] = None,
    actor_user_id: Annotated[UUID | None, Query()] = None,
    created_after: Annotated[datetime | None, Query()] = None,
    created_before: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> list[AuditEntryOut]:
    query = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)
    if action:
        query = query.where(AuditLog.action == action)
    if actor_user_id:
        query = query.where(AuditLog.actor_user_id == actor_user_id)
    if created_after:
        query = query.where(AuditLog.created_at >= created_after)
    if created_before:
        query = query.where(AuditLog.created_at <= created_before)
    entries = (await session.scalars(query)).all()  # RLS scopes to the owner's tenant
    return [
        AuditEntryOut(
            id=e.id,
            actor_user_id=e.actor_user_id,
            action=e.action,
            target_type=e.target_type,
            target_id=e.target_id,
            before=e.before,
            after=e.after,
            ip=e.ip,
            request_id=e.request_id,
            created_at=e.created_at,
        )
        for e in entries
    ]
