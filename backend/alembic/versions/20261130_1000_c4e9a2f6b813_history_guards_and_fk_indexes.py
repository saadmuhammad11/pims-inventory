"""history tables append-only at the database level; index foreign keys

The history tables were append-only by convention only; a trigger now
rejects UPDATE, DELETE and TRUNCATE on them, as on audit_log. And the
foreign keys that link records to records (not the "who did it" user
columns, which are never searched by) get an index each.

Demo data and tests may back-date history rows in a transaction that ran
`SET LOCAL pims.backdate_history = 'on'` (app.db.history.allow_backdating);
nothing else may change them.

Revision ID: c4e9a2f6b813
Revises: b8d1f4c7e250
Create Date: 2026-11-30 10:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c4e9a2f6b813"
down_revision: str | Sequence[str] | None = "b8d1f4c7e250"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Rows written once and never changed: what happened, when and by whom.
APPEND_ONLY = (
    "status_history",
    "transfers",
    "item_restorations",
    "ticket_events",
    "area_issue_events",
    "item_sightings",
    "problem_reports",
    "voided_asset_numbers",
)

INDEXED = (
    ("ai_extractions", "category_id"),
    ("area_check_assignments", "department_id"),
    ("area_check_assignments", "submission_id"),
    ("area_issue_events", "user_id"),
    ("area_issue_evidence", "flag_id"),
    ("area_issues", "after_submission_id"),
    ("area_issues", "repair_log_id"),
    ("change_requests", "from_department_id"),
    ("change_requests", "from_location_id"),
    ("change_requests", "to_department_id"),
    ("change_requests", "to_location_id"),
    ("import_batches", "category_id"),
    ("item_sightings", "location_id"),
    ("items", "ai_extraction_id"),
    ("pm_due_notices", "task_id"),
    ("pm_item_settings", "task_id"),
    ("pm_records", "task_id"),
    ("problem_reports", "photo_id"),
    ("problem_reports", "repair_log_id"),
    ("status_history", "change_request_id"),
    ("ticket_events", "actor_id"),
    ("ticket_events", "assignee_id"),
    ("transfers", "change_request_id"),
    ("transfers", "from_department_id"),
    ("transfers", "from_location_id"),
    ("transfers", "to_department_id"),
    ("transfers", "to_location_id"),
    ("verification_entries", "registered_location_id"),
    ("voided_asset_numbers", "import_batch_id"),
)


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION history_reject_change() RETURNS trigger AS $$
        BEGIN
            -- The one way to change a row: demo data and tests back-date
            -- history, in a transaction that said so (SET LOCAL). Rows are
            -- never deleted, whatever is set.
            IF TG_OP = 'UPDATE'
               AND current_setting('pims.backdate_history', true) = 'on' THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    for table in APPEND_ONLY:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION history_reject_change()"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION history_reject_change()"
        )
    for table, column in INDEXED:
        op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade() -> None:
    for table, column in reversed(INDEXED):
        op.drop_index(f"ix_{table}_{column}", table_name=table)
    for table in APPEND_ONLY:
        op.execute(f"DROP TRIGGER {table}_no_truncate ON {table}")
        op.execute(f"DROP TRIGGER {table}_append_only ON {table}")
    op.execute("DROP FUNCTION history_reject_change()")
