"""Bulk import: mapping a spreadsheet's columns to item fields, the dry run,
and carrying the import out.

The dry run and the import are the same code (`validate`): what the admin is
shown is exactly what will be saved. Every item goes through
`items.create_item`, like one registered by hand - same validation, same asset
id counter, same history and audit rows.
"""

import io
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from difflib import SequenceMatcher
from typing import Any

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import clock
from app.models import Category, Department, ImportBatch, ImportTemplate, Item, Location, User
from app.models.enums import FieldType, ImportStatus
from app.schemas.imports import (
    ColumnMapping,
    DuplicateRef,
    ImportColumn,
    ImportLayout,
    ImportMapping,
    ImportRow,
    ImportSummary,
    ImportTarget,
    RowMessage,
)
from app.schemas.item import ItemCreate
from app.services import asset_id as asset_ids
from app.services import import_parsing as parsing
from app.services import import_values as values
from app.services import items as item_service
from app.services import lists as list_service
from app.services.custom_fields import validate_custom_fields
from app.services.errors import Conflict, ValidationFailed

IGNORE = "ignore"
NOTES_EXTRA = "notes_extra"
SUGGEST_THRESHOLD = 0.8
SAMPLES = 3


@dataclass(frozen=True)
class _Core:
    key: str
    label: str
    kind: str
    required: bool = False
    # Other headings registers use for this. Lower case, no punctuation.
    synonyms: tuple[str, ...] = ()


CORE_TARGETS: tuple[_Core, ...] = (
    _Core("name", "Item name", "text", True,
          ("item", "name", "name of item", "asset", "asset name", "equipment", "equipment name",
           "particulars", "article", "nomenclature", "item description")),
    _Core("description", "Description", "text", False, ("details", "specification", "specs")),
    _Core("manufacturer", "Manufacturer", "text", False, ("make", "brand", "company", "mfr")),
    _Core("model", "Model", "text", False, ("model no", "model number", "model name")),
    _Core("serial_number", "Serial number", "text", False,
          ("serial no", "serial", "s n", "sn", "machine no", "machine serial no")),
    _Core("condition_rating", "Condition (1-10)", "rating", False, ("condition", "rating")),
    _Core("manufacture_date", "Manufacture date", "date", False,
          ("date of manufacture", "manufactured on", "mfg date", "mfd", "year of manufacture")),
    _Core("purchase_date", "Purchase date", "date", False,
          ("date of purchase", "purchased on", "date purchased", "procurement date")),
    _Core("purchase_cost", "Purchase cost", "money", False,
          ("cost", "price", "value", "amount", "unit price", "cost rs", "purchase price")),
    _Core("supplier", "Supplier", "text", False, ("vendor", "supplied by", "firm")),
    _Core("po_invoice_number", "PO / invoice number", "text", False,
          ("po no", "po number", "invoice no", "invoice number", "bill no", "purchase order")),
    _Core("funding_source", "Funding source", "text", False,
          ("fund", "budget head", "donor", "source of funds", "funded by")),
    _Core("warranty_expiry", "Warranty expiry", "date", False,
          ("warranty", "warranty end", "warranty upto", "warranty till", "warranty expires",
           "warranty date")),
    _Core("custodian_name", "Custodian", "text", False,
          ("in charge", "incharge", "issued to", "responsible person", "custodian name")),
    _Core("notes", "Notes", "text", False, ("remarks", "comments", "note")),
    _Core("status", "Status", "status", False, ("working status", "current status")),
    _Core("department", "Department", "lookup", False, ("dept", "ward", "section", "unit")),
    _Core("location", "Location / room", "lookup", False, ("room", "room no", "place")),
)  # fmt: skip

# Headings that are never data: the running number down the side of a register
# ("Sr. No." is a row count in Pakistan, not a serial number), and the columns
# this system's own error report adds.
IGNORED_HEADINGS = {
    "sr", "sr no", "s no", "sno", "s", "no", "sl no", "serial #", "#", "s#", "sr#", "sr #", "s #",
    "row", "outcome", "problems",
}  # fmt: skip


