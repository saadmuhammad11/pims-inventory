"""Merging the earlier departments into the hospital's six
(app/scripts/merge_departments.py)."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    Category,
    Department,
    Item,
    ListValue,
    Location,
    Store,
    Transfer,
    User,
)
from app.models.enums import ItemStatus, ListKind, Role
from app.scripts import hospital_departments as six
from app.scripts import merge_departments
from tests.conftest import make_user


@pytest.fixture
def components(db: Session) -> None:
    db.add_all(
        ListValue(kind=ListKind.HOSPITAL_COMPONENT, value=name) for name in six.DEPARTMENTS.values()
    )
    db.commit()


def test_units_become_places_of_the_six(db: Session, admin: User, components: None) -> None:
    db.info["actor_id"] = admin.id
    pharmacy = Department(
        name="Pharmacy (IH)", code="D-IH-13", hospital_component="Islamabad Hospital (Main)"
    )
    ward = Department(name="Medical Wards", code="D-IH-02",
                      hospital_component="Islamabad Hospital (Main)")  # fmt: skip
    nicu = Department(name="NICU (CH)", code="D-CH-02", hospital_component="Children Hospital")
    store_only = Department(name="HVAC Store", code="D-STR-05")
    category = Category(name="Pumps", code="PMP")
    db.add_all([pharmacy, ward, nicu, store_only, category])
    db.flush()
    # Two "Office"s, told apart by their unit after the merge.
    office = Location(department_id=pharmacy.id, block="Main", floor="1", room="Office")
    ward_office = Location(department_id=ward.id, block="Main", floor="1", room="Office")
    db.add_all([office, ward_office, Store(department_id=store_only.id, code="D-STR-05",
                                            name="HVAC Store")])  # fmt: skip
    db.flush()
    item = Item(asset_id="PIMS-PMP-2026-000001", name="Pump", category_id=category.id,
                department_id=pharmacy.id, location_id=office.id, status=ItemStatus.IN_USE,
                created_by_id=admin.id)  # fmt: skip
    disposed = Item(asset_id="PIMS-PMP-2026-000002", name="Old pump", category_id=category.id,
                    department_id=nicu.id, status=ItemStatus.DISPOSED,
                    created_by_id=admin.id)  # fmt: skip
    db.add_all([item, disposed])
    manager = make_user(db, "pharm", Role.MANAGER, department_id=pharmacy.id)
    nurse = make_user(db, "nurse", Role.STAFF, department_id=nicu.id)

    merge_departments.merge(db, admin)
    db.commit()

    main = db.scalar(select(Department).where(Department.code == "D-IH"))
    children = db.scalar(select(Department).where(Department.code == "D-CH"))
    assert main.name == main.hospital_component == "Islamabad Hospital (Main)"
    assert (office.department_id, office.unit) == (main.id, "Pharmacy")
    assert (ward_office.department_id, ward_office.unit) == (main.id, "Medical Wards")
    # The item moved with a recorded transfer; its place is unchanged.
    assert (item.department_id, item.location_id) == (main.id, office.id)
    transfer = db.scalar(select(Transfer).where(Transfer.item_id == item.id))
    assert transfer.from_department_id == pharmacy.id and "unit of" in transfer.reason
    # A disposed item is read-only: it stays where it was.
    assert disposed.department_id == nicu.id
    assert manager.department_id == main.id and nurse.department_id == children.id
    store = db.scalar(select(Store).where(Store.code == "D-STR-05"))
    assert store.department_id == main.id
    assert not any(d.is_active for d in (pharmacy, ward, nicu, store_only))
    assert {d.code for d in db.scalars(select(Department).where(Department.is_active))} == set(
        six.DEPARTMENTS
    )
    assert db.scalar(
        select(AuditLog).where(AuditLog.entity_type == "locations", AuditLog.entity_id == office.id)
    )

    # Re-running finds nothing to move.
    lines = merge_departments.merge(db, admin)
    assert lines == ["Totals: "]


def test_two_managers_meeting_stop_the_run(db: Session, admin: User, components: None) -> None:
    a = Department(name="ENT (IH)", code="D-IH-24", hospital_component="Islamabad Hospital (Main)")
    b = Department(name="Eye (IH)", code="D-IH-25", hospital_component="Islamabad Hospital (Main)")
    db.add_all([a, b])
    db.flush()
    make_user(db, "m1", Role.MANAGER, department_id=a.id)
    make_user(db, "m2", Role.MANAGER, department_id=b.id)
    with pytest.raises(merge_departments.MergeError, match="manager"):
        merge_departments.merge(db, admin)


def test_unit_names_lose_the_hospital_suffix() -> None:
    assert six.unit_name("Pharmacy (IH)") == "Pharmacy"
    assert six.unit_name("MCH Administration (MCH)") == "MCH Administration"
    assert six.unit_name("Bone Marrow Transplant (BMT) Unit (CH)") == (
        "Bone Marrow Transplant (BMT) Unit"
    )
    assert six.target(None) == "D-IH" and six.target("Cardiac Center") == "D-CC"
