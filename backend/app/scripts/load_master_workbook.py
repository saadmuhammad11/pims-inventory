"""Loads the hospital's master workbook (PIMS_Inventory_System_Master.xlsx,
returned by PIMS on 2026-11-26) into the system.

    python -m app.scripts.load_master_workbook --file - --as <admin> \
        --report /tmp/r.xlsx < book.xlsx
    ... --apply      # without it nothing is kept (a dry run)

What it does, in this order:

1. Reference data, matched by code (re-running changes nothing new):
   - categories ("1. Categories"): renamed / created with the codes in
     CATEGORY_CODES; a code never changes once items carry it;
   - fields ("2. Fields per Category"): the category-specific rows become
     custom fields; of the "All Categories" rows those with no column of their
     own on an item (Operational Status, Installation Date) become a custom
     field of every category. Existing fields are left as they are;
   - the lists (item names, manufacturers, suppliers & contractors, funding
     sources, hospital components);
   - departments and locations. The hospital has six departments
     (app/scripts/hospital_departments.py, 2026-12-02); only those are created
     or switched on. Each row of "List - Departments" (a ward, a unit, an
     engineering section) is a *unit* of one of them - the department of its
     hospital component - and its places carry the unit's name
     (`locations.unit`). The sheet's department codes (D-IH-10, D-UTL-03, ...)
     stay the language of the constants below; `_unit_of` translates them.
     A database that still has those earlier departments switched on is
     refused: run app.scripts.merge_departments first.
2. Items ("Master Consolidated Inventory"): one line of the audit often counts
   many units ("577 split ACs, IH-AC-001 to 577"). Every unit becomes its own
   item, with its own asset id - the system tracks single things - unless the
   line is a lot (unit Lot / Job, or a tag naming a LOT / MISC collection).
   A tag range that matches the quantity gives each unit its tag; otherwise
   the line's tags go in the notes. Nothing is guessed: what the audit says
   and cannot be put in a field (several makes on one line, the capacity, the
   places, the remarks) goes in the notes word for word.
   Items go in through the bulk import (services.imports), one import per
   category, so they get asset numbers without gaps, history, audit rows and
   the "imported, no photo yet" flag - exactly like an uploaded register.
3. The fields the sheet marks compulsory are made compulsory last, so the
   import (an old register) is not refused for them; they are asked for when
   an item is edited or registered by hand.

The "Template - ..." sheets are not loaded: their filled rows are the
workbook's own yellow examples (the same plant the master inventory already
counts), and their white rows are empty.

The report (--report) lists every line of the audit and what was done with
it, every reference value created or changed, and the decisions taken here.
"""

import argparse
import io
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.models import (
    Category,
    CategoryField,
    Department,
    ImportBatch,
    ListValue,
    Location,
    User,
)
from app.models.enums import AreaType, FieldType, ImportStatus, ItemStatus, ListKind
from app.schemas.imports import ColumnMapping, ImportMapping
from app.scripts import hospital_departments as six
from app.services import imports as import_service
from app.services.reference import key_from_label

SOURCE = "PIMS_Inventory_System_Master.xlsx"

# --- how the hospital's categories map onto this system's --------------------------

# Category name in "1. Categories" -> category code (part of every asset id).
# HVC, ELE, ITE and MED are the codes the system already had for those kinds
# of equipment; their categories are renamed to the hospital's names.
CATEGORY_CODES = {
    "HVAC & Cooling Systems": "HVC",
    "Electrical & Power Generation": "ELE",
    "Steam Boilers & Heat Plants": "BLR",
    "Water Supply & Plumbing": "WTR",
    "Medical Gas Systems": "GAS",
    "Telecommunications & IT": "ITE",
    "Biomedical & Clinical Equipment": "MED",
}

# "All Categories" fields that are columns of every item already.
CORE_FIELDS = {
    "Asset Tag / QR Code": "the asset ID the system issues",
    "Hospital Component": "the department's hospital component",
    "Department / Ward": "department",
    "Specific Location / Room": "location",
    "Item Name": "name",
    "Manufacturer / Brand": "manufacturer",
    "Model Number": "model",
    "Serial Number": "serial number",
    "Supplier / Contractor": "supplier",
    "Funding Source": "funding source",
}
FIELD_KEYS = {"Installation Date / Year": "installation_date"}
FIELD_TYPES = {
    "Text": FieldType.TEXT,
    "Number": FieldType.NUMBER,
    "Date": FieldType.DATE,
    "Dropdown / List": FieldType.SELECT,
}
# Choices of the sheet's dropdown fields. The sheet names a list for each but
# gives its values only in the field's description; they are taken from
# there word for word. Operational Status: the six values the master
# inventory itself uses.
FIELD_OPTIONS = {
    "Operational Status": [
        "Operational",
        "Partially Operational",
        "Under Maintenance",
        "Out of Order",
        "Needs Replacement",
        "Critical",
    ],
    "Equipment Type / Sub-Type": ["Split", "Floor Standing", "Cassette", "AHU", "Chiller", "Pump"],
    "Compressor Inverter Type": ["Inverter (INV)", "Non-Inverter (Non-INV)"],
    "Refrigerant Gas Type": ["R22", "R410A", "R407C", "R134a", "Lithium Bromide"],
    "Voltage Level": ["11 kV HT", "415V 3-Phase", "230V 1-Phase"],
    "Number of Poles": ["Single Pole (1P)", "Double Pole (2P)", "3-Pole", "4-Pole"],
    "Operating Fuel": ["Natural Gas", "Diesel", "Dual Fuel", "Electric"],
    "Gas Service Type": ["Oxygen", "Nitrous Oxide", "Medical Air", "Vacuum", "AGSS"],
    "Port / Card Type": ["Analog Line", "Digital Line", "IP Line", "PRI Port", "GSM"],
}
OPERATIONAL_STATUS = "Operational Status"
# The system's own status for each operational status (the rest: in use).
SYSTEM_STATUS = {
    "Out of Order": ItemStatus.UNDER_REPAIR,
    "Under Maintenance": ItemStatus.UNDER_REPAIR,
}

