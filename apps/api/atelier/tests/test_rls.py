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


async def test_cross_tenant_update_and_delete_affect_zero_rows() -> None:
    tenant_a = await seed_tenant_graph(unique_slug("upd"))
    tenant_b = await seed_tenant_graph(unique_slug("del"))

    async with tenant_session(tenant_a) as s:
        updated = await s.execute(
            text("UPDATE products SET title = 'hacked' WHERE tenant_id = :tid RETURNING id"),
            {"tid": tenant_b},
        )
        deleted = await s.execute(
            text("DELETE FROM products WHERE tenant_id = :tid RETURNING id"), {"tid": tenant_b}
        )
    assert updated.all() == []
    assert deleted.all() == []

    async with tenant_session(tenant_b) as s:
        titles = (await s.scalars(text("SELECT title FROM products"))).all()
    assert titles and all("hacked" not in t for t in titles)


async def test_app_role_cannot_update_or_delete_audit_logs() -> None:
    """Invariant #4: append-only at the database level."""
    tenant_a = await seed_tenant_graph(unique_slug("aud"))

    with pytest.raises(ProgrammingError):
        async with tenant_session(tenant_a) as s:
            await s.execute(text("UPDATE audit_logs SET action = 'tampered'"))

    with pytest.raises(ProgrammingError):
        async with tenant_session(tenant_a) as s:
            await s.execute(text("DELETE FROM audit_logs"))


async def test_app_role_cannot_read_stripe_ids_via_tenants_table() -> None:
    """tenants is world-readable for branding; Stripe ids must not live there."""
    tenant_a = await seed_tenant_graph(unique_slug("strp"))
    async with tenant_session(tenant_a) as s:
        cols = (
            await s.scalars(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'tenants'"
                )
            )
        ).all()
    assert "stripe_account_id" not in cols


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
