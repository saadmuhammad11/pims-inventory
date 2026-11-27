"""Managed lists: item names, manufacturers, suppliers, funding sources and
hospital components."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Category, Department, Item, ListValue
from app.models.enums import ListKind
from app.services import lists

API = "/api/v1"


def add(db: Session, kind: ListKind, value: str, **extra: object) -> ListValue:
    entry = ListValue(kind=kind, value=value, **extra)
    db.add(entry)
    db.commit()
    return entry


def test_reading_is_for_everyone_changing_for_administrators(
    client: TestClient, admin_headers: dict, staff_headers: dict, manager_headers: dict
) -> None:
    body = {"value": "Haier", "code": "MFR-01", "details": "Air conditioners"}
    for headers in (staff_headers, manager_headers):
        assert (
            client.post(f"{API}/lists/manufacturer", json=body, headers=headers).status_code == 403
        )
    created = client.post(f"{API}/lists/manufacturer", json=body, headers=admin_headers)
    assert created.status_code == 201, created.text
    assert created.json()["value"] == "Haier" and created.json()["kind"] == "manufacturer"

    listed = client.get(f"{API}/lists/manufacturer", headers=staff_headers)
    assert [entry["value"] for entry in listed.json()] == ["Haier"]
    assert client.get(f"{API}/lists/manufacturer").status_code == 401
    assert client.get(f"{API}/lists/colours", headers=staff_headers).status_code == 422
    assert (
        client.get(f"{API}/lists/manufacturer/unlisted", headers=staff_headers).status_code == 403
    )


def test_one_spelling_per_list(client: TestClient, admin_headers: dict) -> None:
    url = f"{API}/lists/manufacturer"
    assert client.post(url, json={"value": "HP"}, headers=admin_headers).status_code == 201
    again = client.post(url, json={"value": "  hp "}, headers=admin_headers)
    assert again.status_code == 409
    # The same text is fine on another list.
    assert (
        client.post(
            f"{API}/lists/supplier", json={"value": "HP"}, headers=admin_headers
        ).status_code
        == 201
    )


def test_retire_and_rename_change_no_item(
    client: TestClient, admin_headers: dict, db: Session
) -> None:
    entry = add(db, ListKind.FUNDING_SOURCE, "PSDP")
    url = f"{API}/lists/funding_source/{entry.id}"
    renamed = client.patch(url, json={"value": "Federal PSDP"}, headers=admin_headers)
    assert renamed.status_code == 200 and renamed.json()["value"] == "Federal PSDP"
    retired = client.patch(url, json={"is_active": False}, headers=admin_headers)
    assert retired.json()["is_active"] is False
    assert client.get(f"{API}/lists/funding_source", headers=admin_headers).json() == []
    everything = client.get(
        f"{API}/lists/funding_source", params={"include_inactive": True}, headers=admin_headers
    ).json()
    assert [entry["value"] for entry in everything] == ["Federal PSDP"]
    # Asked under another list's name: not found.
    assert (
        client.patch(f"{API}/lists/supplier/{entry.id}", json={}, headers=admin_headers).status_code
        == 404
    )
    assert client.patch(url, json={"value": None}, headers=admin_headers).status_code == 422


def test_item_names_can_belong_to_a_category(
    client: TestClient, admin_headers: dict, staff_headers: dict, db: Session
) -> None:
    hvac = Category(name="HVAC", code="HVC")
    ite = Category(name="IT", code="ITE")
    db.add_all([hvac, ite])
    db.commit()
    url = f"{API}/lists/item_name"
    for value, category in (("Split AC", hvac), ("Laptop", ite), ("Cupboard", None)):
        body = {"value": value, "category_id": category.id if category else None}
        assert client.post(url, json=body, headers=admin_headers).status_code == 201
    names = client.get(url, params={"category_id": hvac.id}, headers=staff_headers).json()
    assert [entry["value"] for entry in names] == ["Cupboard", "Split AC"]
    # Only item names have a category.
    refused = client.post(
        f"{API}/lists/manufacturer",
        json={"value": "Gree", "category_id": hvac.id},
        headers=admin_headers,
    )
    assert refused.status_code == 422


def test_typed_values_are_saved_in_the_lists_spelling(db: Session) -> None:
    add(db, ListKind.MANUFACTURER, "HP")
    add(db, ListKind.ITEM_NAME, "Air Conditioner - Wall Mounted Split", aliases="Split AC, Wall AC")
    add(db, ListKind.ITEM_NAME, "Air Conditioner - Window Type", aliases="Window AC, Wall AC")
    add(db, ListKind.SUPPLIER, "Old Vendor", is_active=False)
    matcher = lists.Matcher(db)
    assert matcher.canonical(ListKind.MANUFACTURER, " hp ") == "HP"
    assert matcher.canonical(ListKind.MANUFACTURER, "Dell") == "Dell"  # "Other": kept
    assert matcher.canonical(ListKind.ITEM_NAME, "split  ac") == (
        "Air Conditioner - Wall Mounted Split"
    )
    # An alias two values share decides nothing.
    assert matcher.canonical(ListKind.ITEM_NAME, "Wall AC") == "Wall AC"
    # A retired value no longer rewrites anything.
    assert matcher.canonical(ListKind.SUPPLIER, "old vendor") == "old vendor"


def test_items_and_departments_use_the_lists(
    client: TestClient, admin_headers: dict, db: Session, department: Department
) -> None:
    category = Category(name="IT", code="ITE")
    db.add(category)
    db.commit()
    add(db, ListKind.MANUFACTURER, "Hewlett Packard", aliases="HP")
    add(db, ListKind.FUNDING_SOURCE, "Hospital Budget (M&R)")
    add(db, ListKind.HOSPITAL_COMPONENT, "Children Hospital")
    created = client.post(
        f"{API}/items",
        json={
            "category_id": category.id,
            "department_id": department.id,
            "name": "Printer",
            "manufacturer": "hp",
            "funding_source": "hospital budget (m&r)",
            "supplier": "A new firm",
        },
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    item = created.json()
    assert item["manufacturer"] == "Hewlett Packard"
    assert item["funding_source"] == "Hospital Budget (M&R)"
    assert item["supplier"] == "A new firm"
    updated = client.patch(
        f"{API}/items/{item['id']}",
        json={"manufacturer": "HEWLETT  PACKARD"},
        headers=admin_headers,
    )
    assert updated.json()["manufacturer"] == "Hewlett Packard"

    unlisted = client.get(f"{API}/lists/supplier/unlisted", headers=admin_headers).json()
    assert unlisted == [{"value": "A new firm", "items": 1}]
    assert client.get(f"{API}/lists/manufacturer/unlisted", headers=admin_headers).json() == []

    made = client.post(
        f"{API}/departments",
        json={"name": "Children OPD", "code": "D-CH-01", "hospital_component": "children hospital"},
        headers=admin_headers,
    )
    assert made.status_code == 201, made.text
    assert made.json()["hospital_component"] == "Children Hospital"
    cleared = client.patch(
        f"{API}/departments/{made.json()['id']}",
        json={"hospital_component": None},
        headers=admin_headers,
    )
    assert cleared.status_code == 200 and cleared.json()["hospital_component"] is None
    assert db.get(Item, item["id"]) is not None
