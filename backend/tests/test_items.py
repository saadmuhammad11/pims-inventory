import io
import re
import threading
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from app.core import clock
from app.models import (
    AssetCounter,
    AuditLog,
    Category,
    CategoryField,
    Department,
    Item,
    Location,
    StatusHistory,
    User,
)
from app.models.enums import FieldType, Role
from app.services import exports
from app.services.asset_id import next_asset_id
from app.storage.local import LocalStorage
from tests.conftest import auth_headers, make_user

API = "/api/v1"
YEAR = clock.today().year  # the hospital's year, as asset ids use


@pytest.fixture
def category(db: Session) -> Category:
    category = Category(name="IT & Electronics", code="ITE")
    db.add(category)
    db.flush()
    db.add_all(
        [
            CategoryField(category_id=category.id, key="processor", label="Processor",
                          field_type=FieldType.TEXT, display_order=1),
            CategoryField(category_id=category.id, key="ram", label="RAM (GB)",
                          field_type=FieldType.NUMBER, display_order=2),
            CategoryField(category_id=category.id, key="os", label="OS",
                          field_type=FieldType.SELECT, options=["windows", "linux"],
                          display_order=3),
            CategoryField(category_id=category.id, key="purchased_on", label="Purchased on",
                          field_type=FieldType.DATE, display_order=4),
            CategoryField(category_id=category.id, key="networked", label="Networked",
                          field_type=FieldType.BOOLEAN, display_order=5),
            CategoryField(category_id=category.id, key="asset_tag", label="Old asset tag",
                          field_type=FieldType.TEXT, is_required=True, display_order=6),
            CategoryField(category_id=category.id, key="retired", label="Retired field",
                          field_type=FieldType.NUMBER, is_active=False, display_order=7),
        ]
    )  # fmt: skip
    db.commit()
    return category


@pytest.fixture
def location(db: Session, department: Department) -> Location:
    location = Location(department_id=department.id, block="A", floor="1", room="101")
    db.add(location)
    db.commit()
    return location


@pytest.fixture
def payload(category: Category, department: Department) -> dict:
    return {
        "category_id": category.id,
        "department_id": department.id,
        "name": "Dell OptiPlex 7010",
        "manufacturer": "Dell",
        "model": "OptiPlex 7010",
        "serial_number": "SN-12345",
        "custom_fields": {"asset_tag": "OLD-1"},
    }


