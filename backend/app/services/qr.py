"""QR codes. The code contains the asset id and nothing else (no URL), so the
web app and the mobile app can both resolve it via GET /items/by-asset-id/{id}."""

import io
from dataclasses import dataclass
from enum import StrEnum

import segno
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from app.core import branding


def _qr(text: str) -> segno.QRCode:
    # Level H: up to 30% of the code can be scratched off or dirty and it still
    # reads (stickers on ward equipment get scrubbed). An asset id still fits a
    # small code (version 2, 25 x 25 modules). Level M, used for stickers
    # printed before 2026-11-23, recovers half as much. Micro QR is disabled
    # because many phone scanners cannot read it.
    return segno.make(text, error="h", micro=False)


def qr_png(text: str, *, scale: int = 10) -> bytes:
    buffer = io.BytesIO()
    _qr(text).save(buffer, kind="png", scale=scale, border=4)
    return buffer.getvalue()


class SheetLayout(StrEnum):
    A4_21 = "a4_21"
    A4_24 = "a4_24"
    A4_14 = "a4_14"


@dataclass(frozen=True)
class _Sheet:
    columns: int
    rows: int
    label_width: float  # all in millimetres
    label_height: float
    margin_left: float
    margin_top: float
    gap_x: float
    gap_y: float = 0.0

    @property
    def per_page(self) -> int:
        return self.columns * self.rows


# Common A4 sticker sheets (dimensions as published for the Avery codes).
SHEETS: dict[SheetLayout, _Sheet] = {
    SheetLayout.A4_21: _Sheet(3, 7, 63.5, 38.1, 7.2, 15.15, 2.5),  # Avery L7160
    SheetLayout.A4_24: _Sheet(3, 8, 63.5, 33.9, 7.2, 12.9, 2.5),  # Avery L7159
    SheetLayout.A4_14: _Sheet(2, 7, 99.1, 38.1, 4.65, 15.15, 2.5),  # Avery L7163
}


MAX_QR_MM = 24
EMBLEM_MM = 7


@dataclass(frozen=True)
class Sticker:
    asset_id: str
    name: str
    department: str


def _latin1(text: str) -> str:
    # The built-in PDF fonts only cover Latin-1.
    return text.encode("latin-1", "replace").decode("latin-1")


def _fit_font_size(text: str, font: str, size: float, width: float, minimum: float = 5) -> float:
    while size > minimum and stringWidth(text, font, size) > width:
        size -= 0.25
    return size


def _draw_qr(canvas: Canvas, text: str, x: float, y: float, size: float) -> None:
    """Draws the code as vector squares with its bottom-left corner at (x, y)."""
    matrix = tuple(_qr(text).matrix)
    module = size / len(matrix)
    canvas.setFillGray(0)
    for row_index, row in enumerate(matrix):
        for column_index, dark in enumerate(row):
            if dark:
                canvas.rect(
                    x + column_index * module,
                    y + size - (row_index + 1) * module,
                    module,
                    module,
                    stroke=0,
                    fill=1,
                )


def _draw_sticker(canvas: Canvas, sticker: Sticker, x: float, y: float, sheet: _Sheet) -> None:
    """(x, y) is the label's bottom-left corner, in points."""
    padding = 3 * mm
    height = sheet.label_height * mm
    # Capped so the text column stays wide enough to print the asset id legibly.
    qr_size = min(height - 2 * padding, MAX_QR_MM * mm)
    _draw_qr(canvas, sticker.asset_id, x + padding, y + (height - qr_size) / 2, qr_size)

    text_x = x + padding + qr_size + 2.5 * mm
    text_width = x + sheet.label_width * mm - padding - text_x
    cursor = y + height - padding - 8

    id_size = _fit_font_size(sticker.asset_id, "Helvetica-Bold", 9, text_width)
    canvas.setFont("Helvetica-Bold", id_size)
    canvas.drawString(text_x, cursor, sticker.asset_id)
    cursor -= 11

    canvas.setFont("Helvetica", 7.5)
    lines = simpleSplit(_latin1(sticker.name), "Helvetica", 7.5, text_width)
    if len(lines) > 2:
        lines = [lines[0], lines[1][: max(len(lines[1]) - 3, 0)].rstrip() + "..."]
    for line in lines:
        canvas.drawString(text_x, cursor, _latin1(line))
        cursor -= 9

    # Small PIMS emblem in the bottom-right corner. It is well clear of the QR
    # code, which stays pure black on white so it scans reliably.
    emblem = EMBLEM_MM * mm
    canvas.drawImage(
        str(branding.EMBLEM_PATH),
        x + sheet.label_width * mm - padding - emblem,
        y + padding,
        width=emblem,
        height=emblem,
        preserveAspectRatio=True,
    )

    department = _latin1(sticker.department)
    department_width = text_width - emblem - 1.5 * mm
    canvas.setFont("Helvetica", _fit_font_size(department, "Helvetica", 7, department_width))
    canvas.setFillGray(0.3)
    canvas.drawString(text_x, y + padding + 1, department)
    canvas.setFillGray(0)


def sticker_sheet_pdf(
    stickers: list[Sticker], layout: SheetLayout = SheetLayout.A4_21, *, start_position: int = 1
) -> bytes:
    """A4 PDF, one sticker per label. `start_position` (1-based, counted left
    to right, top to bottom) skips labels already used on a part-used sheet.
    Print at 100% scale ("actual size"), not "fit to page"."""
    sheet = SHEETS[layout]
    page_height = A4[1]
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=A4)
    canvas.setTitle("PIMS asset stickers")

    slot = (start_position - 1) % sheet.per_page
    for index, sticker in enumerate(stickers):
        if index > 0 and slot == 0:
            canvas.showPage()
        row, column = divmod(slot, sheet.columns)
        x = (sheet.margin_left + column * (sheet.label_width + sheet.gap_x)) * mm
        top = (sheet.margin_top + row * (sheet.label_height + sheet.gap_y)) * mm
        _draw_sticker(canvas, sticker, x, page_height - top - sheet.label_height * mm, sheet)
        slot = (slot + 1) % sheet.per_page

    canvas.save()
    return buffer.getvalue()