def _normal(text: str) -> str:
    return re.sub(r"[^a-z0-9#]+", " ", text.lower()).strip()


def targets_for(category: Category) -> list[ImportTarget]:
    targets = [
        ImportTarget(
            key=core.key, label=core.label, group="standard", kind=core.kind, required=core.required
        )
        for core in CORE_TARGETS
    ]
    kinds = {
        FieldType.TEXT: "text",
        FieldType.NUMBER: "number",
        FieldType.DATE: "date",
        FieldType.SELECT: "choice",
        FieldType.BOOLEAN: "boolean",
    }
    targets += [
        ImportTarget(
            key=f"custom.{f.key}",
            label=f.label,
            group="category",
            kind=kinds[f.field_type],
            required=f.is_required,
            options=f.options if f.field_type == FieldType.SELECT else None,
        )
        for f in category.fields
        if f.is_active
    ]
    targets += [
        ImportTarget(
            key=NOTES_EXTRA,
            label="Add to notes",
            group="other",
            kind="text",
            required=False,
            repeatable=True,
        ),
        ImportTarget(
            key=IGNORE,
            label="Ignore this column",
            group="other",
            kind="text",
            required=False,
            repeatable=True,
        ),
    ]
    return targets


# --- layout and suggested mapping ---------------------------------------------------


def _candidates(category: Category) -> dict[str, set[str]]:
    """target key -> the normalised headings that mean it."""
    found = {
        core.key: {_normal(core.label), _normal(core.key), *core.synonyms} for core in CORE_TARGETS
    }
    for f in category.fields:
        if f.is_active:
            found[f"custom.{f.key}"] = {_normal(f.label), _normal(f.key)}
    return found


def suggest(
    category: Category, headers: list[str], groups: list[str] | None = None
) -> tuple[dict[int, str], dict[int, float]]:
    """Best target for each column by fuzzy-matching its heading, each target
    used at most once. Columns with no confident match are left to the admin."""
    candidates = _candidates(category)
    chosen: dict[int, str] = {}
    confidence: dict[int, float] = {}
    scored: list[tuple[float, int, str]] = []
    for index, header in enumerate(headers):
        heading = _normal(header)
        unnamed = header.startswith("Column ") or header.endswith(")") and "(column " in header
        if not heading or heading in IGNORED_HEADINGS or unnamed:
            if heading in IGNORED_HEADINGS:
                chosen[index], confidence[index] = IGNORE, 1.0
            continue
        # "Date" under a merged "Purchase" heading is also tried as "purchase date".
        group = _normal(groups[index]) if groups and index < len(groups) else ""
        spellings = {heading, f"{group} {heading}"} if group else {heading}
        for key, names in candidates.items():
            score = max(
                1.0 if spelling == name else SequenceMatcher(None, spelling, name).ratio()
                for name in names
                for spelling in spellings
            )
            if score >= SUGGEST_THRESHOLD:
                scored.append((score, index, key))

    used: set[str] = set()
    for score, index, key in sorted(scored, key=lambda s: (-s[0], s[1])):
        if index not in chosen and key not in used:
            chosen[index], confidence[index] = key, round(score, 2)
            used.add(key)

    # Many registers call the item's name "Description".
    if "name" not in used and "description" in used:
        index = next(i for i, key in chosen.items() if key == "description")
        chosen[index] = "name"
    return chosen, confidence


def _from_template(template: ImportTemplate, headers: list[str]) -> dict[int, str]:
    saved = {_normal(column["header"]): column["target"] for column in template.columns}
    return {
        index: saved[_normal(header)]
        for index, header in enumerate(headers)
        if _normal(header) in saved
    }