def create(client: TestClient, headers: dict, payload: dict, **overrides: object) -> dict:
    response = client.post(f"{API}/items", json={**payload, **overrides}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def jpeg_bytes(size: tuple[int, int] = (640, 480), *, orientation: int | None = None) -> bytes:
    image = Image.new("RGB", size, "red")
    exif = Image.Exif()
    exif[0x0110] = "SecretPhone"  # camera model
    if orientation:
        exif[0x0112] = orientation
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


def upload(client: TestClient, headers: dict, *files: bytes, **form: object) -> list[dict]:
    response = client.post(
        f"{API}/photos",
        files=[("files", (f"photo{i}.jpg", data, "image/jpeg")) for i, data in enumerate(files)],
        data=form,
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


# --- create -------------------------------------------------------------------


def test_create_item_generates_asset_id_and_history(
    client: TestClient, db: Session, staff: User, staff_headers: dict, payload: dict
) -> None:
    item = create(client, staff_headers, payload)

    assert item["asset_id"] == f"PIMS-ITE-{YEAR}-000001"
    assert item["status"] == "in_use"
    assert item["created_by"]["id"] == staff.id
    assert item["can_edit"] is True
    assert item["repair_count"] == 0
    assert item["duplicate_warnings"] == []
    assert create(client, staff_headers, payload, serial_number="SN-2")["asset_id"].endswith(
        "000002"
    )

    history = db.scalars(select(StatusHistory).where(StatusHistory.item_id == item["id"])).all()
    assert [(h.old_status, h.new_status, h.changed_by_id) for h in history] == [
        (None, "in_use", staff.id)
    ]
    audit = db.scalar(
        select(AuditLog).where(AuditLog.entity_type == "items", AuditLog.entity_id == item["id"])
    )
    assert audit.action == "create" and audit.user_id == staff.id


def test_asset_numbering_is_per_category_and_year(db: Session) -> None:
    assert next_asset_id(db, "med", year=2026) == "PIMS-MED-2026-000001"
    assert next_asset_id(db, "MED", year=2026) == "PIMS-MED-2026-000002"
    assert next_asset_id(db, "FUR", year=2026) == "PIMS-FUR-2026-000001"
    assert next_asset_id(db, "MED", year=2027) == "PIMS-MED-2027-000001"


def test_asset_ids_are_unique_under_concurrent_inserts(engine: Engine) -> None:
    code, per_thread, threads = "CONC", 25, 8
    results: list[str] = []
    errors: list[Exception] = []
    start = threading.Barrier(threads)

    def worker() -> None:
        try:
            start.wait()
            for _ in range(per_thread):
                with Session(engine) as session:
                    results.append(next_asset_id(session, code, year=2026))
                    session.commit()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    pool = [threading.Thread(target=worker) for _ in range(threads)]
    try:
        for thread in pool:
            thread.start()
        for thread in pool:
            thread.join()
        assert not errors
        assert len(results) == len(set(results)) == per_thread * threads
        # No gaps either: exactly 1..200 were issued.
        assert {int(r.rsplit("-", 1)[1]) for r in results} == set(range(1, len(results) + 1))
    finally:
        with Session(engine) as session:
            session.execute(delete(AssetCounter).where(AssetCounter.category_code == code))
            session.commit()


def test_failed_create_does_not_consume_an_asset_number(
    client: TestClient, staff_headers: dict, payload: dict
) -> None:
    bad = client.post(
        f"{API}/items", json={**payload, "department_id": 999999}, headers=staff_headers
    )
    assert bad.status_code == 422
    assert create(client, staff_headers, payload)["asset_id"].endswith("-000001")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("category_id", 999999),
        ("department_id", 999999),
        ("location_id", 999999),
        ("condition_rating", 0),
        ("condition_rating", 11),
        ("purchase_cost", -1),
        ("name", "   "),
        ("photo_ids", [999999]),
    ],
)
def test_create_rejects_invalid_values(
    client: TestClient, staff_headers: dict, payload: dict, field: str, value: object
) -> None:
    response = client.post(f"{API}/items", json={**payload, field: value}, headers=staff_headers)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][:2] == ["body", field]


# --- custom fields ------------------------------------------------------------


def test_valid_custom_fields_are_saved_and_blanks_dropped(
    client: TestClient, staff_headers: dict, payload: dict
) -> None:
    item = create(
        client,
        staff_headers,
        payload,
        custom_fields={
            "asset_tag": "  OLD-1 ",
            "processor": "",
            "ram": 16,
            "os": "linux",
            "purchased_on": "2024-03-01",
            "networked": True,
        },
    )
    assert item["custom_fields"] == {
        "asset_tag": "OLD-1",
        "ram": 16,
        "os": "linux",
        "purchased_on": "2024-03-01",
        "networked": True,
    }


