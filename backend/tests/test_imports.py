"""Bulk import from Excel / CSV."""

import io
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy.orm import Session

from app.core import clock
from app.models import AuditLog, Category, CategoryField, Department, Item, Location, StatusHistory
from app.models.enums import FieldType, ItemStatus
from app.services import import_parsing as parsing
from app.services import import_values as values
from app.services.imports import suggest
from tests.test_items import create

API = "/api/v1"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# --- reading values ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cell", "order", "expected", "warned"),
    [
        ("25/03/2021", "dmy", date(2021, 3, 25), False),
        ("03/04/2021", "dmy", date(2021, 4, 3), False),  # day first: 3 April
        ("03/04/2021", "mdy", date(2021, 3, 4), False),
        ("3-4-21", "dmy", date(2021, 4, 3), False),
        ("25.03.2021", "dmy", date(2021, 3, 25), False),
        ("2021-03-25", "dmy", date(2021, 3, 25), False),
        ("2021/03/25", "mdy", date(2021, 3, 25), False),
        ("2021-03-25 00:00:00", "dmy", date(2021, 3, 25), False),
        ("25/03/2021 10:30", "dmy", date(2021, 3, 25), False),
        ("25-Mar-2021", "dmy", date(2021, 3, 25), False),
        ("25 March 2021", "dmy", date(2021, 3, 25), False),
        ("5th Sept, 2019", "dmy", date(2019, 9, 5), False),
        ("March 25, 2021", "dmy", date(2021, 3, 25), False),
        ("12-Dec-98", "dmy", date(1998, 12, 12), False),
        ("03/25/2021", "dmy", date(2021, 3, 25), True),  # cannot be day/month: says so
        ("25/03/2021", "mdy", date(2021, 3, 25), True),
        (44280, "dmy", date(2021, 3, 25), True),  # Excel's day count
    ],
)
def test_dates_are_read_in_many_formats(
    cell: Any, order: str, expected: date, warned: bool
) -> None:
    found, warning = values.as_date(cell, order)
    assert found == expected
    assert bool(warning) is warned


@pytest.mark.parametrize(
    "cell", ["31/02/2021", "13/13/2021", "2019", 2019, "soon", "25/03", "1/1/1800", True, 5]
)
def test_unreadable_dates_are_refused_not_guessed(cell: Any) -> None:
    with pytest.raises(values.BadValue):
        values.as_date(cell)


def test_numbers_and_amounts_stored_as_text() -> None:
    assert values.as_number(" 1,200 ") == 1200 and isinstance(values.as_number("16.0"), int)
    assert values.as_number("3.5") == 3.5
    assert values.as_money("Rs. 1,25,000/-") == Decimal("125000.00")
    assert values.as_money("PKR 4500.5") == Decimal("4500.50")
    assert values.as_money(1200) == Decimal("1200.00")
    assert values.as_text(12345.0) == "12345"  # serial number typed into a number cell
    assert values.as_rating("8/10") == 8 and values.as_rating(10) == 10
    assert values.as_boolean("Y") is True and values.as_boolean("no") is False
    assert values.as_choice("HIGH", ["high", "low"]) == "high"
    assert values.as_status("Working") == ItemStatus.IN_USE
    assert values.as_status("out of order") == ItemStatus.UNDER_REPAIR
    for bad, convert in [
        ("12 GB", values.as_number),
        ("-5", values.as_money),
        ("cheap", values.as_money),
        ("11", values.as_rating),
        ("good", values.as_rating),
        ("maybe", values.as_boolean),
        ("lost", values.as_status),
    ]:
        with pytest.raises(values.BadValue):
            convert(bad)
    assert all(values.is_blank(v) for v in (None, "", " - ", "N/A", "nil", "NA"))
    assert not values.is_blank(0) and not values.is_blank("0")


# --- reading files ------------------------------------------------------------------------


def xlsx(rows: list[list[Any]], merges: list[str] = (), sheets: dict | None = None) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Register"
    for row in rows:
        sheet.append(row)
    for cells in merges:
        sheet.merge_cells(cells)
    for name, extra in (sheets or {}).items():
        other = workbook.create_sheet(name)
        for row in extra:
            other.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


MESSY = [
    ["PIMS - Radiology Department Asset Register 2023", None, None, None, None, None],
    [None] * 6,
    [None, None, None, "Purchase", None, None],  # merged group heading
    ["Sr. No", "Item Name ", "Serial No.", "Date", "Cost", "Remarks"],
    [1, "  X-Ray machine  ", "XR-100", datetime(2021, 3, 25), "Rs. 1,250,000/-", "Room 1"],
    [None] * 6,  # a blank row in the middle
    [2, "Ultrasound", 55501.0, "25/03/2021", 800000, None],
    [None, None, None, None, None, None],
    [None, None, None, None, None, None],
]


