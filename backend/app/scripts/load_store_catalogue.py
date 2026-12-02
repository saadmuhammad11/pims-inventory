"""Loads the stores' material sheets PIMS sent on 2026-11-30 ("ALL DEPARTMENT
CLIENT DATA.zip") into the store catalogue.

    python -m app.scripts.load_store_catalogue --dir <folder> --as <admin> \
        --report /tmp/r.xlsx            # a dry run: nothing is kept
    ... --apply                         # keep the result

The sheets are the SAP material-master template ("Material Data": item name,
material type, material group, unit, price control V / S), one file per
store. Each file goes to one store (`stores`, found by its code and created
when there is none yet). A store belongs to one of the hospital's six
departments (app/scripts/hospital_departments.py, 2026-12-02): the Children
Hospital Store to Children Hospital, the others to Islamabad Hospital (Main).
Only those six departments are ever created or switched on. The store codes
are the codes the stores had while they were departments (D-IH-47,
D-STR-01, ...), as app.scripts.merge_departments keeps them.

- the template's own example rows (Pen Ball Point Blue, Notebook A4,
  LED Bulb 12W, USB Keyboard - the first rows of almost every file) are left out;
- a name repeated in one store is one entry (the first); a repeat with another
  unit or group says so in the notes;
- rows without a name are left out;
- "Harticulure 2 Store" is not loaded: every name in it is also in the
  Engineering Store file (chiller valves included) - a copy, to be confirmed
  by the hospital;
- the "Plant", "Storage Location", "Purchasing", "Service" and "Document
  Types" sheets are the template's sample values and are not read.

Entries are created through services.stores (so they are audited) with a note
naming the file and row. Re-running adds only what is not there yet.
"""

import argparse
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.models import Department, Store, StoreMaterial, User
from app.models.enums import PriceControl
from app.schemas.stores import StoreMaterialCreate
from app.scripts import hospital_departments as six
from app.services import stores as store_service


class SheetError(Exception):
    pass


@dataclass(frozen=True)
class StoreSpec:
    code: str
    # The name it gets when it has to be created (hospital_departments.STORE_NAMES
    # wins: the merge gives a store that name too).
    name: str
    # Decides which of the six departments it belongs to (six.target).
    hospital_component: str | None = None

    @property
    def store_name(self) -> str:
        return six.STORE_NAMES.get(self.code, self.name)


# file -> the store that keeps what it lists
FILES: dict[str, StoreSpec] = {
    "CIVIL Store Data_Collection_Sheet_PIMS.xlsx": StoreSpec("D-IH-47", "Civil Dept (IH)"),
    "EM Store Data_Collection_Sheet_PIMS.xlsx": StoreSpec(
        "D-IH-40", "Electromedical Engg. Dept (IH)"
    ),
    # No store named in the file; furniture is bought by the main store.
    "Data_Collection_Sheet_PIMS.xlsx": StoreSpec("D-IH-45", "Stores (IH)"),
    "Data_Collection_Sheet_PIMS (Computer, Printing,Stationary.xlsx": StoreSpec(
        "D-STR-01", "Computer, Printing & Stationery Store"
    ),
    "Data_Collection_Sheet_PIMS (Houskeeping Store).xlsx": StoreSpec(
        "D-STR-02", "Housekeeping Store"
    ),
    "Data_Collection_Sheet_PIMS CH.xlsx": StoreSpec(
        "D-STR-03", "Children Hospital Store (CH)", "Children Hospital"
    ),
    "Engineering Store Data_Collection_Sheet_PIMS.xlsx": StoreSpec("D-STR-04", "Engineering Store"),
    "HVAC  Store Data_Collection_Sheet_PIMS.xlsx": StoreSpec("D-STR-05", "HVAC Store"),
    "Mechinical Store Data_Collection_Sheet_PIMS.xlsx": StoreSpec("D-STR-06", "Mechanical Store"),
    # An old .xls; give it as an .xlsx copy (the image has no .xls reader).
    "RADIOLOGY items DAP 2026-27.xlsx": StoreSpec(
        "D-IH-06", "Radiology & Imaging (X-Ray, CT Scan, MRI, USG)"
    ),
}
NOT_LOADED = {
    "Harticulure 2 Store Data_Collection_Sheet_PIMS.xlsx": "every name in it is also in the "
    "Engineering Store file (chiller valves included) - looks like a copy; ask the hospital "
    "for the Horticulture store's own list",
}
TEMPLATE_EXAMPLES = {"pen ball point blue", "notebook a4 200 pages", "led bulb 12w", "usb keyboard"}
UNIT_WORDS = {"kit", "pic", "pcs", "box", "pak", "pk", "bottal", "bottle", "no", "doz"}
SHEETS = ("Material Data", "Lab item")


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = " ".join(str(value).split())
    return text or None


