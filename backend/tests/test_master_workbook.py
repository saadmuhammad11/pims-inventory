"""The loader for the hospital's master workbook (app/scripts/load_master_workbook.py)."""

import io
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Category, CategoryField, Department, Item, ListValue, Location, User
from app.models.enums import ItemStatus, ListKind
from app.scripts import hospital_departments as six
from app.scripts import load_master_workbook as loader


def test_unit_tags_only_when_the_range_matches_the_quantity() -> None:
    assert loader.unit_tags("IH-AC-001 to 003", 3) == ["IH-AC-001", "IH-AC-002", "IH-AC-003"]
    assert loader.unit_tags("P-BCC-CHW-1 to 3", 3) == ["P-BCC-CHW-1", "P-BCC-CHW-2", "P-BCC-CHW-3"]
    assert loader.unit_tags("SIT2000080-09 to 46", 34) is None  # 38 tags for 34 units
    assert loader.unit_tags("AHU-OT-1, 2, C-1, 2", 4) is None
    assert loader.unit_tags("TW-IH-01", 1) == ["TW-IH-01"]
    assert loader.unit_tags("ET-AS-01", 2) is None
    assert loader.unit_tags(None, 5) is None


def test_lots_and_makes() -> None:
    assert loader.is_lot("BB-FIXTURES-LOT", "Nos") and loader.is_lot("BCC-ELEC-MISC", "Nos")
    assert loader.is_lot("BMS-CC-01", "Lot") and not loader.is_lot("IH-AC-001 to 5", "Nos")
    known = {"haier": "Haier", "mitel / aastra": "Mitel / Aastra", "marley": "Marley"}
    assert loader.make_for("HAIER", known) == ("Haier", None)
    assert loader.make_for("Mitel / Aastra", known) == ("Mitel / Aastra", None)  # on the list
    assert loader.make_for("Marley China", known) == ("Marley", None)
    assert loader.make_for("Local", known) == (None, "Make in the audit: Local")
    assert loader.make_for("Dawlance, Haier, Gree", known) == (
        None,
        "Makes on this audit line: Dawlance, Haier, Gree",
    )
    assert loader.make_for("Grand", known) == ("Grand", None)  # unknown, kept ("Other")


# --- a small workbook with the hospital's layout ---------------------------------------------


def _sheet(book: Workbook, title: str, header_row: int, headers: list[str], rows: list[list]):
    sheet = book.create_sheet(title)
    sheet.cell(1, 1, title)
    for column, header in enumerate(headers, start=1):
        sheet.cell(header_row, column, header)
    for offset, row in enumerate(rows, start=1):
        for column, value in enumerate(row, start=1):
            sheet.cell(header_row + offset, column, value)