@pytest.mark.parametrize(
    ("custom_fields", "bad_key"),
    [
        ({"processor": "i5"}, "asset_tag"),  # required field missing
        ({"asset_tag": ""}, "asset_tag"),  # required field blank
        ({"asset_tag": "x", "ram": "sixteen"}, "ram"),
        ({"asset_tag": "x", "ram": True}, "ram"),
        ({"asset_tag": "x", "os": "macos"}, "os"),
        ({"asset_tag": "x", "purchased_on": "01/03/2024"}, "purchased_on"),
        ({"asset_tag": "x", "purchased_on": "2024-02-30"}, "purchased_on"),
        ({"asset_tag": "x", "networked": "yes"}, "networked"),
        ({"asset_tag": "x", "processor": 5}, "processor"),
        ({"asset_tag": "x", "not_a_field": "x"}, "not_a_field"),
    ],
)
def test_invalid_custom_fields_are_rejected(
    client: TestClient, staff_headers: dict, payload: dict, custom_fields: dict, bad_key: str
) -> None:
    response = client.post(
        f"{API}/items", json={**payload, "custom_fields": custom_fields}, headers=staff_headers
    )
    assert response.status_code == 422
    assert [e["loc"] for e in response.json()["detail"]] == [["body", "custom_fields", bad_key]]


def test_all_custom_field_errors_are_reported_together(
    client: TestClient, staff_headers: dict, payload: dict
) -> None:
    response = client.post(
        f"{API}/items",
        json={**payload, "custom_fields": {"ram": "x", "os": "x"}},
        headers=staff_headers,
    )
    assert {e["loc"][-1] for e in response.json()["detail"]} == {"ram", "os", "asset_tag"}


# --- duplicates ---------------------------------------------------------------


def test_duplicate_serial_warns_but_does_not_block(
    client: TestClient, staff_headers: dict, payload: dict
) -> None:
    first = create(client, staff_headers, payload)
    second = create(client, staff_headers, payload, manufacturer="DELL", serial_number="sn-12345")

    assert second["id"] != first["id"]
    assert [d["asset_id"] for d in second["duplicate_warnings"]] == [first["asset_id"]]

    check = client.get(
        f"{API}/items/duplicate-check",
        params={"manufacturer": "dell", "serial_number": "SN-12345"},
        headers=staff_headers,
    ).json()
    assert {d["id"] for d in check} == {first["id"], second["id"]}


def test_other_manufacturer_or_missing_serial_is_not_a_duplicate(
    client: TestClient, staff_headers: dict, payload: dict
) -> None:
    create(client, staff_headers, payload)
    other_maker = create(client, staff_headers, payload, manufacturer="HP")
    no_serial = create(client, staff_headers, payload, serial_number=None)
    no_serial_again = create(client, staff_headers, payload, serial_number=None)
    assert other_maker["duplicate_warnings"] == []
    assert no_serial["duplicate_warnings"] == no_serial_again["duplicate_warnings"] == []


# --- list / search / filter ----------------------------------------------------


@pytest.fixture
def inventory(
    client: TestClient, db: Session, admin_headers: dict, payload: dict, location: Location
) -> dict[str, dict]:
    other_dept = Department(name="ICU", code="ICU")
    furniture = Category(name="Furniture", code="FUR")
    db.add_all([other_dept, furniture])
    db.commit()
    today = clock.today()
    return {
        "pc": create(client, admin_headers, payload, location_id=location.id, condition_rating=8,
                     warranty_expiry=str(today + timedelta(days=20))),
        "monitor": create(client, admin_headers, payload, name="Samsung Monitor",
                          manufacturer="Samsung", model="S24R350", serial_number="ZX-777",
                          condition_rating=3, status="under_repair",
                          warranty_expiry=str(today + timedelta(days=200))),
        "chair": create(client, admin_headers, payload, name="Office chair",
                        category_id=furniture.id, department_id=other_dept.id,
                        manufacturer="Interwood", model=None, serial_number=None,
                        condition_rating=None, status="in_store", custom_fields={},
                        warranty_expiry=str(today - timedelta(days=5))),
    }  # fmt: skip