def layout(
    batch: ImportBatch, *, header_row: int | None = None, template: ImportTemplate | None = None
) -> ImportLayout:
    rows = batch.raw_rows
    if header_row is None:
        saved = (batch.mapping or {}).get("header_row")
        header_index = saved - 1 if saved else parsing.detect_header_row(rows)
    else:
        header_index = header_row - 1
    if not 0 <= header_index < len(rows):
        raise ValidationFailed(
            [
                {
                    "loc": ["query", "header_row"],
                    "msg": "No such row in the file",
                    "type": "value_error",
                }
            ]
        )
    headers = parsing.headers(rows, header_index)
    data = parsing.data_rows(rows, header_index)
    valid_targets = {target.key for target in targets_for(batch.category)}

    if template is not None:
        chosen = {i: t for i, t in _from_template(template, headers).items() if t in valid_targets}
        confidence = dict.fromkeys(chosen, 1.0)
    else:
        groups = parsing.header_groups(rows, header_index)
        chosen, confidence = suggest(batch.category, headers, groups)

    columns = []
    for index, header in enumerate(headers):
        samples = [values.as_text(row[index]) for _, row in data if row[index] is not None]
        columns.append(ImportColumn(index=index, header=header, samples=samples[:SAMPLES]))
    return ImportLayout(
        header_row=header_index + 1,
        columns=columns,
        data_rows=len(data),
        suggested=ImportMapping(
            header_row=header_index + 1,
            columns=[ColumnMapping(index=i, target=t) for i, t in sorted(chosen.items())],
            date_order=template.date_order if template else "dmy",
        ),
        confidence=confidence,
    )


# --- validation: the dry run ----------------------------------------------------------


@dataclass
class CheckedRow:
    row: int
    cells: list[Any]
    display: dict[str, str] = field(default_factory=dict)
    errors: list[RowMessage] = field(default_factory=list)
    warnings: list[RowMessage] = field(default_factory=list)
    duplicates: list[DuplicateRef] = field(default_factory=list)
    payload: ItemCreate | None = None

    @property
    def status(self) -> str:
        return "error" if self.errors else "warning" if self.warnings else "valid"

    def read(self) -> ImportRow:
        return ImportRow(
            row=self.row,
            status=self.status,
            values=self.display,
            errors=self.errors,
            warnings=self.warnings,
            duplicates=self.duplicates,
        )


def _check_mapping(batch: ImportBatch, mapping: ImportMapping, db: Session) -> dict[int, str]:
    """{column index: target}, or ValidationFailed if the mapping itself is wrong."""
    targets = {target.key: target for target in targets_for(batch.category)}
    problems: list[str] = []
    width = parsing.column_count(batch.raw_rows, mapping.header_row - 1)
    if mapping.header_row > len(batch.raw_rows):
        problems.append("The heading row is beyond the end of the file")
    chosen: dict[int, str] = {}
    for column in mapping.columns:
        if column.target == IGNORE:
            continue
        if column.target not in targets:
            problems.append(f"'{column.target}' is not a field of this category")
        elif not 0 <= column.index < width:
            problems.append(f"There is no column {column.index + 1} in the file")
        else:
            chosen[column.index] = column.target
    used = list(chosen.values())
    for key in set(used):
        if used.count(key) > 1 and not targets[key].repeatable:
            problems.append(f"More than one column is mapped to '{targets[key].label}'")
    if "name" not in used:
        problems.append("Map a column to 'Item name' - every item needs a name")
    if "department" not in used and mapping.default_department_id is None:
        problems.append("Map a column to 'Department', or choose a department for all rows")
    if mapping.default_department_id is not None:
        department = db.get(Department, mapping.default_department_id)
        if department is None or not department.is_active:
            problems.append("The chosen department does not exist")
    if mapping.default_location_id is not None:
        location = db.get(Location, mapping.default_location_id)
        if location is None or not location.is_active:
            problems.append("The chosen location does not exist")
    if problems:
        raise ValidationFailed(
            [{"loc": ["body", "columns"], "msg": p, "type": "value_error"} for p in problems]
        )
    return chosen


def _location_label(location: Location, *, unit: bool = True) -> str:
    """ "Block, Unit, Floor F, Room" - the unit left out with `unit=False`."""
    parts = [location.block, location.unit if unit else None, f"Floor {location.floor}"]
    return ", ".join(filter(None, [*parts, location.room]))


