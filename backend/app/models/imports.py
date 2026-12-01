from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, text, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, TimestampMixin, intpk
from app.models.category import Category
from app.models.enums import ImportStatus, str_enum
from app.models.user import User


class ImportBatch(CreatedAtMixin, Base):
    """One uploaded spreadsheet on its way into the inventory. The file itself
    is not kept: its cells are, exactly as read, so the mapping can be changed
    and the dry run repeated without uploading again. Not audited (it is a
    working table; the items it creates are audited one by one). Never deleted:
    `items.import_batch_id` points here."""

    __tablename__ = "import_batches"

    id: Mapped[intpk]
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    filename: Mapped[str]
    sheet: Mapped[str | None]  # the worksheet read; NULL for CSV
    sheet_names: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    # Every row of the sheet as read, blank ones included, so that
    # raw_rows[n] is spreadsheet row n + 1. Cells: text, number, bool or null;
    # real Excel dates arrive as "YYYY-MM-DD" text.
    raw_rows: Mapped[list[list[Any]]] = mapped_column(JSONB)
    # The mapping last used for a dry run (schemas.imports.ImportMapping).
    mapping: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    status: Mapped[ImportStatus] = mapped_column(
        str_enum(ImportStatus, "status"),
        server_default=ImportStatus.UPLOADED.value,
        default=ImportStatus.UPLOADED,
    )
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))

    # Filled in when the import is carried out.
    imported_at: Mapped[datetime | None]
    imported_count: Mapped[int | None]
    skipped_count: Mapped[int | None]
    failed_count: Mapped[int | None]
    # What happened to each data row: [{row, outcome, messages, asset_id}].
    # Grows chunk by chunk while the import runs.
    outcomes: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    # The choices the import was started with ({include_warnings,
    # skip_duplicates}); continuing a stopped import uses these, not new ones.
    import_options: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # Each asset-number series ("MED:2026") and its last number before this
    # import took any: after the import, every number above it must belong to
    # an item or be voided (services.asset_id.void_gaps).
    asset_numbers_from: Mapped[dict[str, int] | None] = mapped_column(JSONB(none_as_null=True))

    category: Mapped[Category] = relationship()
    created_by: Mapped[User] = relationship()


class ImportTemplate(TimestampMixin, Base):
    """A saved column mapping, reusable for the next file with the same
    headings. Retired with is_active, like other reference data."""

    __tablename__ = "import_templates"

    id: Mapped[intpk]
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    name: Mapped[str]
    # [{"header": "Sr. No", "target": "ignore"}, ...] - matched to a new file by heading.
    columns: Mapped[list[dict[str, str]]] = mapped_column(JSONB)
    date_order: Mapped[str] = mapped_column(server_default="dmy", default="dmy")
    is_active: Mapped[bool] = mapped_column(server_default=true(), default=True)
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


# A name can be reused once the old template is retired.
Index(
    "uq_import_templates_category_name_active",
    ImportTemplate.category_id,
    ImportTemplate.name,
    unique=True,
    postgresql_where=text("is_active"),
)
