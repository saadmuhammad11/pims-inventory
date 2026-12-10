"""Bulk import of items from Excel / CSV registers.

The flow, for any client:

1. `POST /imports` - upload the file and name the category. Returns the
   table found in it, the fields its columns can go to, and a suggested mapping.
2. `POST /imports/{id}/preview` - send the mapping (adjusted as needed); get
   every row back as valid / warning / error with reasons. Nothing is saved.
   Repeat until satisfied.
3. `POST /imports/{id}/commit` - import the rows that pass.
4. `GET /imports/{id}/error-report` - the rows left out, to correct and re-upload.
"""

from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.api.deps import DbSession, require, run_service
from app.api.responses import errors
from app.core import clock
from app.core.config import get_settings
from app.core.permissions import Permission
from app.models import Category, Department, ImportBatch, ImportTemplate, User
from app.schemas.common import Page
from app.schemas.imports import (
    ImportBatchBrief,
    ImportBatchRead,
    ImportCommit,
    ImportLayout,
    ImportMapping,
    ImportPreview,
    ImportTemplateRead,
    ImportTemplateSave,
)
from app.services import import_parsing as parsing
from app.services import import_values as values
from app.services import imports as import_service
from app.services.exports import XLSX_MEDIA_TYPE

log = structlog.get_logger(__name__)
router = APIRouter(tags=["imports"])

Importer = Annotated[User, Depends(require(Permission.ITEMS_IMPORT))]
XLSX = {200: {"content": {XLSX_MEDIA_TYPE: {}}, "description": "Excel workbook (.xlsx)"}}
TOP_ROWS = 12
BATCH_OPTIONS = (
    selectinload(ImportBatch.category).selectinload(Category.fields),
    selectinload(ImportBatch.created_by),
)


def _batch(db: Session, batch_id: int) -> ImportBatch:
    batch = db.scalar(select(ImportBatch).where(ImportBatch.id == batch_id).options(*BATCH_OPTIONS))
    if batch is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Import not found")
    return batch


def _template(db: Session, template_id: int | None, batch: ImportBatch) -> ImportTemplate | None:
    if template_id is None:
        return None
    template = db.get(ImportTemplate, template_id)
    if template is None or not template.is_active or template.category_id != batch.category_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Template not found")
    return template


def _read(batch: ImportBatch) -> ImportBatchRead:
    top = [
        [values.as_text(cell) if cell is not None else "" for cell in row[:12]]
        for row in batch.raw_rows[:TOP_ROWS]
    ]
    return ImportBatchRead(
        **ImportBatchBrief.model_validate(batch).model_dump(),
        sheet=batch.sheet,
        sheet_names=batch.sheet_names,
        targets=import_service.targets_for(batch.category),
        layout=run_service(lambda: import_service.layout(batch)),
        mapping=batch.mapping,
        top_rows=top,
    )


def _xlsx(content: bytes, filename: str) -> Response:
    return Response(
        content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/imports/template",
    summary="Blank Excel template for a category",
    response_class=Response,
    responses=XLSX,
)
def get_import_template_file(category_id: int, _: Importer, db: DbSession) -> Response:
    """An empty workbook with one heading per field of the category (the
    standard ones and its own), and a sheet explaining each column. Files
    filled in from it are mapped automatically."""
    category = db.get(Category, category_id)
    if category is None or not category.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Category not found")
    departments = db.scalars(
        select(Department).where(Department.is_active).order_by(Department.name)
    ).all()
    content = import_service.blank_template(category, list(departments))
    return _xlsx(content, f"pims-import-template-{category.code.lower()}.xlsx")


