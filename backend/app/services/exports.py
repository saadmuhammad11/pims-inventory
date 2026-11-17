"""Excel export of an inventory list: one row per item, core fields first,
then one column per custom field of the categories that appear in it."""

import io
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core import branding, clock
from app.core.config import get_settings
from app.models import Category, CategoryField, Item, RepairLog, User
from app.models.enums import FieldType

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


def status_label(value: str) -> str:
    return value.replace("_", " ").capitalize()


def location_label(item: Item) -> str | None:
    location = item.location
    if location is None:
        return None
    return ", ".join(filter(None, [location.block, f"Floor {location.floor}", location.room]))


def _core_columns() -> list[tuple[str, float, Any]]:
    """(header, width, value getter). Money and dates stay typed so Excel can
    sum and sort them."""
    return [
        ("Asset ID", 22, lambda i, r: i.asset_id),
        ("Name", 32, lambda i, r: i.name),
        ("Category", 20, lambda i, r: i.category.name),
        ("Department", 20, lambda i, r: i.department.name),
        ("Location", 28, lambda i, r: location_label(i)),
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
        ("Registered on", 14, lambda i, r: i.created_at.astimezone(get_settings().timezone).date()),
        ("Registered by", 20, lambda i, r: i.created_by.full_name),
        ("Locked", 8, lambda i, r: "Yes" if i.locked_at else None),
        ("Deleted on", 14, lambda i, r: i.deleted_at.date() if i.deleted_at else None),
    ]


def _write(sheet: Worksheet, row: int, column: int, value: Any) -> None:
    if value is None or value == "":
        return
    cell = sheet.cell(row=row, column=column)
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
        cell.value = value.date()
        cell.number_format = DATE_FORMAT
    elif isinstance(value, date):
        cell.value = value
        cell.number_format = DATE_FORMAT
    else:
        cell.value = value


def _custom_columns(db: Session, items: list[Item]) -> list[tuple[str, str, set[int]]]:
    """(key, header, ids of categories where the field is a date). One column
    per key, in category then form order. Fields that are switched off still
    get a column if any exported item holds a value."""
    category_ids = {item.category_id for item in items}
    used = {key for item in items for key in item.custom_fields}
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


def _header(sheet: Worksheet, column: int, title: str, width: float, fill: PatternFill) -> None:
    cell = sheet.cell(row=1, column=column, value=title)
    cell.font = HEADER_FONT
    cell.fill = fill
    cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.column_dimensions[get_column_letter(column)].width = width


def items_workbook(
    db: Session, items: Iterable[Item], *, generated_by: User, filters: list[str]
) -> bytes:
    """`items` must be loaded with EXPORT_LOAD_OPTIONS."""
    items = list(items)
    repairs = _repair_totals(db, [item.id for item in items])
    core = _core_columns()
    custom = _custom_columns(db, items)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Inventory"
    for column, (title, width, _getter) in enumerate(core, start=1):
        _header(sheet, column, title, width, HEADER_FILL)
    for offset, (_key, title, _dates) in enumerate(custom):
        _header(sheet, len(core) + 1 + offset, title, 20, CUSTOM_FILL)
    sheet.row_dimensions[1].height = 32
    sheet.freeze_panes = "C2"

    for row, item in enumerate(items, start=2):
        totals = repairs.get(item.id, (0, Decimal(0)))
        for column, (_title, _width, getter) in enumerate(core, start=1):
            _write(sheet, row, column, getter(item, totals))
        for offset, (key, _title, date_categories) in enumerate(custom):
            _write(sheet, row, len(core) + 1 + offset, _custom_value(item, key, date_categories))
    last_column = get_column_letter(len(core) + len(custom))
    sheet.auto_filter.ref = f"A1:{last_column}{max(len(items) + 1, 2)}"

    about = workbook.create_sheet("About this export")
    about.column_dimensions["A"].width = 18
    about.column_dimensions["B"].width = 70
    lines = [
        ("Organisation", get_settings().organisation_name),
        ("Report", "Inventory export"),
        ("Generated on", f"{clock.now():%d %b %Y %H:%M} ({get_settings().app_timezone})"),
        ("Generated by", f"{generated_by.full_name} ({generated_by.username})"),
        ("Items", len(items)),
        ("Filters", "\n".join(filters) or "None - the whole inventory"),
        ("Columns", "Grey headings are category-specific fields; blank where they do not apply."),
    ]
    for row, (label, value) in enumerate(lines, start=1):
        about.cell(row=row, column=1, value=label).font = Font(bold=True)
        _write(about, row, 2, value)
        about.cell(row=row, column=2).alignment = Alignment(wrap_text=True, vertical="top")

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
