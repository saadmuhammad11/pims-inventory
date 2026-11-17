from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.enums import ImportStatus, ItemStatus
from app.schemas.common import PersonBrief
from app.schemas.reference import CategoryBrief

DateOrder = Literal["dmy", "mdy"]


class ImportTarget(BaseModel):
    """Something a column can be mapped to."""

    # "name", "serial_number", "custom.<field key>", "department", "location",
    # "status", or the two special ones: "notes_extra" and "ignore".
    key: str
    label: str
    group: Literal["standard", "category", "other"]
    # What the column's values must look like.
    kind: Literal[
        "text", "number", "money", "date", "rating", "status", "choice", "boolean", "lookup"
    ]
    required: bool
    # Whether more than one column may be mapped to it (notes_extra, ignore).
    repeatable: bool = False
    options: list[str] | None = None  # for kind "choice"


class ImportColumn(BaseModel):
    index: int  # 0 = column A
    header: str
    samples: list[str]  # the first few values, to recognise the column by


class ColumnMapping(BaseModel):
    index: int
    target: str  # an ImportTarget.key


class ImportMapping(BaseModel):
    """How to read the file. Everything the dry run and the import need."""

    model_config = ConfigDict(extra="forbid")

    # Spreadsheet row number of the headings (1 = first row).
    header_row: int = Field(ge=1)
    # Columns left out are ignored.
    columns: list[ColumnMapping]
    # Used for rows with no department column, or a blank one.
    default_department_id: int | None = None
    default_location_id: int | None = None
    default_status: ItemStatus = ItemStatus.IN_USE
    # How to read 03/04/2021: "dmy" = 3 April, "mdy" = 4 March.
    date_order: DateOrder = "dmy"


class ImportLayout(BaseModel):
    """The table found in the file for a given heading row, and a suggested
    mapping for it (from a saved template if one was asked for, else by
    matching the headings to field names)."""

    header_row: int
    columns: list[ImportColumn]
    data_rows: int
    suggested: ImportMapping
    # Columns whose suggestion is a confident match, by index -> 0..1.
    confidence: dict[int, float]


class ImportBatchBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    category: CategoryBrief
    status: ImportStatus
    created_by: PersonBrief
    created_at: datetime
    imported_at: datetime | None
    imported_count: int | None
    skipped_count: int | None
    failed_count: int | None


class ImportBatchRead(ImportBatchBrief):
    sheet: str | None
    sheet_names: list[str]
    targets: list[ImportTarget]
    layout: ImportLayout
    # The mapping last used for a dry run, if any.
    mapping: ImportMapping | None
    # The first rows of the sheet as read, for choosing the heading row.
    top_rows: list[list[str]]


class RowMessage(BaseModel):
    # The column heading the message is about, when there is one.
    column: str | None
    message: str


class DuplicateRef(BaseModel):
    id: int
    asset_id: str
    name: str


class ImportRow(BaseModel):
    row: int  # spreadsheet row number
    status: Literal["valid", "warning", "error"]
    # What would be saved, for display: {target label: value}.
    values: dict[str, str]
    errors: list[RowMessage]
    warnings: list[RowMessage]
    # Items already in the inventory with the same manufacturer + serial number.
    duplicates: list[DuplicateRef]


class ImportSummary(BaseModel):
    rows: int
    valid: int
    warnings: int
    errors: int
    # Rows matching an item already in the inventory (counted in `warnings` too).
    duplicates: int


class ImportPreview(BaseModel):
    summary: ImportSummary
    # One page of rows, filtered by `status` if given.
    rows: list[ImportRow]
    matching: int  # rows that match the filter, across all pages


class ImportCommit(BaseModel):
    # Rows with warnings (unusual dates, unknown location...) are imported too.
    include_warnings: bool = True
    # Rows matching an item already in the inventory are left out, so a file
    # uploaded twice does not double the inventory.
    skip_duplicates: bool = True


TemplateName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class TemplateColumn(BaseModel):
    header: Annotated[str, StringConstraints(max_length=200)]
    target: Annotated[str, StringConstraints(max_length=80)]


class ImportTemplateSave(BaseModel):
    """Saving under a name that already exists for the category replaces it."""

    category_id: int
    name: TemplateName
    columns: list[TemplateColumn] = Field(max_length=300)
    date_order: DateOrder = "dmy"


class ImportTemplateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int
    name: str
    columns: list[TemplateColumn]
    date_order: DateOrder
    updated_at: datetime