def names(client: TestClient, headers: dict, **params: object) -> list[str]:
    response = client.get(f"{API}/items", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return sorted(item["name"] for item in response.json()["items"])


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("optiplex", ["Dell OptiPlex 7010"]),  # name / model, case-insensitive
        ("zx-77", ["Samsung Monitor"]),  # partial serial
        ("SAMSUNG", ["Samsung Monitor"]),  # manufacturer
        ("s24r", ["Samsung Monitor"]),  # model
        ("PIMS-FUR", ["Office chair"]),  # asset id
        ("dell 7010", ["Dell OptiPlex 7010"]),  # every word must match somewhere
        ("dell samsung", []),
        ("100%", []),  # wildcard characters are literal
        ("nothing-like-this", []),
    ],
)
def test_search(
    client: TestClient, admin_headers: dict, inventory: dict, query: str, expected: list[str]
) -> None:
    assert names(client, admin_headers, q=query) == expected


def test_filters(client: TestClient, admin_headers: dict, inventory: dict) -> None:
    pc, chair = inventory["pc"], inventory["chair"]
    h = admin_headers
    assert names(client, h, category_id=chair["category"]["id"]) == ["Office chair"]
    assert names(client, h, department_id=chair["department"]["id"]) == ["Office chair"]
    assert names(client, h, location_id=pc["location"]["id"]) == ["Dell OptiPlex 7010"]
    assert names(client, h, status="under_repair") == ["Samsung Monitor"]
    assert names(client, h, status=["under_repair", "in_store"]) == [
        "Office chair",
        "Samsung Monitor",
    ]
    assert names(client, h, condition_min=5) == ["Dell OptiPlex 7010"]
    assert names(client, h, condition_max=4) == ["Samsung Monitor"]
    assert names(client, h, condition_min=3, condition_max=8) == [
        "Dell OptiPlex 7010",
        "Samsung Monitor",
    ]
    # Expiring within 30 days: not the one 200 days out, not the already-expired one.
    assert names(client, h, warranty_expiring_days=30) == ["Dell OptiPlex 7010"]
    assert names(client, h, q="dell", status="in_store") == []
    assert names(client, h, has_location=True) == ["Dell OptiPlex 7010"]
    assert names(client, h, has_location=False) == ["Office chair", "Samsung Monitor"]


def test_unit_filter_and_label(
    client: TestClient, db: Session, admin_headers: dict, inventory: dict, location: Location
) -> None:
    location.unit = "Pharmacy"
    db.commit()
    assert names(client, admin_headers, unit="PHARMACY") == ["Dell OptiPlex 7010"]
    assert names(client, admin_headers, unit="Radiology") == []
    pc = client.get(f"{API}/items/{inventory['pc']['id']}", headers=admin_headers).json()
    assert pc["location"]["unit"] == "Pharmacy"
    assert exports.place_label(location) == "A, Pharmacy, Floor 1, 101"


def test_pagination_and_sorting(client: TestClient, admin_headers: dict, inventory: dict) -> None:
    def page(**params: object) -> dict:
        return client.get(f"{API}/items", params=params, headers=admin_headers).json()

    first = page(limit=2, sort="name")
    assert first["total"] == 3 and first["limit"] == 2 and first["offset"] == 0
    assert [i["name"] for i in first["items"]] == ["Dell OptiPlex 7010", "Office chair"]
    assert [i["name"] for i in page(limit=2, offset=2, sort="name")["items"]] == ["Samsung Monitor"]
    # Newest first by default.
    assert page()["items"][0]["name"] == "Office chair"
    assert (
        client.get(f"{API}/items", params={"limit": 500}, headers=admin_headers).status_code == 422
    )


def test_lookup_by_asset_id_for_qr_scans(
    client: TestClient, admin_headers: dict, inventory: dict
) -> None:
    asset_id = inventory["pc"]["asset_id"]
    found = client.get(f"{API}/items/by-asset-id/{asset_id.lower()}", headers=admin_headers)
    assert found.status_code == 200 and found.json()["id"] == inventory["pc"]["id"]
    missing = client.get(f"{API}/items/by-asset-id/PIMS-XXX-2026-000001", headers=admin_headers)
    assert missing.status_code == 404


# --- update / permissions -------------------------------------------------------


