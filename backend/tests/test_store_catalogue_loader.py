"""The loader for the stores' material sheets (app/scripts/load_store_catalogue.py):
stores are `stores` rows of the hospital's six departments."""

from pathlib import Path

import pytest
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Department, Store, StoreMaterial, User
from app.scripts import hospital_departments as six
from app.scripts import load_store_catalogue as loader

FILES = {
    "ch.xlsx": loader.StoreSpec("D-STR-03", "Children Hospital Store (CH)", "Children Hospital"),
    "eng.xlsx": loader.StoreSpec("D-STR-04", "Engineering Store"),
    "civil.xlsx": loader.StoreSpec("D-IH-47", "Civil Dept (IH)"),
}


def _sheet(path: Path, names: list[str]) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Material Data"
    sheet.append(["Item Name", "Material Type", "Material Group", "Unit", "Price Control"])
    sheet.append(["Pen Ball Point Blue", "Trading Goods", "Stationery", "pcs", "V"])
    for name in names:
        sheet.append([name, "Spare Part", "Spares", "pcs", "S"])
    book.save(path)


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(loader, "FILES", FILES)
    monkeypatch.setattr(loader, "NOT_LOADED", {})
    _sheet(tmp_path / "ch.xlsx", ["Baby cot sheet", "Baby cot sheet"])
    _sheet(tmp_path / "eng.xlsx", ["Gate valve 2 inch"])
    _sheet(tmp_path / "civil.xlsx", ["Cement bag"])
    return tmp_path


def test_stores_are_created_in_the_six_departments(db: Session, admin: User, folder: Path) -> None:
    loader.load(db, folder, admin.username, apply=True, report_path=str(folder / "r.xlsx"))
    assert set(db.scalars(select(Department.code))) == set(six.DEPARTMENTS)
    stores = {s.code: s for s in db.scalars(select(Store))}
    assert stores["D-STR-03"].department.code == "D-CH"
    assert stores["D-STR-04"].department.code == "D-IH"
    assert stores["D-IH-47"].name == "Civil Store"  # hospital_departments.STORE_NAMES
    materials = {m.name: m for m in db.scalars(select(StoreMaterial))}
    assert set(materials) == {"Baby cot sheet", "Gate valve 2 inch", "Cement bag"}
    assert materials["Baby cot sheet"].store_id == stores["D-STR-03"].id

    # Re-running adds nothing.
    loader.load(db, folder, admin.username, apply=True, report_path=str(folder / "2.xlsx"))
    assert len(db.scalars(select(StoreMaterial)).all()) == 3
    assert len(db.scalars(select(Store)).all()) == 3


def test_a_merged_store_is_used_as_it_is(db: Session, admin: User, folder: Path) -> None:
    """After merge_departments: the store keeps its code, its earlier
    department is switched off and is never switched back on."""
    main = Department(code="D-IH", name="Islamabad Hospital (Main)",
                      hospital_component="Islamabad Hospital (Main)")  # fmt: skip
    old = Department(code="D-STR-04", name="Engineering Store", is_active=False)
    store = Store(code="D-STR-04", name="Engineering Store", department=main)
    db.add_all([main, old, store])
    db.commit()
    loader.load(db, folder, admin.username, apply=True, report_path=str(folder / "r.xlsx"))
    db.refresh(old)
    assert not old.is_active
    assert (
        db.scalar(select(StoreMaterial).where(StoreMaterial.name == "Gate valve 2 inch")).store_id
        == store.id
    )
    active = set(db.scalars(select(Department.code).where(Department.is_active)))
    assert active == set(six.DEPARTMENTS)


def test_a_dry_run_keeps_nothing(db: Session, admin: User, folder: Path) -> None:
    loader.load(db, folder, admin.username, apply=False, report_path=str(folder / "r.xlsx"))
    assert db.scalars(select(Department)).all() == []
    assert db.scalars(select(Store)).all() == []
