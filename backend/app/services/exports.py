"""Excel export of an inventory list: one row per item, core fields first,
then one column per custom field of the categories that appear in it."""

import io
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, Cell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet._write_only import WriteOnlyWorksheet
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from app.core import branding, clock
from app.core.config import get_settings
from app.models import Category, CategoryField, Item, RepairLog, User
from app.models.enums import FieldType
from app.schemas.scan import VerificationDetail, VerificationEntryRead

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

EXPORT_LOAD_OPTIONS = (
    selectinload(Item.category),
    selectinload(Item.department),
    selectinload(Item.location),
    selectinload(Item.custodian_user),
    selectinload(Item.created_by),
)

HEADER_FONT = Font(bold=True, color="FFFFFF")
# PIMS brand colours (see core/branding.py): navy for the core columns, teal
# for the category's custom fields.
HEADER_FILL = PatternFill("solid", fgColor=branding.PRIMARY.lstrip("#"))
CUSTOM_FILL = PatternFill("solid", fgColor=branding.SECONDARY.lstrip("#"))
DATE_FORMAT = "dd mmm yyyy"
MONEY_FORMAT = "#,##0.00"
# Items read from the database, and written to the sheet, at a time.
EXPORT_BATCH = 500


def status_label(value: str) -> str:
    return value.replace("_", " ").capitalize()


def location_label(item: Item) -> str | None:
    return place_label(item.location)


# What a document says when an item has no location (the owner, 2026-11-27).
NOT_DEFINED = "Location not defined"
# Floors the hospital's inventory lists did not record are stored as this.
FLOOR_NOT_RECORDED = "Not recorded"


def place_label(location: Any) -> str | None:
    """ "Main Building, Pharmacy, Floor 2, Room 14" for a location (model or
    schema): block, unit, floor, room; a floor that was not recorded is left
    out. None for no location."""
    if location is None:
        return None
    recorded = location.floor and location.floor != FLOOR_NOT_RECORDED
    floor = f"Floor {location.floor}" if recorded else None
    unit = getattr(location, "unit", None)
    return ", ".join(filter(None, [location.block, unit, floor, location.room]))


def _local_date(moment: datetime | None) -> date | None:
    """The hospital's calendar day (containers run in UTC)."""
    return moment.astimezone(get_settings().timezone).date() if moment else None


def _core_columns() -> list[tuple[str, float, Any]]:
    """(header, width, value getter). Money and dates stay typed so Excel can
    sum and sort them."""
    return [
        ("Asset ID", 22, lambda i, r: i.asset_id),
        ("Name", 32, lambda i, r: i.name),
        ("Category", 20, lambda i, r: i.category.name),
        ("Department", 20, lambda i, r: i.department.name),
        ("Location", 28, lambda i, r: location_label(i) or NOT_DEFINED),
        ("Status", 14, lambda i, r: status_label(i.status.value)),
        ("Condition (1-10)", 11, lambda i, r: i.condition_rating),
        ("Manufacturer", 18, lambda i, r: i.manufacturer),
        ("Model", 18, lambda i, r: i.model),
        ("Serial number", 20, lambda i, r: i.serial_number),
        ("Description", 30, lambda i, r: i.description),
        ("Purchase date", 14, lambda i, r: i.purchase_date),
        ("Purchase cost (PKR)", 16, lambda i, r: i.purchase_cost),
        ("Supplier", 20, lambda i, r: i.supplier),
        ("PO / invoice no.", 16, lambda i, r: i.po_invoice_number),
        ("Funding source", 16, lambda i, r: i.funding_source),
        ("Warranty expiry", 14, lambda i, r: i.warranty_expiry),
        (
            "Custodian",
            20,
            lambda i, r: i.custodian_user.full_name if i.custodian_user else i.custodian_name,
        ),
        ("Repairs", 9, lambda i, r: r[0]),
        ("Total repair cost (PKR)", 16, lambda i, r: r[1]),
        ("Notes", 30, lambda i, r: i.notes),
        ("Registered on", 14, lambda i, r: _local_date(i.created_at)),
        ("Registered by", 20, lambda i, r: i.created_by.full_name),
        ("Locked", 8, lambda i, r: "Yes" if i.locked_at else None),
        ("Deleted on", 14, lambda i, r: _local_date(i.deleted_at)),
    ]


class TooManyRows(Exception):
    """An export that would hold more rows than the configured limit. The
    answer to the client is "narrow the filter", not a file built in memory
    until the worker runs out of it."""

    def __init__(self, rows: int, limit: int, noun: str = "items") -> None:
        self.rows, self.limit = rows, limit
        self.message = (
            f"This export would hold {rows:,} {noun}; the most one file may hold is "
            f"{limit:,}. Narrow the filter (a department, a category, a period) and try again."
        )
        super().__init__(self.message)


