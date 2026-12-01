from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DbSession, require, run_service
from app.api.item_filters import ItemFilterDep, Viewer
from app.core.permissions import (
    Permission,
    can_edit_item,
    can_view_item,
    department_scope,
    has_permission,
)
from app.db.audit import record_event
from app.models import ChangeRequest, Department, Item, User
from app.models.enums import AuditAction, RequestStatus
from app.schemas.common import Page
from app.schemas.item import (
    ItemCreate,
    ItemDetail,
    ItemSaved,
    ItemSummary,
    ItemUpdate,
    QrSheetRequest,
)
from app.schemas.lifecycle import ItemRestore
from app.services import condition_ratings, idempotency, lifecycle
from app.services import items as item_service
from app.services import qr as qr_service

router = APIRouter(prefix="/items", tags=["items"])

SORTS = {
    "created_at": Item.created_at.asc(),
    "-created_at": Item.created_at.desc(),
    "asset_id": Item.asset_id.asc(),
    "name": func.lower(Item.name).asc(),
    "condition_rating": Item.condition_rating.asc().nulls_last(),
    "-condition_rating": Item.condition_rating.desc().nulls_last(),
    "warranty_expiry": Item.warranty_expiry.asc().nulls_last(),
}
Sort = Literal[
    "created_at",
    "-created_at",
    "asset_id",
    "name",
    "condition_rating",
    "-condition_rating",
    "warranty_expiry",
]

PNG = {200: {"content": {"image/png": {}}, "description": "QR code image"}}
PDF = {200: {"content": {"application/pdf": {}}, "description": "Printable sticker sheet"}}


def _load(db: Session, item_id: int, user: User) -> Item:
    # Deleted items stay reachable for admins (records are never destroyed).
    item = item_service.get_item(
        db, item_id, include_deleted=has_permission(user, Permission.ITEMS_DELETE)
    )
    # Another department's item does not exist as far as this user can tell.
    if item is None or not can_view_item(user, item):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Item not found")
    return item


def _detail(db: Session, item: Item, user: User) -> dict:
    item_service.annotate_repair_stats(db, [item])
    repairs, open_repairs, repair_cost = lifecycle.repair_totals(db, item.id)
    pending = db.scalars(
        select(ChangeRequest)
        .where(ChangeRequest.item_id == item.id, ChangeRequest.status == RequestStatus.PENDING)
        .order_by(ChangeRequest.id)
    ).all()
    return {
        **ItemSummary.model_validate(item).model_dump(),
        **{
            field: getattr(item, field)
            for field in ItemDetail.model_fields
            if field not in ItemSummary.model_fields and hasattr(item, field)
        },
        "repair_count": repairs,
        "open_repair_count": open_repairs,
        "total_repair_cost": repair_cost,
        "pending_requests": pending,
        "can_edit": can_edit_item(user, item),
        "condition_assessment": condition_ratings.assessment(db, item, user),
    }


def _saved(db: Session, item: Item, user: User) -> dict:
    db.refresh(item)
    duplicates = item_service.find_duplicates(
        db, item.manufacturer, item.serial_number, exclude_item_id=item.id
    )
    visible = [other for other in duplicates if can_view_item(user, other)]
    return {**_detail(db, item, user), "duplicate_warnings": visible}


_run = run_service


