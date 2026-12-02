"""The Scan screen and physical verification (stock-take)."""
# ruff: noqa: F811 (pytest fixtures imported from another test module)

import io
import time

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    Category,
    Department,
    Item,
    Location,
    Notification,
    RepairLog,
    User,
)
from app.models.enums import AuditAction, Role
from app.services import pdf_reports
from tests.conftest import auth_headers, make_user
from tests.test_items import create, jpeg_bytes
from tests.test_lifecycle import category, change_status, icu, post  # noqa: F401

API = "/api/v1"


@pytest.fixture
def ward(db: Session, department: Department) -> Location:
    place = Location(department_id=department.id, block="A", floor="1", room="Ward 3")
    db.add(place)
    db.commit()
    return place


@pytest.fixture
def store(db: Session, department: Department) -> Location:
    place = Location(department_id=department.id, block="A", floor="0", room="Store")
    db.add(place)
    db.commit()
    return place


def register(client, headers, category: Category, department, location=None, **fields) -> dict:
    body = {
        "category_id": category.id,
        "department_id": department.id,
        "location_id": location.id if location else None,
        "name": "Monitor",
        **fields,
    }
    return create(client, headers, body)


def scan(client: TestClient, headers: dict, code: str) -> dict:
    response = client.post(f"{API}/scan", json={"code": code}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def scans_logged(db: Session) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog).where(AuditLog.action == AuditAction.SCAN).order_by(AuditLog.id)
        )
    )


# --- the lookup ------------------------------------------------------------------------


def test_a_sticker_resolves_to_the_item_and_every_read_is_logged(
    client: TestClient,
    db: Session,
    staff: User,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
    ward: Location,
) -> None:
    item = register(client, admin_headers, category, department, ward, condition_rating=7)
    found = scan(client, staff_headers, f"  {item['asset_id'].lower()} ")
    assert found["matched_by"] == "asset_id"
    [card] = found["items"]
    assert card["id"] == item["id"] and card["access"] == "full"
    assert card["location"]["id"] == ward.id and card["condition_rating"] == 7
    assert card["can_report_problem"] and card["can_confirm_here"] and card["can_open_detail"]
    assert card["pending_requests"] == []

    nothing = scan(client, staff_headers, "https://example.com/not-ours")
    assert nothing == {"code": "https://example.com/not-ours", "matched_by": None, "items": []}

    rows = scans_logged(db)
    assert [row.user_id for row in rows] == [staff.id, staff.id]
    assert rows[0].after["item_id"] == item["id"] and rows[0].entity_id == item["id"]
    assert rows[1].after == {"code": "https://example.com/not-ours", "matches": 0}
    # The activity log says it in words, and the item filter finds the scan.
    log = client.get(
        f"{API}/audit-log", params={"item_id": item["id"], "action": "scan"}, headers=admin_headers
    ).json()["items"]
    assert [entry["summary"] for entry in log] == [f"Scanned {item['asset_id']} (Monitor)"]


def test_a_manufacturer_barcode_is_matched_against_serial_numbers(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
) -> None:
    one = register(client, admin_headers, category, department, serial_number="SN-4471a")
    two = register(client, admin_headers, category, department, serial_number="sn-4471A")
    found = scan(client, staff_headers, "SN-4471A")
    assert found["matched_by"] == "serial"
    assert [card["id"] for card in found["items"]] == [one["id"], two["id"]]


def test_another_departments_item_is_shown_read_only(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    icu: Department,
) -> None:
    theirs = register(client, admin_headers, category, icu, name="Ventilator")
    jpeg = jpeg_bytes()
    client.post(
        f"{API}/photos",
        files={"files": ("v.jpg", jpeg, "image/jpeg")},
        data={"item_id": str(theirs["id"])},
        headers=admin_headers,
    )
    [card] = scan(client, staff_headers, theirs["asset_id"])["items"]
    assert card["access"] == "read_only" and card["department"]["name"] == "ICU"
    assert card["primary_photo_id"] is None  # the photo stays with its department
    assert not (card["can_report_problem"] or card["can_confirm_here"] or card["can_open_detail"])
    # Everything else about it is still a 404 (hard rule 8).
    assert client.get(f"{API}/items/{theirs['id']}", headers=staff_headers).status_code == 404
    refused = client.post(
        f"{API}/items/{theirs['id']}/problems",
        json={"problem_type": "broken"},
        headers=staff_headers,
    )
    assert refused.status_code == 404
    # The search for a damaged sticker only offers one's own items.
    assert (
        client.get(
            f"{API}/scan/search", params={"q": theirs["asset_id"][-6:]}, headers=staff_headers
        ).json()
        == []
    )