def test_messy_workbook_title_blank_rows_and_merged_headings() -> None:
    parsed = parsing.read_file(
        "register.xlsx", xlsx(MESSY, merges=["A1:F1", "D3:E3"]), max_rows=100
    )
    assert parsed.sheet == "Register" and len(parsed.rows) == 7  # trailing blanks dropped
    header = parsing.detect_header_row(parsed.rows)
    assert header == 3  # not the title, not the group heading
    assert parsing.headers(parsed.rows, header) == [
        "Sr. No",
        "Item Name",  # trailing space gone
        "Serial No.",
        "Date",
        "Cost",
        "Remarks",
    ]
    rows = parsing.data_rows(parsed.rows, header)
    assert [number for number, _ in rows] == [5, 7]  # real spreadsheet rows; blank one skipped
    assert rows[0][1] == [1, "X-Ray machine", "XR-100", "2021-03-25", "Rs. 1,250,000/-", "Room 1"]
    assert rows[1][1][2] == 55501  # 55501.0 -> 55501


def test_group_headings_tell_repeated_columns_apart() -> None:
    rows = [
        ["Asset", None, "Purchase", None, "Warranty", None],
        ["Name", "Serial", "Date", "Vendor", "Date", None],
        ["Monitor", "S1", "1/2/2020", "X", "1/2/2023", "extra"],
    ]
    parsed = parsing.read_file("r.xlsx", xlsx(rows), max_rows=10)
    header = parsing.detect_header_row(parsed.rows)
    assert parsing.headers(parsed.rows, header) == [
        "Name",
        "Serial",
        "Purchase Date",
        "Vendor",
        "Warranty Date",
        "Warranty (column F)",  # no heading of its own
    ]


def test_group_heading_helps_recognise_a_column(med: Category) -> None:
    rows = [
        ["Register"],
        [None, None, "Purchase", None],
        ["Item", "Make", "Date", "Cost"],
        ["Monitor", "Philips", "1/2/2020", 500],
    ]
    parsed = parsing.read_file("r.xlsx", xlsx(rows, merges=["C2:D2"]), max_rows=10)
    header = parsing.detect_header_row(parsed.rows)
    names = parsing.headers(parsed.rows, header)
    groups = parsing.header_groups(parsed.rows, header)
    assert (header, names) == (2, ["Item", "Make", "Date", "Cost"])  # headings left as written
    assert groups == ["", "", "Purchase", "Purchase"]
    chosen, _ = suggest(med, names, groups)
    assert chosen == {0: "name", 1: "manufacturer", 2: "purchase_date", 3: "purchase_cost"}
    assert 2 not in suggest(med, names)[0]  # a bare "Date" is not guessed at

    text = "Item;Make;Cost\r\nCaf\xe9 table;Interwood;12,5\r\n;;\r\n"
    parsed = parsing.read_file("r.csv", text.encode("cp1252"), max_rows=10)
    assert parsed.rows == [["Item", "Make", "Cost"], ["Caf\xe9 table", "Interwood", "12,5"]]
    bom = parsing.read_file("r.csv", "﻿Item,Make\nChair,X\n".encode(), max_rows=10)
    assert bom.rows[0] == ["Item", "Make"]


def test_files_that_cannot_be_used() -> None:
    for name, data, message in [
        ("old.xls", b"\xd0\xcf\x11\xe0", "Old-format .xls"),
        ("photo.pdf", b"%PDF", "Excel workbook (.xlsx) or a CSV"),
        ("broken.xlsx", b"not a zip", "could not be opened"),
        ("empty.csv", b"\n\n", "empty"),
        ("big.csv", b"a,b\n" * 100, "more than 10 rows"),
    ]:
        with pytest.raises(
            parsing.ImportFileError, match=message.replace("(", r"\(").replace(")", r"\)")
        ):
            parsing.read_file(name, data, max_rows=10)
    with pytest.raises(parsing.ImportFileError, match="no sheet called"):
        parsing.read_file("r.xlsx", xlsx([["a", "b"]]), sheet="Nope", max_rows=10)


# --- fixtures for the API -------------------------------------------------------------------


@pytest.fixture
def med(db: Session) -> Category:
    category = Category(name="Medical Equipment", code="MED")
    db.add(category)
    db.flush()
    db.add_all(
        [
            CategoryField(category_id=category.id, key="criticality", label="Criticality",
                          field_type=FieldType.SELECT, options=["high", "low"], display_order=1),
            CategoryField(category_id=category.id, key="next_calibration_due",
                          label="Next calibration due", field_type=FieldType.DATE, display_order=2),
            CategoryField(category_id=category.id, key="channels", label="Channels",
                          field_type=FieldType.NUMBER, display_order=3),
            CategoryField(category_id=category.id, key="portable", label="Portable",
                          field_type=FieldType.BOOLEAN, display_order=4),
            CategoryField(category_id=category.id, key="old", label="Old field",
                          field_type=FieldType.TEXT, is_active=False, display_order=5),
        ]
    )  # fmt: skip
    db.commit()
    return category


@pytest.fixture
def xray_room(db: Session, department: Department) -> Location:
    location = Location(department_id=department.id, block="Block A", floor="1", room="X-Ray 1")
    db.add(location)
    db.commit()
    return location


def upload(
    client: TestClient,
    headers: dict,
    category: Category,
    rows: list[list[Any]] | None = None,
    *,
    content: bytes | None = None,
    filename: str = "register.xlsx",
    expect: int = 201,
    **form: Any,
) -> dict:
    data = content if content is not None else xlsx(rows or [])
    response = client.post(
        f"{API}/imports",
        files={"file": (filename, data, XLSX)},
        data={"category_id": category.id, **form},
        headers=headers,
    )
    assert response.status_code == expect, response.text
    return response.json()


