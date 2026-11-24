"""The loopholes found by the code audit of 2026-11-23, each shut."""
# ruff: noqa: F811 (pytest fixtures imported from another test module)

import io
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.api.v1.endpoints import area_capture as area_endpoint
from app.core.config import get_settings
from app.models import Category, Department, Location, RefreshToken, User
from app.models.enums import AreaType, Role
from app.services import import_parsing as parsing
from app.services import pdf_reports
from tests.conftest import PASSWORD, auth_headers, login, make_user
from tests.test_area_capture import scene, submit, upload
from tests.test_items import create, jpeg_bytes
from tests.test_lifecycle import category, icu, post, transfer  # noqa: F401

API = "/api/v1"


def item(client: TestClient, headers: dict, category: Category, department, **fields) -> dict:
    body = {"category_id": category.id, "department_id": department.id, "name": "Monitor"}
    return create(client, headers, {**body, **fields})


# --- uploads ----------------------------------------------------------------------------


def test_a_tiny_file_claiming_a_huge_picture_is_refused(
    client: TestClient, staff_headers: dict
) -> None:
    # A one-colour 4,800 x 4,800 PNG (under the PNG size cap): a few KB that
    # would take hundreds of MB to decode.
    buffer = io.BytesIO()
    Image.new("P", (4800, 4800)).save(buffer, format="PNG", optimize=True)
    assert len(buffer.getvalue()) < 50_000
    refused = client.post(
        f"{API}/photos",
        files={"files": ("bomb.png", buffer.getvalue(), "image/png")},
        headers=staff_headers,
    )
    assert refused.status_code == 415 and "not a photograph" in refused.json()["detail"]
    # An ordinary photo still goes through.
    ok = client.post(
        f"{API}/photos",
        files={"files": ("p.jpg", jpeg_bytes((1600, 1200)), "image/jpeg")},
        headers=staff_headers,
    )
    assert ok.status_code == 201


def test_area_check_uploads_waiting_in_memory_are_bounded(
    client: TestClient, staff_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        area_endpoint, "_uploads_in_flight", get_settings().area_check_upload_queue_max
    )
    busy = upload(client, staff_headers, scene(1))
    assert busy.status_code == 503 and busy.headers["retry-after"] == "10"


def test_a_csv_with_absurdly_many_columns_is_refused() -> None:
    line = ",".join(["a"] * (parsing.MAX_COLUMNS + 5)) + "\n"
    with pytest.raises(parsing.ImportFileError, match="more than 500 columns"):
        parsing.read_file("wide.csv", line.encode(), max_rows=10)
    # Empty cells past the limit (a spreadsheet's trailing commas) are fine.
    padded = "Name" + "," * (parsing.MAX_COLUMNS + 50) + "\nBed\n"
    assert parsing.read_file("ok.csv", padded.encode(), max_rows=10).rows[1][0] == "Bed"


def test_routine_area_checks_are_of_ones_own_department(
    client: TestClient, db: Session, staff_headers: dict, icu: Department
) -> None:
    elsewhere = Location(department_id=icu.id, block="B", floor="2", area_type=AreaType.ICU)
    db.add(elsewhere)
    db.commit()
    photo = upload(client, staff_headers, scene(2)).json()
    refused = submit(client, staff_headers, elsewhere, photo["id"])
    assert refused.status_code == 422
    assert refused.json()["detail"][0]["msg"] == "Location not found"


# --- people -------------------------------------------------------------------------------


def test_a_custodian_must_be_an_active_person_of_the_items_department(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
    icu: Department,
) -> None:
    mine = item(client, staff_headers, category, department)
    colleague = make_user(db, "colleague", Role.STAFF, department_id=department.id)
    other = make_user(db, "icu-nurse", Role.STAFF, department_id=icu.id)
    gone = make_user(db, "left", Role.STAFF, department_id=department.id, is_active=False)
    url = f"{API}/items/{mine['id']}"

    def set_to(user: User, headers: dict) -> int:
        return client.patch(url, json={"custodian_user_id": user.id}, headers=headers).status_code

    assert set_to(colleague, staff_headers) == 200
    # Reading back other departments' names, or naming someone who has left: no.
    assert set_to(other, staff_headers) == 422
    assert set_to(gone, staff_headers) == 422
    assert set_to(other, admin_headers) == 200  # an administrator may
    assert set_to(gone, admin_headers) == 422


