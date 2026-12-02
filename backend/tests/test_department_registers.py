"""The loader for the department equipment registers
(app/scripts/load_department_registers.py), in the six-department layout."""

from pathlib import Path

import pytest
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Category, CategoryField, Department, Item, Location, User
from app.models.enums import FieldType
from app.scripts import hospital_departments as six
from app.scripts import load_department_registers as loader

FILE = "Islamabad Hospital(6-Aug-24).xlsx"


def test_every_block_names_a_known_earlier_department() -> None:
    titles = ["Surgical Ward # 01", "Medical Ward #3", "Surgical ICU", "Medical ICU", "LTVU",
              "Mexillofacial OPD", "EEG", "Physiotherapy", "Ophthalmology", "Endoscopy",
              "Dialysis", "EP Lab", "Angio Precath Lab", "Cardiac OT", "Cardiac ER",
              "Cardiac Gen Ward", "Cardiac PFF", "Cardiac ICU", "CCU", "New Nursery"]  # fmt: skip
    for title in titles:
        code, unit = loader.unit_of(loader.place_for(FILE, title).department)
        assert code in six.DEPARTMENTS and unit
    assert loader.unit_of("D-IH-03") == ("D-IH", "Surgical Wards (SW-01 to SW-06)")
    assert loader.unit_of("D-CC-08") == ("D-CC", "Emergency")
    assert loader.unit_of("D-MCH-03") == ("D-MCH", "MCH Nursery & Kangaroo Mother Care (KMC)")
    with pytest.raises(loader.BookError, match="D-XX-01"):
        loader.unit_of("D-XX-01")


def _register(folder: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "IH"
    sheet.append(["Surgical Ward # 01"])
    sheet.append(["Sr No", "Name of Equipment", "Make", "Model", "Serial No", "R No", "Status"])
    sheet.append([1, "Suction Machine", "Medela", "Basic 30", "SM-123456", "Bed 1", "Working"])
    sheet.append([2, "Syringe Pump", "Terumo", "TE-331", "SP-654321", "Store", "Working"])
    book.save(folder / FILE)


@pytest.fixture
def merged(db: Session, admin: User, monkeypatch: pytest.MonkeyPatch) -> Location:
    """A database after merge_departments: the surgical wards are a unit of D-IH."""
    monkeypatch.setattr(loader, "FILES", {FILE: "test register"})
    main = Department(code="D-IH", name="Islamabad Hospital (Main)",
                      hospital_component="Islamabad Hospital (Main)")  # fmt: skip
    old = Department(code="D-IH-03", name="Surgical Wards (SW-01 to SW-06)",
                     hospital_component="Islamabad Hospital (Main)", is_active=False)  # fmt: skip
    medical = Category(name="Medical", code="MED")
    db.add_all([main, old, medical, Category(name="Furniture", code="FUR")])
    db.flush()
    db.add_all([
        CategoryField(category_id=medical.id, key="operational_status",
                      label="Operational Status", field_type=FieldType.TEXT),
        CategoryField(category_id=medical.id, key="installation_date",
                      label="Installation Date", field_type=FieldType.TEXT),
    ])  # fmt: skip
    bed = Location(department_id=main.id, block="Main", unit="Surgical Wards (SW-01 to SW-06)",
                   floor="1", room="SW-01 - Bed 1-4")  # fmt: skip
    db.add(bed)
    db.commit()
    return bed


def test_items_go_to_the_six_and_the_units_places(
    db: Session, admin: User, merged: Location, tmp_path: Path
) -> None:
    _register(tmp_path)
    loader.load(db, tmp_path, admin.username, apply=True, report_path=str(tmp_path / "r.xlsx"))
    items = {item.serial_number: item for item in db.scalars(select(Item))}
    assert items["SM-123456"].location_id == merged.id
    assert items["SM-123456"].department_id == merged.department_id
    assert items["SP-654321"].department_id == merged.department_id
    assert set(db.scalars(select(Department.code).where(Department.is_active))) == set(
        six.DEPARTMENTS
    )
    assert not db.scalar(select(Department).where(Department.code == "D-IH-03")).is_active

    # Re-running adds nothing.
    loader.load(db, tmp_path, admin.username, apply=True, report_path=str(tmp_path / "2.xlsx"))
    assert len(db.scalars(select(Item)).all()) == 2


def test_a_mismatched_earlier_department_stops_the_run(
    db: Session, admin: User, merged: Location, tmp_path: Path
) -> None:
    old = db.scalar(select(Department).where(Department.code == "D-IH-03"))
    old.name = "Surgery (IH)"
    db.commit()
    _register(tmp_path)
    with pytest.raises(loader.BookError, match="EARLIER_DEPARTMENTS"):
        loader.load(db, tmp_path, admin.username, apply=False,
                    report_path=str(tmp_path / "r.xlsx"))  # fmt: skip


def test_an_unmerged_database_is_refused(
    db: Session, admin: User, merged: Location, tmp_path: Path
) -> None:
    db.scalar(select(Department).where(Department.code == "D-IH-03")).is_active = True
    db.commit()
    _register(tmp_path)
    with pytest.raises(loader.BookError, match="merge_departments"):
        loader.load(db, tmp_path, admin.username, apply=False,
                    report_path=str(tmp_path / "r.xlsx"))  # fmt: skip