def mapping(batch: dict, department: Department | None = None, **changes: Any) -> dict:
    """The suggested mapping, optionally with columns re-pointed by heading."""
    suggested = batch["layout"]["suggested"]
    by_header = {column["header"]: column["index"] for column in batch["layout"]["columns"]}
    columns = {column["index"]: column["target"] for column in suggested["columns"]}
    for header, target in changes.pop("columns", {}).items():
        columns[by_header[header]] = target
    return {
        **suggested,
        "columns": [{"index": i, "target": t} for i, t in columns.items()],
        "default_department_id": department.id if department else None,
        **changes,
    }


def preview(client, headers, batch: dict, body: dict, expect: int = 200, **params: Any) -> dict:
    response = client.post(
        f"{API}/imports/{batch['id']}/preview", json=body, params=params, headers=headers
    )
    assert response.status_code == expect, response.text
    return response.json()


def commit(client, headers, batch: dict, expect: int = 200, **body: Any) -> dict:
    response = client.post(f"{API}/imports/{batch['id']}/commit", json=body, headers=headers)
    assert response.status_code == expect, response.text
    return response.json()


def problems(row: dict, kind: str = "errors") -> list[str]:
    return [m["message"] for m in row[kind]]


# --- permissions ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/imports"),
        ("GET", "/imports"),
        ("GET", "/imports/1"),
        ("GET", "/imports/1/layout"),
        ("POST", "/imports/1/preview"),
        ("POST", "/imports/1/commit"),
        ("GET", "/imports/1/error-report"),
        ("GET", "/imports/template?category_id=1"),
        ("GET", "/import-templates"),
        ("POST", "/import-templates"),
        ("DELETE", "/import-templates/1"),
    ],
)
def test_importing_is_for_administrators(
    client: TestClient, staff_headers: dict, method: str, path: str
) -> None:
    response = client.request(method, f"{API}{path}", json={}, headers=staff_headers)
    assert response.status_code == 403 and "items:import" in response.json()["detail"]


# --- upload and mapping suggestions -----------------------------------------------------


def test_upload_finds_the_table_and_suggests_a_mapping(
    client: TestClient, admin_headers: dict, med: Category
) -> None:
    rows = [
        ["Asset register", None, None, None, None, None, None, None, None],
        ["Sr. No", "Description", "Make", "Serial No.", "Date of Purchase", "Cost (Rs)",
         "Dept", "Criticality", "Shelf"],
        [1, "Patient monitor", "Philips", "PM-1", "25/03/2021", "125,000", "RAD", "High", "B4"],
    ]  # fmt: skip
    batch = upload(client, admin_headers, med, rows)
    assert (batch["status"], batch["filename"], batch["sheet"]) == (
        "uploaded",
        "register.xlsx",
        "Register",
    )
    layout = batch["layout"]
    assert (layout["header_row"], layout["data_rows"]) == (2, 1)
    assert layout["columns"][1] == {
        "index": 1,
        "header": "Description",
        "samples": ["Patient monitor"],
    }
    suggested = {
        layout["columns"][c["index"]]["header"]: c["target"] for c in layout["suggested"]["columns"]
    }
    assert suggested == {
        "Sr. No": "ignore",  # a row count, not a serial number
        "Description": "name",  # the only candidate for the item's name
        "Make": "manufacturer",
        "Serial No.": "serial_number",
        "Date of Purchase": "purchase_date",
        "Cost (Rs)": "purchase_cost",
        "Dept": "department",
        "Criticality": "custom.criticality",
    }  # "Shelf" matches nothing: left for the admin
    assert batch["top_rows"][0][0] == "Asset register"

    targets = {t["key"]: t for t in batch["targets"]}
    assert targets["name"]["required"] and targets["custom.criticality"]["options"] == [
        "high",
        "low",
    ]
    assert "custom.old" not in targets  # deactivated field
    assert targets["notes_extra"]["repeatable"] and targets["ignore"]["repeatable"]

    # Nothing has been imported by uploading.
    listed = client.get(f"{API}/imports", headers=admin_headers).json()
    assert listed["total"] == 1 and listed["items"][0]["imported_count"] is None
    assert client.get(f"{API}/items", headers=admin_headers).json()["total"] == 0


def test_fuzzy_matching_tolerates_spelling_but_not_guesswork(med: Category) -> None:
    headers = ["Manufacturar", "Serial Number", "Modle", "Warranty Upto", "Colour", "Remarks", "S#"]
    chosen, confidence = suggest(med, headers)
    assert chosen == {
        0: "manufacturer",
        1: "serial_number",
        2: "model",
        3: "warranty_expiry",
        5: "notes",
        6: "ignore",
    }
    assert confidence[1] == 1.0 and 0.8 < confidence[0] < 1.0


