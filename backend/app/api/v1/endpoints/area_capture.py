"""Area checks: taking a photo of one's surroundings and submitting it.

Photos are uploaded first (`POST /area-checks/photos`, one image as the raw
request body), then claimed by `POST /area-checks/submissions` - the same
order as item photos. Faces are blurred before a photo is kept.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.api.deps import DbSession, StorageDep, require, run_service
from app.api.responses import errors
from app.core.config import get_settings
from app.core.permissions import Permission, has_permission
from app.db.audit import record_event
from app.models import AreaCheckPhoto, AreaCheckSubmission, User
from app.models.enums import AuditAction
from app.schemas.area_checks import (
    AreaPhotoRead,
    MyAreaCheckStatus,
    MyHistoryEntry,
    RoundBrief,
    SubmissionCreate,
    SubmissionRead,
)
from app.schemas.common import Page
from app.services import area_capture as service
from app.services import area_checks, area_issues, area_reports
from app.storage import StorageError

router = APIRouter(prefix="/area-checks", tags=["area-checks"])

Submitter = Annotated[User, Depends(require(Permission.AREA_CHECKS_SUBMIT))]
JPEG = {200: {"content": {"image/jpeg": {}}, "description": "The image"}}
IMAGE_BODY = {
    "requestBody": {
        "required": True,
        "description": "One image: JPEG, PNG or WebP. Not multipart - the bytes themselves.",
        "content": {
            kind: {"schema": {"type": "string", "format": "binary"}}
            for kind in ("image/jpeg", "image/png", "image/webp")
        },
    }
}


def _may_see(user: User, owner_id: int) -> bool:
    return owner_id == user.id or has_permission(user, Permission.AREA_CHECKS_REVIEW)


@router.get("/my/status", summary="Is an area check due for me right now?")
def get_my_area_check_status(user: Submitter, db: DbSession) -> MyAreaCheckStatus:
    """`due` is the round the user is being asked for; `closes_at` is the
    deadline to count down to. A check can also be sent when nothing is due."""
    assignment = service.open_assignment(db, user.id)
    return MyAreaCheckStatus(
        due=RoundBrief.model_validate(assignment.round) if assignment else None,
        status=assignment.status if assignment else None,
        default_location_id=user.location_id,
        max_photos=get_settings().area_check_max_photos,
    )


@router.post(
    "/photos",
    status_code=status.HTTP_201_CREATED,
    summary="Upload one area-check photo",
    openapi_extra=IMAGE_BODY,
    responses=errors(
        {
            400: "The request has no image in it",
            408: "The image did not arrive in time",
            413: "The image is larger than allowed",
            429: "This person already has uploads waiting; try again shortly",
            503: "The server is busy with other uploads; try again shortly",
        }
    ),
)
async def upload_area_photo(
    request: Request, user: Submitter, db: DbSession, storage: StorageDep
) -> AreaPhotoRead:
    """Send the image as the request body (`Content-Type: image/jpeg`), taken
    with the camera just now - not chosen from a gallery.

    Every face found is blurred before the photo is stored; the original is
    held in memory only for the length of this request and is never written
    to disk. A picture identical to one the user sent recently is refused
    with 409. Then pass the returned ids to `POST /area-checks/submissions`."""
    # Each waiting upload holds its picture in memory: bound how many may wait.
    global _uploads_in_flight
    if _uploads_in_flight >= get_settings().area_check_upload_queue_max:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Many photos are arriving at once. Try again in a moment.",
            headers={"Retry-After": "10"},
        )
    # A check is one photo: nobody needs several on the way at once. Without
    # this, one account opening slow uploads could take every place above and
    # turn everyone else's photos away.
    mine = _uploads_by_user.get(user.id, 0)
    if mine >= UPLOADS_PER_USER:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Your previous photo is still being sent. Wait for it to finish.",
            headers={"Retry-After": "10"},
        )
    _uploads_in_flight += 1
    _uploads_by_user[user.id] = mine + 1
    try:
        # Loading the signed-in user opened a transaction, which holds a pooled
        # connection. Hand it back before waiting for the body: a slow phone
        # takes up to RECEIVE_SECONDS, and more uploads may wait at once than
        # the pool has connections.
        await run_in_threadpool(db.commit)
        async with asyncio.timeout(RECEIVE_SECONDS):
            body = await _read_body(request)
        return await _receive_area_photo(body, user, db, storage)
    except TimeoutError:
        raise HTTPException(
            status.HTTP_408_REQUEST_TIMEOUT,
            detail="The photo took too long to arrive. Send it again.",
        ) from None
    finally:
        _uploads_in_flight -= 1
        left = _uploads_by_user.pop(user.id, 1) - 1
        if left > 0:
            _uploads_by_user[user.id] = left


# Uploads between their first byte and their answer, in this process (all and
# per person). Only touched on the event loop, so no lock is needed.
_uploads_in_flight = 0
_uploads_by_user: dict[int, int] = {}
UPLOADS_PER_USER = 2
# Receiving the body - not the blur, which can queue for longer at a shift
# change. A phone photo is a few MB; even a weak ward signal sends it well
# within this.
RECEIVE_SECONDS = 180


async def _read_body(request: Request) -> bytes:
    limit = get_settings().photo_max_upload_mb * 1024 * 1024
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"The photo is larger than the {limit // (1024 * 1024)} MB allowed",
            )
        chunks.append(chunk)
    if size == 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="The request has no image in it")
    return b"".join(chunks)


async def _receive_area_photo(
    data: bytes, user: User, db: Session, storage: StorageDep
) -> AreaPhotoRead:

    def before() -> bool:
        blur_text = area_checks.get_settings_row(db).blur_text
        # Hand the database connection back before the slow part. At a shift
        # change hundreds of photos arrive together; if each kept a connection
        # while its faces were found, the pool would run dry and requests fail.
        db.commit()
        return blur_text

    blur_text = await run_in_threadpool(before)
    # Face detection is seconds of processor time. It runs on its own small
    # pool (AREA_CHECK_BLUR_CONCURRENCY at a time, the rest wait their turn
    # here, holding nothing but the picture), so a burst of uploads cannot
    # take every thread the rest of the API needs.
    user_id = user.id
    prepared = await asyncio.get_running_loop().run_in_executor(
        _blur_pool(),
        lambda: run_service(
            lambda: service.prepare_photo(data, blur_text=blur_text, user_id=user_id)
        ),
    )

    def save() -> AreaCheckPhoto:
        photo = run_service(lambda: service.save_photo(db, storage, prepared, user))
        db.commit()
        db.refresh(photo)
        return photo

    return await run_in_threadpool(save)


@lru_cache
def _blur_pool() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(
        max_workers=get_settings().area_check_blur_concurrency, thread_name_prefix="area-blur"
    )


def _visible_photo(db: Session, photo_id: int, user: User) -> AreaCheckPhoto:
    photo = db.get(AreaCheckPhoto, photo_id)
    allowed = photo is not None and (
        _may_see(user, photo.uploaded_by_id)
        # Evidence of an issue assigned to this person.
        or area_issues.is_evidence_for(db, photo.id, user.id)
    )
    if photo is None or not allowed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Photo not found")
    if photo.purged_at is not None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="This photo has been deleted (retention policy)"
        )
    return photo


def _image(storage: StorageDep, key: str) -> Response:
    try:
        with storage.open(key) as file:
            content = file.read()
    except StorageError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Photo file is missing") from None
    # Never cached by a browser: these photos are deleted on a schedule.
    return Response(content, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get(
    "/photos/{photo_id}",
    summary="Download an area-check photo",
    response_class=Response,
    responses=JPEG,
)
def get_area_photo(photo_id: int, user: Submitter, db: DbSession, storage: StorageDep) -> Response:
    """The stored (blurred) photo. Its uploader, or a reviewer. A reviewer
    opening someone else's photo is recorded in the activity log."""
    photo = _visible_photo(db, photo_id, user)
    if photo.uploaded_by_id != user.id:
        record_event(
            db,
            AuditAction.PHOTO_VIEW,
            entity_type="area_check_photos",
            entity_id=photo.id,
            actor_id=user.id,
        )
        db.commit()
    return _image(storage, photo.storage_key)