# --- who owns what, and where it is ----------------------------------------------------

# Owning unit of the master inventory's plant, by category: the engineering
# sections of the "List - Departments" sheet, which look after it. (A line of
# ACs spans many wards, so a ward cannot own it.) The item is owned by the
# department that unit belongs to (`_unit_of`).
OWNER_BY_CATEGORY = {
    "HVC": "D-IH-10",  # HVAC, Boiler & Electrical Engineering
    "BLR": "D-IH-10",
    "GAS": "D-IH-10",  # no medical-gas department in the list
    "ELE": "D-UTL-01",  # Electrical Substations & Power Distribution
    "WTR": "D-UTL-02",  # Water Supply, Tube Wells & Plumbing
    "ITE": "D-UTL-03",  # Central Telephone Exchange & Telecom
}
# Which unit of the Departments sheet looks after each location of "List -
# Locations" (the sheet gives the hospital component only; a location in this
# system belongs to a department and a unit).
LOCATION_DEPARTMENTS = {
    "LOC-IH-001": "D-IH-10", "LOC-IH-002": "D-IH-10", "LOC-IH-003": "D-IH-01",
    "LOC-IH-004": "D-IH-06", "LOC-IH-005": "D-IH-09", "LOC-IH-006": "D-IH-07",
    "LOC-IH-007": "D-IH-05", "LOC-IH-008": "D-IH-02", "LOC-IH-009": "D-IH-02",
    "LOC-IH-010": "D-IH-03", "LOC-IH-011": "D-IH-03", "LOC-IH-012": "D-IH-03",
    "LOC-IH-013": "D-IH-10", "LOC-IH-014": "D-IH-01",
    "LOC-CC-001": "D-IH-10", "LOC-CC-002": "D-CC-02", "LOC-CC-003": "D-CC-01",
    "LOC-CC-004": "D-CC-01", "LOC-CC-005": "D-IH-10",
    "LOC-BCC-001": "D-IH-10", "LOC-BCC-002": "D-BCC-01", "LOC-BCC-003": "D-BCC-01",
    "LOC-CH-001": "D-UTL-01", "LOC-CH-002": "D-CH-01", "LOC-CH-003": "D-CH-02",
    "LOC-MCH-001": "D-IH-10", "LOC-MCH-002": "D-MCH-01", "LOC-MCH-003": "D-MCH-02",
    "LOC-MCH-004": "D-MCH-04", "LOC-MCH-005": "D-MCH-03",
    "LOC-EXT-001": "D-CH-01", "LOC-BC-001": "D-BC-01",
    "LOC-SUB-001": "D-UTL-01", "LOC-SUB-002": "D-UTL-01", "LOC-SUB-003": "D-UTL-01",
    "LOC-TEL-001": "D-UTL-03",
}  # fmt: skip
# The hospital's major departments (the hospital_component list), as PIMS
# named them on 2026-12-02 - the sheet's own column had nine. Value -> other
# spellings the sheets use for it. Only these are added or switched back on;
# a sheet value that matches none of them is not added.
HOSPITAL_COMPONENTS = {
    "Islamabad Hospital (Main)": "Islamabad Hospital",
    "Children Hospital": None,
    "Mother & Child Health (MCH)": "MCH, Mother & Child Health",
    "Cardiac Center": None,
    "Burn Care Center (BCC)": "BCC, Burn Care Center",
    "New 200 Bedded Emergency": None,
}
# Departments the sheet puts under a component that is no longer one
# (2026-12-02): the Extension split by side (the user's choice); Breast
# Cancer, the college and the utilities under the main hospital
# (provisional - to be confirmed by the hospital).
DEPARTMENT_COMPONENTS = {
    "D-EXT-01": "Children Hospital",
    "D-EXT-02": "Mother & Child Health (MCH)",
    "D-BC-01": "Islamabad Hospital (Main)",
    "D-EDU-01": "Islamabad Hospital (Main)",
    "D-UTL-01": "Islamabad Hospital (Main)",
    "D-UTL-02": "Islamabad Hospital (Main)",
    "D-UTL-03": "Islamabad Hospital (Main)",
}
# Facility type -> area type (decides the area-check checklist). Plant rooms
# and mixed clinical areas have none: an administrator sets it if checks
# are wanted there.
AREA_TYPES = {
    "Inpatient Ward": AreaType.WARD,
    "Inpatient": AreaType.WARD,
    "Critical Care": AreaType.ICU,
    "Surgical": AreaType.OPERATING_THEATRE,
    "Emergency": AreaType.EMERGENCY,
    "Laboratory": AreaType.LABORATORY,
    "Administration": AreaType.OFFICE,
    "Clinical Public": AreaType.CORRIDOR,
}
# Where a line of the audit is, when it names one place of the Locations
# list. Lines spread over many places have none (their places go in notes).
LINE_LOCATIONS = {
    **dict.fromkeys(
        [f"PIMS-HVAC-{n:03d}" for n in range(1, 10)], "LOC-IH-001"
    ),  # IH central plant
    **dict.fromkeys(
        ["PIMS-HVAC-010", "PIMS-HVAC-011", "PIMS-HVAC-012", "PIMS-HVAC-013",
         "PIMS-HVAC-016", "PIMS-HVAC-017", "PIMS-HVAC-018"], "LOC-BCC-001"
    ),
    **dict.fromkeys(
        ["PIMS-HVAC-019", "PIMS-HVAC-021", "PIMS-HVAC-022", "PIMS-HVAC-025",
         "PIMS-HVAC-026", "PIMS-HVAC-027", "PIMS-HVAC-028", "PIMS-HVAC-029",
         "PIMS-HVAC-030", "PIMS-HVAC-031"], "LOC-CC-001"
    ),
    "PIMS-HVAC-020": "LOC-CC-005",  # roof-top cooling towers
    "PIMS-HVAC-041": "LOC-EXT-001",  # JAICA VRV
    "PIMS-HVAC-042": "LOC-BC-001",
    "PIMS-BOIL-001": "LOC-IH-002", "PIMS-BOIL-002": "LOC-IH-002", "PIMS-BOIL-003": "LOC-IH-002",
    "PIMS-BOIL-004": "LOC-MCH-001",
    "PIMS-ELEC-008": "LOC-IH-006", "PIMS-ELEC-009": "LOC-IH-006", "PIMS-ELEC-010": "LOC-IH-006",
    "PIMS-ELEC-011": "LOC-CH-001",
    "PIMS-TEL-001": "LOC-TEL-001", "PIMS-TEL-005": "LOC-TEL-001",
}  # fmt: skip

