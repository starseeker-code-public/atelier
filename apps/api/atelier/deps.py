"""FastAPI dependencies.

Session model: ONE transaction per request. Handlers call ``flush()``, never
``commit()`` — the transaction commits when the dependency exits cleanly and
rolls back on any exception. This keeps the ``app.tenant_id`` GUC (which is
``SET LOCAL``-scoped) alive for the whole request. A stray mid-request
``commit()`` raises ``InvalidRequestError`` on the next statement (the
``session.begin()`` context is closed) — a loud 500, never a silent
cross-tenant result.
"""

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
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
    """Tenant-scoped session (RLS enforced via the app role + GUC).

    Idempotent handlers may commit as their FINAL DB interaction (via
    ``idempotent_operation``); the teardown commit is then a no-op. Any
    statement issued after such a commit autobegins a new transaction
    without the GUC and sees zero rows — fail closed, caught by tests.
    """
    tenant: Tenant | None = getattr(request.state, "tenant", None)
    async with SessionLocal() as session:
        if tenant is not None:
            await session.execute(
                text("SELECT set_config('app.tenant_id', :tid, true)"),
                {"tid": str(tenant.id)},
            )
        try:
            yield session
            await session.commit()
        except BaseException:
            await session.rollback()
            raise


async def get_platform_session() -> AsyncGenerator[AsyncSession, None]:
    """Owner-role session that bypasses RLS. Platform surfaces only —
    never expose to tenant-scoped routes."""
    async with PlatformSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except BaseException:
            await session.rollback()
            raise


CurrentTenant = Annotated[Tenant, Depends(get_current_tenant)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
PlatformSessionDep = Annotated[AsyncSession, Depends(get_platform_session)]
