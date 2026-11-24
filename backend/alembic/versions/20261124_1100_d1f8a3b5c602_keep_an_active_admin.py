"""at least one active administrator, enforced by the database

After any update that takes away an active administrator (role changed or
account deactivated), the trigger takes an advisory lock and checks that an
active administrator remains. The lock makes two such updates at the same
moment run one after the other: the second then sees the first and is
refused. The API makes the same check first (users._keep_an_admin, same
lock) to give a clear message; this catches every other path.

Revision ID: d1f8a3b5c602
Revises: c7d2e9a14b36
Create Date: 2026-11-24 11:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d1f8a3b5c602"
down_revision: str | None = "c7d2e9a14b36"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION users_keep_an_admin() RETURNS trigger AS $$
        BEGIN
            IF OLD.role = 'admin' AND OLD.is_active
               AND NOT (NEW.role = 'admin' AND NEW.is_active) THEN
                PERFORM pg_advisory_xact_lock(hashtext('pims:active-admins'));
                IF NOT EXISTS (SELECT 1 FROM users WHERE role = 'admin' AND is_active) THEN
                    RAISE EXCEPTION 'at least one active administrator must remain'
                        USING ERRCODE = 'check_violation';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER users_keep_an_admin
        AFTER UPDATE OF role, is_active ON users
        FOR EACH ROW EXECUTE FUNCTION users_keep_an_admin()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER users_keep_an_admin ON users")
    op.execute("DROP FUNCTION users_keep_an_admin()")
