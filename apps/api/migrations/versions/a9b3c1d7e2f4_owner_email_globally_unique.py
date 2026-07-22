"""owner email globally unique

Revision ID: a9b3c1d7e2f4
Revises: e5f8a2c7b3d1
Create Date: 2026-07-22

The owner-signup uniqueness check was app-level only: two concurrent signups
with the same email and different slugs could both insert (different
tenant_ids → the per-tenant unique index is satisfied). Enforce it at the DB
with a partial unique index; the service check remains for the friendly 409.
"""

from alembic import op

revision = "a9b3c1d7e2f4"
down_revision = "e5f8a2c7b3d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE UNIQUE INDEX uq_users_owner_email ON users (lower(email)) "
        "WHERE role = 'owner'"
    )


def downgrade() -> None:
    op.execute("DROP INDEX uq_users_owner_email")
