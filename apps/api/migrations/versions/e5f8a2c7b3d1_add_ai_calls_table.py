"""add ai_calls table

Revision ID: e5f8a2c7b3d1
Revises: c7d2e9f4a1b8
Create Date: 2026-07-22

Cost log for model calls (brief §12.2). Tenant-scoped: RLS like every other
business table. Grants arrive via the ALTER DEFAULT PRIVILEGES set up in
8e41b7c9d2a0. App role cannot rewrite history (no UPDATE/DELETE).
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID as PgUUID

revision = "e5f8a2c7b3d1"
down_revision = "c7d2e9f4a1b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_calls",
        sa.Column("id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("product_id", PgUUID(as_uuid=True), nullable=True),
        sa.Column("purpose", sa.String(length=50), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_usd_micros", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_ai_calls_tenant_id_tenants")
        ),
        sa.ForeignKeyConstraint(
            ["product_id"], ["products.id"], name=op.f("fk_ai_calls_product_id_products")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_calls")),
    )
    op.create_index("ix_ai_calls_tenant_id", "ai_calls", ["tenant_id"])
    op.create_index("ix_ai_calls_tenant_created", "ai_calls", ["tenant_id", "created_at"])
    op.execute("ALTER TABLE ai_calls ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON ai_calls "
        "USING (tenant_id::text = current_setting('app.tenant_id', true)) "
        "WITH CHECK (tenant_id::text = current_setting('app.tenant_id', true))"
    )
    op.execute("REVOKE UPDATE, DELETE ON ai_calls FROM atelier_app")


def downgrade() -> None:
    op.drop_table("ai_calls")
