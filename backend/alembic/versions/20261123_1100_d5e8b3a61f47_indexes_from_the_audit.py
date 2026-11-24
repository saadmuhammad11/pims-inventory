"""indexes from the audit

Revision ID: d5e8b3a61f47
Revises: c7d2a4f18e36
Create Date: 2026-11-23 11:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d5e8b3a61f47"
down_revision: str | None = "c7d2a4f18e36"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The inventory list's default order (newest first) and "recent items".
    op.create_index("ix_items_created_at", "items", ["created_at"])
    # "The last check at each location".
    op.create_index(
        "ix_area_check_submissions_location_id_created_at",
        "area_check_submissions",
        ["location_id", "created_at"],
    )
    # "Everything recorded against item N": the item id inside the snapshots.
    # Autogenerate does not write expression indexes reliably - by hand.
    op.create_index(
        "ix_audit_log_after_item_id",
        "audit_log",
        [sa.text("(after ->> 'item_id')")],
        postgresql_where=sa.text("(after ->> 'item_id') IS NOT NULL"),
    )
    op.create_index(
        "ix_audit_log_before_item_id",
        "audit_log",
        [sa.text("(before ->> 'item_id')")],
        postgresql_where=sa.text("(before ->> 'item_id') IS NOT NULL"),
    )
    # One verdict per checklist item per photo (no duplicates existed on
    # 2026-11-23; if any have appeared since, this fails and says so rather
    # than choosing which to keep).
    op.create_unique_constraint(
        "uq_area_check_flags_submission_photo_item",
        "area_check_flags",
        ["submission_id", "photo_id", "checklist_item_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_area_check_flags_submission_photo_item", "area_check_flags", type_="unique"
    )
    op.drop_index("ix_audit_log_before_item_id", table_name="audit_log")
    op.drop_index("ix_audit_log_after_item_id", table_name="audit_log")
    op.drop_index(
        "ix_area_check_submissions_location_id_created_at", table_name="area_check_submissions"
    )
    op.drop_index("ix_items_created_at", table_name="items")
