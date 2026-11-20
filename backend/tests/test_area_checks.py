"""Area checks, stage 1: checklist, area types, shifts, settings, and the
per-person settings on users."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AreaCheckShift, AuditLog, ChecklistItem, Department, Location, User
from app.models.enums import AreaType, ChecklistDomain, Severity
from app.services import area_checklist_defaults as defaults
from app.services import area_checks as service

API = "/api/v1"
BASE = f"{API}/area-checks"

NEW_ITEM = {
    "domain": "safety",
    "title": "Oxygen cylinder near open flame",
    "visual_cues": "A gas cylinder standing close to a stove, heater or naked flame.",
    "default_severity": "critical",
    "area_types": ["kitchen", "ward"],
}


@pytest.fixture
def seeded(db: Session) -> None:
    service.ensure_defaults(db)
    db.commit()


# --- the starter checklist --------------------------------------------------------


def test_starter_checklist_is_complete_and_well_formed() -> None:
    rows = defaults.CHECKLIST
    codes = [row[1] for row in rows]
    assert len(rows) >= 40 and len(set(codes)) == len(codes)
    assert {row[0] for row in rows} == set(ChecklistDomain)
    for domain, code, title, cues, area_types, severity, source in rows:
        assert code.startswith(service.CODE_PREFIX[domain] + "-")
        assert title and len(cues) >= 10
        assert area_types and set(area_types) <= set(AreaType)
        assert severity in Severity
        assert ": " in source  # every item names the document and the reference in it
    # Every kind of area has something to check.
    covered = {a for row in rows for a in row[4]}
    assert covered == set(AreaType)
    # The items the owner named as critical.
    critical = {row[1] for row in rows if row[5] == Severity.CRITICAL}
    assert {"IPC-02", "IPC-05", "SAF-01", "SAF-06"} <= critical


def test_defaults_fill_empty_tables_once(db: Session) -> None:
    service.ensure_defaults(db)
    db.commit()
    items = db.scalars(select(ChecklistItem)).all()
    assert len(items) == len(defaults.CHECKLIST)
    assert len(db.scalars(select(AreaCheckShift)).all()) == 3

    # An administrator's changes survive the next start.
    items[0].is_active = False
    db.commit()
    service.ensure_defaults(db)
    db.commit()
    assert len(db.scalars(select(ChecklistItem)).all()) == len(defaults.CHECKLIST)
    assert db.get(ChecklistItem, items[0].id).is_active is False


# --- reading ----------------------------------------------------------------------


def test_everyone_reads_area_types_checklist_and_shifts(
    client: TestClient, staff_headers: dict, seeded: None
) -> None:
    types = client.get(f"{BASE}/area-types", headers=staff_headers).json()
    assert [t["value"] for t in types] == [a.value for a in AreaType]
    assert {"value": "icu", "label": "ICU"} in types

    washroom = client.get(f"{BASE}/checklist?area_type=washroom", headers=staff_headers).json()
    codes = {item["code"] for item in washroom}
    assert "IPC-13" in codes and "IPC-05" not in codes
    assert all("washroom" in item["area_types"] for item in washroom)

    equipment = client.get(f"{BASE}/checklist?domain=equipment", headers=staff_headers).json()
    assert equipment and all(item["domain"] == "equipment" for item in equipment)

    shifts = client.get(f"{BASE}/shifts", headers=staff_headers).json()
    assert [s["start_time"] for s in shifts] == ["00:00:00", "08:00:00", "16:00:00"]


def test_reading_needs_a_token(client: TestClient) -> None:
    for path in ("area-types", "checklist", "shifts", "settings"):
        assert client.get(f"{BASE}/{path}").status_code == 401


# --- checklist administration -----------------------------------------------------


def test_staff_cannot_change_anything(
    client: TestClient, staff_headers: dict, seeded: None
) -> None:
    assert client.post(f"{BASE}/checklist", json=NEW_ITEM, headers=staff_headers).status_code == 403
    assert client.patch(f"{BASE}/checklist/1", json={}, headers=staff_headers).status_code == 403
    shift = {"name": "Noon", "start_time": "12:00"}
    assert client.post(f"{BASE}/shifts", json=shift, headers=staff_headers).status_code == 403
    assert client.patch(f"{BASE}/shifts/1", json={}, headers=staff_headers).status_code == 403
    assert client.get(f"{BASE}/settings", headers=staff_headers).status_code == 403
    assert client.patch(f"{BASE}/settings", json={}, headers=staff_headers).status_code == 403


def test_admin_adds_a_checklist_item_with_a_generated_code(
    client: TestClient, admin_headers: dict, seeded: None, db: Session
) -> None:
    created = client.post(f"{BASE}/checklist", json=NEW_ITEM, headers=admin_headers)
    assert created.status_code == 201, created.text
    item = created.json()
    last = max(int(row[1].split("-")[1]) for row in defaults.CHECKLIST if row[0] == "safety")
    assert item["code"] == f"SAF-{last + 1}"
    assert item["area_types"] == ["ward", "kitchen"]  # in the fixed order of area types
    assert item["is_active"] is True

    # The change is in the audit trail, like any reference data.
    assert db.scalar(
        select(AuditLog.id).where(
            AuditLog.entity_type == "checklist_items", AuditLog.entity_id == item["id"]
        )
    )


def test_checklist_code_is_unique_and_validated(
    client: TestClient, admin_headers: dict, seeded: None
) -> None:
    taken = client.post(
        f"{BASE}/checklist", json={**NEW_ITEM, "code": "ipc-01"}, headers=admin_headers
    )
    assert taken.status_code == 409 and "IPC-01" in taken.json()["detail"]
    bad = client.post(f"{BASE}/checklist", json={**NEW_ITEM, "code": "x"}, headers=admin_headers)
    assert bad.status_code == 422
    none = client.post(
        f"{BASE}/checklist", json={**NEW_ITEM, "area_types": []}, headers=admin_headers
    )
    assert none.status_code == 422


def test_admin_edits_and_deactivates_a_checklist_item(
    client: TestClient, admin_headers: dict, staff_headers: dict, seeded: None, db: Session
) -> None:
    item = db.scalar(select(ChecklistItem).where(ChecklistItem.code == "IPC-13"))
    changed = client.patch(
        f"{BASE}/checklist/{item.id}",
        json={"default_severity": "high", "area_types": ["washroom", "ward"]},
        headers=admin_headers,
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["default_severity"] == "high"
    assert changed.json()["area_types"] == ["ward", "washroom"]
    assert changed.json()["code"] == "IPC-13"

    # The code and domain are permanent.
    for forbidden in ({"code": "IPC-99"}, {"domain": "safety"}):
        assert (
            client.patch(f"{BASE}/checklist/{item.id}", json=forbidden, headers=admin_headers)
        ).status_code == 422
    assert (
        client.patch(f"{BASE}/checklist/{item.id}", json={"title": None}, headers=admin_headers)
    ).status_code == 422

    off = client.patch(
        f"{BASE}/checklist/{item.id}", json={"is_active": False}, headers=admin_headers
    )
    assert off.json()["is_active"] is False
    active = client.get(f"{BASE}/checklist", headers=staff_headers).json()
    assert "IPC-13" not in {i["code"] for i in active}
    everything = client.get(f"{BASE}/checklist?include_inactive=true", headers=admin_headers).json()
    assert "IPC-13" in {i["code"] for i in everything}

    assert (
        client.patch(f"{BASE}/checklist/999999", json={}, headers=admin_headers).status_code == 404
    )


# --- shifts -----------------------------------------------------------------------


def test_admin_manages_shifts(client: TestClient, admin_headers: dict, seeded: None) -> None:
    created = client.post(
        f"{BASE}/shifts", json={"name": "Noon", "start_time": "12:30"}, headers=admin_headers
    )
    assert created.status_code == 201, created.text
    noon = created.json()
    assert noon["start_time"] == "12:30:00"

    clash = client.post(
        f"{BASE}/shifts", json={"name": "Again", "start_time": "08:00"}, headers=admin_headers
    )
    assert clash.status_code == 409

    moved = client.patch(
        f"{BASE}/shifts/{noon['id']}", json={"start_time": "16:00"}, headers=admin_headers
    )
    assert moved.status_code == 409

    off = client.patch(
        f"{BASE}/shifts/{noon['id']}", json={"is_active": False}, headers=admin_headers
    )
    assert off.status_code == 200 and off.json()["is_active"] is False
    assert len(client.get(f"{BASE}/shifts", headers=admin_headers).json()) == 3
    assert (
        len(client.get(f"{BASE}/shifts?include_inactive=true", headers=admin_headers).json()) == 4
    )
    assert client.patch(f"{BASE}/shifts/999999", json={}, headers=admin_headers).status_code == 404


# --- settings ---------------------------------------------------------------------


def test_settings_defaults_and_changes(client: TestClient, admin_headers: dict) -> None:
    settings = client.get(f"{BASE}/settings", headers=admin_headers).json()
    assert settings == {
        "window_minutes": 120,
        "reminder_minutes": 60,
        "retention_clean_days": 30,
        "retention_issue_days": 30,
        "confidence_threshold": 0.6,
        "due_days": {"critical": 1, "high": 3, "medium": 7, "low": 14},
        "blur_text": False,
        "timezone": "Asia/Karachi",
    }
    changed = client.patch(
        f"{BASE}/settings",
        json={"window_minutes": 90, "reminder_minutes": 45, "blur_text": True},
        headers=admin_headers,
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["window_minutes"] == 90 and changed.json()["blur_text"] is True

    # The reminder has to come before the window closes.
    late = client.patch(f"{BASE}/settings", json={"reminder_minutes": 90}, headers=admin_headers)
    assert late.status_code == 422
    assert (
        client.patch(f"{BASE}/settings", json={"window_minutes": None}, headers=admin_headers)
    ).status_code == 422
    assert (
        client.patch(f"{BASE}/settings", json={"confidence_threshold": 1.5}, headers=admin_headers)
    ).status_code == 422


# --- locations and people ---------------------------------------------------------


def test_admin_sets_a_locations_area_type(
    client: TestClient, admin_headers: dict, department: Department
) -> None:
    created = client.post(
        f"{API}/locations",
        json={"department_id": department.id, "block": "A", "floor": "1", "area_type": "ward"},
        headers=admin_headers,
    )
    assert created.status_code == 201 and created.json()["area_type"] == "ward"
    location_id = created.json()["id"]
    changed = client.patch(
        f"{API}/locations/{location_id}", json={"area_type": "icu"}, headers=admin_headers
    )
    assert changed.json()["area_type"] == "icu"
    cleared = client.patch(
        f"{API}/locations/{location_id}", json={"area_type": None}, headers=admin_headers
    )
    assert cleared.status_code == 200 and cleared.json()["area_type"] is None
    bad = client.patch(
        f"{API}/locations/{location_id}", json={"area_type": "garden"}, headers=admin_headers
    )
    assert bad.status_code == 422


def test_admin_sets_a_persons_area_check_settings(
    client: TestClient,
    admin_headers: dict,
    staff: User,
    staff_headers: dict,
    department: Department,
    seeded: None,
    db: Session,
) -> None:
    location = Location(department_id=department.id, block="B", floor="2", room="12")
    db.add(location)
    db.commit()
    shifts = [s.id for s in service.list_shifts(db)]

    changed = client.patch(
        f"{API}/users/{staff.id}",
        json={
            "location_id": location.id,
            "area_check_exempt_until": "2026-12-01",
            "area_check_shift_ids": [shifts[1], shifts[0], shifts[1]],
        },
        headers=admin_headers,
    )
    assert changed.status_code == 200, changed.text
    body = changed.json()
    assert body["location_id"] == location.id
    assert body["area_check_exempt"] is False
    assert body["area_check_exempt_until"] == "2026-12-01"
    assert body["area_check_shift_ids"] == sorted(shifts[:2])

    # The person sees their own settings (the capture screen starts from them).
    me = client.get(f"{API}/auth/me", headers=staff_headers).json()
    assert me["location_id"] == location.id

    # An empty list means "every shift" and is stored as null.
    every = client.patch(
        f"{API}/users/{staff.id}", json={"area_check_shift_ids": []}, headers=admin_headers
    )
    assert every.json()["area_check_shift_ids"] is None

    for bad in ({"location_id": 999999}, {"area_check_shift_ids": [999999]}):
        assert (
            client.patch(f"{API}/users/{staff.id}", json=bad, headers=admin_headers)
        ).status_code == 422
    assert (
        client.patch(
            f"{API}/users/{staff.id}", json={"area_check_exempt": None}, headers=admin_headers
        )
    ).status_code == 400


def test_a_manager_cannot_change_area_check_settings(
    client: TestClient, manager_headers: dict, staff: User
) -> None:
    refused = client.patch(
        f"{API}/users/{staff.id}", json={"area_check_exempt": True}, headers=manager_headers
    )
    assert refused.status_code == 403
    # ... but can still do what a manager could do before.
    renamed = client.patch(
        f"{API}/users/{staff.id}", json={"full_name": "New Name"}, headers=manager_headers
    )
    assert renamed.status_code == 200


def test_every_standard_item_cites_a_source_and_only_known_areas() -> None:
    codes = [row[1] for row in defaults.CHECKLIST]
    assert len(codes) == len(set(codes))
    for _domain, code, title, cues, area_types, _severity, source in defaults.CHECKLIST:
        assert title and cues and area_types, code
        # Document and reference, e.g. "HSI 2015: Module 3, item 36 ...".
        assert source and ": " in source, f"{code} has no source"


def test_applying_the_standard_adds_and_updates_but_keeps_decisions(db: Session) -> None:
    service.ensure_defaults(db)
    db.commit()
    old = db.scalar(select(ChecklistItem).where(ChecklistItem.code == "IPC-03"))
    old.source_reference = "an old source"
    old.default_severity = Severity.LOW  # an administrator's choice
    old.is_active = False
    gone = db.scalar(select(ChecklistItem).where(ChecklistItem.code == "SAF-18"))
    for link in list(gone.area_links):
        db.delete(link)
    db.delete(gone)
    db.commit()

    preview = service.apply_standard(db, dry_run=True)
    assert preview["added"] == ["SAF-18"] and preview["changed"] == ["IPC-03"]
    db.rollback()
    assert db.scalar(select(ChecklistItem).where(ChecklistItem.code == "SAF-18")) is None

    report = service.apply_standard(db)
    db.commit()
    assert report["added"] == ["SAF-18"] and report["changed"] == ["IPC-03"]
    db.refresh(old)
    assert old.source_reference != "an old source"
    assert old.default_severity == Severity.LOW and old.is_active is False
    again = service.apply_standard(db)
    assert again["added"] == [] and again["changed"] == []