# --- names and makes ---------------------------------------------------------------------

# The audit's name for a kind of equipment -> the name on the hospital's own
# Item Names list, where they are plainly the same thing (singular: each
# item is one unit). Other names are kept as the audit wrote them.
ITEM_NAMES = {
    "Direct Fired Absorption Chiller": "Absorption Chiller - Direct Fired",
    "Direct Fired Chiller/Heater": "Absorption Chiller - Direct Fired",
    "Chilled Water Primary Pump": "Centrifugal Chilled Water Pump",
    "Chilled Water Secondary Pump": "Centrifugal Chilled Water Pump",
    "Chilled Water Circulating Pump": "Centrifugal Chilled Water Pump",
    "Condenser Water Pump": "Centrifugal Condenser Water Pump",
    "Condenser Water Circulating Pump": "Centrifugal Condenser Water Pump",
    "Cooling Tower (Double Cell)": "Cooling Tower",
    "Cross Flow Cooling Tower": "Cooling Tower",
    "Induced Draft Cooling Tower": "Cooling Tower",
    "Central Air Handling Unit (AHU)": "Air Handling Unit (AHU)",
    "Decorative Fan Coil Unit (FCU)": "Fan Coil Unit (FCU)",
    "Split Air Conditioners": "Air Conditioner - Wall Mounted Split",
    "VRV Multi-Type Air Conditioning System": "Air Conditioner - VRV Multi-Split",
    "Packaged Gas-Fired Steam Boiler": "Steam Boiler - Packaged Gas Fired",
    "Deep Tube Well Turbine Pump & Motor": "Deep Tube Well Turbine Pump",
    "Submersible Deep Well Pump & Motor": "Deep Tube Well Submersible Pump",
    "Water Storage Tanks (Overhead & Underground)": "Potable Water Storage Reservoir",
    "Secondary Booster Water Pumps": "Secondary Water Booster Pump",
    "Power Distribution Transformers": "High Voltage Power Transformer",
    "Vacuum Circuit Breakers (VCB)": "Vacuum Circuit Breaker (VCB)",
    "Air Circuit Breakers (ACB)": "Air Circuit Breaker (ACB)",
    "Power Factor Improvement (PFI) Panels": "Power Factor Improvement (PFI) Panel",
    "Diesel Generator Control & ATS Panels": "Diesel Generator Control & ATS Panel",
    "Main LT Power Distribution Panels": "Main LT Distribution Board",
    "Medical Water Ring Vacuum Pumps": "Medical Vacuum Pump Station",
    "Oil-Free Medical Air Compressor": "Medical Air Compressor Station",
    "Medical Refrigerant Air Dryers": "Medical Refrigerant Air Dryer",
    "Central Medical Gas Manifold & Distribution": "Medical Gas Cylinder Manifold",
    "Standard Analog Telephone Sets": "Standard Analog Telephone Set",
    "Public Address System Amplifiers & Speakers": "Public Address Amplifier & Speaker Network",
}
# Words the audit puts where a make goes that are not a make.
NOT_A_MAKE = {
    "local", "submersible", "turbine", "local / turbine", "reinforced concrete", "industrial",
    "automated", "automated / capacitive", "custom fabricated", "heavy duty copper",
    "standard telecom", "commercial / industrial", "centrifugal 2-inch",
    "high pressure brass/copper", "standard hospital spec",
}  # fmt: skip
# The audit's spelling of a make -> the Manufacturers list's, where the list
# has it under a longer name ("Marley China" is Marley, made in China).
MAKES = {
    "KSB / Siemens": "KSB Pumps",  # KSB pump, Siemens motor (in the notes)
    "Marley China": "Marley",
    "McQuay Malaysia": "McQuay",
    "ASEA Sweden": "ASEA",
    "Hirakawa Japan": "Hirakawa",
    "Hitachi Japan": "Hitachi",
    "Tokyo Japan": "Tokyo Japan (SRM)",
    "TOA Japan": "TOA Corporation",
    "Aastra Dialog": "Mitel / Aastra",
}

LOT_UNITS = {"lot", "job"}
TAG_RANGE = re.compile(r"^(?P<prefix>.*?)(?P<start>\d+)\s+to\s+(?P<end>\d+)$", re.IGNORECASE)


# --- reading the workbook ----------------------------------------------------------------


class BookError(Exception):
    pass


Row = dict[str, Any]


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = " ".join(str(value).split())
    return text or None


