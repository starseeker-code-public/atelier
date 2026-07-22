"""Auth dependencies: owner (JWT bearer) and customer (session cookie)."""

from collections.abc import AsyncGenerator
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import SessionLocal
from ..deps import CurrentTenant, PlatformSessionDep, SessionDep
from ..models import User, UserRole
from .security import TokenError, decode_jwt
from .sessions import SESSION_COOKIE, resolve_session

_bearer = HTTPBearer(auto_error=False)


async def get_current_owner(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: PlatformSessionDep,
) -> User:
    if credentials is None:
        raise HTTPException(status_code=401, detail="not_authenticated")
    try:
        claims = decode_jwt(credentials.credentials, expected_type="access")
    except TokenError as exc:
        raise HTTPException(status_code=401, detail="invalid_token") from exc
    user = await session.get(User, UUID(claims["sub"]))
    if user is None or user.role != UserRole.OWNER or str(user.tenant_id) != claims["tid"]:
        raise HTTPException(status_code=401, detail="invalid_token")
    return user


async def get_current_customer(
    request: Request, tenant: CurrentTenant, session: SessionDep
) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="not_authenticated")
    user_id = await resolve_session(token, tenant_id=tenant.id)
    if user_id is None:
        raise HTTPException(status_code=401, detail="not_authenticated")
    user = await session.get(User, user_id)
    if user is None or user.role != UserRole.CUSTOMER:
        raise HTTPException(status_code=401, detail="not_authenticated")
    return user


CurrentOwner = Annotated[User, Depends(get_current_owner)]
CurrentCustomer = Annotated[User, Depends(get_current_customer)]


async def get_owner_session(owner: CurrentOwner) -> AsyncGenerator[AsyncSession, None]:
    """RLS-enforced session scoped to the owner's tenant.

    Dashboard writes go through the app role like everything else — a bug in
    dashboard code can therefore never touch another tenant's rows. Same
    transaction-per-request contract as deps.get_session.
    """
    async with SessionLocal() as session:
        await session.execute(
            text("SELECT set_config('app.tenant_id', :tid, true)"),
            {"tid": str(owner.tenant_id)},
        )
        try:
            yield session
            await session.commit()
        except BaseException:
            await session.rollback()
            raise


OwnerSessionDep = Annotated[AsyncSession, Depends(get_owner_session)]
