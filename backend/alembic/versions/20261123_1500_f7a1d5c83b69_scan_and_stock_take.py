"""scan and stock-take

Revision ID: f7a1d5c83b69
Revises: e6f9c4b72a58
Create Date: 2026-11-23 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f7a1d5c83b69"
down_revision: str | None = "e6f9c4b72a58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIONS_BEFORE = (
    "'create', 'update', 'delete', 'login', 'login_failed', 'logout', 'download', "
    "'assistant', 'photo_view'"
)
ACTIONS_AFTER = f"{ACTIONS_BEFORE}, 'scan'"
KINDS_BEFORE = "'test', 'alerts', 'area_check', 'area_issue', 'backup'"
KINDS_AFTER = f"{KINDS_BEFORE}, 'problem_report'"


def _id() -> sa.Column:
    return sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False)


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    # A manufacturer barcode is matched against serial numbers, in capitals.
    op.create_index(
        "ix_items_serial_number_upper",
        "items",
        [sa.text("upper(serial_number)")],
        postgresql_where=sa.text("serial_number IS NOT NULL AND deleted_at IS NULL"),
    )

    op.create_table(
        "item_sightings",
        _id(),
        sa.Column("item_id", sa.BigInteger(), nullable=False),
        sa.Column("location_id", sa.BigInteger(), nullable=False),
        sa.Column("matches_registered", sa.Boolean(), nullable=False),
        sa.Column("seen_by_id", sa.BigInteger(), nullable=False),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["item_id"], ["items.id"], name=op.f("fk_item_sightings_item_id_items")
        ),
        sa.ForeignKeyConstraint(
            ["location_id"], ["locations.id"], name=op.f("fk_item_sightings_location_id_locations")
        ),
        sa.ForeignKeyConstraint(
            ["seen_by_id"], ["users.id"], name=op.f("fk_item_sightings_seen_by_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_item_sightings")),
    )
    op.create_index(
        "ix_item_sightings_item_id_created_at", "item_sightings", ["item_id", "created_at"]
    )

    op.create_table(
        "problem_reports",
        _id(),
        sa.Column("item_id", sa.BigInteger(), nullable=False),
        sa.Column("problem_type", sa.String(length=32), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("photo_id", sa.BigInteger(), nullable=True),
        sa.Column("repair_log_id", sa.BigInteger(), nullable=False),
        sa.Column("reported_by_id", sa.BigInteger(), nullable=False),
        _created_at(),
        sa.CheckConstraint(
            "problem_type IN ('broken', 'not_working', 'damaged', 'missing_parts', 'other')",
            name=op.f("ck_problem_reports_problem_type"),
        ),
        sa.ForeignKeyConstraint(
            ["item_id"], ["items.id"], name=op.f("fk_problem_reports_item_id_items")
        ),
        sa.ForeignKeyConstraint(
            ["photo_id"], ["item_photos.id"], name=op.f("fk_problem_reports_photo_id_item_photos")
        ),
        sa.ForeignKeyConstraint(
            ["repair_log_id"],
            ["repair_logs.id"],
            name=op.f("fk_problem_reports_repair_log_id_repair_logs"),
        ),
        sa.ForeignKeyConstraint(
            ["reported_by_id"], ["users.id"], name=op.f("fk_problem_reports_reported_by_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_problem_reports")),
    )
    op.create_index(op.f("ix_problem_reports_item_id"), "problem_reports", ["item_id"])

    op.create_table(
        "verifications",
        _id(),
        sa.Column("location_id", sa.BigInteger(), nullable=False),
        sa.Column("department_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="open", nullable=False),
        sa.Column("started_by_id", sa.BigInteger(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_by_id", sa.BigInteger(), nullable=True),
        _created_at(),
        sa.CheckConstraint(
            "status IN ('open', 'finished', 'cancelled')", name=op.f("ck_verifications_status")
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["departments.id"],
            name=op.f("fk_verifications_department_id_departments"),
        ),
        sa.ForeignKeyConstraint(
            ["finished_by_id"], ["users.id"], name=op.f("fk_verifications_finished_by_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["location_id"], ["locations.id"], name=op.f("fk_verifications_location_id_locations")
        ),
        sa.ForeignKeyConstraint(
            ["started_by_id"], ["users.id"], name=op.f("fk_verifications_started_by_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_verifications")),
    )
    op.create_index(
        "ix_verifications_department_id_created_at",
        "verifications",
        ["department_id", "created_at"],
    )
    op.create_index(op.f("ix_verifications_location_id"), "verifications", ["location_id"])
    op.create_index(
        "uq_verifications_one_open_per_location",
        "verifications",
        ["location_id"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )

    op.create_table(
        "verification_entries",
        _id(),
        sa.Column("verification_id", sa.BigInteger(), nullable=False),
        sa.Column("item_id", sa.BigInteger(), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("registered_location_id", sa.BigInteger(), nullable=True),
        sa.Column("scanned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scanned_by_id", sa.BigInteger(), nullable=True),
        sa.Column("flagged", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("flag_note", sa.Text(), nullable=True),
        _created_at(),
        sa.CheckConstraint(
            "outcome IN ('found', 'elsewhere', 'missing')",
            name=op.f("ck_verification_entries_outcome"),
        ),
        sa.ForeignKeyConstraint(
            ["item_id"], ["items.id"], name=op.f("fk_verification_entries_item_id_items")
        ),
        sa.ForeignKeyConstraint(
            ["registered_location_id"],
            ["locations.id"],
            name=op.f("fk_verification_entries_registered_location_id_locations"),
        ),
        sa.ForeignKeyConstraint(
            ["scanned_by_id"],
            ["users.id"],
            name=op.f("fk_verification_entries_scanned_by_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["verification_id"],
            ["verifications.id"],
            name=op.f("fk_verification_entries_verification_id_verifications"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_verification_entries")),
        sa.UniqueConstraint("verification_id", "item_id", name="uq_verification_entries_item"),
    )
    op.create_index(op.f("ix_verification_entries_item_id"), "verification_entries", ["item_id"])

    # audit_log.action and notifications.kind are TEXT with a CHECK.
    op.execute("ALTER TABLE audit_log DROP CONSTRAINT ck_audit_log_action")
    op.execute(
        f"ALTER TABLE audit_log ADD CONSTRAINT ck_audit_log_action "
        f"CHECK (action IN ({ACTIONS_AFTER}))"
    )
    op.execute("ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind")
    op.execute(
        f"ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind "
        f"CHECK (kind IN ({KINDS_AFTER}))"
    )


def downgrade() -> None:
    # Notifications are an inbox, not a record: the new kind is simply removed.
    op.execute("DELETE FROM notifications WHERE kind = 'problem_report'")
    op.execute("ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind")
    op.execute(
        f"ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind "
        f"CHECK (kind IN ({KINDS_BEFORE}))"
    )
    # The audit log is append-only: a database with scan rows cannot go back
    # past this revision, and the CHECK says so rather than losing them.
    op.execute("ALTER TABLE audit_log DROP CONSTRAINT ck_audit_log_action")
    op.execute(
        f"ALTER TABLE audit_log ADD CONSTRAINT ck_audit_log_action "
        f"CHECK (action IN ({ACTIONS_BEFORE}))"
    )
    op.drop_index(op.f("ix_verification_entries_item_id"), table_name="verification_entries")
    op.drop_table("verification_entries")
    op.drop_index("uq_verifications_one_open_per_location", table_name="verifications")
    op.drop_index(op.f("ix_verifications_location_id"), table_name="verifications")
    op.drop_index("ix_verifications_department_id_created_at", table_name="verifications")
    op.drop_table("verifications")
    op.drop_index(op.f("ix_problem_reports_item_id"), table_name="problem_reports")
    op.drop_table("problem_reports")
    op.drop_index("ix_item_sightings_item_id_created_at", table_name="item_sightings")
    op.drop_table("item_sightings")
    op.drop_index("ix_items_serial_number_upper", table_name="items")