@router.post(
    "/imports",
    status_code=status.HTTP_201_CREATED,
    summary="Upload a file to import",
    responses=errors(
        {
            400: "The file cannot be read as a spreadsheet",
            413: "The file is larger than allowed",
        }
    ),
)
def create_import(
    file: UploadFile,
    category_id: Annotated[int, Form(description="Every row becomes an item of this category")],
    user: Importer,
    db: DbSession,
    sheet: Annotated[
        str | None,
        Form(description="Worksheet to read. Default: the first one that has data"),
    ] = None,
) -> ImportBatchRead:
    """`multipart/form-data` with an .xlsx or .csv `file`. Nothing is added
    to the inventory yet. Title rows, blank rows and merged group headings
    above the real headings are coped with; if the heading row was guessed
    wrongly, ask for another with `GET /imports/{id}/layout?header_row=`."""
    settings = get_settings()
    category = db.get(Category, category_id)
    if category is None or not category.is_active:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=[
                {"loc": ["body", "category_id"], "msg": "Category not found", "type": "value_error"}
            ],
        )
    max_bytes = settings.import_max_file_mb * 1024 * 1024
    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"The file is larger than {settings.import_max_file_mb} MB",
        )
    try:
        parsed = parsing.read_file(
            file.filename or "upload", data, sheet=sheet, max_rows=settings.import_max_rows
        )
    except parsing.ImportFileError as problem:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(problem)) from None

    batch = ImportBatch(
        category_id=category.id,
        filename=(file.filename or "upload")[:200],
        sheet=parsed.sheet,
        sheet_names=parsed.sheet_names,
        raw_rows=parsed.rows,
        created_by_id=user.id,
    )
    db.add(batch)
    db.commit()
    log.info("import_uploaded", import_id=batch.id, rows=len(parsed.rows), user_id=user.id)
    return _read(_batch(db, batch.id))