def workbook() -> bytes:  # fmt: skip
    book = Workbook()
    book.remove(book.active)
    _sheet(
        book,
        "1. Categories",
        4,
        [
            "Category ID",
            "Category Name",
            "Action (Choose)",
            "Compulsory Fields Included",
            "Item Count in Sources",
            "Category Description & Equipment Scope",
            "Comments",
        ],
        [
            ["CAT-01", "HVAC & Cooling Systems", "Keep", "", "", "Chillers and ACs", ""],
            ["CAT-06", "Telecommunications & IT", "Keep", "", "", "Phones", ""],
            ["CAT-08", None, "Add"],
        ],
    )
    _sheet(
        book,
        "2. Fields per Category",
        4,
        [
            "Field ID",
            "Category",
            "Field / Attribute Name",
            "Description & Guidance",
            "Data Type",
            "Compulsory? (Yes/No)",
            "Action (Keep/Remove/Rename)",
            "Pre-loaded Controlled List",
            "Comments / Hospital Rules",
        ],
        [
            [
                "FLD-COM-06",
                "All Categories",
                "Manufacturer / Brand",
                "",
                "Dropdown / List",
                "Yes",
                "Keep",
                "",
                "",
            ],
            [
                "FLD-COM-09",
                "All Categories",
                "Operational Status",
                "Running condition",
                "Dropdown / List",
                "Yes",
                "Keep",
                "",
                "",
            ],
            [
                "FLD-HVAC-03",
                "HVAC & Cooling Systems",
                "Compressor Inverter Type",
                "INV or not",
                "Dropdown / List",
                "Yes",
                "Keep",
                "",
                "",
            ],
            [
                "FLD-TEL-01",
                "Telecommunications & IT",
                "Extension Number",
                "",
                "Text",
                "No",
                "Keep",
                "",
                "",
            ],
            ["FLD-USR-01", None, None, None, None, "Yes", "Add"],
        ],
    )
    _sheet(
        book,
        "List - Departments",
        4,
        [
            "Dept Code",
            "Hospital Component",
            "Department / Ward Name",
            "Type",
            "Head",
            "Count",
            "Action (Keep/Remove/Rename)",
            "Comments",
        ],
        [
            [
                "D-IH-10",
                "Islamabad Hospital (Main)",
                "HVAC, Boiler & Electrical Engineering",
                "Engineering",
                "",
                "",
                "Keep",
                "",
            ],
            [
                "D-UTL-03",
                "PIMS Utilities",
                "Central Telephone Exchange & Telecom",
                "Engineering",
                "",
                "",
                "Keep",
                "",
            ],
            ["D-NEW-01", None, None, None, None, None, "Add"],
        ],
    )
    _sheet(
        book,
        "List - Locations",
        4,
        [
            "Location Code",
            "Hospital Component",
            "Building / Block",
            "Floor / Level",
            "Room / Specific Area Name",
            "Facility Type",
            "Action (Keep/Remove/Rename)",
            "Comments",
        ],
        [
            [
                "LOC-IH-001",
                "Islamabad Hospital",
                "Main Hospital Building",
                "Ground Floor",
                "Central HVAC Plant Room",
                "Mechanical Plant",
                "Keep",
                "",
            ]
        ],
    )
    _sheet(
        book,
        "List - Item Names",
        4,
        [
            "Item Code",
            "Standardized Item Name",
            "Primary Category",
            "Alternative Names Found in Audits",
            "Standard Units",
            "Action (Keep/Remove/Rename)",
            "Description & Scope",
        ],
        [
            [
                "ITM-HV-01",
                "Absorption Chiller - Direct Fired",
                "HVAC & Cooling Systems",
                "Direct Fire Chiller",
                "Nos",
                "Keep",
                "Gas-fired chiller",
            ]
        ],
    )
    _sheet(
        book,
        "List - Manufacturers",
        4,
        [
            "MFR Code",
            "Approved Manufacturer / Brand",
            "Country of Origin",
            "Primary Equipment Domain",
            "Source Documents Mentioned",
            "Action (Keep/Remove/Rename)",
            "Comments / Local Support Status",
        ],
        [
            ["MFR-08", "Ebara", "Japan", "Chillers", "", "Keep", ""],
            ["MFR-26", "Hytera", "China", "Radios", "", "Keep", ""],
        ],
    )
    _sheet(
        book,
        "List - Suppliers & Contractors",
        4,
        [
            "Supplier ID",
            "Supplier / Contractor Name",
            "Specialty / Service Domain",
            "Past Projects / Contracts at PIMS",
            "Contact / Official Info Mentioned",
            "Action (Keep/Remove/Rename)",
            "Performance / Maintenance Status",
        ],
        [["SUP-01", "M/s BE Engineers Rawalpindi", "HVAC", "", "", "Keep", ""]],
    )
    _sheet(
        book,
        "List - Funding Sources",
        4,
        [
            "Fund Code",
            "Funding Source Name",
            "Agency / Entity Type",
            "Associated PIMS Projects in Sources",
            "Accounting Treatment",
            "Action (Keep/Remove/Rename)",
            "Comments / Audit Rules",
        ],
        [["FND-01", "Federal Government PSDP", "Government Grant", "", "", "Keep", ""]],
    )
    _sheet(
        book,
        "Master Consolidated Inventory",
        3,
        [
            "Asset ID",
            "Hospital Component",
            "Department / Ward / System",
            "Specific Location / Room",
            "Asset Category",
            "Equipment Name / Item Description",
            "Make / Brand",
            "Model No. / Technical Spec",
            "Capacity / Rating",
            "Qty",
            "Unit",
            "Operational Status",
            "Serial / Tag No.",
            "Condition / Maintenance Remarks",
        ],
        [
            [
                "PIMS-HVAC-001",
                "Islamabad Hospital",
                "Central HVAC Plant Room",
                "Ground Floor Plant Room",
                "HVAC & Cooling",
                "Direct Fired Absorption Chiller",
                "Ebara",
                "RGDKL036PG",
                "350 TR",
                3.0,
                "Nos",
                "Operational",
                "EBARA-01 to 03",
                "Core chillers",
            ],
            [
                "PIMS-HVAC-035",
                "Islamabad Hospital",
                "All IH Departments & Wards",
                "Wards 1-8",
                "HVAC & Cooling",
                "Split & Floor Standing Air Conditioners",
                "Dawlance, Haier, Gree",
                "Inverter & Non-Inverter Models",
                "0.75 Ton to 8.0 Ton",
                2.0,
                "Nos",
                "Partially Operational",
                "IH-AC-001 to 002",
                "Some need replacement",
            ],
            [
                "PIMS-HVAC-027",
                "Cardiac Center",
                "CC Plant Room",
                "Plant Room",
                "HVAC & Cooling",
                "BMS Building Management System",
                "Automated",
                "Central BMS",
                "",
                1.0,
                "Lot",
                "Out of Order",
                "BMS-CC-01",
                "Out of order",
            ],
            [
                "PIMS-TEL-006",
                "PIMS Security & Transport",
                "Radio Network",
                "Security Control",
                "Telecommunications & IT",
                "Walkie-Talkie Base, Repeater & Handsets",
                "Hytera",
                "TC 580",
                "1 Base, 1 Repeater",
                2.0,
                "Nos",
                "Operational",
                "RAD-HYT-01 to 02",
                "",
            ],
            [
                "TOTAL COUNT OF ASSET LINE ENTRIES",
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                "=SUM(J4:J7)",
            ],
        ],
    )
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@pytest.fixture
def small(monkeypatch: pytest.MonkeyPatch) -> None:
    """The mini workbook has two departments and one location."""
    monkeypatch.setattr(loader, "LOCATION_DEPARTMENTS", {"LOC-IH-001": "D-IH-10"})
    monkeypatch.setattr(loader, "OWNER_BY_CATEGORY", {"HVC": "D-IH-10", "ITE": "D-UTL-03"})