def _pydantic_messages(error: ValidationError, labels: dict[str, str]) -> list[RowMessage]:
    messages = []
    for problem in error.errors():
        key = str(problem["loc"][0]) if problem["loc"] else ""
        text = problem["msg"].removeprefix("Value error, ")
        messages.append(RowMessage(column=labels.get(key), message=text))
    return messages


def validate(db: Session, batch: ImportBatch, mapping: ImportMapping) -> list[CheckedRow]:
    """Reads every data row through the mapping. Nothing is written."""
    chosen = _check_mapping(batch, mapping, db)
    category = batch.category
    headers = parsing.headers(batch.raw_rows, mapping.header_row - 1)
    targets = {target.key: target for target in targets_for(category)}
    departments = {
        key: department
        for department in db.scalars(select(Department).where(Department.is_active))
        for key in (department.name.lower(), department.code.lower())
    }
    locations: dict[int, dict[str, Location | None]] = {}
    # By full label across every department: an item may sit in a place
    # another department looks after (a plant room, a ward's AC).
    anywhere: dict[str, Location | None] = {}
    active = db.scalars(select(Location).where(Location.is_active)).all()
    for location in active:
        label = _location_label(location).lower()
        locations.setdefault(location.department_id, {})[label] = location
        anywhere[label] = None if label in anywhere else location  # None: ambiguous
    # Shorter ways a register names a place (no unit, the room alone, unit and
    # room). A full label always wins; a shorter one that fits several places
    # of the department is ambiguous (None) - never a guess.
    full = {key for known in locations.values() for key in known}
    for location in active:
        known = locations[location.department_id]
        shorter = {_location_label(location, unit=False).lower()}
        if location.room:
            shorter.add(location.room.lower())
            if location.unit:
                shorter.add(f"{location.unit}, {location.room}".lower())
        for key in shorter - full:
            known[key] = location if known.get(key, location) is location else None
    default_department = (
        db.get(Department, mapping.default_department_id)
        if mapping.default_department_id is not None
        else None
    )
    matcher = list_service.Matcher(db)

    checked: list[CheckedRow] = []
    for number, cells in parsing.data_rows(batch.raw_rows, mapping.header_row - 1):
        row = CheckedRow(row=number, cells=cells)
        core: dict[str, Any] = {}
        custom: dict[str, Any] = {}
        extra_notes: list[str] = []
        location_text: str | None = None
        department: Department | None = default_department
        used_field_labels: dict[str, str] = {}
        failed_keys: set[str] = set()  # targets whose cell could not be read

        for index, key in chosen.items():
            cell = cells[index]
            if values.is_blank(cell):
                continue
            target, header = targets[key], headers[index]
            try:
                if key == NOTES_EXTRA:
                    extra_notes.append(f"{header}: {values.as_text(cell)}")
                    continue
                if key == "department":
                    found = departments.get(values.as_text(cell).lower())
                    if found is None:
                        raise values.BadValue(f"'{cell}' is not a department (name or code)")
                    department = found
                    row.display[target.label] = found.name
                    continue
                if key == "location":
                    location_text = values.as_text(cell)
                    continue
                warning = None
                match target.kind:
                    case "number":
                        value: Any = values.as_number(cell)
                    case "money":
                        value = values.as_money(cell)
                    case "date":
                        value, warning = values.as_date(cell, mapping.date_order)
                    case "rating":
                        value = values.as_rating(cell)
                    case "status":
                        value = values.as_status(cell)
                    case "choice":
                        value = values.as_choice(cell, target.options or [])
                    case "boolean":
                        value = values.as_boolean(cell)
                    case _:
                        value = values.as_text(cell)
                if warning:
                    row.warnings.append(RowMessage(column=header, message=warning))
            except values.BadValue as problem:
                row.errors.append(RowMessage(column=header, message=str(problem)))
                failed_keys.add(key)
                continue

            shown = value.value.replace("_", " ") if key == "status" else str(value)
            row.display[target.label] = (
                "Yes" if value is True else "No" if value is False else shown
            )
            if key.startswith("custom."):
                is_date = target.kind == "date"
                custom[key.removeprefix("custom.")] = value.isoformat() if is_date else value
            else:
                core[key] = value
                used_field_labels[key] = header

        # Department and location.
        if department is None:
            row.errors.append(RowMessage(column=None, message="No department for this row"))
        else:
            row.display.setdefault("Department", department.name)
        location: Location | None = None
        if location_text and department is not None:
            own = locations.get(department.id, {})
            location = own.get(location_text.lower())
            location = location or anywhere.get(location_text.lower())
            if location is None:
                several = location_text.lower() in own
                extra_notes.append(f"Location: {location_text}")
                row.warnings.append(
                    RowMessage(
                        column=headers[next(i for i, k in chosen.items() if k == "location")],
                        message=(
                            f"'{location_text}' fits several places of {department.name} "
                            "(give the unit too)"
                            if several
                            else f"'{location_text}' is not a known location of {department.name}"
                        )
                        + "; kept in the notes instead",
                    )
                )
        if location is None and mapping.default_location_id is not None:
            location = db.get(Location, mapping.default_location_id)
        if location is not None:
            row.display["Location / room"] = _location_label(location)

        # Name, make, supplier and funding source in their list's spelling,
        # so the dry run shows what will be saved.
        for key, value in list_service.canonical_item_fields(db, core, matcher).items():
            core[key] = value
            if key in targets:
                row.display[targets[key].label] = value
        notes = "\n".join(filter(None, [core.pop("notes", None), *extra_notes])) or None
        if notes:
            row.display["Notes"] = notes
        if not core.get("name"):
            row.errors.append(RowMessage(column=None, message="No item name"))

        custom_errors: list[dict[str, Any]] = []
        clean_custom = validate_custom_fields(category, custom, custom_errors)
        for problem in custom_errors:
            key = f"custom.{problem['loc'][-1]}"
            if key in failed_keys:
                continue  # already reported against its cell; not also "required"
            label = targets[key].label if key in targets else problem["loc"][-1]
            # e.g. a required field with no column, or with a blank cell.
            row.errors.append(RowMessage(column=None, message=f"{label}: {problem['msg']}"))

        status = core.pop("status", mapping.default_status)
        if not row.errors and department is not None:
            try:
                row.payload = ItemCreate(
                    **core,
                    category_id=category.id,
                    department_id=department.id,
                    location_id=location.id if location else None,
                    status=status,
                    notes=notes,
                    custom_fields=clean_custom,
                )
            except ValidationError as error:
                row.errors += _pydantic_messages(error, used_field_labels)
            else:
                # Compulsory when registering by hand; an old register may not
                # have them, so here they are a warning, never a block.
                missing = item_service.missing_required(row.payload.model_dump())
                if missing:
                    names = ", ".join(item_service.REQUIRED_LABELS.get(f, f) for f in missing)
                    row.warnings.append(
                        RowMessage(column=None, message=f"Missing {names} - add it afterwards")
                    )
        checked.append(row)

    _mark_duplicates(db, checked)
    return checked