def test_staff_edit_their_own_item_until_it_is_locked(
    client: TestClient, staff_headers: dict, admin_headers: dict, payload: dict
) -> None:
    item = create(client, staff_headers, payload)
    url = f"{API}/items/{item['id']}"

    edited = client.patch(url, json={"model": "OptiPlex 7020"}, headers=staff_headers)
    assert edited.status_code == 200
    assert edited.json()["model"] == "OptiPlex 7020"
    assert edited.json()["asset_id"] == item["asset_id"]

    assert client.post(f"{url}/lock", headers=staff_headers).status_code == 403
    assert client.post(f"{url}/lock", headers=admin_headers).json()["is_locked"] is True

    assert client.patch(url, json={"model": "x"}, headers=staff_headers).status_code == 403
    assert client.get(url, headers=staff_headers).json()["can_edit"] is False
    # Admins are not affected by the lock.
    assert client.patch(url, json={"model": "x"}, headers=admin_headers).status_code == 200

    assert client.post(f"{url}/unlock", headers=admin_headers).json()["is_locked"] is False
    assert client.patch(url, json={"model": "y"}, headers=staff_headers).status_code == 200


def test_staff_cannot_edit_items_registered_by_someone_else(
    client: TestClient, db: Session, staff_headers: dict, payload: dict
) -> None:
    other = make_user(db, "otherstaff", Role.STAFF, department_id=payload["department_id"])
    item = create(client, auth_headers(client, other), payload)

    url = f"{API}/items/{item['id']}"
    assert client.get(url, headers=staff_headers).status_code == 200  # may view
    assert client.get(url, headers=staff_headers).json()["can_edit"] is False
    assert client.patch(url, json={"name": "Mine now"}, headers=staff_headers).status_code == 403


def test_update_validates_custom_fields_and_required_columns(
    client: TestClient, staff_headers: dict, payload: dict
) -> None:
    item = create(client, staff_headers, payload)
    url = f"{API}/items/{item['id']}"

    bad = client.patch(url, json={"custom_fields": {"ram": "lots"}}, headers=staff_headers)
    assert bad.status_code == 422
    assert client.patch(url, json={"name": None}, headers=staff_headers).status_code == 422

    good = client.patch(
        url, json={"custom_fields": {"asset_tag": "OLD-9", "ram": 8}}, headers=staff_headers
    )
    assert good.json()["custom_fields"] == {"asset_tag": "OLD-9", "ram": 8}
    # Fields not mentioned are untouched.
    assert good.json()["serial_number"] == "SN-12345"


@pytest.mark.parametrize(
    "body", [{"status": "in_store"}, {"department_id": 1}, {"location_id": 1}, {"asset_id": "X"}]
)
def test_status_and_place_cannot_be_changed_by_plain_update(
    client: TestClient, staff_headers: dict, payload: dict, body: dict
) -> None:
    item = create(client, staff_headers, payload)
    response = client.patch(f"{API}/items/{item['id']}", json=body, headers=staff_headers)
    assert response.status_code == 422


def test_delete_is_soft_and_admin_only(
    client: TestClient, db: Session, staff_headers: dict, admin_headers: dict, payload: dict
) -> None:
    item = create(client, staff_headers, payload)
    url = f"{API}/items/{item['id']}"

    assert client.delete(url, headers=staff_headers).status_code == 403
    assert client.delete(url, headers=admin_headers).status_code == 204

    # Gone for staff and from normal lists...
    assert client.get(url, headers=staff_headers).status_code == 404
    assert client.get(f"{API}/items", headers=admin_headers).json()["total"] == 0
    assert (
        client.get(f"{API}/items", params={"include_deleted": True}, headers=staff_headers)
    ).status_code == 403
    # ...but the row still exists and admins can still see it.
    assert db.get(Item, item["id"]) is not None
    assert client.get(url, headers=admin_headers).json()["deleted_at"] is not None
    listed = client.get(f"{API}/items", params={"include_deleted": True}, headers=admin_headers)
    assert listed.json()["total"] == 1
    assert client.patch(url, json={"name": "x"}, headers=admin_headers).status_code == 409
    # A deleted item no longer triggers duplicate warnings.
    assert create(client, staff_headers, payload)["duplicate_warnings"] == []


