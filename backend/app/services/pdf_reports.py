"""Printable PDF reports for the administration and for audits.

Every page carries the organisation name, the report title, what the report
covers, when it was generated and by whom, and "Page x of y" - a loose page
can always be traced back to its report.
"""

import io
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    LongTable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from app.core import branding, clock
from app.core.config import get_settings
from app.models import (
    AssetCounter,
    Category,
    Department,
    Item,
    RepairLog,
    StatusHistory,
    User,
    VoidedAssetNumber,
)
from app.models.enums import ItemStatus
from app.schemas.scan import VerificationDetail
from app.services import asset_id as asset_ids
from app.services.exports import (
    NOT_DEFINED,
    VERIFICATION_COLUMNS,
    VERIFICATION_SHEETS,
    TooManyRows,
    local_time,
    location_label,
    place_label,
    status_label,
    verification_row,
)
from app.services.items import like_pattern

PAGE = landscape(A4)
PAGE_COMPRESSION = 1  # tests switch it off to read the text back
MARGIN = 12 * mm
BRAND = colors.HexColor(branding.PRIMARY)
BRAND_ACCENT = colors.HexColor(branding.SECONDARY)
EMBLEM_SIZE = 11 * mm
RULE = colors.HexColor("#CBD5E1")
STRIPE = colors.HexColor("#F1F5F9")

CELL = ParagraphStyle("cell", fontName="Helvetica", fontSize=7.5, leading=9)
CELL_BOLD = ParagraphStyle("cell-bold", parent=CELL, fontName="Helvetica-Bold")
HEAD = ParagraphStyle("head", parent=CELL_BOLD, textColor=colors.white)
SECTION = ParagraphStyle(
    "section", fontName="Helvetica-Bold", fontSize=11, leading=14, spaceAfter=3
)
NOTE = ParagraphStyle("note", fontName="Helvetica", fontSize=8.5, leading=11)
TA_RIGHT = 2


def _aligned(style: ParagraphStyle, align: str) -> ParagraphStyle:
    if align != "RIGHT":
        return style
    return ParagraphStyle(f"{style.name}-right", parent=style, alignment=TA_RIGHT)


def _text(value: Any) -> str:
    """Display text for a cell. The built-in PDF fonts only cover Latin-1."""
    if value is None or value == "":
        return ""
    if isinstance(value, datetime):
        value = value.astimezone(get_settings().timezone).date()
    if isinstance(value, date):
        return f"{value.day}\xa0{value:%b}\xa0{value.year}"  # never split across lines
    if isinstance(value, Decimal):
        return f"{value:,.2f}"
    return str(value).encode("latin-1", "replace").decode("latin-1")


def _cell(value: Any, style: ParagraphStyle = CELL) -> Paragraph:
    return Paragraph(escape(_text(value)), style)


if TYPE_CHECKING:
    from app.schemas.planning import DowntimeReport, ReplacementPlan


@dataclass
class Column:
    title: str
    width: float  # relative; scaled to the page
    align: str = "LEFT"


@dataclass
class Section:
    """One table. `heading` starts it; `new_page` puts it on a fresh page."""

    rows: list[list[Any]]
    heading: str | None = None
    footer: list[Any] | None = None  # a totals row
    new_page: bool = False
    # A table with columns of its own (default: the report's).
    columns: list[Column] | None = None
    # Shown instead of an empty table (default: none - the table is left out).
    empty_message: str | None = None


@dataclass
class Report:
    title: str
    columns: list[Column]
    sections: list[Section]
    scope: list[str] = field(default_factory=list)  # filters, in words
    summary: list[str] = field(default_factory=list)  # closing lines, e.g. totals
    empty_message: str = "No records."


class _NumberedCanvas(Canvas):
    """Draws the header and footer on every page once the page count is known."""

    def __init__(self, *args: Any, header: "_Header", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._header = header
        self._pages: list[dict[str, Any]] = []

    def showPage(self) -> None:  # noqa: N802 (reportlab's name)
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._pages)
        for number, state in enumerate(self._pages, start=1):
            self.__dict__.update(state)
            self._header.draw(self, number, total)
            super().showPage()
        super().save()


