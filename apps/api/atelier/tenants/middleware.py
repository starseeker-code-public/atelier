"""Subdomain → tenant resolution.

Host shapes (base domain = settings.base_domain, e.g. atelier.localhost):

- ``atelier.localhost``            → platform (tenant = None)
- ``www|api|dashboard.atelier.localhost`` → platform
- ``<slug>.atelier.localhost``     → tenant storefront; unknown slug → 404
- anything else (IPs, localhost, container hostnames for health checks)
  → platform. The reverse proxy only routes our domains in production.
"""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select

from ..db import PlatformSessionLocal
from ..models import Tenant
from ..settings import settings

PLATFORM_SUBDOMAINS = {"www", "api", "dashboard"}


async def resolve_tenant_by_slug(slug: str) -> Tenant | None:
    async with PlatformSessionLocal() as session:
        result = await session.scalars(select(Tenant).where(Tenant.slug == slug))
        return result.first()


async def tenant_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    # strip port and any trailing dot (absolute-FQDN form: "shop.atelier.tld.")
    host = request.headers.get("host", "").split(":")[0].rstrip(".").lower()
    base = settings.base_domain

    tenant: Tenant | None = None
    if host != base and host.endswith(f".{base}"):
        sub = host.removesuffix(f".{base}")
        if sub not in PLATFORM_SUBDOMAINS:
            if "." in sub:  # nested labels are never tenant slugs
                return JSONResponse({"detail": "tenant_not_found"}, status_code=404)
            tenant = await resolve_tenant_by_slug(sub)
            if tenant is None:
                return JSONResponse({"detail": "tenant_not_found"}, status_code=404)

    request.state.tenant = tenant
    return await call_next(request)