def _table(book: Any, sheet: str, header_row: int) -> list[Row]:
    if sheet not in book.sheetnames:
        raise BookError(f"The workbook has no sheet '{sheet}'")
    rows = list(book[sheet].iter_rows(min_row=header_row, values_only=True))
    headers = [_text(cell) or f"Column {i + 1}" for i, cell in enumerate(rows[0])]
    table = []
    for number, cells in enumerate(rows[1:], start=header_row + 1):
        row = {header: _text(cell) for header, cell in zip(headers, cells, strict=False)}
        if any(value for value in row.values()):
            row["_row"] = number
            table.append(row)
    return table


@dataclass
class Book:
    categories: list[Row]
    fields: list[Row]
    departments: list[Row]
    locations: list[Row]
    item_names: list[Row]
    manufacturers: list[Row]
    suppliers: list[Row]
    funding: list[Row]
    lines: list[Row]


def read_book(data: bytes) -> Book:
    book = load_workbook(io.BytesIO(data), data_only=True, read_only=False)

    def named(sheet: str, header_row: int, first: str) -> list[Row]:
        # Rows the hospital left as just an id ("CAT-08", "D-NEW-03" + "Add").
        return [row for row in _table(book, sheet, header_row) if row.get(first)]

    lines = [
        row
        for row in _table(book, "Master Consolidated Inventory", 3)
        if (row.get("Asset ID") or "").startswith("PIMS-")
    ]
    return Book(
        categories=named("1. Categories", 4, "Category Name"),
        fields=named("2. Fields per Category", 4, "Field / Attribute Name"),
        departments=named("List - Departments", 4, "Department / Ward Name"),
        locations=named("List - Locations", 4, "Room / Specific Area Name"),
        item_names=named("List - Item Names", 4, "Standardized Item Name"),
        manufacturers=named("List - Manufacturers", 4, "Approved Manufacturer / Brand"),
        suppliers=named("List - Suppliers & Contractors", 4, "Supplier / Contractor Name"),
        funding=named("List - Funding Sources", 4, "Funding Source Name"),
        lines=lines,
    )


# --- the report --------------------------------------------------------------------------


@dataclass
class Report:
    reference: list[tuple[str, str, str, str]] = field(default_factory=list)
    lines: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    imports: list[dict[str, Any]] = field(default_factory=list)

    def ref(self, kind: str, value: str, action: str, detail: str = "") -> None:
        self.reference.append((kind, value, action, detail))

    def save(self, path: str, applied: bool) -> None:
        book = Workbook()
        bold, head = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3A5F")

        def sheet(title: str, headers: list[str], rows: list[list[Any]], widths: list[int]) -> None:
            ws = book.create_sheet(title)
            ws.append(headers)
            for cell in ws[1]:
                cell.font, cell.fill = bold, head
            for row in rows:
                ws.append([_safe(value) for value in row])
            for index, width in enumerate(widths):
                ws.column_dimensions[chr(65 + index)].width = width
            for row in ws.iter_rows(min_row=2):
                for cell in row:
                    cell.alignment = Alignment(wrap_text=True, vertical="top")
            ws.freeze_panes = "A2"

        book.remove(book.active)
        units = sum(line["units"] for line in self.lines)
        summary = [
            ["Source", SOURCE],
            ["Mode", "APPLIED - saved" if applied else "DRY RUN - nothing was saved"],
            ["Audit lines", len(self.lines)],
            ["Units on those lines", sum(line["quantity"] for line in self.lines)],
            ["Items created" if applied else "Items that would be created", units],
            *[[f"Import #{i['id']}: {i['category']}", i["result"]] for i in self.imports],
        ]
        sheet("Summary", ["", ""], summary, [40, 90])
        sheet("Decisions", ["Decision or question"], [[n] for n in self.notes], [140])
        sheet(
            "Audit lines",
            ["Line", "Category", "Name in the audit", "Name used", "Qty", "Unit", "Items",
             "Tags", "Make used", "Department", "Location", "Operational status",
             "System status", "Notes on each item"],
            [[line[k] for k in ("line", "category", "audit_name", "name", "quantity", "unit",
                                "units", "tags", "make", "department", "location",
                                "operational", "status", "notes")]
             for line in self.lines],
            [16, 22, 34, 34, 6, 7, 7, 30, 22, 14, 22, 18, 14, 80],
        )  # fmt: skip
        sheet("Reference data", ["What", "Value", "Action", "Detail"],
              [list(r) for r in self.reference], [22, 50, 18, 80])  # fmt: skip
        book.save(path)


def _safe(value: Any) -> Any:
    # Never a formula, whatever the text starts with.
    if isinstance(value, str) and value and value[0] in "=+-@":
        return "'" + value
    return value


# --- 1. reference data -------------------------------------------------------------------


@dataclass
class Context:
    categories: dict[str, Category] = field(default_factory=dict)  # by sheet name
    # The sheet's department code -> (one of the six departments, unit name).
    units: dict[str, tuple[Department, str]] = field(default_factory=dict)
    locations: dict[str, Location] = field(default_factory=dict)  # by LOC code
    required_fields: list[CategoryField] = field(default_factory=list)


def _master_category(name: str, ctx: Context) -> Category:
    """The master inventory says 'HVAC & Cooling' for 'HVAC & Cooling Systems'."""
    for sheet_name, category in ctx.categories.items():
        if sheet_name == name or sheet_name.startswith(name):
            return category
    raise BookError(f"Category '{name}' of the master inventory is not on the Categories sheet")