@dataclass
class _Header:
    organisation: str
    title: str
    scope: str
    generated: str

    def draw(self, canvas: Canvas, page: int, pages: int) -> None:
        width, height = PAGE
        top = height - MARGIN
        canvas.saveState()
        # The PIMS emblem, then the text beside it.
        canvas.drawImage(
            str(branding.EMBLEM_PATH),
            MARGIN,
            top - EMBLEM_SIZE,
            width=EMBLEM_SIZE,
            height=EMBLEM_SIZE,
            preserveAspectRatio=True,
        )
        text_x = MARGIN + EMBLEM_SIZE + 3 * mm
        canvas.setFillColor(BRAND)
        canvas.setFont("Helvetica-Bold", 12)
        canvas.drawString(text_x, top - 4 * mm, self.organisation)
        canvas.setFillColor(colors.black)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(text_x, top - 9.5 * mm, self.title)
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(width - MARGIN, top - 4 * mm, self.generated)
        canvas.drawRightString(width - MARGIN, top - 9.5 * mm, self.scope)
        canvas.setStrokeColor(BRAND)
        canvas.setLineWidth(1.5)
        canvas.line(MARGIN, top - 12.5 * mm, width - MARGIN, top - 12.5 * mm)
        canvas.setStrokeColor(BRAND_ACCENT)
        canvas.setLineWidth(0.75)
        canvas.line(MARGIN, top - 13.3 * mm, width - MARGIN, top - 13.3 * mm)

        canvas.setStrokeColor(RULE)
        canvas.setLineWidth(0.5)
        canvas.line(MARGIN, MARGIN + 4 * mm, width - MARGIN, MARGIN + 4 * mm)
        canvas.setFillColor(colors.HexColor("#475569"))
        canvas.setFont("Helvetica", 7.5)
        canvas.drawString(MARGIN, MARGIN, f"{self.title} - {self.generated}")
        canvas.drawRightString(width - MARGIN, MARGIN, f"Page {page} of {pages}")
        canvas.restoreState()


def _table(report: Report, section: Section, width: float) -> Flowable:
    columns = section.columns or report.columns
    total = sum(column.width for column in columns)
    widths = [width * column.width / total for column in columns]
    aligns = [column.align for column in columns]

    def line(values: list[Any], style: ParagraphStyle) -> list[Paragraph]:
        return [_cell(v, _aligned(style, a)) for v, a in zip(values, aligns, strict=True)]

    data = [line([column.title for column in columns], HEAD)]
    data += [line(row, CELL) for row in section.rows]
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), BRAND),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("ROWBACKGROUNDS", (0, 1), (-1, len(section.rows)), [colors.white, STRIPE]),
    ]
    if section.footer:
        data.append(line(section.footer, CELL_BOLD))
        style.append(("LINEABOVE", (0, -1), (-1, -1), 0.75, colors.black))
    table = LongTable(data, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle(style))
    return table


