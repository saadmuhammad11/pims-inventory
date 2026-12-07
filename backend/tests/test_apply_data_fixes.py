"""The correction list runner (app/scripts/apply_data_fixes.py): every change
goes through the app's services, is noted on the item, and a bad row does
not stop the others."""

import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Category,
    CategoryField,
    Department,
    Item,
    Location,
    RepairLog,
    StatusHistory,
    Store,
    StoreMaterial,
    Transfer,
    User,
)
from app.models.enums import FieldType, ItemStatus
from app.scripts import apply_data_fixes as fixes


@pytest.fixture
def setup(db: Session, admin: User) -> dict:
    db.info["actor_id"] = admin.id
    dept = Department(name="Islamabad Hospital (Main)", code="D-IH")
    category = Category(name="HVAC", code="HVC")
    db.add_all([dept, category])
    db.flush()
    # Compulsory, as the master workbook made it: the imported items predate that.
    db.add(CategoryField(category_id=category.id, key="operational_status",
                         label="Operational Status", field_type=FieldType.SELECT,
                         options=["Operational", "Out of Order"], is_required=True))  # fmt: skip
    office = Location(department_id=dept.id, block="Main", unit="Ward", floor="1", room="Office")
    db.add(office)
    db.flush()

    def item(n: int, **kw: object) -> Item:
        values: dict = {
            "asset_id": f"PIMS-HVC-2026-{900000 + n:06d}",
            "name": "Air Conditioner - Wall Mounted Split",
            "category_id": category.id, "department_id": dept.id, "location_id": office.id,
            "status": ItemStatus.IN_USE, "manufacturer": "Gree", "created_by_id": admin.id,
        }  # fmt: skip
        values.update(kw)
        row = Item(**values)
        db.add(row)
        return row

    items = {n: item(n) for n in (1, 2, 3, 4)}
    db.commit()
    return {"dept": dept, "office": office, "items": items}


def _run(db: Session, admin: User, rows: list[dict[str, str]]) -> fixes.Result:
    result = fixes.Result()
    fixes.run(db, rows, lambda s, r: fixes.apply_item_fix(s, r, admin, result), result)
    return result


def _row(asset_id: str, action: str, target: str = "", value: str = "") -> dict[str, str]:
    return {"asset_id": asset_id, "action": action, "target": target, "value": value,
            "reason": "The list says so.", "source": "List.xlsx, row 2"}  # fmt: skip


def test_corrections_go_through_the_services(db: Session, admin: User, setup: dict) -> None:
    one, two, three, four = (setup["items"][n] for n in (1, 2, 3, 4))
    result = _run(db, admin, [
        _row(one.asset_id, "set", "name", "Air Conditioner - Floor Standing"),
        _row(one.asset_id, "move", "D-IH / Main / Ward / Not recorded / Surgical ICU"),
        _row(two.asset_id, "status", value="in_store"),
        _row(three.asset_id, "repair_open", value="Outdoor parts stolen"),
        _row(four.asset_id, "delete", value=one.asset_id),
        _row("PIMS-HVC-2026-999999", "set", "model", "X"),
    ])  # fmt: skip
    db.commit()

    assert len(result.failed) == 1 and "no live item" in result.failed[0]
    db.refresh(one)
    assert one.name == "Air Conditioner - Floor Standing"
    assert one.location.room == "Surgical ICU" and one.department_id == setup["dept"].id
    assert db.scalar(select(Transfer).where(Transfer.item_id == one.id)) is not None
    assert "Corrected" in one.notes and "List.xlsx, row 2" in one.notes
    assert result.places_created == ["D-IH / Main / Ward / Not recorded / Surgical ICU"]

    assert two.status == ItemStatus.IN_STORE
    assert db.scalar(select(StatusHistory).where(StatusHistory.item_id == two.id)) is not None
    assert three.status == ItemStatus.UNDER_REPAIR
    assert four.deleted_at is not None and four.asset_id in one.notes


def test_a_wrong_repair_is_removed_and_custom_fields_set(
    db: Session, admin: User, setup: dict
) -> None:
    one = setup["items"][1]
    _run(db, admin, [_row(one.asset_id, "repair_open", value="Waiting power connection")])
    assert one.status == ItemStatus.UNDER_REPAIR
    result = _run(db, admin, [
        _row(one.asset_id, "repair_remove"),
        _row(one.asset_id, "set", "cf:operational_status", "Operational"),
        _row(one.asset_id, "set", "cf:operational_status", "Broken"),
        _row(one.asset_id, "set", "cf:no_such_field", "x"),
    ])  # fmt: skip
    # One value is corrected without the item's other compulsory fields;
    # a value the field does not allow, or a field it does not have, is refused.
    assert len(result.failed) == 2
    assert one.custom_fields == {"operational_status": "Operational"}
    assert one.status == ItemStatus.IN_USE
    repairs = db.scalars(select(RepairLog).where(RepairLog.item_id == one.id)).all()
    assert all(r.deleted_at is not None for r in repairs)


def test_a_missing_unit_is_created(db: Session, admin: User, setup: dict) -> None:
    spec = {"department": "D-IH", "category": "HVC", "name": "Air Conditioner - Window Type",
            "manufacturer": "Not recorded", "notes": "From List.xlsx, row 9.",
            "custom_fields": {"operational_status": "Operational"}}  # fmt: skip
    row = _row("", "create", "D-IH / Main / Ward / 1 / Office", json.dumps(spec))
    result = _run(db, admin, [row])
    assert result.failed == [] and result.places_created == []
    created = db.scalar(select(Item).where(Item.name == "Air Conditioner - Window Type"))
    assert created is not None and created.location_id == setup["office"].id


def test_store_fixes(db: Session, admin: User, setup: dict) -> None:
    rows = [
        {"action": "store_create", "store_code": "D-STR-07", "name": "Horticulture Store",
         "value": "D-IH", "reason": "Its own sheet", "source": "x"},
        {"action": "mat_create", "store_code": "D-STR-07", "name": "Rose plant",
         "value": json.dumps({"unit": "Pot"}), "reason": "row 6", "source": "x"},
        {"action": "mat_retire", "store_code": "D-STR-07", "name": "Rose plant",
         "value": "", "reason": "A heading row", "source": "x"},
    ]  # fmt: skip
    result = fixes.Result()
    fixes.run(db, rows, lambda s, r: fixes.apply_store_fix(s, r, admin), result)
    assert result.failed == []
    store = db.scalar(select(Store).where(Store.code == "D-STR-07"))
    assert store is not None
    material = db.scalar(select(StoreMaterial).where(StoreMaterial.store_id == store.id))
    assert material is not None and not material.is_active and "A heading row" in material.notes
