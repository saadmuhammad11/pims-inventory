"""area check notification kinds

Revision ID: b4c1e7a90d52
Revises: 8ed52f633a58
Create Date: 2026-11-19 10:30:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b4c1e7a90d52"
down_revision: str | None = "8ed52f633a58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BEFORE = "'test', 'alerts'"
AFTER = f"{BEFORE}, 'area_check', 'area_issue'"


def upgrade() -> None:
    # notifications.kind is TEXT with a CHECK: allow the two area-check kinds.
    op.execute("ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind")
    op.execute(
        f"ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind CHECK (kind IN ({AFTER}))"
    )


def downgrade() -> None:
    # Notifications are an inbox, not a record: the new kinds are simply removed.
    op.execute("DELETE FROM notifications WHERE kind IN ('area_check', 'area_issue')")
    op.execute("ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind")
    op.execute(
        f"ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind CHECK (kind IN ({BEFORE}))"
    )