def setup_categories(db: Session, book: Book, ctx: Context, report: Report) -> None:
    for row in book.categories:
        name = row["Category Name"]
        if (row.get("Action (Choose)") or "").lower() == "remove":
            report.notes.append(
                f"Category '{name}' is marked Remove: left alone (nothing is deleted)."
            )
            continue
        code = CATEGORY_CODES.get(name)
        if code is None:
            raise BookError(f"New category '{name}': give it a code in CATEGORY_CODES first")
        description = row.get("Category Description & Equipment Scope")
        category = db.scalar(select(Category).where(Category.code == code))
        if category is None:
            category = Category(name=name, code=code, description=description)
            db.add(category)
            report.ref("Category", name, "created", f"code {code}")
        else:
            changed = []
            if category.name != name:
                changed.append(f"renamed from '{category.name}'")
                category.name = name
            if description and category.description != description:
                category.description = description
                changed.append("description from the sheet")
            if not category.is_active:
                category.is_active = True
                changed.append("reactivated")
            report.ref("Category", name, "updated" if changed else "unchanged",
                       f"code {code}; " + "; ".join(changed))  # fmt: skip
        ctx.categories[name] = category
    db.flush()


def _field_spec(row: Row) -> tuple[str, FieldType, list[str] | None, bool, str | None]:
    label = row["Field / Attribute Name"]
    kind = FIELD_TYPES.get(row.get("Data Type") or "")
    if kind is None:
        raise BookError(f"Field '{label}': unknown data type '{row.get('Data Type')}'")
    options = None
    if kind == FieldType.SELECT:
        options = FIELD_OPTIONS.get(label)
        if not options:
            raise BookError(f"Dropdown field '{label}' has no choices in FIELD_OPTIONS")
    required = (row.get("Compulsory? (Yes/No)") or "").lower() == "yes"
    help_text = row.get("Description & Guidance")
    return label, kind, options, required, help_text


def _ensure_field(db: Session, category: Category, row: Row, report: Report, ctx: Context) -> None:
    label, kind, options, required, help_text = _field_spec(row)
    key = FIELD_KEYS.get(label) or key_from_label(label)
    existing = next((f for f in category.fields if f.key == key), None)
    if existing is None:
        existing = next((f for f in category.fields if f.label.lower() == label.lower()), None)
    if existing is not None:
        if existing.field_type != kind or (
            kind == FieldType.SELECT and existing.options != options
        ):
            report.notes.append(
                f"{category.name}: field '{label}' already exists with another type or choices;"
                " left as it is."
            )
        else:
            report.ref("Field", f"{category.name}: {label}", "unchanged", key)
        if required and not existing.is_required:
            ctx.required_fields.append(existing)
        return
    created = CategoryField(
        category_id=category.id,
        key=key,
        label=label,
        field_type=kind,
        options=options,
        help_text=help_text,
        is_required=False,  # made compulsory after the import (see module docstring)
        display_order=max((f.display_order for f in category.fields), default=0) + 10,
    )
    db.add(created)
    category.fields.append(created)
    if required:
        ctx.required_fields.append(created)
    detail = f"{kind.value}" + (f": {', '.join(options)}" if options else "")
    report.ref("Field", f"{category.name}: {label}", "created",
               f"key {key}; {detail}" + ("; compulsory" if required else ""))  # fmt: skip


def setup_fields(db: Session, book: Book, ctx: Context, report: Report) -> None:
    for row in book.fields:
        label = row["Field / Attribute Name"]
        if (row.get("Action (Keep/Remove/Rename)") or "").lower() == "remove":
            report.notes.append(f"Field '{label}' is marked Remove: not added.")
            continue
        scope = row.get("Category") or ""
        if scope == "All Categories":
            if label in CORE_FIELDS:
                report.ref("Field", f"All categories: {label}", "built in",
                           f"held by {CORE_FIELDS[label]}")  # fmt: skip
                continue
            for category in ctx.categories.values():
                _ensure_field(db, category, row, report, ctx)
            continue
        category = ctx.categories.get(scope)
        if category is None:
            raise BookError(f"Field '{label}' names an unknown category '{scope}'")
        _ensure_field(db, category, row, report, ctx)
    db.flush()


def _component(code: str, name: str | None) -> str | None:
    """A department's hospital component: DEPARTMENT_COMPONENTS, else the
    sheet's value matched to HOSPITAL_COMPONENTS (any capitals, or an alias),
    else None."""
    if code in DEPARTMENT_COMPONENTS:
        return DEPARTMENT_COMPONENTS[code]
    if not name:
        return None
    wanted = name.strip().lower()
    for value, aliases in HOSPITAL_COMPONENTS.items():
        spellings = [value, *(aliases or "").split(",")]
        if wanted in {s.strip().lower() for s in spellings}:
            return value
    return None


def _ensure_value(
    db: Session, kind: ListKind, value: str, report: Report, **extra: Any
) -> ListValue:
    entry = db.scalar(select(ListValue).where(ListValue.kind == kind, ListValue.value.ilike(value)))
    if entry is None:
        entry = ListValue(kind=kind, value=value, **extra)
        db.add(entry)
        report.ref(f"List: {kind.value}", value, "added", extra.get("code") or "")
    else:
        changed = [k for k, v in extra.items() if v is not None and getattr(entry, k) != v]
        for name in changed:
            setattr(entry, name, extra[name])
        if not entry.is_active:
            entry.is_active = True
            changed.append("is_active")
        report.ref(f"List: {kind.value}", value, "updated" if changed else "unchanged",
                   ", ".join(changed))  # fmt: skip
    return entry


def _details(row: Row, *columns: str) -> str | None:
    parts = [f"{column}: {row[column]}" for column in columns if row.get(column)]
    return "\n".join(parts) or None


