"""Admin management of categories, custom fields, departments and locations."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import AuditLog, Category, CategoryField, Department, Item
from app.models.enums import FieldType
from app.services.reference import key_from_label
from tests.test_items import create

API = "/api/v1"


def call(client: TestClient, method: str, path: str, headers: dict, body: Any = None, expect=200):
    response = client.request(method, f"{API}{path}", json=body, headers=headers)
    assert response.status_code == expect, response.text
    return response.json() if response.content else None


@pytest.fixture
def category(client: TestClient, admin_headers: dict) -> dict:
    return call(
        client,
        "POST",
        "/categories",
        admin_headers,
        {"name": "IT & Electronics", "code": "ite", "description": " Computers "},
        201,
    )


def add_field(client: TestClient, headers: dict, category: dict, expect=201, **body: Any) -> dict:
    payload = {"label": "Screen size", "field_type": "number", **body}
    return call(client, "POST", f"/categories/{category['id']}/fields", headers, payload, expect)


def register(client, headers, category: dict, department: Department, **custom: Any) -> dict:
    return create(
        client,
        headers,
        {
            "category_id": category["id"],
            "department_id": department.id,
            "name": "Thing",
            "custom_fields": custom,
        },
    )


def categories(client: TestClient, headers: dict, **params: Any) -> list[dict]:
    return client.get(f"{API}/categories", params=params, headers=headers).json()


# --- permission boundary --------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/categories", {"name": "X", "code": "XX"}),
        ("PATCH", "/categories/1", {"name": "X"}),
        ("POST", "/categories/1/fields", {"label": "X", "field_type": "text"}),
        ("PUT", "/categories/1/fields/order", {"field_ids": [1]}),
        ("PATCH", "/category-fields/1", {"label": "X"}),
        ("GET", "/category-fields/1/usage", None),
        ("POST", "/departments", {"name": "X", "code": "XX"}),
        ("PATCH", "/departments/1", {"name": "X"}),
        ("POST", "/locations", {"department_id": 1, "block": "A", "floor": "1"}),
        ("PATCH", "/locations/1", {"block": "A"}),
    ],
)
def test_staff_cannot_manage_reference_data(
    client: TestClient, staff_headers: dict, method: str, path: str, body: dict | None
) -> None:
    response = client.request(method, f"{API}{path}", json=body, headers=staff_headers)
    assert response.status_code == 403
    assert "reference:manage" in response.json()["detail"]


# --- categories ------------------------------------------------------------------------


def test_create_and_edit_category(client: TestClient, admin_headers: dict, category: dict) -> None:
    assert category["code"] == "ITE"  # upper-cased
    assert category["description"] == "Computers"
    assert category["item_count"] == 0 and category["code_locked"] is False

    edited = call(
        client,
        "PATCH",
        f"/categories/{category['id']}",
        admin_headers,
        {"name": "IT Equipment", "code": "itx", "description": ""},
    )
    assert (edited["name"], edited["code"], edited["description"]) == ("IT Equipment", "ITX", None)


@pytest.mark.parametrize("code", ["I", "TOOLONGX", "IT-E", "IT E", ""])
def test_category_code_format(client: TestClient, admin_headers: dict, code: str) -> None:
    call(client, "POST", "/categories", admin_headers, {"name": "X", "code": code}, 422)


def test_duplicate_category_name_or_code_is_a_conflict(
    client: TestClient, admin_headers: dict, category: dict
) -> None:
    call(client, "POST", "/categories", admin_headers, {"name": "Other", "code": "ITE"}, 409)
    call(
        client,
        "POST",
        "/categories",
        admin_headers,
        {"name": "IT & Electronics", "code": "X1"},
        409,
    )
    other = call(
        client, "POST", "/categories", admin_headers, {"name": "Other", "code": "OTH"}, 201
    )
    call(client, "PATCH", f"/categories/{other['id']}", admin_headers, {"code": "ITE"}, 409)


def test_category_code_is_locked_once_items_exist(
    client: TestClient, admin_headers: dict, category: dict, department: Department
) -> None:
    item = register(client, admin_headers, category, department)
    assert item["asset_id"].startswith("PIMS-ITE-")

    listed = categories(client, admin_headers)[0]
    assert listed["item_count"] == 1 and listed["code_locked"] is True

    url = f"/categories/{category['id']}"
    refused = client.patch(f"{API}{url}", json={"code": "NEW"}, headers=admin_headers)
    assert refused.status_code == 409 and "1 item(s)" in refused.json()["detail"]
    # Everything else is still editable, and re-sending the same code is fine.
    edited = call(client, "PATCH", url, admin_headers, {"name": "Renamed", "code": "ITE"})
    assert edited["name"] == "Renamed"

    # Still locked after the item is deleted: its asset id lives on.
    client.delete(f"{API}/items/{item['id']}", headers=admin_headers)
    call(client, "PATCH", url, admin_headers, {"code": "NEW"}, 409)


def test_deactivated_category_is_hidden_from_forms_but_items_keep_it(
    client: TestClient,
    admin_headers: dict,
    staff_headers: dict,
    category: dict,
    department: Department,
) -> None:
    item = register(client, staff_headers, category, department)
    call(client, "PATCH", f"/categories/{category['id']}", admin_headers, {"is_active": False})

    assert categories(client, staff_headers) == []
    assert [c["is_active"] for c in categories(client, admin_headers, include_inactive=True)] == [
        False
    ]
    # No new items in it...
    refused = client.post(
        f"{API}/items",
        json={"category_id": category["id"], "department_id": department.id, "name": "New"},
        headers=staff_headers,
    )
    assert refused.status_code == 422
    # ...existing ones are untouched.
    kept = client.get(f"{API}/items/{item['id']}", headers=staff_headers).json()
    assert kept["category"]["id"] == category["id"]

    call(client, "PATCH", f"/categories/{category['id']}", admin_headers, {"is_active": True})
    assert len(categories(client, staff_headers)) == 1


# --- fields ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "key"),
    [
        ("Screen size (inches)", "screen_size_inches"),
        ("  RAM  ", "ram"),
        ("AMC/CMC vendor", "amc_cmc_vendor"),
        ("2nd battery", "f_2nd_battery"),
        ("???", "field"),
        ("Très long " * 10, ("tr_s_long_" * 10)[:50].rstrip("_")),
    ],
)
def test_key_is_generated_from_the_label(label: str, key: str) -> None:
    assert key_from_label(label) == key


def test_add_fields_with_generated_and_explicit_keys(
    client: TestClient, admin_headers: dict, category: dict
) -> None:
    first = add_field(
        client,
        admin_headers,
        category,
        label="Screen size (inches)",
        ai_extractable=True,
        help_text=" Diagonal, in inches ",
    )
    assert first["key"] == "screen_size_inches"
    assert first["help_text"] == "Diagonal, in inches" and first["ai_extractable"] is True
    assert first["is_active"] is True and first["options"] is None

    # Same label again: the generated key is made unique.
    assert add_field(client, admin_headers, category, label="Screen size (inches)")["key"] == (
        "screen_size_inches_2"
    )
    explicit = add_field(
        client,
        admin_headers,
        category,
        label="Operating system",
        key="os",
        field_type="select",
        options=[" Windows ", "Linux", "Windows", ""],
    )
    assert explicit["key"] == "os" and explicit["options"] == ["Windows", "Linux"]
    add_field(client, admin_headers, category, label="OS again", key="os", expect=409)

    # New fields go to the end.
    keys = [f["key"] for f in categories(client, admin_headers)[0]["fields"]]
    assert keys == ["screen_size_inches", "screen_size_inches_2", "os"]


@pytest.mark.parametrize(
    "body",
    [
        {"field_type": "select"},  # no options
        {"field_type": "select", "options": [" ", ""]},
        {"field_type": "colour"},
        {"label": " "},
        {"key": "Bad Key"},
        {"key": "1abc"},
    ],
)
def test_invalid_fields_are_rejected(
    client: TestClient, admin_headers: dict, category: dict, body: dict
) -> None:
    add_field(client, admin_headers, category, expect=422, **body)


def test_edit_field_but_never_its_key(
    client: TestClient, admin_headers: dict, category: dict
) -> None:
    field = add_field(client, admin_headers, category)
    url = f"/category-fields/{field['id']}"
    edited = call(
        client,
        "PATCH",
        url,
        admin_headers,
        {"label": "Display size", "is_required": True, "help_text": "In inches"},
    )
    assert (edited["label"], edited["is_required"], edited["help_text"]) == (
        "Display size",
        True,
        "In inches",
    )
    assert edited["key"] == "screen_size"  # unchanged by the new label
    call(client, "PATCH", url, admin_headers, {"key": "display_size"}, 422)
    # Options given to a non-select field are dropped, not stored.
    assert call(client, "PATCH", url, admin_headers, {"options": ["a"]})["options"] is None


def test_reorder_fields(client: TestClient, admin_headers: dict, category: dict) -> None:
    a, b, c = (add_field(client, admin_headers, category, label=label) for label in "ABC")
    url = f"/categories/{category['id']}/fields/order"

    reordered = call(client, "PUT", url, admin_headers, {"field_ids": [c["id"], a["id"], b["id"]]})
    assert [f["label"] for f in reordered] == ["C", "A", "B"]
    assert [f["label"] for f in categories(client, admin_headers)[0]["fields"]] == ["C", "A", "B"]

    for bad in (
        [a["id"], b["id"]],
        [a["id"], a["id"], b["id"], c["id"]],
        [a["id"], b["id"], 999999],
    ):
        call(client, "PUT", url, admin_headers, {"field_ids": bad}, 422)


def test_deactivated_field_is_hidden_from_forms_but_its_data_is_kept(
    client: TestClient,
    admin_headers: dict,
    staff_headers: dict,
    category: dict,
    department: Department,
) -> None:
    field = add_field(client, admin_headers, category, is_required=True)
    item = register(client, staff_headers, category, department, screen_size=24)

    call(client, "PATCH", f"/category-fields/{field['id']}", admin_headers, {"is_active": False})

    assert categories(client, staff_headers)[0]["fields"] == []  # gone from forms
    admin_view = categories(client, admin_headers, include_inactive=True)[0]["fields"]
    assert [(f["key"], f["is_active"]) for f in admin_view] == [("screen_size", False)]

    # The stored value is still there...
    url = f"{API}/items/{item['id']}"
    assert client.get(url, headers=staff_headers).json()["custom_fields"] == {"screen_size": 24}
    # ...survives an edit that re-sends it, and the field is no longer required.
    edited = client.patch(url, json={"custom_fields": {"screen_size": 24}}, headers=staff_headers)
    assert edited.status_code == 200 and edited.json()["custom_fields"] == {"screen_size": 24}
    register(client, staff_headers, category, department)  # new item without it: fine

    call(client, "PATCH", f"/category-fields/{field['id']}", admin_headers, {"is_active": True})
    assert len(categories(client, staff_headers)[0]["fields"]) == 1


# --- changing a field's type ---------------------------------------------------------------------


def test_type_change_is_free_while_no_item_has_a_value(
    client: TestClient, admin_headers: dict, category: dict, department: Department
) -> None:
    field = add_field(client, admin_headers, category)
    register(client, admin_headers, category, department)  # item exists, but no value
    usage = call(client, "GET", f"/category-fields/{field['id']}/usage", admin_headers)
    assert usage == {"items_with_value": 0, "values": []}
    changed = call(
        client, "PATCH", f"/category-fields/{field['id']}", admin_headers, {"field_type": "text"}
    )
    assert changed["field_type"] == "text"


def test_type_change_with_values_needs_confirmation_showing_the_count(
    client: TestClient, db: Session, admin_headers: dict, category: dict, department: Department
) -> None:
    field = add_field(client, admin_headers, category, label="RAM", field_type="text")
    items = [
        register(client, admin_headers, category, department, ram=v) for v in ("16", "16", "8.5")
    ]
    url = f"/category-fields/{field['id']}"

    usage = call(client, "GET", f"{url}/usage", admin_headers)
    assert usage["items_with_value"] == 3
    assert usage["values"][0] == {"value": "16", "items": 2}

    unconfirmed = client.patch(f"{API}{url}", json={"field_type": "number"}, headers=admin_headers)
    assert unconfirmed.status_code == 409
    assert "3 item(s)" in unconfirmed.json()["detail"]
    assert "confirm_conversion" in unconfirmed.json()["detail"]
    assert db.get(CategoryField, field["id"]).field_type == FieldType.TEXT  # nothing changed
    assert db.get(Item, items[0]["id"]).custom_fields == {"ram": "16"}

    confirmed = call(
        client, "PATCH", url, admin_headers, {"field_type": "number", "confirm_conversion": True}
    )
    assert confirmed["field_type"] == "number"
    values = [db.get(Item, i["id"]).custom_fields["ram"] for i in items]
    assert values == [16, 16, 8.5] and isinstance(values[0], int)

    # The converted items are valid under the new type, and each conversion was audited.
    ok = client.patch(
        f"{API}/items/{items[0]['id']}", json={"custom_fields": {"ram": 32}}, headers=admin_headers
    )
    assert ok.status_code == 200
    audit = db.query(AuditLog).filter_by(entity_type="items", entity_id=items[2]["id"]).all()
    assert audit[-1].before == {"custom_fields": {"ram": "8.5"}}
    assert audit[-1].after == {"custom_fields": {"ram": 8.5}}


def test_type_change_is_blocked_when_a_value_cannot_be_converted(
    client: TestClient, db: Session, admin_headers: dict, category: dict, department: Department
) -> None:
    field = add_field(client, admin_headers, category, label="RAM", field_type="text")
    good = register(client, admin_headers, category, department, ram="16")
    bad = register(client, admin_headers, category, department, ram="16 GB")

    response = client.patch(
        f"{API}/category-fields/{field['id']}",
        json={"field_type": "number", "confirm_conversion": True},  # confirming does not help
        headers=admin_headers,
    )
    assert response.status_code == 409
    assert "1 of 2 item(s)" in response.json()["detail"] and "'16 GB'" in response.json()["detail"]
    # All or nothing: the convertible item was not touched either.
    assert db.get(CategoryField, field["id"]).field_type == FieldType.TEXT
    assert db.get(Item, good["id"]).custom_fields == {"ram": "16"}
    assert db.get(Item, bad["id"]).custom_fields == {"ram": "16 GB"}


@pytest.mark.parametrize(
    ("from_type", "value", "to_type", "options", "expected"),
    [
        ("number", 24, "text", None, "24"),
        ("boolean", True, "text", None, "Yes"),
        ("text", "2024-03-01", "date", None, "2024-03-01"),
        ("text", "yes", "boolean", None, True),
        ("text", "linux", "select", ["Windows", "Linux"], "Linux"),
        ("text", "March 2024", "date", None, None),
        ("text", "maybe", "boolean", None, None),
        ("number", 1, "boolean", None, None),
        ("text", "BSD", "select", ["Windows", "Linux"], None),
        ("date", "2024-03-01", "number", None, None),
    ],
)
def test_conversions(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    category: dict,
    department: Department,
    from_type: str,
    value: Any,
    to_type: str,
    options: list[str] | None,
    expected: Any,
) -> None:
    field = add_field(client, admin_headers, category, label="F", field_type=from_type)
    item = register(client, admin_headers, category, department, f=value)
    response = client.patch(
        f"{API}/category-fields/{field['id']}",
        json={"field_type": to_type, "options": options, "confirm_conversion": True},
        headers=admin_headers,
    )
    stored = db.get(Item, item["id"]).custom_fields["f"]
    if expected is None:
        assert response.status_code == 409 and stored == value
    else:
        assert response.status_code == 200, response.text
        assert stored == expected and type(stored) is type(expected)


def test_select_option_in_use_cannot_be_removed(
    client: TestClient, admin_headers: dict, category: dict, department: Department
) -> None:
    field = add_field(
        client,
        admin_headers,
        category,
        label="Fuel",
        field_type="select",
        options=["petrol", "diesel", "cng"],
    )
    register(client, admin_headers, category, department, fuel="cng")
    url = f"/category-fields/{field['id']}"

    refused = client.patch(
        f"{API}{url}",
        json={"options": ["petrol", "diesel"], "confirm_conversion": True},
        headers=admin_headers,
    )
    assert refused.status_code == 409 and "'cng'" in refused.json()["detail"]

    # Adding options, or removing one nobody uses, needs no confirmation.
    assert (
        call(
            client, "PATCH", url, admin_headers, {"options": ["petrol", "diesel", "cng", "hybrid"]}
        )["options"][-1]
        == "hybrid"
    )
    # Removing an unused one touches no values but still asks, since items hold values.
    call(client, "PATCH", url, admin_headers, {"options": ["cng", "hybrid"]}, 409)
    kept = call(
        client,
        "PATCH",
        url,
        admin_headers,
        {"options": ["cng", "hybrid"], "confirm_conversion": True},
    )
    assert kept["options"] == ["cng", "hybrid"]


def test_help_text_reaches_the_ai_prompt(db: Session) -> None:
    from app.ai.prompt import field_specs

    category = Category(name="X", code="XX")
    category.fields = [
        CategoryField(
            key="size",
            label="Size",
            help_text="Diagonal in inches",
            field_type=FieldType.NUMBER,
            ai_extractable=True,
            is_active=True,
        )
    ]
    assert field_specs(category)[-1].description == "Size (Diagonal in inches)"


# --- departments and locations ---------------------------------------------------


def test_manage_departments(
    client: TestClient, admin_headers: dict, staff_headers: dict, department: Department
) -> None:
    created = call(
        client, "POST", "/departments", admin_headers, {"name": "Oncology", "code": "onc"}, 201
    )
    assert created == {
        "id": created["id"],
        "name": "Oncology",
        "code": "ONC",
        "hospital_component": None,
        "is_active": True,
    }
    call(client, "POST", "/departments", admin_headers, {"name": "Oncology 2", "code": "ONC"}, 409)
    call(client, "POST", "/departments", admin_headers, {"name": "", "code": "X1"}, 422)

    url = f"/departments/{created['id']}"
    assert call(client, "PATCH", url, admin_headers, {"name": "Clinical Oncology"})["name"] == (
        "Clinical Oncology"
    )
    call(client, "PATCH", url, admin_headers, {"code": department.code}, 409)
    call(client, "PATCH", url, admin_headers, {"name": None}, 422)

    call(client, "PATCH", url, admin_headers, {"is_active": False})
    visible = [d["code"] for d in client.get(f"{API}/departments", headers=staff_headers).json()]
    assert visible == ["RAD"]
    everything = client.get(
        f"{API}/departments", params={"include_inactive": True}, headers=admin_headers
    ).json()
    assert {d["code"]: d["is_active"] for d in everything} == {"ONC": False, "RAD": True}


def test_manage_locations(
    client: TestClient, admin_headers: dict, staff_headers: dict, department: Department
) -> None:
    body = {"department_id": department.id, "block": " Block A ", "floor": "1", "room": "X-Ray 1"}
    location = call(client, "POST", "/locations", admin_headers, body, 201)
    assert (location["block"], location["room"]) == ("Block A", "X-Ray 1")
    call(client, "POST", "/locations", admin_headers, body, 409)  # exact duplicate
    corridor = call(client, "POST", "/locations", admin_headers, {**body, "room": ""}, 201)
    assert corridor["room"] is None
    call(client, "POST", "/locations", admin_headers, {**body, "room": None}, 409)
    call(client, "POST", "/locations", admin_headers, {**body, "department_id": 999999}, 404)
    call(client, "POST", "/locations", admin_headers, {**body, "floor": " "}, 422)

    url = f"/locations/{location['id']}"
    assert call(client, "PATCH", url, admin_headers, {"room": "X-Ray 2"})["room"] == "X-Ray 2"
    call(client, "PATCH", url, admin_headers, {"room": None}, 409)  # would duplicate the corridor
    call(client, "PATCH", url, admin_headers, {"department_id": 5}, 422)  # stays in its department
    call(client, "PATCH", url, admin_headers, {"block": None}, 422)

    call(client, "PATCH", url, admin_headers, {"is_active": False})
    params = {"department_id": department.id}
    active = client.get(f"{API}/locations", params=params, headers=staff_headers).json()
    assert [loc["id"] for loc in active] == [corridor["id"]]
    everything = client.get(
        f"{API}/locations", params={**params, "include_inactive": True}, headers=admin_headers
    ).json()
    assert len(everything) == 2


def test_reference_changes_are_audited(
    client: TestClient, db: Session, admin: Any, admin_headers: dict, category: dict
) -> None:
    field = add_field(client, admin_headers, category)
    call(client, "PATCH", f"/category-fields/{field['id']}", admin_headers, {"is_active": False})
    rows = db.query(AuditLog).filter_by(entity_type="category_fields", entity_id=field["id"]).all()
    assert [(r.action, r.user_id) for r in rows] == [("create", admin.id), ("update", admin.id)]
    assert rows[1].after == {"is_active": False}


def test_hospital_wide_item_counts_are_for_those_who_manage_categories(
    client: TestClient,
    admin_headers: dict,
    staff_headers: dict,
    category: dict,
    department: Department,
) -> None:
    register(client, admin_headers, category, department)
    seen_by_admin = categories(client, admin_headers)[0]
    seen_by_staff = categories(client, staff_headers)[0]
    assert seen_by_admin["item_count"] == 1
    assert seen_by_staff["item_count"] == 0 and seen_by_staff["code_locked"] is True
