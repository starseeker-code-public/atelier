"""Invariant #1: tenant isolation via Postgres RLS. See docs/invariants.md."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from atelier.models import Product, Tenant

from .util import TENANT_TABLES, seed_tenant_graph, tenant_session, unique_slug


async def test_cross_tenant_isolation_on_every_business_table() -> None:
    tenant_a = await seed_tenant_graph(unique_slug("aaa"))
    tenant_b = await seed_tenant_graph(unique_slug("bbb"))

    for table in TENANT_TABLES:
        async with tenant_session(tenant_a) as s:
            total = await s.scalar(text(f"SELECT count(*) FROM {table}"))  # noqa: S608
            own = await s.scalar(
                text(f"SELECT count(*) FROM {table} WHERE tenant_id = :tid"),  # noqa: S608
                {"tid": tenant_a},
            )
            cross = await s.scalar(
                text(f"SELECT count(*) FROM {table} WHERE tenant_id = :tid"),  # noqa: S608
                {"tid": tenant_b},
            )
        assert cross == 0, f"{table}: tenant A can see tenant B rows"
        assert own == 1, f"{table}: tenant A cannot see its own row"
        assert total == own, f"{table}: rows leak from other tenants"


async def test_no_tenant_guc_returns_zero_rows() -> None:
    await seed_tenant_graph(unique_slug("ccc"))
    for table in TENANT_TABLES:
        async with tenant_session(None) as s:
            total = await s.scalar(text(f"SELECT count(*) FROM {table}"))  # noqa: S608
        assert total == 0, f"{table}: visible without app.tenant_id — RLS is not fail-closed"


async def test_cannot_insert_rows_for_another_tenant() -> None:
    tenant_a = await seed_tenant_graph(unique_slug("ddd"))
    tenant_b = await seed_tenant_graph(unique_slug("eee"))

    with pytest.raises(DBAPIError):
        async with tenant_session(tenant_a) as s:
            s.add(Product(tenant_id=tenant_b, title="Sneaky", slug="sneaky"))
            await s.flush()


async def test_app_role_cannot_write_tenants_table() -> None:
    tenant_a = await seed_tenant_graph(unique_slug("fff"))

    with pytest.raises(ProgrammingError):
        async with tenant_session(tenant_a) as s:
            s.add(Tenant(slug=unique_slug("evil"), display_name="Evil", default_currency="USD"))
            await s.flush()


async def test_tenants_table_is_readable_by_app_role() -> None:
    tenant_a = await seed_tenant_graph(unique_slug("ggg"))
    async with tenant_session(tenant_a) as s:
        count = await s.scalar(
            text("SELECT count(*) FROM tenants WHERE id = :tid"), {"tid": tenant_a}
        )
    assert count == 1
