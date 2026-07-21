"""FastAPI dependencies.

Session model: ONE transaction per request. Handlers call ``flush()``, never
``commit()`` — the transaction commits when the dependency exits cleanly and
rolls back on any exception. This keeps the ``app.tenant_id`` GUC (which is
``SET LOCAL``-scoped) alive for the whole request; a stray mid-request commit
would clear it and RLS would fail closed (zero rows), which tests catch loudly.
"""

from collections.abc import AsyncGenerator

from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .db import PlatformSessionLocal, SessionLocal
from .models import Tenant


def get_current_tenant(request: Request) -> Tenant:
    """The tenant resolved from the subdomain; 404 on platform hosts."""
    tenant: Tenant | None = getattr(request.state, "tenant", None)
    if tenant is None:
        raise HTTPException(status_code=404, detail="tenant_not_found")
    return tenant


async def get_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """Tenant-scoped session (RLS enforced via the app role + GUC)."""
    tenant: Tenant | None = getattr(request.state, "tenant", None)
    async with SessionLocal() as session, session.begin():
        if tenant is not None:
            await session.execute(
                text("SELECT set_config('app.tenant_id', :tid, true)"),
                {"tid": str(tenant.id)},
            )
        yield session


async def get_platform_session() -> AsyncGenerator[AsyncSession, None]:
    """Owner-role session that bypasses RLS. Platform surfaces only —
    never expose to tenant-scoped routes."""
    async with PlatformSessionLocal() as session, session.begin():
        yield session