def test_deleted_items_are_found_by_administrators_only(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
) -> None:
    item = register(client, admin_headers, category, department)
    assert client.delete(f"{API}/items/{item['id']}", headers=admin_headers).status_code == 204
    assert scan(client, staff_headers, item["asset_id"])["items"] == []
    [card] = scan(client, admin_headers, item["asset_id"])["items"]
    assert card["is_deleted"] and not card["can_report_problem"]


def test_search_as_you_type(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
) -> None:
    item = register(client, admin_headers, category, department, serial_number="XK-90")
    tail = item["asset_id"][-6:]
    found = client.get(f"{API}/scan/search", params={"q": tail}, headers=staff_headers).json()
    assert [row["id"] for row in found] == [item["id"]]
    by_serial = client.get(f"{API}/scan/search", params={"q": "xk-9"}, headers=staff_headers)
    assert [row["asset_id"] for row in by_serial.json()] == [item["asset_id"]]
    short = client.get(f"{API}/scan/search", params={"q": "X"}, headers=staff_headers)
    assert short.status_code == 422


def test_the_lookups_use_indexes_and_are_fast(
    client: TestClient,
    db: Session,
    admin: User,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
) -> None:
    """With an inventory of realistic size the planner must choose the unique
    asset-id index and the serial-number index - not read the table."""
    db.execute(
        text(
            "INSERT INTO items (asset_id, category_id, department_id, created_by_id, name, "
            "serial_number) SELECT 'PIMS-FIL-2026-' || lpad(n::text, 6, '0'), :category, "
            ":department, :user, 'Filler', 'FILL-' || n FROM generate_series(1, 5000) AS n"
        ),
        {"category": category.id, "department": department.id, "user": admin.id},
    )
    db.execute(text("ANALYZE items"))
    for sql, index in (
        ("SELECT id FROM items WHERE asset_id = 'PIMS-FIL-2026-004242'", "uq_items_asset_id"),
        (
            "SELECT id FROM items WHERE upper(serial_number) = 'FILL-4242' "
            "AND serial_number IS NOT NULL AND deleted_at IS NULL",
            "ix_items_serial_number_upper",
        ),
    ):
        plan = "\n".join(row[0] for row in db.execute(text(f"EXPLAIN {sql}")))
        assert index in plan and "Seq Scan" not in plan, plan

    scan(client, staff_headers, "PIMS-FIL-2026-004242")  # warm up
    for code in ("PIMS-FIL-2026-004242", "fill-4242", "nothing-at-all"):
        started = time.perf_counter()
        found = scan(client, staff_headers, code)
        assert time.perf_counter() - started < 0.3, code
        assert len(found["items"]) == (0 if code == "nothing-at-all" else 1)


# --- at the item -------------------------------------------------------------------------


def test_report_a_problem_opens_a_repair_and_tells_the_manager(
    client: TestClient,
    db: Session,
    staff: User,
    staff_headers: dict,
    manager: User,
    admin: User,
    admin_headers: dict,
    category: Category,
    department: Department,
) -> None:
    item = register(client, admin_headers, category, department)
    [photo] = client.post(
        f"{API}/photos",
        files={"files": ("p.jpg", jpeg_bytes(), "image/jpeg")},
        data={"kind": "other"},
        headers=staff_headers,
    ).json()
    report = post(
        client,
        staff_headers,
        f"/items/{item['id']}/problems",
        {"problem_type": "not_working", "note": "No display", "photo_id": photo["id"]},
        201,
    )
    assert report["problem_type"] == "not_working" and report["photo_id"] == photo["id"]
    assert report["repair"]["is_open"] and report["repair"]["issue"] == "Not working: No display"
    # The report is the fault ticket: one id, and the ticket shows what was reported.
    assert report["id"] == report["ticket_id"] and report["note"] == "No display"
    ticket = client.get(f"{API}/tickets/{report['ticket_id']}", headers=staff_headers).json()
    assert (ticket["problem_type"], ticket["note"], ticket["photo_id"]) == (
        "not_working",
        "No display",
        photo["id"],
    )
    assert ticket["repair_id"] == report["repair"]["id"]
    detail = client.get(f"{API}/items/{item['id']}", headers=staff_headers).json()
    assert detail["status"] == "in_use" and detail["open_repair_count"] == 1
    assert photo["id"] in [p["id"] for p in detail["photos"]]
    assert detail["primary_photo_id"] is None  # a photo of the fault is not the item's picture

    told = db.scalars(select(Notification).where(Notification.kind == "problem_report")).all()
    assert {n.user_id for n in told} == {manager.id, admin.id}
    # Counts and a link only - never the item's name or asset id.
    for note in told:
        assert item["asset_id"] not in note.body + note.title and "Monitor" not in note.body
        assert note.url == f"/tickets/{report['ticket_id']}"  # the fault ticket it opened

    # The photo was used up; someone else's photo cannot be claimed.
    again = client.post(
        f"{API}/items/{item['id']}/problems",
        json={"problem_type": "broken", "photo_id": photo["id"]},
        headers=staff_headers,
    )
    assert again.status_code == 422
    assert db.scalar(select(RepairLog.id).where(RepairLog.item_id == item["id"])) is not None


