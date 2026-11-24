import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import AuditLog, Department, User

API = "/api/v1"


def audit_rows(db: Session, entity_type: str, entity_id: int) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.entity_type == entity_type, AuditLog.entity_id == entity_id)
            .order_by(AuditLog.id)
        )
    )


def test_api_writes_are_audited_with_actor_and_request_id(
    client: TestClient, db: Session, admin: User, admin_headers: dict[str, str]
) -> None:
    created = client.post(
        f"{API}/users",
        headers=admin_headers,
        json={"full_name": "Audited", "username": "audited", "password": "a-long-password"},
    ).json()
    client.patch(f"{API}/users/{created['id']}", json={"role": "admin"}, headers=admin_headers)

    create_row, update_row = audit_rows(db, "users", created["id"])

    assert create_row.action == "create"
    assert create_row.user_id == admin.id
    assert create_row.request_id == "test-request"
    assert create_row.before is None
    assert create_row.after["username"] == "audited"

    assert update_row.action == "update"
    assert update_row.user_id == admin.id
    # Only what changed is recorded.
    assert update_row.before == {"role": "staff"}
    assert update_row.after == {"role": "admin"}


def test_password_hashes_never_reach_the_audit_log(
    client: TestClient, db: Session, staff: User, admin_headers: dict[str, str]
) -> None:
    client.post(
        f"{API}/users/{staff.id}/reset-password",
        json={"new_password": "reset-by-the-admin"},
        headers=admin_headers,
    )
    rows = audit_rows(db, "users", staff.id)
    assert rows[0].after["password_hash"] == "[redacted]"  # the create
    assert rows[-1].before == {"password_hash": "[redacted]", "password_changed_at": None}
    assert rows[-1].after["password_hash"] == "[redacted]"
    assert set(rows[-1].after) == {"password_hash", "password_changed_at"}


def test_unauthenticated_login_is_not_attributed_to_previous_actor(
    client: TestClient, db: Session, staff: User, admin_headers: dict[str, str]
) -> None:
    client.get(f"{API}/users", headers=admin_headers)
    client.post(f"{API}/auth/login", json={"username": "staff", "password": "wrong-password"})
    assert "actor_id" not in db.info


def test_orm_changes_outside_the_api_are_audited_as_system(db: Session) -> None:
    department = Department(name="Oncology", code="ONC")
    db.add(department)
    db.commit()
    department.name = "Clinical Oncology"
    db.commit()
    db.delete(department)
    db.commit()

    create_row, update_row, delete_row = audit_rows(db, "departments", department.id)
    assert [r.action for r in (create_row, update_row, delete_row)] == [
        "create",
        "update",
        "delete",
    ]
    assert create_row.user_id is None
    assert update_row.before == {"name": "Oncology"}
    assert update_row.after == {"name": "Clinical Oncology"}
    assert delete_row.before["code"] == "ONC" and delete_row.after is None


def test_rolled_back_change_leaves_no_audit_row(db: Session) -> None:
    department = Department(name="Oncology", code="ONC")
    db.add(department)
    db.flush()
    department_id = department.id
    db.rollback()
    assert audit_rows(db, "departments", department_id) == []


@pytest.mark.parametrize(
    "statement",
    [update(AuditLog).values(entity_type="tampered"), delete(AuditLog), text("TRUNCATE audit_log")],
    ids=["update", "delete", "truncate"],
)
def test_audit_log_is_append_only(db: Session, statement: object) -> None:
    db.add(Department(name="Oncology", code="ONC"))
    db.commit()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(statement)