def _key(manufacturer: str | None, serial: str | None) -> tuple[str, str] | None:
    if not serial or not serial.strip():
        return None
    return (manufacturer or "").strip().lower(), serial.strip().lower()


def _mark_duplicates(db: Session, rows: list[CheckedRow]) -> None:
    """Same manufacturer + serial number as an item already in the inventory,
    or as an earlier row of this file. A warning, as everywhere else - never
    an error; the admin decides at import time whether to skip them."""
    keyed = [
        (row, key)
        for row in rows
        if row.payload and (key := _key(row.payload.manufacturer, row.payload.serial_number))
    ]
    if not keyed:
        return
    serials = sorted({key[1] for _, key in keyed})
    existing: dict[tuple[str, str], list[Item]] = {}
    for start in range(0, len(serials), 2000):
        for item in db.scalars(
            select(Item).where(
                Item.deleted_at.is_(None),
                func.lower(Item.serial_number).in_(serials[start : start + 2000]),
            )
        ):
            key = _key(item.manufacturer, item.serial_number)
            if key:
                existing.setdefault(key, []).append(item)

    first_seen: dict[tuple[str, str], int] = {}
    for row, key in keyed:
        for item in existing.get(key, [])[:3]:
            row.duplicates.append(DuplicateRef(id=item.id, asset_id=item.asset_id, name=item.name))
        if row.duplicates:
            ids = ", ".join(d.asset_id for d in row.duplicates)
            row.warnings.append(
                RowMessage(
                    column=None,
                    message=f"Same manufacturer and serial number as {ids} (already recorded)",
                )
            )
        if key in first_seen:
            row.warnings.append(
                RowMessage(
                    column=None,
                    message=f"Same manufacturer and serial number as row {first_seen[key]} "
                    "of this file",
                )
            )
        else:
            first_seen[key] = row.row


