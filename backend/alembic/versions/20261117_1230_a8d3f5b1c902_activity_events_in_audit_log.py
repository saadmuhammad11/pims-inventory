"""activity events in audit_log

Revision ID: a8d3f5b1c902
Revises: 7c41a9d2e6b3
Create Date: 2026-11-17 12:30:00.000000+00:00

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a8d3f5b1c902"
down_revision: str | None = "7c41a9d2e6b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RECORD_CHANGES = "'create', 'update', 'delete'"
EVENTS = "'login', 'login_failed', 'logout', 'download', 'assistant'"


def upgrade() -> None:
    # audit_log.action is TEXT with a CHECK: allow the event actions too.
    op.execute("ALTER TABLE audit_log DROP CONSTRAINT ck_audit_log_action")
    op.execute(
        "ALTER TABLE audit_log ADD CONSTRAINT ck_audit_log_action "
        f"CHECK (action IN ({RECORD_CHANGES}, {EVENTS}))"
    )
    # The activity log page lists by time and filters by action.
    op.create_index("ix_audit_log_action_created_at", "audit_log", ["action", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_audit_log_action_created_at", table_name="audit_log")
    # The table is append-only (a trigger rejects DELETE), so event rows cannot
    # be removed here: the constraint is put back NOT VALID, which enforces the
    # old values for new rows and leaves the recorded events in place.
    op.execute("ALTER TABLE audit_log DROP CONSTRAINT ck_audit_log_action")
    op.execute(
        "ALTER TABLE audit_log ADD CONSTRAINT ck_audit_log_action "
        f"CHECK (action IN ({RECORD_CHANGES})) NOT VALID"
    )