def test_this_item_is_here(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
    ward: Location,
    store: Location,
) -> None:
    item = register(client, admin_headers, category, department, ward)
    here = post(client, staff_headers, f"/items/{item['id']}/sightings", {}, 201)
    assert here["location"]["id"] == ward.id and here["matches_registered"] is True
    there = post(
        client, staff_headers, f"/items/{item['id']}/sightings", {"location_id": store.id}, 201
    )
    assert there["matches_registered"] is False
    # A sighting never moves the item.
    detail = client.get(f"{API}/items/{item['id']}", headers=staff_headers).json()
    assert detail["location"]["id"] == ward.id

    nowhere = register(client, admin_headers, category, department)
    refused = client.post(f"{API}/items/{nowhere['id']}/sightings", json={}, headers=staff_headers)
    assert refused.status_code == 422


def test_a_manager_sees_the_requests_they_may_approve(
    client: TestClient,
    staff_headers: dict,
    manager_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
) -> None:
    item = register(client, admin_headers, category, department)
    change_status(client, staff_headers, item, "condemned")  # needs approval
    [staff_card] = scan(client, staff_headers, item["asset_id"])["items"]
    assert staff_card["pending_requests"] == []
    [card] = scan(client, manager_headers, item["asset_id"])["items"]
    [request] = card["pending_requests"]
    assert request["target_status"] == "condemned"
    post(client, manager_headers, f"/change-requests/{request['id']}/approve", {})
    [card] = scan(client, manager_headers, item["asset_id"])["items"]
    assert card["status"] == "condemned" and card["pending_requests"] == []


# --- stock-take ----------------------------------------------------------------------------


def test_a_stock_take_with_a_missing_and_a_misplaced_item(
    client: TestClient,
    db: Session,
    manager: User,
    manager_headers: dict,
    admin_headers: dict,
    category: Category,
    department: Department,
    ward: Location,
    store: Location,
) -> None:
    present = register(client, admin_headers, category, department, ward, name="Bed")
    missing = register(client, admin_headers, category, department, ward, name="Trolley")
    misplaced = register(client, admin_headers, category, department, store, name="Chair")

    session = post(client, manager_headers, "/verifications", {"location_id": ward.id}, 201)
    assert session["status"] == "open"
    assert session["counts"] == {"expected": 2, "found": 0, "elsewhere": 0, "missing": 2}
    # One count of a room at a time.
    again = client.post(
        f"{API}/verifications", json={"location_id": ward.id}, headers=manager_headers
    )
    assert again.status_code == 409

    url = f"/verifications/{session['id']}"
    first = post(client, manager_headers, f"{url}/scans", {"code": present["asset_id"]})
    assert first["outcome"] == "found" and first["item"]["id"] == present["id"]
    assert first["counts"] == {"expected": 2, "found": 1, "elsewhere": 0, "missing": 1}
    assert (
        post(client, manager_headers, f"{url}/scans", {"code": present["asset_id"]})["outcome"]
        == "already_scanned"
    )
    second = post(client, manager_headers, f"{url}/scans", {"code": misplaced["asset_id"]})
    assert second["outcome"] == "elsewhere"
    unknown = post(client, manager_headers, f"{url}/scans", {"code": "PIMS-XXX-2026-000009"})
    assert unknown == {
        "outcome": "not_found",
        "item": None,
        "counts": {"expected": 2, "found": 1, "elsewhere": 1, "missing": 1},
    }
    live = client.get(f"{API}{url}", headers=manager_headers).json()
    assert [row["item"]["id"] for row in live["missing"]] == [missing["id"]]
    assert live["missing"][0]["id"] is None

    done = post(client, manager_headers, f"{url}/finish")
    assert done["status"] == "finished"
    assert [r["item"]["id"] for r in done["found"]] == [present["id"]]
    assert [r["item"]["id"] for r in done["missing"]] == [missing["id"]]
    [elsewhere] = done["elsewhere"]
    assert elsewhere["item"]["id"] == misplaced["id"] and elsewhere["can_transfer"]
    assert elsewhere["registered_location"]["id"] == store.id
    assert (
        client.post(
            f"{API}{url}/scans", json={"code": missing["asset_id"]}, headers=manager_headers
        ).status_code
        == 409
    )

    flagged = post(
        client,
        manager_headers,
        f"{url}/entries/{done['missing'][0]['id']}/flag",
        {"note": "Ask the night shift"},
    )
    assert flagged["flagged"] and flagged["flag_note"] == "Ask the night shift"

    # Move the misplaced chair to where it was found.
    moved = post(
        client,
        manager_headers,
        f"/items/{misplaced['id']}/transfers",
        {"to_department_id": department.id, "to_location_id": ward.id, "reason": "Found in Ward 3"},
    )
    assert moved["status"] == "approved"
    after = client.get(f"{API}{url}", headers=manager_headers).json()
    assert after["elsewhere"][0]["can_transfer"] is False

    # Every scan is in the activity log with where it happened.
    logged = [row.after for row in scans_logged(db)]
    assert len(logged) == 4
    assert all(row["location_id"] == ward.id for row in logged)
    assert [row["outcome"] for row in logged] == [
        "found",
        "already_scanned",
        "elsewhere",
        "not_found",
    ]

    # The reports, for audits.
    pdf_reports.PAGE_COMPRESSION = 0
    try:
        pdf = client.get(f"{API}/exports{url}/pdf", headers=manager_headers)
    finally:
        pdf_reports.PAGE_COMPRESSION = 1
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert b"Physical Verification Report" in pdf.content
    assert b"Trolley" in pdf.content and b"Ask the night shift" in pdf.content
    xlsx = client.get(f"{API}/exports{url}/xlsx", headers=manager_headers)
    assert xlsx.status_code == 200
    book = load_workbook(io.BytesIO(xlsx.content))
    assert book.sheetnames == ["Found", "Registered elsewhere", "Missing", "About this report"]
    assert book["Missing"]["C2"].value == "Trolley"
    assert book["Missing"]["I2"].value == "Yes"
    assert book["Registered elsewhere"]["C2"].value == "Chair"

    listed = client.get(f"{API}/verifications", headers=manager_headers).json()
    assert listed["total"] == 1 and listed["items"][0]["counts"]["missing"] == 1
    assert listed["items"][0]["started_by"]["id"] == manager.id