def _cell(sheet: WriteOnlyWorksheet, value: Any) -> Cell | None:
    """One cell of a streamed sheet; None = leave it empty. Every text goes
    through here - headings too - so none of it can ever be a formula."""
    if value is None or value == "":
        return None
    cell = WriteOnlyCell(sheet)
    if isinstance(value, bool):
        cell.value = "Yes" if value else "No"
    elif isinstance(value, str):
        cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
        # Never let a value typed into the inventory ("=HYPERLINK(...)") be
        # run as a formula by whoever opens the file.
        cell.data_type = "s"
    elif isinstance(value, Decimal):
        cell.value = float(value)
        cell.number_format = MONEY_FORMAT
    elif isinstance(value, datetime):
        cell.value = clock.local_date(value)
        cell.number_format = DATE_FORMAT
    elif isinstance(value, date):
        cell.value = value
        cell.number_format = DATE_FORMAT
    else:
        cell.value = value
    return cell


def _custom_columns(
    db: Session, category_ids: set[int], used: set[str]
) -> list[tuple[str, str, set[int]]]:
    """(key, header, ids of categories where the field is a date). One column
    per key, in category then form order. Fields that are switched off still
    get a column if any exported item holds a value (`used`)."""
    fields = db.execute(
        select(CategoryField, Category.name)
        .join(Category, Category.id == CategoryField.category_id)
        .where(CategoryField.category_id.in_(category_ids))
        .order_by(Category.name, CategoryField.display_order, CategoryField.id)
    ).all()

    labels: dict[str, list[str]] = {}
    dates: dict[str, set[int]] = {}
    for field, _category in fields:
        if not field.is_active and field.key not in used:
            continue
        seen = labels.setdefault(field.key, [])
        if field.label not in seen:
            seen.append(field.label)
        if field.field_type == FieldType.DATE:
            dates.setdefault(field.key, set()).add(field.category_id)
    return [(key, " / ".join(names), dates.get(key, set())) for key, names in labels.items()]


def _custom_value(item: Item, key: str, date_categories: set[int]) -> Any:
    value = item.custom_fields.get(key)
    if isinstance(value, str) and item.category_id in date_categories:
        try:
            return date.fromisoformat(value)
        except ValueError:
            return value
    return value


def _repair_totals(db: Session, item_ids: list[int]) -> dict[int, tuple[int, Decimal]]:
    totals: dict[int, tuple[int, Decimal]] = {}
    for start in range(0, len(item_ids), 5000):
        rows = db.execute(
            select(RepairLog.item_id, func.count(), func.coalesce(func.sum(RepairLog.cost), 0))
            .where(
                RepairLog.item_id.in_(item_ids[start : start + 5000]),
                RepairLog.deleted_at.is_(None),
            )
            .group_by(RepairLog.item_id)
        )
        totals.update({item_id: (count, Decimal(cost)) for item_id, count, cost in rows})
    return totals


def _write(sheet: Worksheet, row: int, column: int, value: Any) -> None:
    """One cell of an ordinary (not streamed) sheet - the small reports that
    are built whole. The same rule as `_cell`: text is never a formula."""
    if value is None or value == "":
        return
    cell = sheet.cell(row=row, column=column)
    if isinstance(value, bool):
        cell.value = "Yes" if value else "No"
    elif isinstance(value, str):
        cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
        cell.data_type = "s"
    elif isinstance(value, Decimal):
        cell.value = float(value)
        cell.number_format = MONEY_FORMAT
    elif isinstance(value, datetime):
        cell.value = clock.local_date(value)
        cell.number_format = DATE_FORMAT
    elif isinstance(value, date):
        cell.value = value
        cell.number_format = DATE_FORMAT
    else:
        cell.value = value


def _header(sheet: Worksheet, column: int, title: str, width: float, fill: PatternFill) -> None:
    # Through `_write`: a heading can come from data (a custom field's label,
    # a shift's name) and must be as inert as any other text.
    _write(sheet, 1, column, title)
    cell = sheet.cell(row=1, column=column)
    cell.font = HEADER_FONT
    cell.fill = fill
    cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.column_dimensions[get_column_letter(column)].width = width


def _heading(sheet: WriteOnlyWorksheet, title: str, fill: PatternFill) -> Cell | None:
    cell = _cell(sheet, title)
    if cell is not None:
        cell.font = HEADER_FONT
        cell.fill = fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    return cell