def test_another_heading_row_or_sheet_can_be_chosen(
    client: TestClient, admin_headers: dict, med: Category
) -> None:
    content = xlsx(
        [["Name", "Make"], ["Monitor", "Philips"], ["Pump", "Braun"]],
        sheets={"Stores": [["Item", "Serial No"], ["Bed", "B-1"]]},
    )
    batch = upload(client, admin_headers, med, content=content)
    assert batch["sheet_names"] == ["Register", "Stores"]

    url = f"{API}/imports/{batch['id']}/layout"
    moved = client.get(url, params={"header_row": 2}, headers=admin_headers).json()
    assert [c["header"] for c in moved["columns"]] == ["Monitor", "Philips"]
    assert moved["data_rows"] == 1
    assert client.get(url, params={"header_row": 99}, headers=admin_headers).status_code == 422

    stores = upload(client, admin_headers, med, content=content, sheet="Stores")
    assert [c["header"] for c in stores["layout"]["columns"]] == ["Item", "Serial No"]


def test_bad_uploads_are_refused_with_a_reason(
    client: TestClient, admin_headers: dict, med: Category
) -> None:
    old = upload(client, admin_headers, med, content=b"x", filename="register.xls", expect=400)
    assert "Save As" in old["detail"]
    upload(client, admin_headers, med, content=b"", filename="r.csv", expect=400)
    med.is_active = False
    upload(client, admin_headers, med, [["Name"], ["x"]], expect=422)


# --- the dry run ----------------------------------------------------------------------------


REGISTER = [
    ["Item Name", "Make", "Serial No", "Purchase Date", "Cost", "Warranty", "Condition",
     "Criticality", "Next calibration due", "Channels", "Portable", "Status", "Room", "Shelf"],
    ["Patient monitor", "Philips", "PM-1", "25/03/2021", "Rs. 125,000/-", "2026-03-25", "8/10",
     "HIGH", "1-Jun-2027", "12", "Yes", "Working", "X-Ray 1", "B4"],
    ["  ECG machine ", "GE", "E-77", "03/25/2021", 90000, None, 7,
     "low", None, None, "no", None, "Basement", None],
    [None] * 14,
    ["Defibrillator", "Zoll", "D-9", "31/02/2021", "cheap", None, 15,
     "urgent", "soon", "12 ch", "maybe", "lost", None, None],
    [None, "Zoll", "D-10", None, None, None, None, None, None, None, None, None, None, None],
    ["Suction unit", "N/A", "-", None, None, None, None, None, None, None, None, None, None, None],
]  # fmt: skip


def test_dry_run_reports_every_row_with_reasons(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    med: Category,
    department: Department,
    xray_room: Location,
) -> None:
    batch = upload(client, admin_headers, med, REGISTER)
    body = mapping(batch, department, columns={"Room": "location", "Shelf": "notes_extra"})
    result = preview(client, admin_headers, batch, body)
    assert result["summary"] == {"rows": 5, "valid": 2, "warnings": 1, "errors": 2, "duplicates": 0}
    rows = {row["row"]: row for row in result["rows"]}
    assert list(rows) == [2, 3, 5, 6, 7]  # spreadsheet row numbers; the blank row 4 is skipped

    good = rows[2]
    assert good["status"] == "valid"
    assert good["values"] == {
        "Item name": "Patient monitor",
        "Manufacturer": "Philips",
        "Serial number": "PM-1",
        "Purchase date": "2021-03-25",
        "Purchase cost": "125000.00",
        "Warranty expiry": "2026-03-25",
        "Condition (1-10)": "8",
        "Criticality": "high",
        "Next calibration due": "2027-06-01",
        "Channels": "12",
        "Portable": "Yes",
        "Status": "in use",
        "Department": "Radiology",
        "Location / room": "Block A, Floor 1, X-Ray 1",
        "Notes": "Shelf: B4",
    }

    odd = rows[3]
    assert odd["status"] == "warning" and odd["values"]["Item name"] == "ECG machine"
    assert odd["values"]["Purchase date"] == "2021-03-25"
    assert [w["column"] for w in odd["warnings"]] == ["Purchase Date", "Room"]
    assert "read as month/day/year" in odd["warnings"][0]["message"]
    assert "not a known location" in odd["warnings"][1]["message"]
    assert odd["values"]["Notes"] == "Location: Basement"  # kept, not lost

    bad = rows[5]
    assert bad["status"] == "error"
    assert {m["column"]: m["message"] for m in bad["errors"]} == {
        "Purchase Date": "'31/02/2021' is not a real date",
        "Cost": "'cheap' is not an amount",
        "Condition": "'15' is not a rating from 1 to 10",
        "Criticality": "'urgent' is not one of: high, low",
        "Next calibration due": "'soon' is not a date",
        "Channels": "'12 ch' is not a number",
        "Portable": "'maybe' is not yes or no",
        "Status": "'lost' is not a status (use: in use, in store, under repair, condemned, "
        "disposed)",
    }
    assert problems(rows[6]) == ["No item name"]
    # "N/A" and "-" count as empty, so they never collide as serial numbers.
    assert rows[7]["status"] == "valid" and "Serial number" not in rows[7]["values"]

    # Filtering and paging.
    errors = preview(client, admin_headers, batch, body, status="error", limit=1)
    assert (errors["matching"], [r["row"] for r in errors["rows"]]) == (2, [5])
    assert (
        preview(client, admin_headers, batch, body, status="error", offset=1)["rows"][0]["row"] == 6
    )
    # A dry run writes nothing.
    assert db.query(Item).count() == 0