def summarise(rows: list[CheckedRow]) -> ImportSummary:
    return ImportSummary(
        rows=len(rows),
        valid=sum(row.status == "valid" for row in rows),
        warnings=sum(row.status == "warning" for row in rows),
        errors=sum(row.status == "error" for row in rows),
        duplicates=sum(bool(row.duplicates) for row in rows),
    )


# --- carrying it out --------------------------------------------------------------------


def _messages(row: CheckedRow) -> list[str]:
    return [
        f"{m.column}: {m.message}" if m.column else m.message for m in [*row.errors, *row.warnings]
    ]


# Rows saved per transaction. Each chunk holds the category's asset-number
# lock only from its first new item until its commit - a moment - so people
# registering items by hand are never held up for the length of an import.
IMPORT_CHUNK_ROWS = 100


def _outcome(
    db: Session,
    batch: ImportBatch,
    user: User,
    row: CheckedRow,
    options: dict[str, Any],
) -> dict[str, Any]:
    outcome, messages, asset_id = "imported", _messages(row), None
    duplicate = bool(row.duplicates) and options["skip_duplicates"]
    if row.payload is None:
        outcome = "failed"
    elif duplicate or (row.status == "warning" and not options["include_warnings"]):
        outcome = "skipped"
    else:
        # A savepoint per row: whatever goes wrong with this row is undone -
        # its asset number included - and the rest of the chunk carries on.
        try:
            with db.begin_nested():
                item = item_service.create_item(db, row.payload, user, complete=False)
                item.import_batch_id = batch.id
        except ValidationFailed as problem:
            outcome = "failed"
            messages += [str(error["msg"]) for error in problem.errors]
        except IntegrityError:
            outcome = "failed"
            messages.append("The database refused this row; nothing was saved for it.")
        else:
            asset_id = item.asset_id
    return {"row": row.row, "outcome": outcome, "messages": messages, "asset_id": asset_id}


def _tally(batch: ImportBatch) -> None:
    outcomes = batch.outcomes or []
    for name in ("imported", "skipped", "failed"):
        setattr(batch, f"{name}_count", sum(entry["outcome"] == name for entry in outcomes))


def _import_chunk(db: Session, batch: ImportBatch, user: User, chunk: list[CheckedRow]) -> None:
    # One importer at a time per chunk; rows another request has done since
    # are left alone (two people pressing Import work through the file together).
    db.refresh(batch, with_for_update=True)
    if batch.status != ImportStatus.IMPORTING:
        return
    done = {entry["row"] for entry in batch.outcomes or []}
    todo = [row for row in chunk if row.row not in done]
    if not todo:
        return
    # Where this import's asset numbers start, per series (read before this
    # chunk takes any): everything above it is accounted for at the end.
    code, year = batch.category.code, clock.today().year
    starts = dict(batch.asset_numbers_from or {})
    key = asset_ids.series_key(code, year)
    if key not in starts:
        starts[key] = asset_ids.last_issued(db, code, year)
        batch.asset_numbers_from = starts
    options = batch.import_options or {"include_warnings": False, "skip_duplicates": True}
    added = [_outcome(db, batch, user, row, options) for row in todo]
    batch.outcomes = [*(batch.outcomes or []), *added]  # reassigned: the change is seen
    _tally(batch)