# --- photos ---------------------------------------------------------------------


def test_upload_processes_photos_and_attaches_them_on_create(
    client: TestClient, staff_headers: dict, payload: dict, storage: LocalStorage
) -> None:
    label = upload(client, staff_headers, jpeg_bytes(), kind="label")[0]
    product_a, product_b = upload(client, staff_headers, jpeg_bytes((4000, 3000)), jpeg_bytes())
    assert label["kind"] == "label" and product_a["kind"] == "product"
    assert product_a["item_id"] is None

    item = create(
        client, staff_headers, payload, photo_ids=[label["id"], product_a["id"], product_b["id"]]
    )
    assert [p["id"] for p in item["photos"]] == [label["id"], product_a["id"], product_b["id"]]
    # The first full-item photo is the primary one, not the label.
    assert item["primary_photo_id"] == product_a["id"]

    full = client.get(f"{API}/photos/{product_a['id']}/file", headers=staff_headers)
    thumb = client.get(f"{API}/photos/{product_a['id']}/thumbnail", headers=staff_headers)
    assert full.headers["content-type"] == thumb.headers["content-type"] == "image/jpeg"
    full_image, thumb_image = (
        Image.open(io.BytesIO(full.content)),
        Image.open(io.BytesIO(thumb.content)),
    )
    assert full_image.size == (2000, 1500)  # resized, aspect ratio kept
    assert thumb_image.size == (400, 300)
    assert not full_image.getexif()  # metadata stripped
    assert len(full.content) == product_a["size_bytes"]

    # A photo can only be claimed once.
    again = client.post(
        f"{API}/items", json={**payload, "photo_ids": [label["id"]]}, headers=staff_headers
    )
    assert again.status_code == 422


def test_phone_photos_are_rotated_upright(client: TestClient, staff_headers: dict) -> None:
    # Orientation 6 = "rotate 90 degrees to display": a 640x480 sensor image is a portrait photo.
    photo = upload(client, staff_headers, jpeg_bytes((640, 480), orientation=6))[0]
    full = client.get(f"{API}/photos/{photo['id']}/file", headers=staff_headers)
    assert Image.open(io.BytesIO(full.content)).size == (480, 640)


def test_png_with_transparency_is_accepted(client: TestClient, staff_headers: dict) -> None:
    buffer = io.BytesIO()
    Image.new("RGBA", (50, 50), (0, 0, 255, 0)).save(buffer, format="PNG")
    photo = upload(client, staff_headers, buffer.getvalue())[0]
    assert photo["content_type"] == "image/jpeg"


@pytest.mark.parametrize(
    ("data", "status"),
    [
        (b"this is not an image", 415),
        (b"GIF89a" + b"\x00" * 50, 415),
        (b"%PDF-1.4 fake", 415),
    ],
)
def test_non_images_are_rejected_whatever_they_claim_to_be(
    client: TestClient, staff_headers: dict, data: bytes, status: int
) -> None:
    response = client.post(
        f"{API}/photos",
        files=[("files", ("photo.jpg", data, "image/jpeg"))],
        headers=staff_headers,
    )
    assert response.status_code == status


def test_oversized_upload_is_rejected(
    client: TestClient, staff_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "photo_max_upload_mb", 0)
    response = client.post(
        f"{API}/photos",
        files=[("files", ("photo.jpg", jpeg_bytes(), "image/jpeg"))],
        headers=staff_headers,
    )
    assert response.status_code == 413


