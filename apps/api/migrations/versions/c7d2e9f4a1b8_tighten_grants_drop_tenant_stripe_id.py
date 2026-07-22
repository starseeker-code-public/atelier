"""tighten grants; drop tenants.stripe_account_id

Revision ID: c7d2e9f4a1b8
Revises: 8e41b7c9d2a0
Create Date: 2026-07-22

Phase 2 review fixes:
- audit_logs is append-only for the app role (invariant #4) — the blanket
  grant in 8e41b7c9d2a0 accidentally allowed UPDATE/DELETE.
- tenants is readable by every tenant session (public branding), so the
  denormalized stripe_account_id column leaked all tenants' Stripe ids to any
  accidental `SELECT *`. Stripe ids live only in the RLS-guarded
  stripe_accounts table now.
"""

import sqlalchemy as sa
from alembic import op

revision = "c7d2e9f4a1b8"
down_revision = "8e41b7c9d2a0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("REVOKE UPDATE, DELETE ON audit_logs FROM atelier_app")
    op.drop_column("tenants", "stripe_account_id")


def downgrade() -> None:
    op.add_column(
        "tenants", sa.Column("stripe_account_id", sa.String(length=255), nullable=True)
    )
    op.execute("GRANT UPDATE, DELETE ON audit_logs TO atelier_app")