@dataclass
class Row:
    file: str
    sheet: str
    line: int
    name: str
    material_type: str | None
    material_group: str | None
    unit: str | None
    price_control: PriceControl | None


def _price(value: str | None) -> PriceControl | None:
    return {"V": PriceControl.MOVING_AVERAGE, "S": PriceControl.STANDARD}.get(
        (value or "").strip().upper()
    )


def read_rows(path: Path, report: "Report") -> list[Row]:
    rows: list[Row] = []
    book = load_workbook(path, read_only=True, data_only=True)
    if not any(name in book.sheetnames for name in SHEETS):  # Radiology: S#, name, unit, type
        sheet = book.worksheets[0]
        for number, raw in enumerate(sheet.iter_rows(values_only=True), start=1):
            cells = [_text(c) for c in raw] + [None] * 4
            if number > 1 and cells[1]:
                rows.append(
                    Row(path.name, sheet.title, number, cells[1], cells[3], None, cells[2], None)
                )
        return rows
    for sheet_name in SHEETS:
        if sheet_name not in book.sheetnames:
            continue
        data_rows = 0
        for number, raw in enumerate(book[sheet_name].iter_rows(values_only=True), start=1):
            cells = [_text(c) for c in raw][:5] + [None] * 5
            name, mtype, group, unit, price = cells[:5]
            if name is None:
                if any(cells[1:5]):
                    report.left_out.append([path.name, sheet_name, number, "", "no item name"])
                continue
            if name.startswith("Item Name") or name == "Material Data":
                continue
            data_rows += 1
            if data_rows <= 4 and name.lower() in TEMPLATE_EXAMPLES:
                report.left_out.append(
                    [path.name, sheet_name, number, name, "the template's own example row"]
                )
                continue
            # The lab sheet has the unit one column to the left.
            if unit is None and group and group.lower() in UNIT_WORDS:
                group, unit = None, group
            rows.append(Row(path.name, sheet_name, number, name, mtype, group, unit, _price(price)))
    return rows


@dataclass
class Report:
    lines: list[list[Any]] = field(default_factory=list)
    left_out: list[list[Any]] = field(default_factory=list)
    stores: list[list[Any]] = field(default_factory=list)

    def save(self, path: str) -> None:
        book = Workbook()
        sheets = [
            (
                "Loaded",
                [
                    "Store",
                    "File",
                    "Sheet",
                    "Row",
                    "Name",
                    "Type",
                    "Group",
                    "Unit",
                    "Price control",
                    "Result",
                ],
                self.lines,
            ),
            ("Left out", ["File", "Sheet", "Row", "Name", "Why"], self.left_out),
            (
                "Stores",
                ["Store code", "Store", "Department", "Created now?", "Materials added"],
                self.stores,
            ),
        ]
        book.remove(book.active)
        for title, head, rows in sheets:
            ws = book.create_sheet(title)
            ws.append(head)
            for row in rows:
                ws.append([str(v) if isinstance(v, PriceControl) else v for v in row])
            for cell in ws[1]:
                cell.font = Font(bold=True)
            for row in ws.iter_rows(min_row=2):
                for cell in row:
                    cell.alignment = Alignment(wrap_text=True, vertical="top")
        book.save(path)


def _store(db: Session, spec: StoreSpec, departments: dict[str, Department]) -> tuple[Store, bool]:
    """The store with this code, or a new one in its department of the six."""
    store = db.scalar(select(Store).where(Store.code == spec.code))
    if store is not None:
        if not store.is_active:
            raise SheetError(f"store {spec.code} '{store.name}' is retired")
        return store, False
    name = spec.store_name
    if db.scalar(select(Store).where(func.lower(Store.name) == name.lower())):
        raise SheetError(f"a store named '{name}' exists with another code")
    department = departments[six.target(spec.hospital_component)]
    store = Store(code=spec.code, name=name, department_id=department.id)
    db.add(store)
    db.flush()
    return store, True