@router.get("/imports", summary="List imports")
def list_imports(
    _: Importer,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[ImportBatchBrief]:
    """Newest first. Uploads that were never carried out are listed too."""
    total = db.scalar(select(func.count()).select_from(ImportBatch)) or 0
    batches = db.scalars(
        select(ImportBatch)
        .options(selectinload(ImportBatch.category), selectinload(ImportBatch.created_by))
        .order_by(ImportBatch.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return Page(items=batches, total=total, limit=limit, offset=offset)


@router.get("/imports/{import_id}", summary="Get an import")
def get_import(import_id: int, _: Importer, db: DbSession) -> ImportBatchRead:
    return _read(_batch(db, import_id))


@router.get("/imports/{import_id}/layout", summary="Columns and suggested mapping")
def get_import_layout(
    import_id: int,
    _: Importer,
    db: DbSession,
    header_row: Annotated[
        int | None,
        Query(ge=1, description="Spreadsheet row holding the headings. Default: detected"),
    ] = None,
    template_id: Annotated[
        int | None, Query(description="Suggest from this saved mapping instead of by matching")
    ] = None,
) -> ImportLayout:
    """Use it when the detected heading row is wrong, or to apply a saved
    mapping: columns are matched to the template by their headings."""
    batch = _batch(db, import_id)
    template = _template(db, template_id, batch)
    return run_service(
        lambda: import_service.layout(batch, header_row=header_row, template=template)
    )


@router.post("/imports/{import_id}/preview", summary="Dry run: check every row")
def preview_import(
    import_id: int,
    mapping: ImportMapping,
    _: Importer,
    db: DbSession,
    row_status: Annotated[
        Literal["valid", "warning", "error"] | None,
        Query(alias="status", description="Only rows with this result"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ImportPreview:
    """Reads every row through the mapping and reports what would happen.
    Nothing is saved except the mapping itself, which `commit` then uses.

    - **error**: the row cannot be imported (the reasons say why).
    - **warning**: importable, but look at it - a date read the unusual way
      round, a location that was not recognised, or a duplicate: the same
      manufacturer + serial number as an existing item or an earlier row.
    - **valid**: nothing to report."""
    batch = _batch(db, import_id)
    # Locked until this answer is saved: an Import pressed meanwhile waits,
    # and one already under way is seen here - it must not get a new mapping.
    db.refresh(batch, with_for_update=True)
    if batch.status != "uploaded":
        raise HTTPException(status.HTTP_409_CONFLICT, detail="This file has already been imported")
    rows = run_service(lambda: import_service.validate(db, batch, mapping))
    batch.mapping = mapping.model_dump(mode="json")
    db.commit()
    matching = [row for row in rows if row_status is None or row.status == row_status]
    return ImportPreview(
        summary=import_service.summarise(rows),
        rows=[row.read() for row in matching[offset : offset + limit]],
        matching=len(matching),
    )


@router.post("/imports/{import_id}/commit", summary="Import the rows that pass")
def commit_import(
    import_id: int, body: ImportCommit, user: Importer, db: DbSession
) -> ImportBatchRead:
    """Uses the mapping of the last preview. Each imported row becomes an item
    with a new asset id, marked as imported (`is_imported`) and without photos
    - find them later with `GET /items?has_photo=false`. Rows with errors are
    left out; get them with the error report. An import cannot be undone as a
    whole, and a file can be imported only once.

    Rows are saved 100 at a time. If the import stops part way (409, saying
    how far it got), the batch is `importing`: the rows done are in the
    inventory, and calling this again continues with the rest, using the
    choices it was started with."""
    batch = _batch(db, import_id)
    try:
        run_service(
            lambda: import_service.commit(
                db,
                batch,
                user,
                include_warnings=body.include_warnings,
                skip_duplicates=body.skip_duplicates,
            )
        )
    except SQLAlchemyError:
        db.rollback()
        log.exception("import_stopped", import_id=import_id, user_id=user.id)
        stopped = _batch(db, import_id)
        done = len(stopped.outcomes or [])
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=(
                f"The import stopped after {done} rows. Those rows are in the inventory; "
                "press Import again to continue with the rest."
            ),
        ) from None
    log.info(
        "import_committed",
        import_id=batch.id,
        imported=batch.imported_count,
        skipped=batch.skipped_count,
        failed=batch.failed_count,
        user_id=user.id,
    )
    return _read(_batch(db, import_id))


@router.get(
    "/imports/{import_id}/error-report",
    summary="Rows that were not imported, as Excel",
    response_class=Response,
    responses=XLSX,
)
def get_import_error_report(import_id: int, _: Importer, db: DbSession) -> Response:
    """Before the import: the rows the last preview marked as errors. After
    it: every row left out (errors and skipped duplicates). The original
    columns are kept as they were, with the row number and the reasons in
    front - correct the cells and upload the same file."""
    batch = _batch(db, import_id)
    content = run_service(lambda: import_service.error_report(db, batch))
    return _xlsx(content, f"pims-import-{batch.id}-not-imported-{clock.today().isoformat()}.xlsx")


# --- saved mappings ---------------------------------------------------------------------------


@router.get("/import-templates", summary="List saved column mappings")
def list_import_templates(
    _: Importer, db: DbSession, category_id: int | None = None
) -> list[ImportTemplateRead]:
    query = select(ImportTemplate).where(ImportTemplate.is_active).order_by(ImportTemplate.name)
    if category_id is not None:
        query = query.where(ImportTemplate.category_id == category_id)
    return db.scalars(query).all()


@router.post("/import-templates", summary="Save a column mapping for reuse")
def save_import_template(
    body: ImportTemplateSave, user: Importer, db: DbSession
) -> ImportTemplateRead:
    """Columns are remembered by their heading, so the template fits any later
    file with the same headings, whatever their order. Saving with the name of
    an existing template of the category replaces it."""
    category = db.get(Category, body.category_id)
    if category is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Category not found")
    known = {target.key for target in import_service.targets_for(category)}
    unknown = sorted({column.target for column in body.columns} - known)
    if unknown:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=[
                {
                    "loc": ["body", "columns"],
                    "msg": f"Unknown field(s): {', '.join(unknown)}",
                    "type": "value_error",
                }
            ],
        )
    template = db.scalar(
        select(ImportTemplate).where(
            ImportTemplate.category_id == category.id,
            func.lower(ImportTemplate.name) == body.name.lower(),
            ImportTemplate.is_active,
        )
    )
    if template is None:
        template = ImportTemplate(category_id=category.id, created_by_id=user.id)
        db.add(template)
    template.name = body.name
    template.columns = [column.model_dump() for column in body.columns]
    template.date_order = body.date_order
    db.commit()
    db.refresh(template)
    return template


@router.delete(
    "/import-templates/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a saved column mapping",
)
def delete_import_template(template_id: int, _: Importer, db: DbSession) -> None:
    """Retires the template (it is kept, switched off). Imports already made
    with it are unaffected."""
    template = db.get(ImportTemplate, template_id)
    if template is None or not template.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Template not found")
    template.is_active = False
    db.commit()