def test_mapping_must_make_sense(
    client: TestClient, admin_headers: dict, med: Category, department: Department
) -> None:
    batch = upload(client, admin_headers, med, [["Thing", "Make", "Other"], ["Monitor", "X", "Y"]])
    base = {"header_row": 1, "default_department_id": department.id}

    def messages(columns: list[dict], **changes: Any) -> list[str]:
        body = {**base, "columns": columns, **changes}
        return [e["msg"] for e in preview(client, admin_headers, batch, body, 422)["detail"]]

    assert "every item needs a name" in messages([{"index": 1, "target": "manufacturer"}])[0]
    assert messages([{"index": 0, "target": "name"}], default_department_id=None) == [
        "Map a column to 'Department', or choose a department for all rows"
    ]
    assert messages([{"index": 0, "target": "name"}, {"index": 1, "target": "name"}]) == [
        "More than one column is mapped to 'Item name'"
    ]
    assert messages([{"index": 0, "target": "name"}, {"index": 1, "target": "custom.nope"}]) == [
        "'custom.nope' is not a field of this category"
    ]
    assert (
        "no column 9"
        in messages([{"index": 0, "target": "name"}, {"index": 8, "target": "model"}])[0]
    )
    assert messages([{"index": 0, "target": "name"}], default_department_id=999999) == [
        "The chosen department does not exist"
    ]
    # Several columns may go to the notes; unmapped ones are simply ignored.
    ok = preview(
        client,
        admin_headers,
        batch,
        {**base, "columns": [{"index": 0, "target": "name"}, {"index": 1, "target": "notes_extra"},
                             {"index": 2, "target": "notes_extra"}]},
    )  # fmt: skip
    assert ok["rows"][0]["values"]["Notes"] == "Make: X\nOther: Y"


def test_department_column_and_required_custom_fields(
    client: TestClient, db: Session, admin_headers: dict, med: Category, department: Department
) -> None:
    db.query(CategoryField).filter_by(key="criticality").one().is_required = True
    db.add(Department(name="ICU", code="ICU"))
    db.commit()
    rows = [
        ["Name", "Department", "Criticality"],
        ["Monitor", "icu", "high"],  # by code, any case
        ["Pump", "Radiology", "low"],  # by name
        ["Bed", "Paediatrics", "low"],
        ["Lamp", None, None],
    ]
    batch = upload(client, admin_headers, med, rows)
    result = preview(client, admin_headers, batch, mapping(batch))
    by_row = {row["row"]: row for row in result["rows"]}
    assert by_row[2]["values"]["Department"] == "ICU" and by_row[3]["status"] == "valid"
    assert problems(by_row[4]) == [
        "'Paediatrics' is not a department (name or code)",
        "No department for this row",
    ]
    assert problems(by_row[5]) == [
        "No department for this row",
        "Criticality: This field is required",
    ]

    # With a default department, blank cells fall back to it.
    again = preview(client, admin_headers, batch, mapping(batch, department))
    assert {row["row"]: row for row in again["rows"]}[5]["values"]["Department"] == "Radiology"


def test_duplicates_are_warnings(
    client: TestClient, admin_headers: dict, med: Category, department: Department
) -> None:
    existing = create(
        client,
        admin_headers,
        {"category_id": med.id, "department_id": department.id, "name": "Old monitor",
         "manufacturer": "Philips", "serial_number": "PM-1"},
    )  # fmt: skip
    rows = [
        ["Name", "Make", "Serial No"],
        ["Monitor", "PHILIPS", " pm-1 "],  # same as the existing item, ignoring case and spaces
        ["Pump", "Braun", "B-5"],
        ["Pump again", "braun", "b-5"],  # same as the row above
        ["Monitor", "Mindray", "PM-1"],  # another make: not a duplicate
        ["Chair", None, None],
        ["Chair", None, None],  # no serial number: never a duplicate
    ]
    batch = upload(client, admin_headers, med, rows)
    result = preview(client, admin_headers, batch, mapping(batch, department))
    assert result["summary"] == {"rows": 6, "valid": 4, "warnings": 2, "errors": 0, "duplicates": 1}
    by_row = {row["row"]: row for row in result["rows"]}
    assert by_row[2]["duplicates"] == [
        {"id": existing["id"], "asset_id": existing["asset_id"], "name": "Old monitor"}
    ]
    assert existing["asset_id"] in problems(by_row[2], "warnings")[0]
    assert problems(by_row[4], "warnings") == [
        "Same manufacturer and serial number as row 3 of this file"
    ]


# --- importing ------------------------------------------------------------------------------