def test_unattached_photos_are_private_to_the_uploader(
    client: TestClient, db: Session, staff_headers: dict, payload: dict
) -> None:
    colleague = make_user(db, "otherstaff", Role.STAFF, department_id=payload["department_id"])
    other_headers = auth_headers(client, colleague)
    photo = upload(client, staff_headers, jpeg_bytes())[0]
    url = f"{API}/photos/{photo['id']}"

    assert client.get(f"{url}/file", headers=other_headers).status_code == 404
    stolen = client.post(
        f"{API}/items", json={**payload, "photo_ids": [photo["id"]]}, headers=other_headers
    )
    assert stolen.status_code == 422

    # Once attached to an item, everyone who can view the inventory can see it.
    create(client, staff_headers, payload, photo_ids=[photo["id"]])
    assert client.get(f"{url}/thumbnail", headers=other_headers).status_code == 200
    # ...but only someone who may edit the item can remove it.
    assert client.delete(url, headers=other_headers).status_code == 403
    assert client.delete(url, headers=staff_headers).status_code == 204
    assert client.get(f"{url}/file", headers=staff_headers).status_code == 404


def test_add_photo_to_existing_item(client: TestClient, staff_headers: dict, payload: dict) -> None:
    item = create(client, staff_headers, payload)
    photo = upload(client, staff_headers, jpeg_bytes(), item_id=item["id"])[0]
    detail = client.get(f"{API}/items/{item['id']}", headers=staff_headers).json()
    assert [p["id"] for p in detail["photos"]] == [photo["id"]]
    assert detail["primary_photo_id"] == photo["id"]

    missing = client.post(
        f"{API}/photos",
        files=[("files", ("p.jpg", jpeg_bytes(), "image/jpeg"))],
        data={"item_id": 999999},
        headers=staff_headers,
    )
    assert missing.status_code == 404


# --- QR codes ---------------------------------------------------------------------


def test_qr_png(client: TestClient, staff_headers: dict, payload: dict) -> None:
    item = create(client, staff_headers, payload)
    response = client.get(f"{API}/items/{item['id']}/qr", headers=staff_headers)
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    image = Image.open(io.BytesIO(response.content))
    assert image.width == image.height and image.width > 200

    bigger = client.get(f"{API}/items/{item['id']}/qr", params={"scale": 20}, headers=staff_headers)
    assert Image.open(io.BytesIO(bigger.content)).width == image.width * 2


def test_qr_encodes_exactly_the_asset_id() -> None:
    import segno

    from app.services.qr import qr_png

    # Same input -> same image; and the image is what segno produces for the bare asset id,
    # at the highest error correction (a scratched sticker still reads).
    code = segno.make("PIMS-MED-2026-000123", error="h", micro=False)
    assert code.error == "H" and code.version == 2
    expected = io.BytesIO()
    code.save(expected, kind="png", scale=10, border=4)
    assert qr_png("PIMS-MED-2026-000123") == expected.getvalue()
    assert qr_png("PIMS-MED-2026-000124") != expected.getvalue()