def items_workbook(
    db: Session, statement: Select[tuple[Item]], *, generated_by: User, filters: list[str]
) -> tuple[bytes, int]:
    """The workbook for the items `statement` selects (filtered and ordered),
    and how many there were. Raises `TooManyRows` above EXPORT_EXCEL_MAX_ROWS.

    Streamed: the items are read from the database a batch at a time and
    written straight into a write-only workbook, so memory does not grow with
    the size of the inventory."""
    plain = statement.order_by(None)
    total = db.scalar(plain.with_only_columns(func.count())) or 0
    limit = get_settings().export_excel_max_rows
    if total > limit:
        raise TooManyRows(total, limit)

    # Which custom-field columns there will be has to be known before the
    # first row is written: ask the database rather than reading every item.
    ids = plain.with_only_columns(Item.id)
    category_ids = set(db.scalars(select(Item.category_id).where(Item.id.in_(ids)).distinct()))
    used = set(
        db.scalars(
            select(func.jsonb_object_keys(Item.custom_fields)).where(Item.id.in_(ids)).distinct()
        )
    )
    core = _core_columns()
    custom = _custom_columns(db, category_ids, used)

    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("Inventory")
    # In a streamed sheet, widths and panes come before the first row.
    for column, (_title, width, _getter) in enumerate(core, start=1):
        sheet.column_dimensions[get_column_letter(column)].width = width
    for offset in range(len(custom)):
        sheet.column_dimensions[get_column_letter(len(core) + 1 + offset)].width = 20
    sheet.freeze_panes = "C2"
    sheet.row_dimensions[1].height = 32
    sheet.append(
        [_heading(sheet, title, HEADER_FILL) for title, _width, _getter in core]
        + [_heading(sheet, title, CUSTOM_FILL) for _key, title, _dates in custom]
    )

    written = 0
    rows = db.scalars(
        statement.options(*EXPORT_LOAD_OPTIONS).execution_options(yield_per=EXPORT_BATCH)
    )
    for batch in rows.partitions():
        repairs = _repair_totals(db, [item.id for item in batch])
        for item in batch:
            totals = repairs.get(item.id, (0, Decimal(0)))
            sheet.append(
                [_cell(sheet, getter(item, totals)) for _title, _width, getter in core]
                + [
                    _cell(sheet, _custom_value(item, key, date_categories))
                    for key, _title, date_categories in custom
                ]
            )
            # Done with it: do not let the session keep every item alive.
            db.expunge(item)
        written += len(batch)
    last_column = get_column_letter(len(core) + len(custom))
    sheet.auto_filter.ref = f"A1:{last_column}{max(written + 1, 2)}"

    about = workbook.create_sheet("About this export")
    about.column_dimensions["A"].width = 18
    about.column_dimensions["B"].width = 70
    lines = [
        ("Organisation", get_settings().organisation_name),
        ("Report", "Inventory export"),
        ("Generated on", f"{clock.now():%d %b %Y %H:%M} ({get_settings().app_timezone})"),
        ("Generated by", f"{generated_by.full_name} ({generated_by.username})"),
        ("Items", written),
        ("Filters", "\n".join(filters) or "None - the whole inventory"),
        ("Columns", "Grey headings are category-specific fields; blank where they do not apply."),
    ]
    for label, value in lines:
        name, detail = _cell(about, label), _cell(about, value)
        if name is not None:
            name.font = Font(bold=True)
        if detail is not None:
            detail.alignment = Alignment(wrap_text=True, vertical="top")
        about.append([name, detail])

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue(), written


# --- physical verification ------------------------------------------------------------

VERIFICATION_SHEETS = (
    ("found", "Found", "Found in the right place"),
    ("elsewhere", "Registered elsewhere", "Found here but registered elsewhere"),
    ("missing", "Missing", "Registered here but not found"),
)
VERIFICATION_COLUMNS = (
    ("#", 5),
    ("Asset ID", 22),
    ("Item", 30),
    ("Category", 18),
    ("Owning department", 20),
    ("Registered location", 28),
    ("Status", 13),
    ("Scanned at", 18),
    ("Flagged", 9),
    ("Flag note", 30),
)


