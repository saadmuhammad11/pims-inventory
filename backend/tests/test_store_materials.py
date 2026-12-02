"""Stores and their catalogues: a store belongs to a department, and its
materials are scoped by that department."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Department, Store, StoreMaterial
from app.models.enums import Role
from tests.conftest import auth_headers, make_user

API = "/api/v1/store-materials"
STORES = "/api/v1/stores"


@pytest.fixture
def store(db: Session, department: Department) -> Store:
    """The Radiology department's one store."""
    own = Store(name="Radiology Store", code="STR-RAD", department=department)
    db.add(own)
    db.commit()
    return own


def other_store(db: Session) -> Store:
    engineering = Department(name="Engineering", code="ENG")
    store = Store(name="HVAC Store", code="STR-HVAC", department=engineering)
    db.add(store)
    db.commit()
    return store


def test_manager_runs_own_store_staff_reads_it(
    client: TestClient,
    manager_headers: dict,
    staff_headers: dict,
    department: Department,
    store: Store,
) -> None:
    body = {
        "department_id": department.id,
        "name": "  X-ray  film 14x17 ",
        "unit": "box",
        "material_type": "Trading Goods",
        "material_group": "Radiology items",
        "price_control": "moving_average",
    }
    assert client.post(API, json=body, headers=staff_headers).status_code == 403
    created = client.post(API, json=body, headers=manager_headers)
    assert created.status_code == 201, created.text
    material = created.json()
    assert material["name"] == "X-ray film 14x17"
    # `department_id` alone still works: the department has one store.
    assert material["store_id"] == store.id and material["store_name"] == "Radiology Store"
    assert material["department_name"] == "Radiology" and material["can_edit"] is True

    listed = client.get(API, headers=staff_headers).json()
    assert listed["total"] == 1 and listed["items"][0]["can_edit"] is False
    assert client.get(API).status_code == 401

    summary = client.get(f"{API}/summary", headers=staff_headers).json()
    assert summary == [
        {
            "store_id": store.id,
            "store_name": "Radiology Store",
            "department_id": department.id,
            "department_name": "Radiology",
            "materials": 1,
            "groups": {"Radiology items": 1},
        }
    ]


def test_another_store_is_out_of_reach(
    client: TestClient,
    db: Session,
    manager_headers: dict,
    staff_headers: dict,
    admin_headers: dict,
) -> None:
    store = other_store(db)
    created = client.post(
        API, json={"store_id": store.id, "name": 'Copper pipe 1/2"'}, headers=admin_headers
    )
    assert created.status_code == 201
    material_id = created.json()["id"]

    for headers in (staff_headers, manager_headers):
        assert client.get(f"{API}/{material_id}", headers=headers).status_code == 404
        listed = client.get(API, params={"store_id": store.id}, headers=headers).json()
        assert listed["total"] == 0
    assert (
        client.patch(f"{API}/{material_id}", json={"unit": "ft"}, headers=manager_headers)
    ).status_code == 404
    refused = client.post(API, json={"store_id": store.id, "name": "Flux"}, headers=manager_headers)
    assert refused.status_code == 403
    assert client.get(f"{API}/{material_id}", headers=admin_headers).json()["can_edit"] is True


def test_one_name_per_store_and_retire_not_delete(
    client: TestClient, db: Session, admin_headers: dict, department: Department, store: Store
) -> None:
    hvac = other_store(db)
    body = {"store_id": store.id, "name": "Gloves"}
    first = client.post(API, json=body, headers=admin_headers).json()
    assert (
        client.post(API, json={**body, "name": "GLOVES "}, headers=admin_headers).status_code == 409
    )
    # The same name in another store is fine.
    assert (
        client.post(API, json={**body, "store_id": hvac.id}, headers=admin_headers)
    ).status_code == 201

    retired = client.patch(f"{API}/{first['id']}", json={"is_active": False}, headers=admin_headers)
    assert retired.status_code == 200 and retired.json()["is_active"] is False
    assert (
        client.get(API, params={"department_id": department.id}, headers=admin_headers).json()[
            "total"
        ]
        == 0
    )
    shown = client.get(
        API,
        params={"department_id": department.id, "include_inactive": True},
        headers=admin_headers,
    ).json()
    assert shown["total"] == 1
    assert db.get(StoreMaterial, first["id"]) is not None
    assert (
        client.patch(f"{API}/{first['id']}", json={"name": None}, headers=admin_headers)
    ).status_code == 422


