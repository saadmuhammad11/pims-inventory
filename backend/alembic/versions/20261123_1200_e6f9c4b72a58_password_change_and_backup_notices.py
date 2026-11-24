"""password change and backup notices

Revision ID: e6f9c4b72a58
Revises: d5e8b3a61f47
Create Date: 2026-11-23 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e6f9c4b72a58"
down_revision: str | None = "d5e8b3a61f47"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BEFORE = "'test', 'alerts', 'area_check', 'area_issue'"
AFTER = f"{BEFORE}, 'backup'"


def upgrade() -> None:
    # Somebody who must choose a new password before doing anything else, and
    # when the password last changed (older access tokens are refused).
    op.add_column(
        "users",
        sa.Column(
            "must_change_password", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.add_column(
        "users", sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True)
    )

    # Backup problems the administrators have already been told about.
    op.create_table(
        "backup_notices",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_backup_notices")),
        sa.UniqueConstraint("key", name=op.f("uq_backup_notices_key")),
    )

    # notifications.kind is TEXT with a CHECK: allow "backup".
    op.execute("ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind")
    op.execute(
        f"ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind CHECK (kind IN ({AFTER}))"
    )


def downgrade() -> None:
    # Notifications are an inbox, not a record: the new kind is simply removed.
    op.execute("DELETE FROM notifications WHERE kind = 'backup'")
    op.execute("ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind")
    op.execute(
        f"ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind CHECK (kind IN ({BEFORE}))"
    )
    op.drop_table("backup_notices")
    op.drop_column("users", "password_changed_at")
    op.drop_column("users", "must_change_password")