def commit(
    db: Session, batch: ImportBatch, user: User, *, include_warnings: bool, skip_duplicates: bool
) -> None:
    """Creates an item for every row that passes, using the mapping of the
    last dry run, `IMPORT_CHUNK_ROWS` rows per transaction - this function
    commits. If it stops part way, the rows done stay imported, the batch is
    left `importing`, and calling it again carries on where it stopped with
    the choices it was started with. At the end every asset number issued
    during the import belongs to an item, or is voided with the reason."""
    if batch.status == ImportStatus.IMPORTED:
        raise Conflict("This file has already been imported")
    if batch.mapping is None:
        raise Conflict("Run the preview first, so the import uses a mapping you have seen")
    db.refresh(batch, with_for_update=True)
    if batch.status == ImportStatus.IMPORTED:
        raise Conflict("This file has already been imported")
    if batch.status == ImportStatus.UPLOADED:
        batch.status = ImportStatus.IMPORTING
        batch.import_options = {
            "include_warnings": include_warnings,
            "skip_duplicates": skip_duplicates,
        }
        batch.outcomes = []
    db.commit()

    rows = validate(db, batch, ImportMapping.model_validate(batch.mapping))
    for start in range(0, len(rows), IMPORT_CHUNK_ROWS):
        _import_chunk(db, batch, user, rows[start : start + IMPORT_CHUNK_ROWS])
        db.commit()

    db.refresh(batch, with_for_update=True)
    if batch.status != ImportStatus.IMPORTING:
        return  # someone else's request finished it
    for key, after in (batch.asset_numbers_from or {}).items():
        code, year = key.split(":")
        asset_ids.void_gaps(
            db,
            code,
            int(year),
            after=after,
            reason=f"Issued during import #{batch.id} ({batch.filename}) but no item was saved",
            import_batch_id=batch.id,
        )
    _tally(batch)
    batch.status = ImportStatus.IMPORTED
    batch.imported_at = datetime.now(UTC)
    db.commit()


# --- files: error report and blank template ---------------------------------------------

HEADER_FONT = Font(bold=True, color="FFFFFF")
GREEN = PatternFill("solid", fgColor="065F46")
RED = PatternFill("solid", fgColor="B91C1C")
SLATE = PatternFill("solid", fgColor="334155")


def _put(sheet: Any, row: int, column: int, value: Any) -> None:
    if value is None:
        return
    cell = sheet.cell(row=row, column=column)
    if isinstance(value, str):
        cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
        cell.data_type = "s"  # never a formula, whatever the text starts with
    else:
        cell.value = value


def _head(sheet: Any, column: int, title: str, fill: PatternFill, width: float = 20) -> None:
    _put(sheet, 1, column, title)
    cell = sheet.cell(row=1, column=column)
    cell.font, cell.fill = HEADER_FONT, fill
    cell.alignment = Alignment(wrap_text=True, vertical="center")
    sheet.column_dimensions[get_column_letter(column)].width = width