def test_validation_and_search(
    client: TestClient, admin_headers: dict, department: Department, store: Store
) -> None:
    assert (
        client.post(
            API, json={"department_id": department.id, "name": " "}, headers=admin_headers
        ).status_code
        == 422
    )
    assert (
        client.post(
            API, json={"store_id": 999999, "name": "Tape"}, headers=admin_headers
        ).status_code
        == 422
    )
    assert (
        client.post(
            API,
            json={"department_id": department.id, "name": "Tape", "price_control": "cheap"},
            headers=admin_headers,
        ).status_code
        == 422
    )
    for name, group in (("Masking tape", "Stationery"), ("Duct tape", "Repair"), ("Pen", None)):
        client.post(
            API,
            json={"department_id": department.id, "name": name, "material_group": group},
            headers=admin_headers,
        )
    found = client.get(API, params={"q": "TAPE"}, headers=admin_headers).json()
    assert [m["name"] for m in found["items"]] == ["Duct tape", "Masking tape"]
    grouped = client.get(API, params={"material_group": "stationery"}, headers=admin_headers)
    assert [m["name"] for m in grouped.json()["items"]] == ["Masking tape"]
    loose = client.get(API, params={"ungrouped": True}, headers=admin_headers).json()
    assert [m["name"] for m in loose["items"]] == ["Pen"]
    page = client.get(API, params={"limit": 1, "offset": 1}, headers=admin_headers).json()
    assert page["total"] == 3 and [m["name"] for m in page["items"]] == ["Masking tape"]


def test_changes_are_in_the_activity_log(
    client: TestClient, db: Session, admin_headers: dict, department: Department, store: Store
) -> None:
    created = client.post(
        API, json={"department_id": department.id, "name": "Mop"}, headers=admin_headers
    ).json()
    client.patch(f"{API}/{created['id']}", json={"unit": "Each"}, headers=admin_headers)
    rows = db.scalars(
        select(AuditLog).where(
            AuditLog.entity_type == "store_materials", AuditLog.entity_id == created["id"]
        )
    ).all()
    assert [row.action for row in rows] == ["create", "update"]
    log = client.get(
        "/api/v1/audit-log", params={"entity_type": "store_materials"}, headers=admin_headers
    ).json()
    assert any("store material" in entry["summary"] for entry in log["items"])


def test_a_user_without_a_department_sees_no_store(
    client: TestClient, db: Session, admin_headers: dict, department: Department, store: Store
) -> None:
    client.post(API, json={"department_id": department.id, "name": "Soap"}, headers=admin_headers)
    loner = make_user(db, "loner", Role.STAFF)
    assert client.get(API, headers=auth_headers(client, loner)).json()["total"] == 0
    assert client.get(STORES, headers=auth_headers(client, loner)).json() == []


def test_a_department_with_several_stores_needs_the_store(
    client: TestClient, db: Session, admin_headers: dict, department: Department, store: Store
) -> None:
    db.add(Store(name="Radiology Spares", code="STR-RAD-2", department=department))
    db.commit()
    refused = client.post(
        API, json={"department_id": department.id, "name": "Film"}, headers=admin_headers
    )
    assert refused.status_code == 422 and refused.json()["detail"][0]["loc"] == [
        "body",
        "store_id",
    ]
    assert client.post(API, json={"name": "Film"}, headers=admin_headers).status_code == 422


def test_stores_are_listed_by_scope_and_managed_by_admins(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    manager_headers: dict,
    staff_headers: dict,
    department: Department,
    store: Store,
) -> None:
    hvac = other_store(db)
    assert client.get(STORES).status_code == 401
    assert [s["name"] for s in client.get(STORES, headers=staff_headers).json()] == [
        "Radiology Store"
    ]
    assert [s["name"] for s in client.get(STORES, headers=admin_headers).json()] == [
        "HVAC Store",
        "Radiology Store",
    ]

    body = {"code": "STR-NEW", "name": "Linen Store", "department_id": department.id}
    assert client.post(STORES, json=body, headers=manager_headers).status_code == 403
    created = client.post(STORES, json=body, headers=admin_headers)
    assert created.status_code == 201 and created.json()["department_name"] == "Radiology"
    assert client.post(STORES, json=body, headers=admin_headers).status_code == 409
    assert (
        client.post(STORES, json={**body, "department_id": 999999, "code": "X", "name": "Y"},
                    headers=admin_headers).status_code
        == 422
    )  # fmt: skip

    # Moving a store takes its catalogue along; retiring hides it, deletes nothing.
    material = client.post(
        API, json={"store_id": hvac.id, "name": "Refrigerant R-410A"}, headers=admin_headers
    ).json()
    moved = client.patch(
        f"{STORES}/{hvac.id}", json={"department_id": department.id}, headers=admin_headers
    )
    assert moved.status_code == 200 and moved.json()["department_id"] == department.id
    assert client.get(f"{API}/{material['id']}", headers=staff_headers).status_code == 200
    assert (
        client.patch(f"{STORES}/{hvac.id}", json={"is_active": False}, headers=manager_headers)
    ).status_code == 403
    client.patch(f"{STORES}/{hvac.id}", json={"is_active": False}, headers=admin_headers)
    names = [s["name"] for s in client.get(STORES, headers=admin_headers).json()]
    assert "HVAC Store" not in names
    every = client.get(STORES, params={"include_inactive": True}, headers=admin_headers).json()
    assert "HVAC Store" in [s["name"] for s in every]
