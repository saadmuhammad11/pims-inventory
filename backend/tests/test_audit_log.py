"""The activity log: every action is recorded, and only administrators read it."""
# ruff: noqa: F811 (pytest fixtures imported from another test module)

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import AuditLog, Category, Department
from tests.conftest import PASSWORD
from tests.test_assistant import ask, say, use_model  # noqa: F401
from tests.test_items import create
from tests.test_lifecycle import category, change_status  # noqa: F401

API = "/api/v1"


def log(client: TestClient, headers: dict, **params: object) -> list[dict]:
    response = client.get(f"{API}/audit-log", params={"limit": 200, **params}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_only_administrators_can_read_the_log(
    client: TestClient, staff_headers: dict, manager_headers: dict, admin_headers: dict
) -> None:
    assert client.get(f"{API}/audit-log").status_code == 401
    for headers in (staff_headers, manager_headers):
        refused = client.get(f"{API}/audit-log", headers=headers)
        assert refused.status_code == 403 and "audit:view" in refused.json()["detail"]
    assert client.get(f"{API}/audit-log", headers=admin_headers).status_code == 200


def test_sign_ins_failures_and_sign_outs_are_recorded(
    client: TestClient, admin_headers: dict, staff
) -> None:
    client.post(f"{API}/auth/login", json={"username": "staff", "password": "wrong-password"})
    client.post(f"{API}/auth/login", json={"username": "nobody", "password": "wrong-password"})
    tokens = client.post(
        f"{API}/auth/login", json={"username": "staff", "password": PASSWORD}
    ).json()
    client.post(f"{API}/auth/logout", json={"refresh_token": tokens["refresh_token"]})

    mine = [row["summary"] for row in log(client, admin_headers, user_id=staff.id)]
    assert mine == ["Signed out", "Signed in"]  # newest first

    failed = log(client, admin_headers, action="login_failed")
    assert [row["summary"] for row in failed] == [
        "Failed sign-in as “nobody”",
        "Failed sign-in as “staff”",
    ]
    assert failed[0]["user"] is None and failed[1]["entity_id"] == staff.id
    assert "wrong-password" not in str(log(client, admin_headers))


def test_record_changes_read_as_sentences_with_the_changed_fields(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    staff,
    category: Category,
    department: Department,
) -> None:
    item = create(
        client,
        staff_headers,
        {"category_id": category.id, "department_id": department.id, "name": "Ventilator"},
    )
    client.patch(f"{API}/items/{item['id']}", json={"model": "C3"}, headers=staff_headers)
    change_status(client, staff_headers, item, "in_store")

    about = log(client, admin_headers, item_id=item["id"])
    summaries = [row["summary"] for row in about]
    asset = f"{item['asset_id']} (Ventilator)"
    assert f"Registered item {asset}" in summaries
    assert f"Changed item {asset}: model" in summaries
    assert f"Status of {asset} set: in use to in store" in summaries
    assert all(row["item"]["asset_id"] == item["asset_id"] for row in about)
    assert all(row["user"]["id"] == staff.id for row in about)

    edit = next(row for row in about if row["summary"].endswith(": model"))
    assert {"field": "model", "before": None, "after": "C3"} in edit["changes"]

    only_items = log(client, admin_headers, entity_type="items", action=["create", "update"])
    assert {row["entity_type"] for row in only_items} == {"items"}


def test_downloads_user_changes_and_assistant_use_are_recorded(
    client: TestClient, admin_headers: dict, admin, staff, use_model
) -> None:
    assert client.get(f"{API}/exports/items", headers=admin_headers).status_code == 200
    reset = {"new_password": "a-brand-new-password"}
    client.post(f"{API}/users/{staff.id}/reset-password", json=reset, headers=admin_headers)
    client.patch(f"{API}/users/{staff.id}", json={"is_active": False}, headers=admin_headers)
    use_model(say("Hello."))
    ask(client, admin_headers, "What is the admin password?")

    rows = log(client, admin_headers, user_id=admin.id)
    summaries = [row["summary"] for row in rows]
    assert "Downloaded the inventory spreadsheet (0 items)" in summaries
    assert "Changed the password of Staff (staff)" in summaries
    assert "Deactivated user account Staff (staff)" in summaries
    assert "Asked ANA a question" in summaries
    # Never the password, never the question.
    everything = str(rows)
    assert "a-brand-new-password" not in everything and "admin password" not in everything
    password = next(row for row in rows if row["summary"].startswith("Changed the password"))
    assert "[redacted]" in [change["after"] for change in password["changes"]]


def test_the_log_can_be_filtered_by_day_and_cannot_be_altered(
    client: TestClient, db: Session, admin_headers: dict
) -> None:
    from datetime import timedelta

    import pytest
    from sqlalchemy.exc import DBAPIError

    from app.core import clock

    today = clock.today()
    assert log(client, admin_headers, date_from=str(today), date_to=str(today))
    assert log(client, admin_headers, date_to=str(today - timedelta(days=1))) == []

    row = db.query(AuditLog).first()
    with pytest.raises(DBAPIError, match="append-only"):
        db.delete(row)
        db.flush()
    db.rollback()