@router.get("", summary="Search and filter the inventory")
def list_items(
    filters: ItemFilterDep,
    db: DbSession,
    sort: Sort = "-created_at",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[ItemSummary]:
    """`GET /exports/items` takes the same filters and returns the whole
    result as an Excel file.

    Managers and staff get the items of their own department only;
    administrators get every department."""
    query = filters.select()
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = list(
        db.scalars(
            query.options(*item_service.ITEM_LOAD_OPTIONS)
            .order_by(SORTS[sort], Item.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    item_service.annotate_repair_stats(db, items)
    return Page(items=items, total=total, limit=limit, offset=offset)


IdempotencyKey = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=200,
        description="A unique value (e.g. a UUID) for this one registration. Send the same "
        "value when retrying after a timeout or lost connection: the item is created once "
        "and every retry gets the same response.",
    ),
]


def _replay(stored: object) -> JSONResponse:
    return JSONResponse(
        stored.response,  # type: ignore[attr-defined]
        status_code=stored.status_code,  # type: ignore[attr-defined]
        headers={"Idempotency-Replayed": "true"},
    )


@router.post("", status_code=status.HTTP_201_CREATED, summary="Register a new item")
def create_item(
    body: ItemCreate,
    user: Annotated[User, Depends(require(Permission.ITEMS_CREATE))],
    db: DbSession,
    idempotency_key: IdempotencyKey = None,
) -> ItemSaved:
    """The asset id is generated by the server. Upload photos first with
    `POST /photos` and pass their ids in `photo_ids`.

    **Retrying safely:** send an `Idempotency-Key` header. If the response to
    the first attempt was lost, repeating the request with the same key and
    the same body returns the item that was created (with the header
    `Idempotency-Replayed: true`) instead of registering it twice. Reusing a
    key with a different body is a 422. Keys are remembered for 48 hours."""
    scope = department_scope(user)
    # (A department that does not exist is left to validation, as a 422.)
    elsewhere = body.department_id != scope and db.get(Department, body.department_id) is not None
    if scope is not None and elsewhere:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="You can only register items for your own department",
        )
    operation = "create_item"
    request_body = body.model_dump(mode="json")
    if idempotency_key:
        stored = _run(
            lambda: idempotency.find(db, user.id, operation, idempotency_key, request_body)
        )
        if stored is not None:
            return _replay(stored)  # type: ignore[return-value]

    item = _run(lambda: item_service.create_item(db, body, user))
    # The response is built before the commit (it is stored with the key in
    # the same transaction), so everything must have reached the database.
    db.flush()
    saved = ItemSaved.model_validate(_saved(db, item, user)).model_dump(mode="json")
    if idempotency_key:
        idempotency.remember(
            db, user.id, operation, idempotency_key, request_body, status.HTTP_201_CREATED, saved
        )
    try:
        db.commit()
    except IntegrityError:
        # Two attempts with the same key arrived together and the other one
        # won: this one's item was rolled back, so answer with the winner's.
        db.rollback()
        stored = (
            idempotency.find(db, user.id, operation, idempotency_key, request_body)
            if idempotency_key
            else None
        )
        if stored is None:
            raise
        return _replay(stored)  # type: ignore[return-value]
    condition_ratings.notify_new(db)
    return saved  # type: ignore[return-value]


@router.get("/duplicate-check", summary="Find items with the same manufacturer and serial number")
def check_duplicates(
    user: Viewer,
    db: DbSession,
    serial_number: Annotated[str, Query(max_length=200)],
    manufacturer: Annotated[str | None, Query(max_length=200)] = None,
    exclude_item_id: int | None = None,
) -> list[ItemSummary]:
    """For warning the user while they type. An empty list means no duplicate.
    Duplicates are never rejected by the API."""
    found = item_service.find_duplicates(
        db, manufacturer, serial_number, exclude_item_id=exclude_item_id
    )
    return [item for item in found if can_view_item(user, item)]


@router.get("/by-asset-id/{asset_id}", summary="Look up an item by its asset id (QR scan)")
def get_item_by_asset_id(
    asset_id: Annotated[str, Path(max_length=64, examples=["PIMS-MED-2026-000123"])],
    user: Viewer,
    db: DbSession,
) -> ItemDetail:
    """QR stickers contain the asset id only (plain text, e.g.
    `PIMS-MED-2026-000123`); this resolves a scan to the item. Letter case and
    surrounding spaces are ignored. 404 if no item has that asset id - which
    is also what a QR code from somewhere else produces."""
    # Asset ids are always stored in capitals, so the scan is put in capitals
    # and compared as it is: that is what lets the unique index answer it.
    item_id = db.scalar(select(Item.id).where(Item.asset_id == asset_id.strip().upper()))
    if item_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Item not found")
    return _detail(db, _load(db, item_id, user), user)


@router.post(
    "/qr-sheet",
    summary="Printable PDF sheet of QR stickers",
    response_class=Response,
    responses=PDF,
)
def create_qr_sheet(body: QrSheetRequest, user: Viewer, db: DbSession) -> Response:
    """One sticker per item, in the order given: QR code (asset id), asset id,
    item name and department. Layouts are A4 sticker sheets: `a4_21`
    (63.5 x 38.1 mm, Avery L7160), `a4_24` (63.5 x 33.9 mm, L7159), `a4_14`
    (99.1 x 38.1 mm, L7163). Print at 100% scale."""
    found = {
        item.id: item
        for item in db.scalars(
            select(Item)
            .where(Item.id.in_(body.item_ids), Item.deleted_at.is_(None))
            .options(*item_service.ITEM_LOAD_OPTIONS)
        )
        if can_view_item(user, item)
    }
    missing = [item_id for item_id in body.item_ids if item_id not in found]
    if missing:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Items not found: {missing}")

    stickers = [
        qr_service.Sticker(
            asset_id=found[item_id].asset_id,
            name=found[item_id].name,
            department=found[item_id].department.name,
        )
        for item_id in body.item_ids
    ]
    pdf = qr_service.sticker_sheet_pdf(stickers, body.layout, start_position=body.start_position)
    record_event(
        db,
        AuditAction.DOWNLOAD,
        entity_type="reports",
        details={"report": "qr-stickers", "format": "pdf", "items": len(stickers)},
    )
    db.commit()
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="pims-asset-stickers.pdf"'},
    )