def test_a_new_password_must_differ_and_in_production_be_strong(
    client: TestClient, staff: User, staff_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    def change(new: str) -> int:
        return client.post(
            f"{API}/auth/change-password",
            json={"current_password": PASSWORD, "new_password": new},
            headers=staff_headers,
        ).status_code

    assert change(PASSWORD) == 422
    monkeypatch.setattr(get_settings(), "app_env", "production")
    assert change("12345678") == 422  # an obvious default
    assert change("a-real-passphrase-2026") == 200


def test_a_session_left_unused_ends(client: TestClient, db: Session, staff: User) -> None:
    tokens = login(client, staff.username)
    refresh = lambda token: client.post(  # noqa: E731
        f"{API}/auth/refresh", json={"refresh_token": token}
    )
    fresh = refresh(tokens["refresh_token"])
    assert fresh.status_code == 200
    hours = get_settings().refresh_token_idle_hours
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == staff.id, RefreshToken.revoked_at.is_(None))
        .values(created_at=datetime.now(UTC) - timedelta(hours=hours, minutes=1))
    )
    db.commit()
    assert refresh(fresh.json()["refresh_token"]).status_code == 401
    # Not taken for a stolen copy: the person's other sessions are untouched.
    other = login(client, staff.username)
    assert refresh(other["refresh_token"]).status_code == 200


# --- department scope -------------------------------------------------------------------


def test_scanning_other_departments_items_is_limited_and_shows_no_condition(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
    icu: Department,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "scan_other_department_per_hour", 2)
    theirs = [item(client, admin_headers, category, icu, condition_rating=9) for _ in range(3)]
    mine = item(client, admin_headers, category, department)

    def scan(code: str):
        return client.post(f"{API}/scan", json={"code": code}, headers=staff_headers)

    first = scan(theirs[0]["asset_id"]).json()["items"][0]
    assert first["access"] == "read_only" and first["condition_rating"] is None
    assert scan(theirs[1]["asset_id"]).status_code == 200
    blocked = scan(theirs[2]["asset_id"])
    assert blocked.status_code == 429 and blocked.headers["retry-after"] == "3600"
    # One's own items are never held back.
    assert scan(mine["asset_id"]).json()["items"][0]["access"] == "full"


