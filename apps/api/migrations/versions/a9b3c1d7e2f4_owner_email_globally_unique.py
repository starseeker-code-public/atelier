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
    # Fail LOUDLY and actionably if the pre-fix race already produced
    # duplicates — a bare unique-index failure mid-deploy is much worse.
    op.execute(
        """
        DO $$
        DECLARE dupes text;
        BEGIN
            SELECT string_agg(lower(email), ', ') INTO dupes FROM (
                SELECT lower(email) AS email FROM users WHERE role = 'owner'
                GROUP BY lower(email) HAVING count(*) > 1
            ) d;
            IF dupes IS NOT NULL THEN
                RAISE EXCEPTION
                    'duplicate owner emails exist (%s); merge or retire these accounts before migrating',
                    dupes;
            END IF;
        END
        $$;
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_users_owner_email ON users (lower(email)) "
        "WHERE role = 'owner'"
    )


def downgrade() -> None:
    op.execute("DROP INDEX uq_users_owner_email")