def _save(workbook: Workbook) -> bytes:
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def error_report(db: Session, batch: ImportBatch) -> bytes:
    """The rows that were not (or would not be) imported, as a workbook: the
    original columns untouched, with the row number and the reasons in front.
    Correct the cells and upload this same file - the three extra columns are
    ignored automatically."""
    if batch.mapping is None:
        raise Conflict("Run the preview first")
    header_index = batch.mapping["header_row"] - 1
    if batch.outcomes is not None:
        failed = {
            entry["row"]: (entry["outcome"], entry["messages"])
            for entry in batch.outcomes
            if entry["outcome"] != "imported"
        }
    else:
        mapping = ImportMapping.model_validate(batch.mapping)
        failed = {
            row.row: ("error", _messages(row))
            for row in validate(db, batch, mapping)
            if row.status == "error"
        }

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Not imported"
    labels = {"failed": "Error", "error": "Error", "skipped": "Skipped"}
    for column, title in enumerate(("Row", "Outcome", "Problems"), start=1):
        _head(sheet, column, title, RED, 60 if title == "Problems" else 10)
    for offset, header in enumerate(parsing.headers(batch.raw_rows, header_index)):
        _head(sheet, 4 + offset, header, SLATE)
    sheet.freeze_panes = "D2"
    line = 2
    for number, cells in parsing.data_rows(batch.raw_rows, header_index):
        if number not in failed:
            continue
        outcome, messages = failed[number]
        _put(sheet, line, 1, number)
        _put(sheet, line, 2, labels[outcome])
        _put(sheet, line, 3, "\n".join(messages))
        sheet.cell(row=line, column=3).alignment = Alignment(wrap_text=True, vertical="top")
        for offset, cell in enumerate(cells):
            _put(sheet, line, 4 + offset, cell)
        line += 1
    return _save(workbook)


def blank_template(category: Category, departments: list[Department]) -> bytes:
    """An empty register for one category: headings this system maps by
    itself, and a sheet explaining what goes in each column."""
    targets = [t for t in targets_for(category) if t.group != "other"]
    workbook = Workbook()
    sheet = workbook.active
    # Excel refuses \ / ? * [ ] : in a sheet name (and openpyxl raises), and a
    # name may not start or end with an apostrophe or be the guide's name.
    title = re.sub(r"[\\/?*\[\]:]", "-", category.name).strip("' ")[:31] or "Items"
    sheet.title = "Items" if title == "How to fill this in" else title
    for column, target in enumerate(targets, start=1):
        _head(sheet, column, target.label, GREEN if target.required else SLATE, 22)
    sheet.row_dimensions[1].height = 30
    sheet.freeze_panes = "A2"

    guide = workbook.create_sheet("How to fill this in")
    guide.column_dimensions["A"].width = 26
    guide.column_dimensions["B"].width = 12
    guide.column_dimensions["C"].width = 90
    explain = {
        "text": "Text.",
        "number": "A number.",
        "money": "An amount in rupees, e.g. 125000 or 125,000.",
        "date": "A date: 25/03/2021, 25-Mar-2021 or 2021-03-25 (day first).",
        "rating": "A whole number from 1 (barely working) to 10 (new).",
        "status": "One of: in use, in store, under repair, condemned, disposed. Blank = in use.",
        "boolean": "Yes or No.",
    }
    names = ", ".join(department.name for department in departments)
    lines: list[tuple[str, str, str]] = [
        ("Column", "Required", "What to enter"),
    ]
    for target in targets:
        if target.key == "department":
            text = f"The owning department's name or code. One of: {names}."
        elif target.key == "location":
            text = "A room or location of that department, as set up in the system. Optional."
        elif target.kind == "choice":
            text = f"One of: {', '.join(target.options or [])}."
        else:
            text = explain[target.kind]
        lines.append((target.label, "Yes" if target.required else "", text))
    lines += [
        ("", "", ""),
        ("Notes", "", "One item per row. Leave a cell empty if the value is not known."),
        ("", "", "Do not add an asset ID: the system issues one to every item it imports."),
        ("", "", "Extra columns are fine. They can be added to the item's notes or ignored."),
        ("", "", "If every item belongs to one department, the column can be left out "
                 "and the department chosen when importing."),
    ]  # fmt: skip
    for row, (first, second, third) in enumerate(lines, start=1):
        for column, text in enumerate((first, second, third), start=1):
            _put(guide, row, column, text)
            if row == 1 or (column == 1 and first == "Notes"):
                guide.cell(row=row, column=column).font = Font(bold=True)
        guide.cell(row=row, column=3).alignment = Alignment(wrap_text=True, vertical="top")
    return _save(workbook)