def test_managers_count_their_own_departments_locations_only(
    client: TestClient,
    db: Session,
    manager_headers: dict,
    staff_headers: dict,
    admin_headers: dict,
    icu: Department,
    ward: Location,
) -> None:
    icu_bay = db.scalar(select(Location).where(Location.department_id == icu.id))
    assert icu_bay is not None
    refused = client.post(
        f"{API}/verifications", json={"location_id": icu_bay.id}, headers=manager_headers
    )
    assert refused.status_code == 422
    # Staff do not run stock-takes at all.
    assert (
        client.post(
            f"{API}/verifications", json={"location_id": ward.id}, headers=staff_headers
        ).status_code
        == 403
    )
    assert client.get(f"{API}/verifications", headers=staff_headers).status_code == 403

    # An administrator counts anywhere; a manager of another department
    # cannot see that count.
    theirs = post(client, admin_headers, "/verifications", {"location_id": icu_bay.id}, 201)
    assert (
        client.get(f"{API}/verifications/{theirs['id']}", headers=manager_headers).status_code
        == 404
    )
    assert client.get(f"{API}/verifications", headers=manager_headers).json()["total"] == 0
    icu_manager = make_user(db, "icu-manager", Role.MANAGER, department_id=icu.id)
    icu_headers = auth_headers(client, icu_manager)
    assert client.get(f"{API}/verifications/{theirs['id']}", headers=icu_headers).status_code == 200

    cancelled = post(client, icu_headers, f"/verifications/{theirs['id']}/cancel")
    assert cancelled["status"] == "cancelled"
    # Cancelled: the location can be counted again.
    post(client, admin_headers, "/verifications", {"location_id": icu_bay.id}, 201)


def test_a_misplaced_item_of_another_department_is_listed_but_cannot_be_moved(
    client: TestClient,
    manager_headers: dict,
    admin_headers: dict,
    category: Category,
    icu: Department,
    ward: Location,
) -> None:
    theirs = register(client, admin_headers, category, icu, name="Ventilator")
    session = post(client, manager_headers, "/verifications", {"location_id": ward.id}, 201)
    url = f"/verifications/{session['id']}"
    scanned = post(client, manager_headers, f"{url}/scans", {"code": theirs["asset_id"]})
    assert scanned["outcome"] == "elsewhere" and scanned["item"]["access"] == "read_only"
    done = post(client, manager_headers, f"/verifications/{session['id']}/finish")
    assert done["elsewhere"][0]["can_transfer"] is False


def test_item_records_are_untouched_by_a_stock_take(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    category: Category,
    department: Department,
    ward: Location,
) -> None:
    item = register(client, admin_headers, category, department, ward)
    session = post(client, admin_headers, "/verifications", {"location_id": ward.id}, 201)
    post(client, admin_headers, f"/verifications/{session['id']}/finish")
    row = db.get(Item, item["id"])
    assert row is not None and row.location_id == ward.id
