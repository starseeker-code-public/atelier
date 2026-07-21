"""Database engines and session factories.

Two engines, two roles (docs/multi-tenancy.md):

- ``engine`` connects as ``atelier_app`` — subject to row-level security.
  Every tenant-scoped request uses it, with ``app.tenant_id`` set as a
  transaction-local GUC. Missing GUC → policies compare against NULL →
  zero rows: fail closed.
- ``platform_engine`` connects as ``atelier`` — the table owner, which
  Postgres exempts from RLS (no FORCE). Used ONLY for platform work with no
  tenant context: resolving a subdomain to a tenant, owner signup, admin.
"""

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from .settings import settings

engine = create_async_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

platform_engine = create_async_engine(settings.database_admin_url, pool_pre_ping=True)
PlatformSessionLocal = async_sessionmaker(platform_engine, expire_on_commit=False)