def setup_lists(db: Session, book: Book, ctx: Context, report: Report) -> None:
    for row in book.item_names:
        category = ctx.categories.get(row.get("Primary Category") or "")
        _ensure_value(
            db, ListKind.ITEM_NAME, row["Standardized Item Name"], report,
            code=row.get("Item Code"),
            category_id=category.id if category else None,
            aliases=row.get("Alternative Names Found in Audits"),
            details=_details(row, "Description & Scope", "Standard Units"),
        )  # fmt: skip
    for row in book.manufacturers:
        _ensure_value(
            db, ListKind.MANUFACTURER, row["Approved Manufacturer / Brand"], report,
            code=row.get("MFR Code"),
            details=_details(row, "Country of Origin", "Primary Equipment Domain",
                             "Comments / Local Support Status"),
        )  # fmt: skip
    for row in book.suppliers:
        _ensure_value(
            db, ListKind.SUPPLIER, row["Supplier / Contractor Name"], report,
            code=row.get("Supplier ID"),
            details=_details(row, "Specialty / Service Domain", "Past Projects / Contracts at PIMS",
                             "Performance / Maintenance Status"),
        )  # fmt: skip
    for row in book.funding:
        _ensure_value(
            db, ListKind.FUNDING_SOURCE, row["Funding Source Name"], report,
            code=row.get("Fund Code"),
            details=_details(row, "Agency / Entity Type", "Associated PIMS Projects in Sources",
                             "Accounting Treatment", "Comments / Audit Rules"),
        )  # fmt: skip
    for value, aliases in HOSPITAL_COMPONENTS.items():
        _ensure_value(db, ListKind.HOSPITAL_COMPONENT, value, report, aliases=aliases)
    db.flush()


def _unit_of(ctx: Context, code: str) -> tuple[Department, str]:
    """The sheet's department code -> (the department of the six, unit name)."""
    try:
        return ctx.units[code]
    except KeyError:
        raise BookError(f"Department {code} is used but is not on the Departments sheet") from None


def setup_departments(db: Session, book: Book, ctx: Context, report: Report) -> None:
    sheet_codes = {row["Dept Code"] for row in book.departments}
    if active := six.still_active(db, sheet_codes):
        raise BookError(
            f"Departments {', '.join(active)} are still switched on: merge them into the "
            "hospital's six first (python -m app.scripts.merge_departments)"
        )
    departments, changes = six.ensure_departments(db)
    for code, department in departments.items():
        report.ref("Department", f"{code} {department.name}", changes.get(code, "unchanged"))

    for row in book.departments:
        code, name = row["Dept Code"], row["Department / Ward Name"]
        if (row.get("Action (Keep/Remove/Rename)") or "").lower() == "remove":
            report.notes.append(f"Department {code} '{name}' is marked Remove: not added.")
            continue
        sheet = row.get("Hospital Component")
        hospital = _component(code, sheet)
        if sheet and hospital is None:
            report.notes.append(
                f"Department {code} '{name}': hospital component '{sheet}' is not one of "
                f"HOSPITAL_COMPONENTS - put under {six.DEFAULT}; add it to DEPARTMENT_COMPONENTS."
            )
        department = departments[six.target(hospital)]
        unit = six.unit_name(name)
        ctx.units[code] = (department, unit)
        report.ref("Unit", f"{code} {name}", "unit of a department",
                   f"'{unit}' of {department.code} {department.name}")  # fmt: skip
    for code in {*OWNER_BY_CATEGORY.values(), *LOCATION_DEPARTMENTS.values()}:
        _unit_of(ctx, code)

    for row in book.locations:
        code = row["Location Code"]
        if (row.get("Action (Keep/Remove/Rename)") or "").lower() == "remove":
            continue
        owner = LOCATION_DEPARTMENTS.get(code)
        if owner is None:
            report.notes.append(
                f"Location {code} ({row['Room / Specific Area Name']}) is new: add which "
                "department looks after it to LOCATION_DEPARTMENTS; not added."
            )
            continue
        department, unit = _unit_of(ctx, owner)
        block = row.get("Building / Block") or row.get("Hospital Component") or "-"
        # "Ground Floor" -> "Ground": the system shows it as "Floor Ground".
        floor = re.sub(r"\s+Floor$", "", row.get("Floor / Level") or "-") or "-"
        room = row["Room / Specific Area Name"]
        location = db.scalar(
            select(Location).where(
                Location.department_id == department.id,
                Location.block == block,
                Location.unit == unit,
                Location.floor == floor,
                Location.room == room,
            )
        )
        area = AREA_TYPES.get(row.get("Facility Type") or "")
        if location is None:
            location = Location(
                department_id=department.id, block=block, unit=unit, floor=floor, room=room,
                area_type=area,
            )  # fmt: skip
            db.add(location)
            report.ref("Location", f"{code} {room}", "created",
                       f"{department.code}, unit '{unit}'; {block}, {floor}; area type "
                       f"{area.value if area else 'not set'}")  # fmt: skip
        else:
            location.is_active = True
            report.ref("Location", f"{code} {room}", "unchanged",
                       f"{department.code}, unit '{unit}'")  # fmt: skip
        ctx.locations[code] = location
    db.flush()


# --- 2. items ----------------------------------------------------------------------------


def unit_tags(tag: str | None, quantity: int) -> list[str] | None:
    """One tag per unit when the audit's tag is a plain range of exactly the
    line's quantity ('IH-AC-001 to 577'); a single unit keeps its tag."""
    if not tag:
        return None
    if quantity == 1:
        return [tag]
    found = TAG_RANGE.match(tag)
    if not found:
        return None
    start, end = int(found["start"]), int(found["end"])
    if end - start + 1 != quantity:
        return None
    width = len(found["start"])
    return [f"{found['prefix']}{n:0{width}d}" for n in range(start, end + 1)]