def test_import_creates_items_with_asset_ids_and_marks_them_imported(
    client: TestClient,
    db: Session,
    admin: Any,
    admin_headers: dict,
    staff_headers: dict,
    med: Category,
    department: Department,
    xray_room: Location,
) -> None:
    by_hand = create(
        client,
        admin_headers,
        {"category_id": med.id, "department_id": department.id, "name": "Registered by hand"},
    )
    batch = upload(client, admin_headers, med, REGISTER)
    body = mapping(batch, department, columns={"Room": "location", "Shelf": "notes_extra"})
    commit(client, admin_headers, batch, expect=409)  # no preview yet: nothing to go by
    preview(client, admin_headers, batch, body)

    done = commit(client, admin_headers, batch)
    assert (
        done["status"],
        done["imported_count"],
        done["failed_count"],
        done["skipped_count"],
    ) == (
        "imported",
        3,
        2,
        0,
    )
    assert done["imported_at"] is not None

    items = client.get(
        f"{API}/items", params={"import_batch_id": batch["id"], "sort": "asset_id"},
        headers=admin_headers,
    ).json()["items"]  # fmt: skip
    assert [i["name"] for i in items] == ["Patient monitor", "ECG machine", "Suction unit"]
    year = clock.today().year
    assert [i["asset_id"] for i in items] == [f"PIMS-MED-{year}-00000{n}" for n in (2, 3, 4)]
    assert all(i["is_imported"] and i["primary_photo_id"] is None for i in items)

    detail = client.get(f"{API}/items/{items[0]['id']}", headers=admin_headers).json()
    assert detail["serial_number"] == "PM-1" and detail["purchase_date"] == "2021-03-25"
    assert Decimal(detail["purchase_cost"]) == Decimal("125000") and detail["condition_rating"] == 8
    assert detail["warranty_expiry"] == "2026-03-25" and detail["status"] == "in_use"
    assert detail["location"]["id"] == xray_room.id and detail["notes"] == "Shelf: B4"
    assert detail["custom_fields"] == {
        "criticality": "high",
        "next_calibration_due": "2027-06-01",
        "channels": 12,
        "portable": True,
    }
    assert detail["created_by"]["id"] == admin.id

    # Like any registered item: history and audit rows exist.
    assert db.query(StatusHistory).filter_by(item_id=detail["id"]).count() == 1
    audit = db.query(AuditLog).filter_by(entity_type="items", entity_id=detail["id"]).all()
    assert [(row.action, row.user_id) for row in audit][0] == ("create", admin.id)

    # Finding what still needs a photo - staff can do this, and attach one.
    def names(**params: Any) -> set[str]:
        found = client.get(f"{API}/items", params=params, headers=staff_headers).json()["items"]
        return {i["name"] for i in found}

    assert names(imported=True) == {"Patient monitor", "ECG machine", "Suction unit"}
    assert names(imported=False) == {"Registered by hand"}
    assert len(names(has_photo=False)) == 4 and names(has_photo=True) == set()
    assert by_hand["is_imported"] is False

    # A file is imported once.
    assert commit(client, admin_headers, batch, expect=409)["detail"] == (
        "This file has already been imported"
    )
    preview(client, admin_headers, batch, body, expect=409)
    assert db.query(Item).count() == 4


def test_photo_can_be_attached_to_an_imported_item_by_staff(
    client: TestClient,
    admin_headers: dict,
    staff_headers: dict,
    med: Category,
    department: Department,
) -> None:
    from tests.test_items import jpeg_bytes

    batch = upload(client, admin_headers, med, [["Name"], ["Wheelchair"]])
    preview(client, admin_headers, batch, mapping(batch, department))
    commit(client, admin_headers, batch)
    item = client.get(f"{API}/items", params={"has_photo": False}, headers=staff_headers).json()[
        "items"
    ][0]

    uploaded = client.post(
        f"{API}/photos",
        files={"files": ("a.jpg", jpeg_bytes(), "image/jpeg")},
        data={"item_id": item["id"]},
        headers=staff_headers,
    )
    assert uploaded.status_code == 201, uploaded.text
    waiting = client.get(f"{API}/items", params={"has_photo": False}, headers=staff_headers).json()
    assert waiting["total"] == 0
    after = client.get(f"{API}/items/{item['id']}", headers=staff_headers).json()
    assert after["primary_photo_id"] == uploaded.json()[0]["id"] and after["is_imported"] is True


def test_duplicates_are_skipped_unless_asked_and_warnings_can_be_held_back(
    client: TestClient, db: Session, admin_headers: dict, med: Category, department: Department
) -> None:
    rows = [["Name", "Make", "Serial No", "Bought"], ["Monitor", "Philips", "PM-1", "03/25/2021"],
            ["Pump", "Braun", "B-5", None]]  # fmt: skip
    first = upload(client, admin_headers, med, rows)
    body = mapping(first, department, columns={"Bought": "purchase_date"})
    preview(client, admin_headers, first, body)
    held = commit(client, admin_headers, first, include_warnings=False)
    assert (held["imported_count"], held["skipped_count"]) == (1, 1)  # the odd date was held back

    # The same file again: the pump is now a duplicate and is skipped by default.
    second = upload(client, admin_headers, med, rows)
    again = preview(client, admin_headers, second, body)
    assert again["summary"]["duplicates"] == 1
    assert commit(client, admin_headers, second)["imported_count"] == 1  # only the monitor
    assert db.query(Item).count() == 2

    third = upload(client, admin_headers, med, rows)
    preview(client, admin_headers, third, body)
    forced = commit(client, admin_headers, third, skip_duplicates=False)
    assert forced["imported_count"] == 2 and db.query(Item).count() == 4


