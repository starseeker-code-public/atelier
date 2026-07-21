"""enable row level security

Revision ID: 8e41b7c9d2a0
Revises: 3f53aaf0703f
Create Date: 2026-07-21

Creates the RLS-subject application role ``atelier_app`` and enables
tenant-isolation policies on every business table. The ``atelier`` role keeps
table ownership and therefore bypasses RLS (Postgres exempts owners unless
FORCE) — it is reserved for migrations and platform operations.

The dev password below is overridden in production by running
``ALTER ROLE atelier_app PASSWORD '...'`` out of band (never in a migration).
"""

from alembic import op

revision = "8e41b7c9d2a0"
down_revision = "3f53aaf0703f"
branch_labels = None
depends_on = None

# Every table that carries tenant_id (invariant #1).
TENANT_TABLES = [
    "users",
    "stripe_accounts",
    "products",
    "variants",
    "inventory",
    "orders",
    "order_items",
    "payments",
    "shipping_labels",
    "audit_logs",
]

POLICY = (
    "CREATE POLICY tenant_isolation ON {table} "
    "USING (tenant_id::text = current_setting('app.tenant_id', true)) "
    "WITH CHECK (tenant_id::text = current_setting('app.tenant_id', true))"
)


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'atelier_app') THEN
                CREATE ROLE atelier_app LOGIN PASSWORD 'atelier_app';
            END IF;
        END
        $$;
        """
    )
    op.execute("GRANT USAGE ON SCHEMA public TO atelier_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO atelier_app")
    op.execute("REVOKE ALL ON alembic_version FROM atelier_app")
    # Future tables created by migrations (run as `atelier`) get grants automatically.
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO atelier_app"
    )

    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(POLICY.format(table=table))

    # tenants has no tenant_id; storefronts must read branding for any host.
    # App role: read-only. Writes (signup, settings) go through the platform role.
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenants_public_read ON tenants FOR SELECT USING (true)")
    op.execute("REVOKE INSERT, UPDATE, DELETE ON tenants FROM atelier_app")


def downgrade() -> None:
    op.execute("GRANT INSERT, UPDATE, DELETE ON tenants TO atelier_app")
    op.execute("DROP POLICY tenants_public_read ON tenants")
    op.execute("ALTER TABLE tenants DISABLE ROW LEVEL SECURITY")
    for table in TENANT_TABLES:
        op.execute(f"DROP POLICY tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM atelier_app"
    )
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM atelier_app")
    op.execute("REVOKE USAGE ON SCHEMA public FROM atelier_app")