def is_lot(tag: str | None, unit: str | None) -> bool:
    return (unit or "").lower() in LOT_UNITS or bool(re.search(r"\b(LOT|MISC)\b", tag or ""))


def make_for(raw: str | None, known: dict[str, str]) -> tuple[str | None, str | None]:
    """(make to record, note). `known`: the Manufacturers list, lower case ->
    its spelling. Several makes on one line, or a word that is not a make,
    leave the make empty and say what the audit had."""
    if not raw:
        return None, None
    if raw.lower() in known:
        return known[raw.lower()], None
    if raw in MAKES:
        note = "Motor: Siemens (audit: 'KSB / Siemens')" if raw == "KSB / Siemens" else None
        return MAKES[raw], note
    if raw.lower() in NOT_A_MAKE:
        return None, f"Make in the audit: {raw}"
    if "," in raw or " / " in raw:
        return None, f"Makes on this audit line: {raw}"
    return raw, None


@dataclass
class UnitRow:
    category: Category
    cells: list[Any]


HEADERS = ["Item name", "Make", "Model", "Serial / tag", "Department", "Location", "Status",
           "Operational Status", "Notes"]  # fmt: skip


def _location_text(location: Location) -> str:
    return import_service._location_label(location)


def build_rows(db: Session, book: Book, ctx: Context, report: Report) -> list[UnitRow]:
    known_makes = {
        entry.value.lower(): entry.value
        for entry in db.scalars(select(ListValue).where(ListValue.kind == ListKind.MANUFACTURER))
    }
    rows: list[UnitRow] = []
    for line in book.lines:
        line_id = line["Asset ID"]
        category = _master_category(line["Asset Category"] or "", ctx)
        owner, owner_unit = _unit_of(ctx, OWNER_BY_CATEGORY[category.code])
        quantity_text = line.get("Qty") or "1"
        try:
            quantity = int(float(quantity_text))
        except ValueError:
            raise BookError(f"{line_id}: quantity '{quantity_text}' is not a number") from None
        unit, tag = line.get("Unit"), line.get("Serial / Tag No.")
        lot = is_lot(tag, unit)
        count = 1 if lot else quantity
        tags = None if lot else unit_tags(tag, quantity)

        audit_name = line.get("Equipment Name / Item Description") or line_id
        name = ITEM_NAMES.get(audit_name, audit_name)
        make, make_note = make_for(line.get("Make / Brand"), known_makes)
        model = line.get("Model No. / Technical Spec")
        operational = line.get("Operational Status")
        if operational not in FIELD_OPTIONS[OPERATIONAL_STATUS]:
            raise BookError(f"{line_id}: operational status '{operational}' is not on the list")
        status = SYSTEM_STATUS.get(operational, ItemStatus.IN_USE)
        location_code = LINE_LOCATIONS.get(line_id)
        location = ctx.locations.get(location_code) if location_code else None
        places = ", ".join(filter(None, [line.get("Hospital Component"),
                                         line.get("Department / Ward / System"),
                                         line.get("Specific Location / Room")]))  # fmt: skip

        notes = [
            f"From the PIMS master inventory, line {line_id}"
            + (f" ({quantity} {unit or 'units'} recorded together)." if quantity > 1 else "."),
        ]
        if lot:
            notes.append(f"One record for the whole line: {quantity} {unit or ''}".strip() + ".")
        if name != audit_name:
            notes.append(f"Name in the audit: {audit_name}")
        if make_note:
            notes.append(make_note)
        if make is None and model:
            notes.append(f"Model / spec on the audit line: {model}")
            model = None
        if line.get("Capacity / Rating"):
            notes.append(f"Capacity / rating: {line['Capacity / Rating']}")
        if not tags and tag:
            notes.append(f"Tag(s) on the audit line: {tag}")
        notes.append(f"Where (audit): {places}")
        if line.get("Condition / Maintenance Remarks"):
            notes.append(f"Remarks (audit): {line['Condition / Maintenance Remarks']}")
        if quantity > 1 and not lot and operational != "Operational":
            notes.append(f"'{operational}' is the status of the whole line, not checked per unit.")

        for index in range(count):
            serial = tags[index] if tags else None
            unit_notes = list(notes)
            if count > 1:
                unit_notes.insert(1, f"Unit {index + 1} of {count}.")
            rows.append(
                UnitRow(
                    category=category,
                    cells=[
                        name,
                        make,
                        model,
                        serial,
                        owner.code,
                        _location_text(location) if location else None,
                        status.value.replace("_", " "),
                        operational,
                        "\n".join(unit_notes),
                    ],
                )  # fmt: skip
            )
        report.lines.append(
            {
                "line": line_id,
                "category": category.name,
                "audit_name": audit_name,
                "name": name,
                "quantity": quantity,
                "unit": unit,
                "units": count,
                "tags": (f"{tags[0]} ... {tags[-1]}" if tags and len(tags) > 1
                         else tags[0] if tags else f"(in notes) {tag or ''}"),
                "make": make or "(empty - see notes)",
                "department": f"{owner.code} ({owner_unit})",
                "location": location.room if location else "(none - places in notes)",
                "operational": operational,
                "status": status.value,
                "notes": "\n".join(notes),
            }
        )  # fmt: skip
    return rows


def _mapping(category: Category, ctx: Context) -> ImportMapping:
    targets = ["name", "manufacturer", "model", "serial_number", "department", "location",
               "status", f"custom.{key_from_label(OPERATIONAL_STATUS)}", "notes"]  # fmt: skip
    return ImportMapping(
        header_row=1,
        columns=[ColumnMapping(index=i, target=t) for i, t in enumerate(targets)],
    )


# --- running it --------------------------------------------------------------------------