def test_csv_import_end_to_end(
    client: TestClient, admin_headers: dict, med: Category, department: Department
) -> None:
    text = (
        'Sr No,Equipment,Brand,Price\n1,Nebuliser , Omron ,"4,500"\n,,,\n'
        "2,Glucometer,Accu-Chek,1200\n"
    )
    batch = upload(client, admin_headers, med, content=text.encode(), filename="list.csv")
    assert batch["sheet"] is None and batch["layout"]["data_rows"] == 2
    preview(client, admin_headers, batch, mapping(batch, department))
    assert commit(client, admin_headers, batch)["imported_count"] == 2
    items = client.get(f"{API}/items", params={"sort": "asset_id"}, headers=admin_headers).json()
    assert [(i["name"], i["manufacturer"]) for i in items["items"]] == [
        ("Nebuliser", "Omron"),
        ("Glucometer", "Accu-Chek"),
    ]


def test_row_limit(
    client: TestClient,
    admin_headers: dict,
    med: Category,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "import_max_rows", 3)
    monkeypatch.setattr(parsing, "HEADER_SEARCH_ROWS", 1)
    rows = [["Name"], *[[f"Item {n}"] for n in range(10)]]
    refused = upload(client, admin_headers, med, rows, expect=400)
    assert "more than 3 rows" in refused["detail"]


# --- error report and blank template ------------------------------------------------------


def sheet_rows(response) -> list[list[Any]]:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == XLSX
    sheet = load_workbook(io.BytesIO(response.content)).worksheets[0]
    return [[cell.value for cell in row] for row in sheet.iter_rows()]


def test_error_report_lists_failed_rows_and_can_be_uploaded_again(
    client: TestClient, admin_headers: dict, med: Category, department: Department
) -> None:
    batch = upload(client, admin_headers, med, REGISTER)
    url = f"{API}/imports/{batch['id']}/error-report"
    assert client.get(url, headers=admin_headers).status_code == 409  # no preview yet
    preview(client, admin_headers, batch, mapping(batch, department))

    before = sheet_rows(client.get(url, headers=admin_headers))
    assert before[0][:5] == ["Row", "Outcome", "Problems", "Item Name", "Make"]
    assert [(row[0], row[1], row[5]) for row in before[1:]] == [
        (5, "Error", "D-9"),
        (6, "Error", "D-10"),
    ]
    assert "Cost: 'cheap' is not an amount" in before[1][2] and before[2][2] == "No item name"
    assert before[1][7] == "cheap"  # the original cell, untouched

    commit(client, admin_headers, batch)
    report = client.get(url, headers=admin_headers)
    assert f"pims-import-{batch['id']}-not-imported" in report.headers["content-disposition"]
    assert [row[0] for row in sheet_rows(report)[1:]] == [5, 6]

    # The report is itself a valid upload: its three extra columns are ignored.
    retry = upload(client, admin_headers, med, content=report.content, filename="fixed.xlsx")
    suggested = {
        retry["layout"]["columns"][c["index"]]["header"]: c["target"]
        for c in retry["layout"]["suggested"]["columns"]
    }
    assert [suggested[h] for h in ("Row", "Outcome", "Problems")] == ["ignore"] * 3
    assert suggested["Item Name"] == "name" and retry["layout"]["data_rows"] == 2


def test_error_report_includes_skipped_duplicates(
    client: TestClient, admin_headers: dict, med: Category, department: Department
) -> None:
    rows = [["Name", "Make", "Serial No"], ["Monitor", "Philips", "PM-1"]]
    for _ in range(2):
        batch = upload(client, admin_headers, med, rows)
        preview(client, admin_headers, batch, mapping(batch, department))
        commit(client, admin_headers, batch)
    report = sheet_rows(
        client.get(f"{API}/imports/{batch['id']}/error-report", headers=admin_headers)
    )
    assert report[1][:2] == [2, "Skipped"] and "already recorded" in report[1][2]


def test_blank_template_for_a_category_name_excel_would_refuse(
    client: TestClient, db: Session, admin_headers: dict, med: Category
) -> None:
    med.name = "Furniture/Fixtures [old]: misc?"
    db.commit()
    response = client.get(
        f"{API}/imports/template", params={"category_id": med.id}, headers=admin_headers
    )
    assert response.status_code == 200
    sheet = load_workbook(io.BytesIO(response.content)).worksheets[0]
    assert sheet.title == "Furniture-Fixtures -old-- misc-"


def test_blank_template_maps_itself(
    client: TestClient, admin_headers: dict, med: Category, department: Department
) -> None:
    response = client.get(
        f"{API}/imports/template", params={"category_id": med.id}, headers=admin_headers
    )
    assert "pims-import-template-med.xlsx" in response.headers["content-disposition"]
    workbook = load_workbook(io.BytesIO(response.content))
    assert workbook.sheetnames == ["Medical Equipment", "How to fill this in"]
    headings = [cell.value for cell in workbook.worksheets[0][1]]
    assert headings[:3] == ["Item name", "Description", "Manufacturer"]
    assert headings[-4:] == ["Criticality", "Next calibration due", "Channels", "Portable"]
    assert "Old field" not in headings
    guide = {row[0].value: row[2].value for row in workbook["How to fill this in"].iter_rows()}
    assert guide["Criticality"] == "One of: high, low."
    assert "Radiology" in guide["Department"] and "25/03/2021" in guide["Purchase date"]

    # Fill in one row and upload it: every column is recognised.
    workbook.worksheets[0].append(["Monitor"] + [None] * (len(headings) - 1))
    buffer = io.BytesIO()
    workbook.save(buffer)
    batch = upload(client, admin_headers, med, content=buffer.getvalue())
    suggested = batch["layout"]["suggested"]["columns"]
    assert len(suggested) == len(headings) and batch["layout"]["confidence"] == {
        str(i): 1.0 for i in range(len(headings))
    }
    missing = client.get(
        f"{API}/imports/template", params={"category_id": 999}, headers=admin_headers
    )
    assert missing.status_code == 404