def test_the_scan_limit_counts_items_shown_not_scans(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    icu: Department,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A maker's barcode can match several items; each one shown counts."""
    monkeypatch.setattr(get_settings(), "scan_other_department_per_hour", 3)
    for _ in range(2):
        item(client, admin_headers, category, icu, manufacturer="Acme", serial_number="SN-SHARED")
    other = item(client, admin_headers, category, icu)

    def scan(code: str):
        return client.post(f"{API}/scan", json={"code": code}, headers=staff_headers)

    assert len(scan("sn-shared").json()["items"]) == 2  # 2 of 3 used
    assert scan(other["asset_id"]).status_code == 200  # 3 of 3
    assert scan("SN-SHARED").status_code == 429  # would be 5


def test_a_request_is_hidden_once_its_item_belongs_to_another_department(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
    icu: Department,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "transfer_approval_required", True)
    mine = item(client, staff_headers, category, department)
    asked = transfer(client, staff_headers, mine, icu)
    assert asked["status"] == "pending"

    def listed() -> list[int]:
        page = client.get(f"{API}/change-requests", headers=staff_headers).json()
        return [request["id"] for request in page["items"]]

    assert listed() == [asked["id"]]
    post(client, admin_headers, f"/change-requests/{asked['id']}/approve", {})
    assert listed() == []
    cancel = client.post(f"{API}/change-requests/{asked['id']}/cancel", headers=staff_headers)
    assert cancel.status_code == 404


def test_deleting_an_item_cancels_its_requests_and_hides_them_from_staff(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
    icu: Department,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "transfer_approval_required", True)
    mine = item(client, staff_headers, category, department)
    asked = transfer(client, staff_headers, mine, icu)
    assert client.delete(f"{API}/items/{mine['id']}", headers=admin_headers).status_code == 204

    seen_by_admin = client.get(
        f"{API}/change-requests", params={"status": "cancelled"}, headers=admin_headers
    ).json()["items"]
    cancelled = next(request for request in seen_by_admin if request["id"] == asked["id"])
    assert "deleted" in cancelled["decision_remarks"]
    # Nothing left in the approvals queue that could never be approved...
    pending = client.get(
        f"{API}/change-requests", params={"status": "pending"}, headers=admin_headers
    ).json()["items"]
    assert asked["id"] not in [request["id"] for request in pending]
    # ...and a deleted item's paperwork is for administrators only.
    staff_list = client.get(f"{API}/change-requests", headers=staff_headers).json()["items"]
    assert staff_list == []
    gone = client.post(f"{API}/change-requests/{asked['id']}/cancel", headers=staff_headers)
    assert gone.status_code == 404


def test_deciding_a_request_twice_is_refused_after_the_first_decision(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    manager_headers: dict,
    category: Category,
    department: Department,
) -> None:
    """The lock makes the second decision wait and then see the first; in a
    single test session that shows as the plain refusal."""
    mine = item(client, staff_headers, category, department)
    asked = post(
        client,
        staff_headers,
        f"/items/{mine['id']}/status-changes",
        {"status": "condemned", "reason": "Beyond repair"},
    )
    post(client, manager_headers, f"/change-requests/{asked['id']}/approve", {})
    again = client.post(f"{API}/change-requests/{asked['id']}/cancel", headers=staff_headers)
    assert again.status_code == 409


# --- the asset register ----------------------------------------------------------------


def test_a_number_now_in_another_category_is_explained(
    client: TestClient, db: Session, admin_headers: dict, department: Department
) -> None:
    med = Category(name="Medical Equipment", code="MED")
    fur = Category(name="Furniture", code="FUR")
    db.add_all([med, fur])
    db.commit()
    moved = item(client, admin_headers, med, department, name="Stool")
    item(client, admin_headers, med, department, name="Monitor")
    patched = client.patch(
        f"{API}/items/{moved['id']}",
        json={"category_id": fur.id, "custom_fields": {}},
        headers=admin_headers,
    )
    assert patched.status_code == 200, patched.text
    pdf_reports.PAGE_COMPRESSION = 0
    try:
        content = client.get(
            f"{API}/exports/asset-register", params={"category_id": med.id}, headers=admin_headers
        ).content
    finally:
        pdf_reports.PAGE_COMPRESSION = 1
    assert moved["asset_id"].encode() in content
    # (The cell wraps: one line each.)
    assert b"(Now in another category: Stool)" in content
    assert b"(- listed under Furniture)" in content
    assert b"Every asset number issued is accounted for." in content


def test_staff_login_still_works_with_the_address_lock(client: TestClient, staff: User) -> None:
    assert auth_headers(client, staff)["Authorization"].startswith("Bearer ")


def test_a_transfer_to_a_department_closed_since_cannot_be_approved(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
    icu: Department,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "transfer_approval_required", True)
    mine = item(client, staff_headers, category, department)
    asked = transfer(client, staff_headers, mine, icu)
    icu.is_active = False
    db.commit()
    refused = client.post(
        f"{API}/change-requests/{asked['id']}/approve", json={}, headers=admin_headers
    )
    assert refused.status_code == 409 and "closed" in refused.json()["detail"]
    assert (
        client.get(f"{API}/items/{mine['id']}", headers=admin_headers).json()["department"]["id"]
        == department.id
    )


def test_an_administrator_restores_a_deleted_item_with_a_reason(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
) -> None:
    from app.models import ItemRestoration

    mine = item(client, staff_headers, category, department)
    url = f"{API}/items/{mine['id']}"
    reason = {"reason": "Deleted by mistake"}
    # Not deleted: nothing to restore.
    assert client.post(f"{url}/restore", json=reason, headers=admin_headers).status_code == 409
    assert client.delete(url, headers=admin_headers).status_code == 204
    assert client.get(url, headers=staff_headers).status_code == 404

    # Staff may not; a reason is required.
    assert client.post(f"{url}/restore", json=reason, headers=staff_headers).status_code == 403
    assert (
        client.post(f"{url}/restore", json={"reason": ""}, headers=admin_headers).status_code == 422
    )
    restored = client.post(f"{url}/restore", json=reason, headers=admin_headers)
    assert restored.status_code == 200, restored.text
    assert restored.json()["deleted_at"] is None
    # Back for its department, as it was.
    back = client.get(url, headers=staff_headers)
    assert back.status_code == 200 and back.json()["name"] == mine["name"]
    kept = db.query(ItemRestoration).filter_by(item_id=mine["id"]).one()
    assert kept.reason == "Deleted by mistake" and kept.deleted_at is not None