def _count(db: Session, model: Any) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def test_a_dry_run_keeps_nothing(db: Session, admin: User, small: None, tmp_path: Path) -> None:
    report = loader.load(db, workbook(), admin.username, apply=False,
                         report_path=str(tmp_path / "r.xlsx"))  # fmt: skip
    assert sum(line["units"] for line in report.lines) == 3 + 2 + 1 + 2
    assert _count(db, Item) == 0 and _count(db, ListValue) == 0 and _count(db, Department) == 0
    assert (tmp_path / "r.xlsx").stat().st_size > 0


def test_loading_the_workbook(db: Session, admin: User, small: None, tmp_path: Path) -> None:
    hvac = Category(name="HVAC", code="HVC")
    db.add(hvac)
    db.commit()
    loader.load(db, workbook(), admin.username, apply=True, report_path=str(tmp_path / "r.xlsx"))

    # Categories: the existing one renamed (its code kept), a new one with its code.
    assert hvac.name == "HVAC & Cooling Systems" and hvac.description == "Chillers and ACs"
    tel = db.scalar(select(Category).where(Category.code == "ITE"))
    assert tel is not None and tel.name == "Telecommunications & IT"
    # Fields: per category, the common one on every category, compulsory after the import.
    fields = {(f.category_id, f.key): f for f in db.scalars(select(CategoryField))}
    status_field = fields[(hvac.id, "operational_status")]
    assert status_field.options[:2] == ["Operational", "Partially Operational"]
    assert status_field.is_required and fields[(tel.id, "operational_status")].is_required
    assert fields[(hvac.id, "compressor_inverter_type")].is_required
    assert not fields[(tel.id, "extension_number")].is_required
    # Only the hospital's six departments; the sheet's departments are units of them.
    assert set(db.scalars(select(Department.code))) == set(six.DEPARTMENTS)
    engineering = db.scalar(select(Department).where(Department.code == "D-IH"))
    assert engineering.hospital_component == "Islamabad Hospital (Main)"
    component = db.scalar(
        select(ListValue).where(ListValue.kind == ListKind.HOSPITAL_COMPONENT,
                                ListValue.value == "Islamabad Hospital (Main)")
    )  # fmt: skip
    assert component is not None and "Islamabad Hospital" in component.aliases
    # Only the hospital's six components; a retired one's department is moved.
    components = db.scalars(
        select(ListValue.value).where(ListValue.kind == ListKind.HOSPITAL_COMPONENT)
    ).all()
    assert set(components) == set(loader.HOSPITAL_COMPONENTS)
    plant = db.scalar(select(Location).where(Location.room == "Central HVAC Plant Room"))
    assert plant.department_id == engineering.id and plant.floor == "Ground"
    assert plant.unit == "HVAC, Boiler & Electrical Engineering"

    items = {item.serial_number or item.name: item for item in db.scalars(select(Item))}
    assert len(items) == 3 + 2 + 1 + 2
    chiller = items["EBARA-02"]
    assert chiller.name == "Absorption Chiller - Direct Fired"
    assert chiller.manufacturer == "Ebara" and chiller.model == "RGDKL036PG"
    assert chiller.location_id == plant.id and chiller.department_id == engineering.id
    assert chiller.custom_fields == {"operational_status": "Operational"}
    assert chiller.is_imported and chiller.asset_id.startswith("PIMS-HVC-")
    assert "Unit 2 of 3." in chiller.notes and "Capacity / rating: 350 TR" in chiller.notes

    ac = items["IH-AC-002"]
    assert ac.manufacturer is None and ac.model is None
    assert "Makes on this audit line: Dawlance, Haier, Gree" in ac.notes
    assert "not checked per unit" in ac.notes

    bms = items["BMS Building Management System"]  # a lot: one record, tag in the notes
    assert bms.status == ItemStatus.UNDER_REPAIR
    assert "Tag(s) on the audit line: BMS-CC-01" in bms.notes
    radio = items["RAD-HYT-01"]
    assert radio.category_id == tel.id and radio.manufacturer == "Hytera"
    # D-UTL-03 ("PIMS Utilities", no longer a component) is a unit of the main hospital.
    assert radio.department_id == engineering.id

    # Running it again adds nothing.
    loader.load(db, workbook(), admin.username, apply=True, report_path=str(tmp_path / "2.xlsx"))
    assert _count(db, Item) == 8 and _count(db, Location) == 1
    assert set(db.scalars(select(Department.code))) == set(six.DEPARTMENTS)


