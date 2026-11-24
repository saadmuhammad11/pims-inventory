"""audit log refuses TRUNCATE

The row trigger of the initial schema rejects UPDATE and DELETE; TRUNCATE
fires no row triggers, so it needs a statement-level one of its own.

Revision ID: b4e1c7d93a20
Revises: a3c9e2f41d07
Create Date: 2026-11-24 09:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b4e1c7d93a20"
down_revision: str | None = "a3c9e2f41d07"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TRIGGER audit_log_no_truncate
        BEFORE TRUNCATE ON audit_log
        FOR EACH STATEMENT EXECUTE FUNCTION audit_log_reject_change()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_log_no_truncate ON audit_log")