def pdf_pages(pdf: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page\b", pdf))


def test_qr_sticker_sheet_pdf(client: TestClient, staff_headers: dict, payload: dict) -> None:
    ids = [
        create(client, staff_headers, payload, name=f"Item {n}", serial_number=None)["id"]
        for n in range(22)
    ]

    def sheet(**body: object) -> bytes:
        response = client.post(f"{API}/items/qr-sheet", json=body, headers=staff_headers)
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "application/pdf"
        assert response.content.startswith(b"%PDF")
        return response.content

    assert pdf_pages(sheet(item_ids=ids[:21])) == 1  # exactly fills a 21-label sheet
    assert pdf_pages(sheet(item_ids=ids)) == 2  # the 22nd spills over
    assert pdf_pages(sheet(item_ids=ids, layout="a4_24")) == 1
    assert pdf_pages(sheet(item_ids=ids, layout="a4_14")) == 2
    # Starting on label 21 of a part-used sheet: 1 sticker on page one, 1 on page two.
    assert pdf_pages(sheet(item_ids=ids[:2], start_position=21)) == 2

    missing = client.post(
        f"{API}/items/qr-sheet", json={"item_ids": [ids[0], 999999]}, headers=staff_headers
    )
    assert missing.status_code == 404


def test_sticker_text_survives_long_and_non_latin_names() -> None:
    from app.services.qr import Sticker, sticker_sheet_pdf

    pdf = sticker_sheet_pdf(
        [
            Sticker("PIMS-MED-2026-000123", "Ventilator " * 30, "Intensive Care Unit " * 5),
            Sticker("PIMS-FUR-2026-000001", "کرسی", "ایمرجنسی"),
        ]
    )
    assert pdf.startswith(b"%PDF") and pdf_pages(pdf) == 1


# --- reference data and the AI hook -------------------------------------------------


def test_categories_list_includes_only_active_fields_in_order(
    client: TestClient, staff_headers: dict, category: Category
) -> None:
    categories = client.get(f"{API}/categories", headers=staff_headers).json()
    assert [c["code"] for c in categories] == ["ITE"]
    keys = [f["key"] for f in categories[0]["fields"]]
    assert keys == ["processor", "ram", "os", "purchased_on", "networked", "asset_tag"]
    assert categories[0]["fields"][2]["options"] == ["windows", "linux"]


def test_locations_filter_by_department(
    client: TestClient, staff_headers: dict, location: Location
) -> None:
    mine = client.get(
        f"{API}/locations", params={"department_id": location.department_id}, headers=staff_headers
    )
    assert [l["room"] for l in mine.json()] == ["101"]  # noqa: E741
    other = client.get(f"{API}/locations", params={"department_id": 999999}, headers=staff_headers)
    assert other.json() == []


# --- audit fixes -------------------------------------------------------------------------


def test_only_an_administrator_registers_an_item_as_disposed(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    manager_headers: dict,
    department: Department,
) -> None:
    category = Category(name="Old stock", code="OLD")
    db.add(category)
    db.commit()
    body = {"category_id": category.id, "department_id": department.id, "name": "Scrap bed"}
    refused = client.post(
        f"{API}/items", json={**body, "status": "disposed"}, headers=manager_headers
    )
    assert refused.status_code == 403, refused.text
    assert "administrator" in refused.json()["detail"]
    assert create(client, admin_headers, body, status="disposed")["status"] == "disposed"


def test_a_deleted_items_photos_go_with_it(
    client: TestClient,
    db: Session,
    staff_headers: dict,
    admin_headers: dict,
    department: Department,
) -> None:
    category = Category(name="Monitors", code="MON")
    db.add(category)
    db.commit()
    photo = upload(client, staff_headers, jpeg_bytes())[0]["id"]
    item = create(
        client,
        staff_headers,
        {"category_id": category.id, "department_id": department.id, "name": "Monitor"},
        photo_ids=[photo],
    )
    path = f"{API}/photos/{photo}/thumbnail"
    assert client.get(path, headers=staff_headers).status_code == 200
    removed = client.delete(f"{API}/items/{item['id']}", headers=admin_headers)
    assert removed.status_code in (200, 204)
    assert client.get(path, headers=staff_headers).status_code == 404
    assert client.get(path, headers=admin_headers).status_code == 200


def test_a_custom_date_must_be_a_plain_calendar_date() -> None:
    from app.models.category import CategoryField
    from app.models.enums import FieldType
    from app.services.custom_fields import _problem

    field = CategoryField(key="next_calibration_due", label="Due", field_type=FieldType.DATE)
    assert _problem(field, "2026-11-23") is None
    for bad in ("2026-W01-1", "2026-02-30", "20261123  ", "2026-1-01 "):
        assert _problem(field, bad) == "Must be a date in YYYY-MM-DD format", bad
