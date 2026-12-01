"""Reading an uploaded register (.xlsx or .csv) into plain rows, and finding
where its table starts. Pure: no database, no HTTP.

Real registers are untidy: a title across the top, a blank line or two, group
headings over the real headings ("Purchase" above "Date" and "Cost"), totals
at the bottom. Nothing here guesses what a column *means* - only where the
heading row is and what each column is called.
"""

import csv
import io
import math
import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

Cell = str | int | float | bool | None
HEADER_SEARCH_ROWS = 30
CSV_DELIMITERS = ",;\t|"
_SPACE = re.compile(r"\s+")


class ImportFileError(Exception):
    """The file cannot be used; the message is for the person who uploaded it."""


@dataclass
class ParsedFile:
    rows: list[list[Cell]]  # rows[n] is spreadsheet row n + 1
    sheet: str | None
    sheet_names: list[str]


def _cell(value: Any) -> Cell:
    """A spreadsheet cell as something JSON can hold."""
    if value is None or isinstance(value, bool | int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            # inf / nan cannot be stored as JSON: kept as text, so the value
            # check reports it as unreadable rather than guessing.
            return str(value)
        return int(value) if value.is_integer() else value
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return value.isoformat(timespec="minutes")
    # Postgres stores no NUL character in text or JSONB.
    text = _SPACE.sub(" ", str(value).replace("\xa0", " ").replace("\x00", "")).strip()
    return text or None


def _trim(rows: list[list[Cell]]) -> list[list[Cell]]:
    """Drops empty rows at the end and empty cells at the end of each row."""
    for row in rows:
        while row and row[-1] is None:
            row.pop()
    while rows and not rows[-1]:
        rows.pop()
    return rows


# A workbook is a zip: 10 MB on the wire can unpack to gigabytes, and openpyxl
# reads the shared strings into memory whole. Real registers are a few MB.
MAX_UNPACKED_BYTES = 100 * 1024 * 1024
# Wider than any register; a sheet claiming more is not one.
MAX_COLUMNS = 500


def _refuse_oversized(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            unpacked = sum(entry.file_size for entry in archive.infolist())
    except zipfile.BadZipFile:
        return  # not a workbook at all: load_workbook says so below
    if unpacked > MAX_UNPACKED_BYTES:
        raise ImportFileError(
            "This workbook is too large to import "
            f"(more than {MAX_UNPACKED_BYTES // (1024 * 1024)} MB once unpacked). "
            "Split it into smaller files, or save the sheet as CSV."
        )


def _read_xlsx(data: bytes, sheet: str | None, max_rows: int) -> ParsedFile:
    _refuse_oversized(data)
    try:
        # data_only: the last calculated value of a formula, not the formula.
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise ImportFileError(
            "This file could not be opened as an Excel workbook. Save it as .xlsx "
            "(not the older .xls) or as CSV and try again."
        ) from None
    try:
        names = workbook.sheetnames
        if sheet is not None and sheet not in names:
            raise ImportFileError(f"The workbook has no sheet called '{sheet}'")
        chosen = sheet
        rows: list[list[Cell]] = []
        # Without a choice, take the first sheet that has anything in it.
        for name in [sheet] if sheet else names:
            rows = []
            for values in workbook[name].iter_rows(values_only=True, max_col=MAX_COLUMNS + 1):
                if len(values) > MAX_COLUMNS and any(v is not None for v in values[MAX_COLUMNS:]):
                    raise ImportFileError(
                        f"Sheet '{name}' has more than {MAX_COLUMNS} columns. "
                        "Remove the columns that are not part of the register and try again."
                    )
                rows.append([_cell(value) for value in values[:MAX_COLUMNS]])
                if len(rows) > max_rows:
                    break
            rows = _trim(rows)
            chosen = name
            if rows:
                break
        return ParsedFile(rows=rows, sheet=chosen, sheet_names=names)
    finally:
        workbook.close()


def _read_csv(data: bytes, max_rows: int) -> ParsedFile:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")  # Excel's "CSV" on Windows
    sample = text[:20000]
    counts = {d: sample.count(d) for d in CSV_DELIMITERS}
    delimiter = max(counts, key=lambda d: counts[d]) if any(counts.values()) else ","
    rows: list[list[Cell]] = []
    try:
        for values in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter):
            # The same limit as a workbook: a line of millions of commas would
            # otherwise be stored whole and matched against every heading.
            if len(values) > MAX_COLUMNS and any(v.strip() for v in values[MAX_COLUMNS:]):
                raise ImportFileError(
                    f"The file has more than {MAX_COLUMNS} columns. "
                    "Remove the columns that are not part of the register and try again."
                )
            rows.append([_cell(value) for value in values[:MAX_COLUMNS]])
            if len(rows) > max_rows:
                break
    except csv.Error:
        raise ImportFileError("This file could not be read as CSV.") from None
    return ParsedFile(rows=_trim(rows), sheet=None, sheet_names=[])


def read_file(filename: str, data: bytes, *, sheet: str | None = None, max_rows: int) -> ParsedFile:
    """`max_rows` bounds the *data* rows; a little extra is read for headings."""
    limit = max_rows + HEADER_SEARCH_ROWS
    lowered = filename.lower()
    if lowered.endswith((".xlsx", ".xlsm")):
        # A workbook is a zip archive; anything else under that name is refused
        # before it is handed to the parser.
        if data[:4] != b"PK\x03\x04":
            raise ImportFileError(
                "This file could not be opened as an Excel workbook. Save it as .xlsx "
                "(not the older .xls) or as CSV and try again."
            )
        parsed = _read_xlsx(data, sheet, limit)
    elif lowered.endswith((".csv", ".txt")):
        if b"\x00" in data[:4096]:
            raise ImportFileError("This file is not text. Upload a CSV or an Excel workbook.")
        parsed = _read_csv(data, limit)
    elif lowered.endswith(".xls"):
        raise ImportFileError(
            "Old-format .xls files are not supported. Open it in Excel and use "
            "Save As > Excel Workbook (.xlsx), or save it as CSV."
        )
    else:
        raise ImportFileError("Upload an Excel workbook (.xlsx) or a CSV file.")
    if not parsed.rows:
        raise ImportFileError("The file is empty.")
    if len(parsed.rows) > limit:
        raise ImportFileError(
            f"The file has more than {max_rows:,} rows. Split it into smaller files."
        )
    return parsed


def _is_label(value: Cell) -> bool:
    """Text that could be a column heading (not a number, not a date)."""
    if not isinstance(value, str):
        return False
    return not re.fullmatch(r"[\d\s.,/:-]+", value)


def detect_header_row(rows: list[list[Cell]]) -> int:
    """Index of the row holding the column headings: the first row, near the
    top, that is (nearly) as full of text labels as any. A title or a group
    heading above it has fewer filled cells and is passed over."""
    scores = [sum(_is_label(cell) for cell in row) for row in rows[:HEADER_SEARCH_ROWS]]
    best = max(scores, default=0)
    if best < 2:
        return next((i for i, row in enumerate(rows) if row), 0)
    threshold = max(2, 0.7 * best)
    return next(i for i, score in enumerate(scores) if score >= threshold)


def column_count(rows: list[list[Cell]], header_index: int) -> int:
    return max((len(row) for row in rows[header_index:]), default=0)


def header_groups(rows: list[list[Cell]], header_index: int) -> list[str]:
    """The group heading over each column ("" where there is none): the row
    above the headings, when it holds merged labels such as "Purchase" spanning
    "Date" and "Cost". A single label up there is a title, not a grouping."""
    width = column_count(rows, header_index)
    groups = [""] * width
    if header_index > 0:
        above = [*rows[header_index - 1], *[None] * width][:width]
        filled = [str(cell) for cell in above if cell is not None]
        if len(set(filled)) >= 2 or (len(filled) == 1 and above[0] is None):
            current = ""
            for index, cell in enumerate(above):
                if cell is not None:
                    current = str(cell)
                groups[index] = current
    return groups


def headers(rows: list[list[Cell]], header_index: int) -> list[str]:
    """A name for every column. Blank headings become "Column C". Where two
    columns share a heading, the group heading above tells them apart
    ("Purchase Date", "Warranty Date")."""
    width = column_count(rows, header_index)
    row = [*rows[header_index], *[None] * width][:width]
    names = [str(cell) if cell is not None else "" for cell in row]
    groups = header_groups(rows, header_index)

    result = []
    for index, name in enumerate(names):
        group = groups[index]
        letter = get_column_letter(index + 1)
        if not name:
            # Named so that it is never mistaken for a real heading.
            name = f"{group} (column {letter})" if group else f"Column {letter}"
        elif group and group != name and names.count(name) > 1:
            name = f"{group} {name}"
        result.append(name)
    return result


def data_rows(rows: list[list[Cell]], header_index: int) -> list[tuple[int, list[Cell]]]:
    """(spreadsheet row number, cells) for every non-blank row under the headings."""
    width = column_count(rows, header_index)
    found = []
    for index in range(header_index + 1, len(rows)):
        row = rows[index]
        if any(cell is not None for cell in row):
            found.append((index + 1, [*row, *[None] * width][:width]))
    return found
