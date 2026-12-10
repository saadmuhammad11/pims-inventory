from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import DbSession, StorageDep, require, run_service
from app.api.responses import errors
from app.core.config import get_settings
from app.core.permissions import (
    Permission,
    can_add_item_photos,
    can_edit_item,
    can_view_item,
    has_permission,
)
from app.models import Item, ItemPhoto, User
from app.models.enums import PhotoKind
from app.schemas.item import PhotoRead
from app.services import items as item_service
from app.services import lifecycle
from app.services import photos as photo_service
from app.storage import StorageError

router = APIRouter(prefix="/photos", tags=["photos"])

MAX_FILES_PER_REQUEST = 10
Viewer = Annotated[User, Depends(require(Permission.INVENTORY_VIEW))]
JPEG = {200: {"content": {"image/jpeg": {}}, "description": "The image"}}


def _visible_photo(db: Session, photo_id: int, user: User) -> ItemPhoto:
    photo = db.get(ItemPhoto, photo_id)
    # A photo not yet attached to an item is private to whoever uploaded it.
    hidden = photo is not None and (
        photo.deleted_at is not None
        or (
            photo.item_id is None
            and photo.uploaded_by_id != user.id
            and not has_permission(user, Permission.ITEMS_EDIT_ANY)
        )
    )
    if photo is None or hidden:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Photo not found")
    # A photo of another department's item is as hidden as the item itself.
    if photo.item_id is not None:
        item = db.get(Item, photo.item_id)
        # ... and a deleted item's photos go with it, for everyone who cannot
        # open deleted items (the rule of GET /items/{id}).
        gone = item is not None and item.deleted_at is not None
        if (
            item is None
            or not can_view_item(user, item)
            or (gone and not has_permission(user, Permission.ITEMS_DELETE))
        ):
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Photo not found")
    return photo


def _image_response(storage: StorageDep, key: str, request: Request) -> Response:
    """Stored images never change (a new photo gets a new key), so the key is
    the ETag. `no-cache` = the browser may keep a copy but must ask before
    each use: on a shared ward phone the next person's request still goes
    through the permission check above (and gets a cheap 304 if allowed),
    instead of being answered from the cache for a week."""
    etag = f'"{key}"'
    headers = {"Cache-Control": "private, no-cache", "ETag": etag}
    if etag in request.headers.get("if-none-match", ""):
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    try:
        with storage.open(key) as file:
            content = file.read()
    except StorageError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Photo file is missing") from None
    return Response(content, media_type="image/jpeg", headers=headers)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Upload one or more photos",
    responses=errors(
        {
            400: "No files, or more than allowed in one request",
            413: "A file, or the whole request, is larger than allowed",
            415: "A file is not a JPEG, PNG or WebP image (HEIC is refused)",
        }
    ),
)
def upload_photos(
    files: list[UploadFile],
    user: Annotated[User, Depends(require(Permission.PHOTOS_UPLOAD))],
    db: DbSession,
    storage: StorageDep,
    kind: Annotated[
        PhotoKind,
        Form(description="`product` = the whole item, `label` = serial / rating plate"),
    ] = PhotoKind.PRODUCT,
    item_id: Annotated[
        int | None,
        Form(description="Attach to an existing item. Omit when registering a new item."),
    ] = None,
) -> list[PhotoRead]:
    """`multipart/form-data` with one or more `files` (JPEG, PNG or WebP).

    Each image is rotated upright, resized, re-encoded as JPEG and stripped of
    metadata (including GPS position); a thumbnail is generated.

    When registering a new item, upload without `item_id`, then pass the
    returned ids as `photo_ids` to `POST /items`."""
    settings = get_settings()
    max_bytes = settings.photo_max_upload_mb * 1024 * 1024
    if not 1 <= len(files) <= MAX_FILES_PER_REQUEST:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail=f"Upload between 1 and {MAX_FILES_PER_REQUEST} files per request",
        )

    first_photo = False
    if item_id is not None:
        item = item_service.get_item(db, item_id)
        if item is None or not can_view_item(user, item):
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Item not found")
        run_service(lambda: lifecycle.ensure_mutable(item, viewer=user))
        if not can_add_item_photos(user, item):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                detail="This item is locked: only an administrator can change its photos",
            )
        first_photo = not item.photos

    photos: list[ItemPhoto] = []
    try:
        for upload in files:
            label = upload.filename or "file"
            data = upload.file.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise HTTPException(
                    status.HTTP_413_CONTENT_TOO_LARGE,
                    detail=f"{label}: larger than {settings.photo_max_upload_mb} MB",
                )
            try:
                photo = photo_service.store_photo(
                    db, storage, data, kind=kind, uploaded_by_id=user.id, item_id=item_id
                )
            except photo_service.InvalidImage as exc:
                raise HTTPException(
                    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=f"{label}: {exc}"
                ) from None
            photos.append(photo)

        if first_photo:
            photos[0].is_primary = True
        db.commit()
    except BaseException:
        # All or nothing: the files of the photos already stored in this
        # request have no row now, so nothing (not even housekeeping, which
        # works from rows) would ever remove them.
        db.rollback()
        for photo in photos:
            for key in (photo.storage_key, photo.thumbnail_key):
                if storage.exists(key):
                    storage.delete(key)
        raise
    return photos


@router.get("/{photo_id}/file", summary="Full-size photo", response_class=Response, responses=JPEG)
def get_photo_file(
    photo_id: int, user: Viewer, db: DbSession, storage: StorageDep, request: Request
) -> Response:
    return _image_response(storage, _visible_photo(db, photo_id, user).storage_key, request)


@router.get(
    "/{photo_id}/thumbnail", summary="Photo thumbnail", response_class=Response, responses=JPEG
)
def get_photo_thumbnail(
    photo_id: int, user: Viewer, db: DbSession, storage: StorageDep, request: Request
) -> Response:
    return _image_response(storage, _visible_photo(db, photo_id, user).thumbnail_key, request)


@router.delete(
    "/{photo_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Remove a photo (soft delete)"
)
def delete_photo(photo_id: int, user: Viewer, db: DbSession) -> None:
    """Allowed for the uploader while the photo is not attached to an item,
    and afterwards for anyone who may edit the item."""
    photo = _visible_photo(db, photo_id, user)
    if photo.item_id is None:
        allowed = photo.uploaded_by_id == user.id or has_permission(user, Permission.ITEMS_EDIT_ANY)
    else:
        item = item_service.get_item(db, photo.item_id, include_deleted=True)
        if item is not None:
            run_service(lambda: lifecycle.ensure_mutable(item, viewer=user))
        allowed = item is not None and can_edit_item(user, item)
    if not allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="You cannot remove this photo")
    photo.deleted_at = datetime.now(UTC)
    photo.is_primary = False
    db.commit()
