"""Building audit rows (invariant #4 — the DB guard lives in the migrations).

Every money-touching and admin action calls ``audit_row`` and adds the result
to the SAME transaction as the change it describes: either both commit or
neither does.
"""

from typing import Any
from uuid import UUID

from ..models import AuditLog
from .context import request_meta_var


def audit_row(
    *,
    tenant_id: UUID,
    action: str,
    target_type: str,
    target_id: str,
    actor_user_id: UUID | None = None,  # None = system (webhook, cron)
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> AuditLog:
    meta = request_meta_var.get()
    return AuditLog(
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        before=before,
        after=after,
        ip=meta.ip if meta else None,
        user_agent=meta.user_agent if meta else None,
        request_id=meta.request_id if meta else None,
    )
