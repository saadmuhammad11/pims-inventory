"""History tables are append-only in the database itself, like audit_log."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tests.test_lifecycle import category, item  # noqa: F401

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


def test_every_history_table_has_its_guards(db: Session) -> None:
    found = set(
        db.execute(
            text(
                "SELECT c.relname, t.tgname FROM pg_trigger t "
                "JOIN pg_class c ON c.oid = t.tgrelid WHERE NOT t.tgisinternal"
            )
        ).all()
    )
    for table in APPEND_ONLY:
        assert (table, f"{table}_append_only") in found
        assert (table, f"{table}_no_truncate") in found


@pytest.mark.parametrize("table", APPEND_ONLY)
def test_a_history_table_cannot_be_emptied(db: Session, table: str) -> None:
    with pytest.raises(DBAPIError, match=f"{table} is append-only"):
        db.execute(text(f"TRUNCATE {table} CASCADE"))


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE status_history SET reason = 'tampered' WHERE item_id = :item",
        "DELETE FROM status_history WHERE item_id = :item",
    ],
    ids=["update", "delete"],
)
def test_a_status_history_row_cannot_be_changed(
    client: TestClient,
    db: Session,
    item: dict,  # noqa: F811
    statement: str,
) -> None:
    with pytest.raises(DBAPIError, match="status_history is append-only"):
        db.execute(text(statement), {"item": item["id"]})


def test_back_dating_is_allowed_only_when_asked_for_and_never_deletes(
    client: TestClient,
    db: Session,
    item: dict,  # noqa: F811
) -> None:
    from app.db.history import allow_backdating

    allow_backdating(db)
    db.execute(
        text("UPDATE status_history SET changed_at = now() - interval '9 days' WHERE item_id = :i"),
        {"i": item["id"]},
    )
    with pytest.raises(DBAPIError, match="status_history is append-only"):
        db.execute(text("DELETE FROM status_history WHERE item_id = :i"), {"i": item["id"]})