# --- saved mappings ---------------------------------------------------------------------


def test_save_and_reuse_a_mapping(
    client: TestClient, admin_headers: dict, med: Category, department: Department
) -> None:
    saved = client.post(
        f"{API}/import-templates",
        json={
            "category_id": med.id,
            "name": " Radiology register ",
            "date_order": "mdy",
            "columns": [
                {"header": "Thing", "target": "name"},
                {"header": "Ref", "target": "serial_number"},
                {"header": "Shelf", "target": "notes_extra"},
                {"header": "Colour", "target": "ignore"},
            ],
        },
        headers=admin_headers,
    )
    assert saved.status_code == 200, saved.text
    template = saved.json()
    assert template["name"] == "Radiology register"
    listed = client.get(
        f"{API}/import-templates", params={"category_id": med.id}, headers=admin_headers
    ).json()
    assert [t["id"] for t in listed] == [template["id"]]

    # A later file: same headings, different order and spacing, plus a new column.
    batch = upload(
        client, admin_headers, med, [["SHELF", "ref ", "New", "Thing"], ["B4", "R-1", "x", "Lamp"]]
    )
    assert batch["layout"]["suggested"]["columns"] == []  # nothing matches by itself
    applied = client.get(
        f"{API}/imports/{batch['id']}/layout",
        params={"template_id": template["id"]},
        headers=admin_headers,
    ).json()
    assert applied["suggested"]["date_order"] == "mdy"
    assert {c["index"]: c["target"] for c in applied["suggested"]["columns"]} == {
        0: "notes_extra",
        1: "serial_number",
        3: "name",
    }

    # Saving under the same name replaces it; another category cannot use it.
    replaced = client.post(
        f"{API}/import-templates",
        json={"category_id": med.id, "name": "radiology REGISTER",
              "columns": [{"header": "Thing", "target": "name"}]},
        headers=admin_headers,
    ).json()  # fmt: skip
    assert replaced["id"] == template["id"] and len(replaced["columns"]) == 1
    unknown = client.post(
        f"{API}/import-templates",
        json={
            "category_id": med.id,
            "name": "x",
            "columns": [{"header": "a", "target": "custom.nope"}],
        },
        headers=admin_headers,
    )
    assert unknown.status_code == 422

    assert (
        client.delete(f"{API}/import-templates/{template['id']}", headers=admin_headers).status_code
        == 204
    )
    assert client.get(f"{API}/import-templates", headers=admin_headers).json() == []
    gone = client.get(
        f"{API}/imports/{batch['id']}/layout",
        params={"template_id": template["id"]},
        headers=admin_headers,
    )
    assert gone.status_code == 404


# --- audit fixes: oversized workbooks ------------------------------------------------------


def test_a_workbook_that_unpacks_too_large_or_too_wide_is_refused(monkeypatch) -> None:
    from app.services import import_parsing

    data = xlsx([["Name", "Make", "Model", "Serial"], ["Bed", "Hill-Rom", "P1900", "S1"]])
    assert len(import_parsing.read_file("register.xlsx", data, max_rows=100).rows) == 2

    monkeypatch.setattr(import_parsing, "MAX_COLUMNS", 3)
    with pytest.raises(import_parsing.ImportFileError, match="more than 3 columns"):
        import_parsing.read_file("register.xlsx", data, max_rows=100)

    monkeypatch.setattr(import_parsing, "MAX_UNPACKED_BYTES", 1000)
    with pytest.raises(import_parsing.ImportFileError, match="too large"):
        import_parsing.read_file("register.xlsx", data, max_rows=100)


def test_a_place_another_department_looks_after_is_found_by_its_full_name(
    client: TestClient, admin_headers: dict, med: Category, department: Department, db: Session
) -> None:
    engineering = Department(name="Engineering", code="ENG")
    db.add(engineering)
    db.flush()
    plant = Location(department_id=engineering.id, block="Main", floor="Ground", room="Plant Room")
    twin = Location(department_id=engineering.id, block="Annex", floor="1", room="Store")
    other = Location(department_id=department.id, block="Annex", floor="1", room="Store")
    db.add_all([plant, twin, other])
    db.commit()
    rows = [
        ["Item", "Location"],
        ["Chiller", "Main, Floor Ground, Plant Room"],  # engineering's: found by full label
        ["Pump", "Plant Room"],  # a bare room of another department: not guessed
    ]
    batch = upload(client, admin_headers, med, rows)
    result = preview(client, admin_headers, batch, mapping(batch, department))
    chiller, pump = result["rows"]
    assert chiller["values"]["Location / room"] == "Main, Floor Ground, Plant Room"
    assert "Location / room" not in pump["values"]
    assert "kept in the notes" in problems(pump, "warnings")[0]