def _signatures(width: float) -> Flowable:
    """Blank lines for the people who sign a printed register."""
    labels = ["Prepared by", "Verified by", "Approved by"]
    gap = 12 * mm
    line_width = (width - 2 * gap) / 3
    table = Table(
        [[""] * 5, [labels[0], "", labels[1], "", labels[2]]],
        colWidths=[line_width, gap, line_width, gap, line_width],
        rowHeights=[14 * mm, 5 * mm],
    )
    table.setStyle(
        TableStyle(
            [
                *[("LINEABOVE", (c, 1), (c, 1), 0.5, colors.black) for c in (0, 2, 4)],
                ("FONT", (0, 1), (-1, 1), "Helvetica", 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return KeepTogether([Spacer(1, 6 * mm), table])


def render(report: Report, generated_by: User) -> bytes:
    settings = get_settings()
    header = _Header(
        organisation=_text(settings.organisation_name),
        title=_text(report.title),
        scope=_text("; ".join(report.scope) or "All departments and categories"),
        generated=_text(
            f"Generated {clock.now():%d %b %Y %H:%M} by "
            f"{generated_by.full_name} ({generated_by.username})"
        ),
    )
    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=PAGE,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN + 15 * mm,
        bottomMargin=MARGIN + 7 * mm,
        title=header.title,
        author=header.organisation,
        subject=header.generated,
        pageCompression=PAGE_COMPRESSION,
    )
    width = PAGE[0] - 2 * MARGIN
    story: list[Flowable] = []
    sections = [section for section in report.sections if section.rows]
    if not sections:
        story.append(Paragraph(escape(report.empty_message), NOTE))
    else:  # an empty section with something to say still appears
        sections = [s for s in report.sections if s.rows or s.empty_message]
    for index, section in enumerate(sections):
        if section.new_page and index > 0:
            story.append(PageBreak())
        elif index > 0:
            story.append(Spacer(1, 5 * mm))
        if section.heading:
            story.append(Paragraph(escape(_text(section.heading)), SECTION))
        if section.rows:
            story.append(_table(report, section, width))
        else:
            story.append(Paragraph(escape(_text(section.empty_message)), NOTE))
    if report.summary:
        story.append(Spacer(1, 4 * mm))
        story += [Paragraph(escape(_text(line)), NOTE) for line in report.summary]
    story.append(_signatures(width))
    document.build(story, canvasmaker=lambda *a, **k: _NumberedCanvas(*a, header=header, **k))
    return buffer.getvalue()


# --- the reports ---------------------------------------------------------------------

ITEM_OPTIONS = (
    selectinload(Item.category),
    selectinload(Item.department),
    selectinload(Item.location),
)


def _scope(
    db: Session, department_id: int | None, category_id: int | None
) -> tuple[list[Any], list[str]]:
    conditions: list[Any] = [Item.deleted_at.is_(None)]
    words: list[str] = []
    if department_id is not None:
        conditions.append(Item.department_id == department_id)
        department = db.get(Department, department_id)
        words.append(f"Department: {department.name if department else department_id}")
    if category_id is not None:
        conditions.append(Item.category_id == category_id)
        category = db.get(Category, category_id)
        words.append(f"Category: {category.name if category else category_id}")
    return conditions, words


def scope_words(db: Session, department_id: int | None, category_id: int | None) -> list[str]:
    """The filters, in words, for a report's header."""
    return _scope(db, department_id, category_id)[1]


def _make_model(item: Item) -> str:
    return " ".join(filter(None, [item.manufacturer, item.model]))


def _count(number: int, noun: str = "item") -> str:
    return f"{number:,} {noun}{'' if number == 1 else 's'}"


REGISTER_COLUMNS = [
    Column("#", 3),
    Column("Asset ID", 16.5),
    Column("Item", 19),
    Column("Category", 11),
    Column("Make / model", 14),
    Column("Serial no.", 12),
    Column("Location", 16),
    Column("Status", 8),
    Column("Cond.", 5, "RIGHT"),
    Column("Purchased", 8.5),
    Column("Cost (PKR)", 9.5, "RIGHT"),
    Column("Warranty to", 8.5),
]


def _register_row(number: int, item: Item, *, department: bool) -> list[Any]:
    where = location_label(item) or NOT_DEFINED
    return [
        number,
        item.asset_id,
        item.name,
        item.category.name,
        _make_model(item),
        item.serial_number,
        ", ".join(filter(None, [item.department.name, where])) if department else where,
        status_label(item.status.value),
        item.condition_rating,
        item.purchase_date,
        item.purchase_cost,
        item.warranty_expiry,
    ]


def _cost_footer(items: list[Item], label: str) -> list[Any]:
    cost = sum((item.purchase_cost or Decimal(0) for item in items), Decimal(0))
    return ["", "", f"{label}: {_count(len(items))}", "", "", "", "", "", "", "", cost, ""]


def _ensure_fits(db: Session, query: Select[Any], noun: str = "items") -> None:
    """A PDF is laid out whole, in memory: past EXPORT_PDF_MAX_ROWS rows it is
    refused (`TooManyRows`) before anything is loaded."""
    rows = db.scalar(query.order_by(None).with_only_columns(func.count())) or 0
    limit = get_settings().export_pdf_max_rows
    if rows > limit:
        raise TooManyRows(rows, limit, noun)


def asset_register(
    db: Session, *, department_id: int | None = None, category_id: int | None = None
) -> Report:
    """Every item on record (deleted ones excluded), in asset id order."""
    conditions, scope = _scope(db, department_id, category_id)
    query = select(Item).where(*conditions).options(*ITEM_OPTIONS).order_by(Item.asset_id)
    _ensure_fits(db, query)
    items = list(db.scalars(query))
    rows = [_register_row(n, item, department=True) for n, item in enumerate(items, start=1)]
    sections = [Section(rows=rows, footer=_cost_footer(items, "Total"))]
    summary = ["Purchase cost is totalled over the items that have one recorded."]
    # A number series is per category, not per department: the account of
    # missing numbers belongs to the register of every department.
    if department_id is None:
        category = db.get(Category, category_id) if category_id is not None else None
        gaps, words = _numbers_not_listed(db, category.code if category else None)
        if gaps:
            sections.append(Section(rows=gaps, heading="Asset numbers not listed above, and why"))
        summary.append(words)
    return Report(
        title="Asset Register",
        columns=REGISTER_COLUMNS,
        sections=sections,
        scope=scope,
        summary=summary,
        empty_message="No items match.",
    )


def _numbers_not_listed(db: Session, category_code: str | None) -> tuple[list[list[Any]], str]:
    """Every issued asset number missing from the register, with the reason:
    a deleted item (its record is kept), a voided number, or - which should
    never happen - none recorded. Auditors look for exactly these gaps."""
    explained: list[tuple[str, str, str, Any]] = []
    deleted = select(Item).where(Item.deleted_at.is_not(None)).options(*ITEM_OPTIONS)
    voided = select(VoidedAssetNumber)
    counters = select(AssetCounter)
    if category_code is not None:
        # By the number's series, not the item's category today: an asset id
        # keeps its code when the item moves to another category.
        series = like_pattern(f"PIMS-{category_code}-").removeprefix("%")
        deleted = deleted.where(Item.asset_id.like(series))
        voided = voided.where(VoidedAssetNumber.category_code == category_code)
        counters = counters.where(AssetCounter.category_code == category_code)
        moved = (
            select(Item)
            .join(Category)
            .where(
                Item.asset_id.like(series),
                Item.deleted_at.is_(None),
                Category.code != category_code,
            )
            .options(*ITEM_OPTIONS)
        )
        for item in db.scalars(moved):
            explained.append(
                (
                    item.asset_id,
                    "Now in another category",
                    f"{item.name} - listed under {item.category.name}",
                    None,
                )
            )
    for item in db.scalars(deleted):
        explained.append((item.asset_id, "Deleted", f"{item.name} - record kept", item.deleted_at))
    for entry in db.scalars(voided):
        explained.append((entry.asset_id, "Voided", entry.reason, entry.created_at))
    unexplained = [
        f"PIMS-{counter.category_code}-{counter.year}-{number:06d}"
        for counter in db.scalars(counters)
        for number in asset_ids.unaccounted(db, counter.category_code, counter.year)
    ]
    for asset_id in unexplained:
        explained.append((asset_id, "NOT EXPLAINED", "No item and no voided entry", None))
    explained.sort()
    rows = [
        [number, asset_id, f"{kind}: {why}", "", "", "", "", "", "", when, "", ""]
        for number, (asset_id, kind, why, when) in enumerate(explained, start=1)
    ]
    words = (
        "Every asset number issued is accounted for."
        if not unexplained
        else f"{len(unexplained)} asset number(s) issued with no item and no recorded reason."
    )
    return rows, words


def department_inventory(
    db: Session, *, department_id: int | None = None, category_id: int | None = None
) -> Report:
    """What each department holds: one section (and page) per department.
    Disposed items have left the hospital and are not listed."""
    conditions, scope = _scope(db, department_id, category_id)
    query = (
        select(Item)
        .join(Item.department)
        .where(*conditions, Item.status != ItemStatus.DISPOSED)
        .options(*ITEM_OPTIONS)
        .order_by(Department.name, Item.asset_id)
    )
    _ensure_fits(db, query)
    items = list(db.scalars(query))
    groups: dict[int, list[Item]] = {}
    for item in items:
        groups.setdefault(item.department_id, []).append(item)
    sections = [
        Section(
            heading=f"{group[0].department.name} ({group[0].department.code})",
            rows=[_register_row(n, item, department=False) for n, item in enumerate(group, 1)],
            footer=_cost_footer(group, "Department total"),
            new_page=True,
        )
        for group in groups.values()
    ]
    return Report(
        title="Department-wise Inventory",
        columns=REGISTER_COLUMNS,
        sections=sections,
        scope=[*scope, "Disposed items excluded"],
        summary=[f"{_count(len(items))} in {_count(len(groups), 'department')}."],
        empty_message="No items match.",
    )


def condemned_disposed_register(
    db: Session, *, department_id: int | None = None, category_id: int | None = None
) -> Report:
    """Items written off, with when, why and on whose authority - taken from
    the status history, which is never edited."""
    conditions, scope = _scope(db, department_id, category_id)
    retired = (ItemStatus.CONDEMNED, ItemStatus.DISPOSED)
    query = (
        select(Item)
        .where(*conditions, Item.status.in_(retired))
        .options(*ITEM_OPTIONS)
        .order_by(Item.status, Item.asset_id)
    )
    _ensure_fits(db, query)
    items = list(db.scalars(query))
    # The latest move into each item's current status.
    history: dict[int, StatusHistory] = {}
    if items:
        rows = db.scalars(
            select(StatusHistory)
            .where(
                StatusHistory.item_id.in_([item.id for item in items]),
                StatusHistory.new_status.in_(retired),
            )
            .options(
                selectinload(StatusHistory.changed_by),
                selectinload(StatusHistory.change_request),
            )
            .order_by(StatusHistory.changed_at, StatusHistory.id)
        )
        by_item = {item.id: item for item in items}
        for row in rows:
            if row.new_status == by_item[row.item_id].status:
                history[row.item_id] = row

    def section(status: ItemStatus, title: str) -> Section:
        group = [item for item in items if item.status == status]
        rows = []
        for number, item in enumerate(group, start=1):
            entry = history.get(item.id)
            rows.append(
                [
                    number,
                    item.asset_id,
                    item.name,
                    item.category.name,
                    _make_model(item),
                    item.serial_number,
                    item.department.name,
                    entry.changed_at if entry else None,
                    entry.reason if entry else None,
                    entry.changed_by.full_name if entry else None,
                    item.purchase_date,
                    item.purchase_cost,
                ]
            )
        cost = sum((item.purchase_cost or Decimal(0) for item in group), Decimal(0))
        footer = ["", "", f"Total: {_count(len(group))}", "", "", "", "", "", "", "", "", cost]
        return Section(heading=title, rows=rows, footer=footer, new_page=True)

    return Report(
        title="Condemned and Disposed Register",
        columns=[
            Column("#", 3),
            Column("Asset ID", 16.5),
            Column("Item", 16),
            Column("Category", 10),
            Column("Make / model", 12),
            Column("Serial no.", 11),
            Column("Department", 11),
            Column("Date", 8.5),
            Column("Reason", 20),
            Column("Authorised by", 11),
            Column("Purchased", 8.5),
            Column("Cost (PKR)", 9.5, "RIGHT"),
        ],
        sections=[
            section(ItemStatus.CONDEMNED, "Condemned (awaiting disposal)"),
            section(ItemStatus.DISPOSED, "Disposed"),
        ],
        scope=scope,
        summary=['"Authorised by" is the administrator who made or approved the status change.'],
        empty_message="No condemned or disposed items.",
    )


def repair_history(
    db: Session,
    *,
    department_id: int | None = None,
    category_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Report:
    """Every repair logged in the period, oldest first, with the total cost."""
    conditions, scope = _scope(db, department_id, category_id)
    query = (
        select(RepairLog, Item)
        .join(Item, Item.id == RepairLog.item_id)
        .where(*conditions, RepairLog.deleted_at.is_(None))
        .options(selectinload(Item.department), selectinload(Item.category))
        .order_by(RepairLog.repair_date, RepairLog.id)
    )
    if date_from is not None:
        query = query.where(RepairLog.repair_date >= date_from)
    if date_to is not None:
        query = query.where(RepairLog.repair_date <= date_to)
    if date_from or date_to:
        scope.append(
            f"Period: {_text(date_from) or 'the beginning'} to {_text(date_to) or 'today'}"
        )
    _ensure_fits(db, query, noun="repairs")
    repairs = db.execute(query).all()

    rows = [
        [
            number,
            repair.repair_date,
            item.asset_id,
            item.name,
            item.department.name,
            repair.issue,
            repair.action_taken,
            repair.technician,
            repair.downtime_days,
            repair.cost,
            "Open" if repair.closed_at is None else "Closed",
        ]
        for number, (repair, item) in enumerate(repairs, start=1)
    ]
    cost = sum((repair.cost or Decimal(0) for repair, _ in repairs), Decimal(0))
    downtime = sum(repair.downtime_days or 0 for repair, _ in repairs)
    footer = [
        "",
        "",
        "",
        f"Total: {_count(len(repairs), 'repair')}",
        "",
        "",
        "",
        "",
        downtime,
        cost,
        "",
    ]
    return Report(
        title="Repair History Report",
        columns=[
            Column("#", 3),
            Column("Date", 8.5),
            Column("Asset ID", 16.5),
            Column("Item", 15),
            Column("Department", 11),
            Column("Issue", 21),
            Column("Action taken", 21),
            Column("Technician / vendor", 12),
            Column("Days down", 6, "RIGHT"),
            Column("Cost (PKR)", 9.5, "RIGHT"),
            Column("State", 6),
        ],
        sections=[Section(rows=rows, footer=footer)],
        scope=scope,
        summary=[
            f"{_count(len({item.id for _, item in repairs}))} repaired; "
            f"{sum(repair.closed_at is None for repair, _ in repairs)} repair(s) still open."
        ],
        empty_message="No repairs in this period.",
    )


def verification_report(verification: VerificationDetail) -> Report:
    """A stock-take of one location, for audits: the three lists and the
    counts, under the usual header and signature block."""
    widths = [3, 15, 17, 10, 11, 15, 7, 9, 5, 14]
    counts = verification.counts
    scope = [
        f"Location: {place_label(verification.location)}",
        f"Department: {verification.department.name}",
        f"Started {local_time(verification.started_at)} by {verification.started_by.full_name}",
        (
            f"Finished {local_time(verification.finished_at)}"
            if verification.finished_at
            else "Not finished - the lists may still change"
        )
        if verification.status.value != "cancelled"
        else "Cancelled",
    ]
    sections = []
    for key, _sheet, heading in VERIFICATION_SHEETS:
        entries = getattr(verification, key)
        rows = [verification_row(number, entry) for number, entry in enumerate(entries, start=1)]
        sections.append(Section(rows=rows, heading=f"{heading} ({len(rows)})"))
    return Report(
        title="Physical Verification Report",
        columns=[
            Column(title, width)
            for (title, _excel_width), width in zip(VERIFICATION_COLUMNS, widths, strict=True)
        ],
        sections=sections,
        scope=scope,
        summary=[
            f"Registered at this location: {_count(counts.expected)}. "
            f"Found: {counts.found}. Missing: {counts.missing}. "
            f"Found here but registered elsewhere: {counts.elsewhere}."
        ],
        empty_message="Nothing was scanned and nothing is registered at this location.",
    )


# --- downtime and replacement planning ----------------------------------------------

REASON_LABELS = {
    "past_useful_life": "Past useful life",
    "poor_condition": "Poor condition",
    "frequent_repairs": "Frequent repairs",
    "costly_repairs": "Costly repairs",
}
BASIS_LABELS = {
    "category_estimate": "Category estimate",
    "purchase_cost_inflated": "Purchase cost + inflation",
    "unknown": "Needs an estimate",
}


VENDOR_COLUMNS = [
    Column("#", 3),
    Column("Vendor", 24),
    Column("Repairs", 7, "RIGHT"),
    Column("Calls", 7, "RIGHT"),
    Column("Response avg", 9, "RIGHT"),
    Column("Response max", 9, "RIGHT"),
    Column("Fix avg", 9, "RIGHT"),
    Column("Fix max", 9, "RIGHT"),
    Column("Awaiting visit", 9, "RIGHT"),
]


def downtime(report: "DowntimeReport", scope: list[str]) -> Report:
    """Days out of service per item, worst first, then vendor turnaround."""
    period = f"Period: {_text(report.period_start)} to {_text(report.period_end)}"
    period += f" ({report.period_days} days)"
    item_rows = [
        [
            number,
            row.item.asset_id,
            row.item.name,
            row.item.category,
            row.item.department,
            row.days_down,
            row.availability_percent,
            row.repairs,
            row.repair_cost,
            f"Since {_text(row.down_since)}" if row.down_now else "In service",
            ", ".join(row.vendors),
        ]
        for number, row in enumerate(report.items, start=1)
    ]
    vendor_rows = [
        [
            number,
            vendor.vendor,
            vendor.repairs,
            vendor.calls,
            vendor.response_days_average,
            vendor.response_days_longest,
            vendor.fix_days_average,
            vendor.fix_days_longest,
            vendor.awaiting_visit,
        ]
        for number, vendor in enumerate(report.vendors, start=1)
    ]
    totals = report.totals
    summary = [
        f"{_count(totals.items)} tracked; {totals.items_with_downtime} had downtime, "
        f"{totals.days_down} days out of service in all; {totals.down_now} out of service now."
    ]
    if totals.availability_percent is not None:
        summary.append(f"Average availability: {totals.availability_percent:.1f}%.")
    summary.append(
        "Days out of service come from the repair log: from the day a repair was logged to "
        "the day it was fixed (still open: to today); overlapping repairs count once."
    )
    return Report(
        title="Equipment Downtime Report",
        columns=[
            Column("#", 3),
            Column("Asset ID", 15),
            Column("Item", 15),
            Column("Category", 11),
            Column("Department", 11),
            Column("Days down", 6, "RIGHT"),
            Column("Available (%)", 7, "RIGHT"),
            Column("Repairs", 6, "RIGHT"),
            Column("Repair cost (PKR)", 10, "RIGHT"),
            Column("Now", 9),
            Column("Vendor(s)", 12),
        ],
        sections=[
            Section(rows=item_rows),
            Section(
                rows=vendor_rows,
                heading="Vendor turnaround - days from the call to the visit (response) "
                "and to the fix",
                columns=VENDOR_COLUMNS,
                empty_message="No vendor was recorded on a repair in this period.",
            ),
        ],
        scope=[period, *scope],
        summary=summary,
        empty_message="No equipment matches.",
    )


def replacement_plan(plan: "ReplacementPlan", scope: list[str]) -> Report:
    """The ranked replacement list with estimated costs and their total."""
    rows = [
        [
            row.rank,
            row.item.asset_id,
            row.item.name + (" (critical)" if row.critical else ""),
            row.item.category,
            row.item.department,
            row.score,
            ", ".join(REASON_LABELS[reason] for reason in row.reasons),
            row.age_years,
            row.useful_life_years,
            row.condition_rating,
            row.repair_cost_3y,
            row.estimated_cost if row.estimated_cost is not None else "Needs an estimate",
            BASIS_LABELS[row.cost_basis],
        ]
        for row in plan.rows
    ]
    totals = plan.totals
    footer = ["", "", f"Total: {_count(totals.items)}", "", "", "", "", "", "", "", "",
              totals.estimated_cost, ""]  # fmt: skip
    weights = ", ".join(
        f"{name.replace('_', ' ')} {weight}" for name, weight in plan.weights.items()
    )
    summary = [
        f"Estimated total for {plan.budget_year}: PKR {totals.estimated_cost:,.2f} for "
        f"{_count(totals.items)} ({totals.critical_items} critical)."
    ]
    if totals.without_estimate:
        summary.append(
            f"{_count(totals.without_estimate)} need(s) an estimate (no category replacement "
            "cost and no purchase cost) and are not in the total."
        )
    summary += [
        f"Estimates: the category's replacement cost where set; otherwise the purchase cost "
        f"raised by {plan.inflation_percent:g}% a year since purchase.",
        f"Score (0-100) weights: {weights}. Missing data adds nothing to the score.",
    ]
    return Report(
        title=f"Equipment Replacement Plan {plan.budget_year}",
        columns=[
            Column("Rank", 4, "RIGHT"),
            Column("Asset ID", 14),
            Column("Item", 14),
            Column("Category", 10),
            Column("Department", 10),
            Column("Score", 5, "RIGHT"),
            Column("Why", 13),
            Column("Age (years)", 5, "RIGHT"),
            Column("Useful life (years)", 5, "RIGHT"),
            Column("Condition", 6, "RIGHT"),
            Column("Repairs 3 yrs (PKR)", 9, "RIGHT"),
            Column("Estimated cost (PKR)", 11, "RIGHT"),
            Column("Basis", 10),
        ],
        sections=[Section(rows=rows, footer=footer)],
        scope=[f"Budget year: {plan.budget_year}", *scope],
        summary=summary,
        empty_message="Nothing needs replacing on these rules.",
    )