@router.get(
    "/photos/{photo_id}/thumbnail",
    summary="Download an area-check photo's thumbnail",
    response_class=Response,
    responses=JPEG,
)
def get_area_photo_thumbnail(
    photo_id: int, user: Submitter, db: DbSession, storage: StorageDep
) -> Response:
    return _image(storage, _visible_photo(db, photo_id, user).thumbnail_key)


@router.post("/submissions", status_code=status.HTTP_201_CREATED, summary="Submit an area check")
def create_area_check_submission(
    body: SubmissionCreate, user: Submitter, db: DbSession
) -> SubmissionRead:
    """One photo of one location. If a check is due for the user it
    is marked as done. The photo is analysed in the background: the response
    comes back at once with `analysis_status: queued`."""
    submission = run_service(
        lambda: service.create_submission(
            db, user, location_id=body.location_id, photo_ids=body.photo_ids
        )
    )
    db.commit()
    db.refresh(submission)
    return submission


@router.get("/my/submissions", summary="List my area checks")
def list_my_area_check_submissions(
    user: Submitter,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[SubmissionRead]:
    """Newest first, with what came of each: `outcome` is the model's view,
    `issues_raised` / `flags_pending` what an administrator made of it."""
    rows, total = service.my_submissions(db, user.id, limit=limit, offset=offset)
    counts = area_reports.flag_counts(db, [row.id for row in rows])
    items = []
    for row in rows:
        pending, raised = counts.get(row.id, (0, 0))
        items.append(
            SubmissionRead.model_validate(row).model_copy(
                update={"flags_pending": pending, "issues_raised": raised}
            )
        )
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/my/history", summary="List my area checks and the ones I missed")
def list_my_area_check_history(
    user: Submitter,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[MyHistoryEntry]:
    """What a simple history screen needs and no more, newest first: the
    photo, when, and one of `ok` (no problem found), `problem` (something was
    flagged) or `missed`. For the detail use `GET /area-checks/my/submissions`."""
    entries, total = service.my_history(db, user.id, limit=limit, offset=offset)
    return Page(
        items=[MyHistoryEntry.model_validate(entry) for entry in entries],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/submissions/{submission_id}", summary="Get one area check")
def get_area_check_submission(submission_id: int, user: Submitter, db: DbSession) -> SubmissionRead:
    submission = db.get(AreaCheckSubmission, submission_id)
    if submission is None or not _may_see(user, submission.user_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Area check not found")
    return submission
