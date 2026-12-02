"""problem reports merged into tickets

A fault report wrote three rows: `problem_reports`, its `tickets` row (1:1)
and an open `repair_logs` row. The problem report only repeated the ticket,
so what was chosen on screen (problem type, note, photo) now lives on the
ticket and `problem_reports` goes. The API still answers `POST
/items/{id}/problems` with the same fields; its `id` is now the ticket's.

Every report is carried over: its ticket gets the fields, and a report that
somehow had no ticket gets one (as the fault-tickets migration did).

Revision ID: a9c4e7b2d815
Revises: e5b2c8d4a613
Create Date: 2026-12-02 11:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9c4e7b2d815"
down_revision: str | Sequence[str] | None = "e5b2c8d4a613"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROBLEM_TYPES = "'broken', 'not_working', 'damaged', 'missing_parts', 'other'"


def _guards(table: str) -> None:
    # The same two triggers as migration c4e9a2f6b813 gives a history table.
    op.execute(
        f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
        "FOR EACH ROW EXECUTE FUNCTION history_reject_change()"
    )
    op.execute(
        f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
        "FOR EACH STATEMENT EXECUTE FUNCTION history_reject_change()"
    )


def upgrade() -> None:
    op.add_column("tickets", sa.Column("problem_type", sa.String(length=32), nullable=True))
    op.add_column("tickets", sa.Column("note", sa.Text(), nullable=True))
    op.add_column("tickets", sa.Column("photo_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_tickets_photo_id_item_photos"), "tickets", "item_photos", ["photo_id"], ["id"]
    )
    op.create_index(op.f("ix_tickets_photo_id"), "tickets", ["photo_id"])
    op.create_check_constraint(
        op.f("ck_tickets_problem_type"), "tickets", f"problem_type IN ({PROBLEM_TYPES})"
    )

    # A report without a ticket (none should exist) gets one, as in c253165115f4.
    op.execute(
        """
        INSERT INTO tickets (problem_report_id, item_id, repair_log_id, status,
                             reported_by_id, closed_at, created_at, updated_at)
        SELECT p.id, p.item_id, p.repair_log_id,
               CASE WHEN r.deleted_at IS NOT NULL THEN 'cancelled'
                    WHEN r.closed_at IS NOT NULL THEN 'resolved'
                    ELSE 'open' END,
               p.reported_by_id,
               COALESCE(r.deleted_at, r.closed_at),
               p.created_at, now()
        FROM problem_reports p JOIN repair_logs r ON r.id = p.repair_log_id
        WHERE NOT EXISTS (SELECT 1 FROM tickets t WHERE t.problem_report_id = p.id)
          AND NOT EXISTS (SELECT 1 FROM tickets t WHERE t.repair_log_id = p.repair_log_id)
        """
    )
    op.execute(
        """
        INSERT INTO ticket_events (ticket_id, kind, status, actor_id, created_at)
        SELECT t.id, 'created', 'open', t.reported_by_id, t.created_at FROM tickets t
        WHERE NOT EXISTS (SELECT 1 FROM ticket_events e WHERE e.ticket_id = t.id)
        """
    )
    op.execute(
        """
        UPDATE tickets t
        SET problem_type = p.problem_type, note = p.note, photo_id = p.photo_id
        FROM problem_reports p
        WHERE p.id = t.problem_report_id
        """
    )
    op.alter_column("tickets", "problem_type", nullable=False)

    # Dropping the column takes its unique constraint and foreign key with it.
    op.drop_column("tickets", "problem_report_id")
    op.execute("DROP TRIGGER problem_reports_no_truncate ON problem_reports")
    op.execute("DROP TRIGGER problem_reports_append_only ON problem_reports")
    op.drop_table("problem_reports")  # its indexes go with it


def downgrade() -> None:
    op.create_table(
        "problem_reports",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("item_id", sa.BigInteger(), nullable=False),
        sa.Column("problem_type", sa.String(length=32), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("photo_id", sa.BigInteger(), nullable=True),
        sa.Column("repair_log_id", sa.BigInteger(), nullable=False),
        sa.Column("reported_by_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"problem_type IN ({PROBLEM_TYPES})",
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
    op.create_index("ix_problem_reports_photo_id", "problem_reports", ["photo_id"])
    op.create_index("ix_problem_reports_repair_log_id", "problem_reports", ["repair_log_id"])

    # One report per ticket, numbered as the ticket (the id the API showed).
    op.execute(
        """
        INSERT INTO problem_reports (id, item_id, problem_type, note, photo_id,
                                     repair_log_id, reported_by_id, created_at)
        SELECT id, item_id, problem_type, note, photo_id, repair_log_id,
               reported_by_id, created_at
        FROM tickets
        """
    )
    op.execute(
        "SELECT setval(pg_get_serial_sequence('problem_reports', 'id'), "
        "COALESCE((SELECT max(id) FROM problem_reports), 0) + 1, false)"
    )
    _guards("problem_reports")

    op.add_column("tickets", sa.Column("problem_report_id", sa.BigInteger(), nullable=True))
    op.execute("UPDATE tickets SET problem_report_id = id")
    op.alter_column("tickets", "problem_report_id", nullable=False)
    op.create_foreign_key(
        op.f("fk_tickets_problem_report_id_problem_reports"),
        "tickets",
        "problem_reports",
        ["problem_report_id"],
        ["id"],
    )
    op.create_unique_constraint(
        op.f("uq_tickets_problem_report_id"), "tickets", ["problem_report_id"]
    )

    op.drop_constraint(op.f("ck_tickets_problem_type"), "tickets", type_="check")
    op.drop_index(op.f("ix_tickets_photo_id"), table_name="tickets")
    op.drop_constraint(op.f("fk_tickets_photo_id_item_photos"), "tickets", type_="foreignkey")
    op.drop_column("tickets", "photo_id")
    op.drop_column("tickets", "note")
    op.drop_column("tickets", "problem_type")