def load(db: Session, folder: Path, username: str, *, apply: bool, report_path: str) -> Report:
    report = Report()
    user = db.scalar(select(User).where(User.username == username, User.is_active))
    if user is None or user.role != "admin":
        raise SheetError(f"'{username}' is not an active administrator")
    db.info["actor_id"] = user.id
    for name, why in NOT_LOADED.items():
        report.left_out.append([name, "", "", "", f"Whole file not loaded: {why}"])
    departments, _ = six.ensure_departments(db)

    for filename, spec in FILES.items():
        path = folder / filename
        if not path.exists():
            raise SheetError(f"{filename} is not in {folder}")
        store, created = _store(db, spec, departments)
        existing = {
            n.lower()
            for n in db.scalars(
                select(StoreMaterial.name).where(StoreMaterial.store_id == store.id)
            )
        }
        firsts: dict[str, StoreMaterial | Row] = {}
        added = 0
        for row in read_rows(path, report):
            key = row.name.lower()
            values = [
                store.name,
                row.file,
                row.sheet,
                row.line,
                row.name,
                row.material_type,
                row.material_group,
                row.unit,
                row.price_control,
            ]
            if key in existing:
                report.lines.append([*values, "already in the catalogue - left as it is"])
                continue
            first = firsts.get(key)
            if first is not None:
                differs = [
                    f"{label} {getattr(row, attr)}"
                    for label, attr in (
                        ("unit", "unit"),
                        ("group", "material_group"),
                        ("type", "material_type"),
                    )
                    if getattr(row, attr) and getattr(row, attr) != getattr(first, attr)
                ]
                if differs and isinstance(first, StoreMaterial):
                    first.notes = (
                        f"{first.notes}\nAlso listed at row {row.line} with "
                        + ", ".join(differs)
                        + "."
                    )
                report.lines.append(
                    [
                        *values,
                        "repeat of an earlier row - one entry"
                        + (f" (noted: {', '.join(differs)})" if differs else ""),
                    ]
                )
                continue
            body = StoreMaterialCreate(
                store_id=store.id,
                name=row.name,
                material_type=row.material_type,
                material_group=row.material_group,
                unit=row.unit,
                price_control=row.price_control,
                notes=f"From the store's material sheet: {row.file}, sheet '{row.sheet}', "
                f"row {row.line}.",
            )
            material = store_service.create(db, user, body)
            db.flush()
            firsts[key] = material
            added += 1
            report.lines.append([*values, "added" if apply else "would be added"])
        report.stores.append(
            [store.code, store.name, store.department.name, "yes" if created else "no", added]
        )

    if apply:
        db.commit()
    else:
        db.rollback()
    report.save(report_path)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", required=True, help="Folder with the unzipped files")
    parser.add_argument("--as", dest="username", required=True, help="An administrator")
    parser.add_argument("--report", required=True, help="Where to write the report (.xlsx)")
    parser.add_argument("--apply", action="store_true", help="Keep the result (default: dry run)")
    args = parser.parse_args()
    configure_logging()
    with get_sessionmaker()() as db:
        try:
            report = load(
                db, Path(args.dir), args.username, apply=args.apply, report_path=args.report
            )
        except SheetError as problem:
            db.rollback()
            sys.exit(f"Stopped, nothing saved: {problem}")
    verb = "Added" if args.apply else "Dry run - would add"
    print(
        f"{verb} {sum(s[4] for s in report.stores)} materials; {len(report.left_out)} rows / "
        f"files left out. Report: {args.report}"
    )
    for code, name, department, created, added in report.stores:
        print(
            f"  {code} {name} ({department}): {added} materials"
            + (" (store created)" if created == "yes" else "")
        )
    reasons = Counter(
        row[-1].split(":")[0] for row in report.lines if row[-1] not in ("added", "would be added")
    )
    for reason, count in reasons.most_common():
        print(f"  {count} x {reason}")


if __name__ == "__main__":
    main()