@router.get("/{item_id}", summary="Get an item")
def get_item(item_id: int, user: Viewer, db: DbSession) -> ItemDetail:
    return _detail(db, _load(db, item_id, user), user)


@router.patch("/{item_id}", summary="Update an item")
def update_item(item_id: int, body: ItemUpdate, user: Viewer, db: DbSession) -> ItemSaved:
    """Staff can update items they registered until an admin locks them;
    admins can update any item. Disposed items are read-only. Status,
    department and location are changed with `POST /items/{id}/status-changes`
    and `POST /items/{id}/transfers`, not here. The asset id never changes."""
    item = _load(db, item_id, user)
    _run(lambda: lifecycle.ensure_mutable(item, viewer=user))
    if not can_edit_item(user, item):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="You can only edit items you registered, and only until they are locked",
        )
    _run(lambda: item_service.update_item(db, item, body, user))
    db.commit()
    condition_ratings.notify_new(db)
    return _saved(db, item, user)


@router.delete(
    "/{item_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete an item (soft delete)"
)
def delete_item(
    item_id: int,
    user: Annotated[User, Depends(require(Permission.ITEMS_DELETE))],
    db: DbSession,
) -> None:
    """Marks the item deleted. Nothing is destroyed: the record, its photos
    and its history are kept and stay visible to administrators."""
    item = _load(db, item_id, user)
    if item.deleted_at is None:
        _run(lambda: lifecycle.delete_item(db, item))
        db.commit()


@router.post("/{item_id}/restore", summary="Restore a deleted item")
def restore_item(
    item_id: int,
    body: ItemRestore,
    user: Annotated[User, Depends(require(Permission.ITEMS_DELETE))],
    db: DbSession,
) -> ItemDetail:
    """Brings a deleted item back exactly as it was. A reason is required and
    kept, with when it had been deleted, in the item's history (and the
    activity log). 409 if the item is not deleted. Requests cancelled by the
    deletion are not reopened."""
    item = _load(db, item_id, user)
    _run(lambda: lifecycle.restore_item(db, item, user, body.reason))
    db.commit()
    return _detail(db, item, user)


@router.post("/{item_id}/lock", summary="Lock an item against staff edits")
def lock_item(
    item_id: int,
    user: Annotated[User, Depends(require(Permission.ITEMS_LOCK))],
    db: DbSession,
) -> ItemDetail:
    item = _load(db, item_id, user)
    _run(lambda: lifecycle.ensure_mutable(item, viewer=user))
    if item.locked_at is None:
        item.locked_at = datetime.now(UTC)
        item.locked_by_id = user.id
        db.commit()
    return _detail(db, item, user)


@router.post("/{item_id}/unlock", summary="Unlock an item")
def unlock_item(
    item_id: int,
    user: Annotated[User, Depends(require(Permission.ITEMS_LOCK))],
    db: DbSession,
) -> ItemDetail:
    item = _load(db, item_id, user)
    _run(lambda: lifecycle.ensure_mutable(item, viewer=user))
    if item.locked_at is not None:
        item.locked_at = None
        item.locked_by_id = None
        db.commit()
    return _detail(db, item, user)


@router.get(
    "/{item_id}/qr",
    summary="QR code for an item, as a PNG",
    response_class=Response,
    responses=PNG,
)
def get_item_qr(
    item_id: int,
    user: Viewer,
    db: DbSession,
    scale: Annotated[int, Query(ge=2, le=40, description="Pixels per QR module")] = 10,
) -> Response:
    """The QR code contains the asset id as plain text (not a URL)."""
    item = _load(db, item_id, user)
    return Response(
        qr_service.qr_png(item.asset_id, scale=scale),
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=86400"},
    )