def load(db: Session, data: bytes, username: str, *, apply: bool, report_path: str) -> Report:
    report = Report()
    user = db.scalar(select(User).where(User.username == username, User.is_active))
    if user is None or user.role != "admin":
        raise BookError(f"'{username}' is not an active administrator")
    db.info["actor_id"] = user.id  # the activity log names who loaded it
    book = read_book(data)
    ctx = Context()

    setup_categories(db, book, ctx, report)
    setup_fields(db, book, ctx, report)
    setup_lists(db, book, ctx, report)
    setup_departments(db, book, ctx, report)
    rows = build_rows(db, book, ctx, report)
    report.notes += DECISIONS
    if apply:
        db.commit()  # reference data first: the imports read it

    by_category: dict[int, list[UnitRow]] = defaultdict(list)
    for row in rows:
        by_category[row.category.id].append(row)
    for category_id, unit_rows in by_category.items():
        category = db.get(Category, category_id)
        assert category is not None
        filename = f"{SOURCE} - {category.name}"
        done = db.scalar(
            select(ImportBatch).where(
                ImportBatch.filename == filename, ImportBatch.status == ImportStatus.IMPORTED
            )
        )
        if done is not None:
            report.imports.append({"id": done.id, "category": category.name,
                                   "result": "already imported - skipped"})  # fmt: skip
            continue
        batch = ImportBatch(
            category_id=category.id,
            filename=filename,
            sheet="Master Consolidated Inventory",
            sheet_names=["Master Consolidated Inventory"],
            raw_rows=[HEADERS, *[row.cells for row in unit_rows]],
            created_by_id=user.id,
        )
        db.add(batch)
        db.flush()
        mapping = _mapping(category, ctx)
        checked = import_service.validate(db, batch, mapping)
        summary = import_service.summarise(checked)
        problems = Counter(
            message.message for row in checked for message in [*row.errors, *row.warnings]
        )
        result = (f"{summary.rows} rows: {summary.valid} clean, {summary.warnings} with a "
                  f"warning, {summary.errors} refused")  # fmt: skip
        if problems:
            result += "; " + "; ".join(f"{n} x {m}" for m, n in problems.most_common(6))
        if apply:
            batch.mapping = mapping.model_dump(mode="json")
            db.commit()
            import_service.commit(db, batch, user, include_warnings=True, skip_duplicates=True)
            db.refresh(batch)
            result += (f" -> imported {batch.imported_count}, skipped {batch.skipped_count}, "
                       f"failed {batch.failed_count}")  # fmt: skip
        report.imports.append({"id": batch.id, "category": category.name, "result": result})

    # 3. compulsory fields, now that the register is in.
    for category_field in ctx.required_fields:
        category_field.is_required = True
    if apply:
        db.commit()
    else:
        db.rollback()
    report.save(report_path, applied=apply)
    return report


DECISIONS = [
    "Each unit on an audit line is its own item with its own asset ID and QR sticker; lines "
    "counted as a Lot or Job, or tagged LOT / MISC, are one record.",
    "A tag range on the line that matches the quantity (IH-AC-001 to 577) gives each unit its "
    "tag in the serial / tag field, so a search or scan of the old tag finds it. Other lines "
    "keep their tags in the notes.",
    'Several makes on one line ("Dawlance, Haier, Gree ..."): the make is left empty and the '
    "list is in the notes - fill it in when the unit is stickered. The make is compulsory, so "
    "the item will ask for it when edited.",
    "Plant equipment is owned by the department of the engineering section that looks after "
    "it (HVAC, boilers and medical gases: D-IH-10; electrical: D-UTL-01; water: D-UTL-02; "
    "telecom: D-UTL-03 - all units of Islamabad Hospital (Main), D-IH). Its manager sees it; "
    "other departments' staff see it read-only when they scan it.",
    "The hospital has six departments (2026-12-02). Every row of the Departments sheet is a "
    "unit of the department of its hospital component; its places carry the unit's name.",
    "Operational status is kept as given, in the new 'Operational Status' field. Out of Order "
    "and Under Maintenance also set the system status to 'under repair'.",
    "'Template - ...' sheets were not loaded: their rows are the workbook's examples (the same "
    "plant the master inventory counts), and the rows for the hospital are empty.",
    "Existing fields of the renamed categories were kept (e.g. HVAC 'Refrigerant type' beside "
    "the sheet's 'Refrigerant Gas Type'). Switch off the ones no longer wanted in "
    "Categories & fields.",
    "Furniture (FUR) and Vehicles (VEH) are not on the Categories sheet; they were left active.",
    "The 'Biomedical & Clinical Equipment' category (the former Medical Equipment, code MED) "
    "has no items in the master inventory - the hospital marked it 'to be populated'.",
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--file", required=True, help="The workbook, or - for standard input")
    parser.add_argument("--as", dest="username", required=True, help="An administrator")
    parser.add_argument("--report", required=True, help="Where to write the report (.xlsx)")
    parser.add_argument("--apply", action="store_true", help="Keep the result (default: dry run)")
    args = parser.parse_args()
    configure_logging()
    data = sys.stdin.buffer.read() if args.file == "-" else open(args.file, "rb").read()  # noqa: SIM115
    with get_sessionmaker()() as db:
        try:
            report = load(db, data, args.username, apply=args.apply, report_path=args.report)
        except BookError as problem:
            db.rollback()
            sys.exit(f"Stopped, nothing saved: {problem}")
    units = sum(line["units"] for line in report.lines)
    verb = "Created" if args.apply else "Dry run - would create"
    print(f"{verb} {units} items from {len(report.lines)} audit lines. Report: {args.report}")
    for entry in report.imports:
        print(f"  #{entry['id']} {entry['category']}: {entry['result']}")


if __name__ == "__main__":
    main()