def local_time(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return f"{moment.astimezone(get_settings().timezone):%d %b %Y %H:%M}"


def verification_row(number: int, entry: VerificationEntryRead) -> list[Any]:
    return [
        number,
        entry.item.asset_id,
        entry.item.name,
        entry.item.category.name,
        entry.item.department.name,
        place_label(entry.registered_location) or NOT_DEFINED,
        status_label(entry.item.status.value),
        local_time(entry.scanned_at),
        "Yes" if entry.flagged else None,
        entry.flag_note,
    ]


def verification_workbook(verification: VerificationDetail, generated_by: User) -> bytes:
    """One sheet per list, then who counted what, where and when. Small (one
    room), so built whole."""
    workbook = Workbook()
    workbook.remove(workbook.active)  # type: ignore[arg-type]
    for key, title, _heading_text in VERIFICATION_SHEETS:
        sheet = workbook.create_sheet(title)
        for column, (name, width) in enumerate(VERIFICATION_COLUMNS, start=1):
            _header(sheet, column, name, width, HEADER_FILL)
        sheet.freeze_panes = "C2"
        entries: list[VerificationEntryRead] = getattr(verification, key)
        for number, entry in enumerate(entries, start=1):
            for column, value in enumerate(verification_row(number, entry), start=1):
                _write(sheet, number + 1, column, value)
        last = get_column_letter(len(VERIFICATION_COLUMNS))
        sheet.auto_filter.ref = f"A1:{last}{len(entries) + 1}"

    about = workbook.create_sheet("About this report")
    about.column_dimensions["A"].width = 22
    about.column_dimensions["B"].width = 60
    counts = verification.counts
    settings = get_settings()
    lines: list[tuple[str, Any]] = [
        ("Organisation", settings.organisation_name),
        ("Report", "Physical verification (stock-take)"),
        ("Location", place_label(verification.location)),
        ("Department", verification.department.name),
        ("Status", verification.status.value.capitalize()),
        ("Started", local_time(verification.started_at)),
        ("Started by", verification.started_by.full_name),
        ("Finished", local_time(verification.finished_at) or "Not finished"),
        ("Registered here", counts.expected),
        ("Found", counts.found),
        ("Registered elsewhere", counts.elsewhere),
        ("Missing", counts.missing),
        ("Generated on", f"{clock.now():%d %b %Y %H:%M} ({settings.app_timezone})"),
        ("Generated by", f"{generated_by.full_name} ({generated_by.username})"),
    ]
    for row, (label, value) in enumerate(lines, start=1):
        _write(about, row, 1, label)
        about.cell(row=row, column=1).font = Font(bold=True)
        _write(about, row, 2, value)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def report_workbook(report: Any, generated_by: User) -> bytes:
    """Any PDF report (`pdf_reports.Report`) as a workbook: one sheet per
    table, with its own headings, then one saying what the report is, its
    scope, its closing lines and who generated it. Every cell through
    `_write`, so text from the data stays text."""
    workbook = Workbook()
    workbook.remove(workbook.active)  # type: ignore[arg-type]
    used: set[str] = set()
    for index, section in enumerate(report.sections, start=1):
        title = _sheet_title(section.heading or report.title, index, used)
        sheet = workbook.create_sheet(title)
        columns = section.columns or report.columns
        for column, spec in enumerate(columns, start=1):
            _header(sheet, column, spec.title, max(8.0, spec.width * 1.6), HEADER_FILL)
        sheet.freeze_panes = "A2"
        rows = section.rows or [[section.empty_message or report.empty_message]]
        for number, values in enumerate(rows, start=2):
            for column, value in enumerate(values, start=1):
                _write(sheet, number, column, value)
        if section.footer:
            footer_row = len(rows) + 2
            for column, value in enumerate(section.footer, start=1):
                _write(sheet, footer_row, column, value)
                sheet.cell(row=footer_row, column=column).font = Font(bold=True)
        if section.rows:
            last = get_column_letter(len(columns))
            sheet.auto_filter.ref = f"A1:{last}{len(rows) + 1}"

    about = workbook.create_sheet("About this report")
    about.column_dimensions["A"].width = 22
    about.column_dimensions["B"].width = 100
    settings = get_settings()
    lines: list[tuple[str, Any]] = [
        ("Organisation", settings.organisation_name),
        ("Report", report.title),
        *[("Scope", line) for line in report.scope or ["All departments and categories"]],
        *[("Note", line) for line in report.summary],
        ("Generated on", f"{clock.now():%d %b %Y %H:%M} ({settings.app_timezone})"),
        ("Generated by", f"{generated_by.full_name} ({generated_by.username})"),
    ]
    for row, (label, value) in enumerate(lines, start=1):
        _write(about, row, 1, label)
        about.cell(row=row, column=1).font = Font(bold=True)
        _write(about, row, 2, value)
        about.cell(row=row, column=2).alignment = Alignment(wrap_text=True, vertical="top")
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _sheet_title(text: str, index: int, used: set[str]) -> str:
    """Excel refuses \\ / ? * [ ] : in a sheet name, and more than 31 characters."""
    title = re.sub(r"[\\/?*\[\]:]", "-", text).strip("' ")[:28] or f"Sheet {index}"
    while title in used:
        title = f"{title[:25]} {index}"
    used.add(title)
    return title