def test_a_merged_database_keeps_six_departments(
    db: Session, admin: User, small: None, tmp_path: Path
) -> None:
    """After merge_departments: the earlier department is switched off and its
    place is a unit of D-IH. The loader uses that place and never switches the
    earlier department back on."""
    main = Department(code="D-IH", name="Islamabad Hospital (Main)",
                      hospital_component="Islamabad Hospital (Main)")  # fmt: skip
    old = Department(code="D-IH-10", name="HVAC, Boiler & Electrical Engineering",
                     hospital_component="Islamabad Hospital (Main)", is_active=False)  # fmt: skip
    db.add_all([main, old])
    db.flush()
    plant = Location(department_id=main.id, block="Main Hospital Building", floor="Ground",
                     unit="HVAC, Boiler & Electrical Engineering",
                     room="Central HVAC Plant Room")  # fmt: skip
    db.add(plant)
    db.commit()

    loader.load(db, workbook(), admin.username, apply=True, report_path=str(tmp_path / "r.xlsx"))
    db.refresh(old)
    assert not old.is_active
    assert db.scalars(select(Location)).all() == [plant]
    chiller = db.scalar(select(Item).where(Item.serial_number == "EBARA-01"))
    assert chiller.location_id == plant.id and chiller.department_id == main.id


def test_an_unmerged_database_is_refused(
    db: Session, admin: User, small: None, tmp_path: Path
) -> None:
    db.add(Department(code="D-IH-10", name="HVAC, Boiler & Electrical Engineering"))
    db.commit()
    with pytest.raises(loader.BookError, match="merge_departments"):
        loader.load(db, workbook(), admin.username, apply=True,
                    report_path=str(tmp_path / "r.xlsx"))  # fmt: skip


def test_an_unknown_category_stops_everything(
    db: Session, admin: User, small: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(loader, "CATEGORY_CODES", {"HVAC & Cooling Systems": "HVC"})
    with pytest.raises(loader.BookError, match="Telecommunications & IT"):
        loader.load(db, workbook(), admin.username, apply=True,
                    report_path=str(tmp_path / "r.xlsx"))  # fmt: skip


def test_out_of_order_items_get_an_open_repair(
    db: Session, admin: User, small: None, tmp_path: Path
) -> None:
    from app.models import RepairLog
    from app.scripts import open_audit_repairs

    loader.load(db, workbook(), admin.username, apply=True, report_path=str(tmp_path / "r.xlsx"))
    opened = open_audit_repairs.open_repairs(db, admin)
    db.commit()
    assert [item.name for item in opened] == ["BMS Building Management System"]
    repair = db.scalar(select(RepairLog).where(RepairLog.item_id == opened[0].id))
    assert repair.is_open and repair.issue == "From the master inventory audit: Out of order"
    assert repair.previous_status == ItemStatus.IN_USE
    assert open_audit_repairs.open_repairs(db, admin) == []  # once only
