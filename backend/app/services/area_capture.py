"""Area checks, the capture side: taking in a photo (faces blurred before it
is kept), and turning one to four photos into a submission.

The picture a client sends exists only in memory, inside `prepare_photo`. What
is written to storage, hashed, shown to anyone or sent to the vision model is
always the blurred copy.
"""

import io
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    AreaCheckAssignment,
    AreaCheckPhoto,
    AreaCheckRound,
    AreaCheckSubmission,
    Location,
    User,
)
from app.models.enums import AnalysisStatus, AssignmentStatus, SubmissionPurpose
from app.services import area_checks, photos
from app.services.custom_fields import field_error
from app.services.errors import Conflict, ValidationFailed
from app.storage import Storage
from app.vision import privacy

log = structlog.get_logger(__name__)

NO_AREA_TYPE = (
    "This location has no area type yet, so the photo could not be checked. "
    "Set one under Checklist settings, then run the analysis again."
)


def _now() -> datetime:
    return datetime.now(UTC)


# --- photos -----------------------------------------------------------------------


def _is_duplicate(db: Session, user_id: int, phash: str) -> bool:
    settings = get_settings()
    since = _now() - timedelta(days=settings.area_check_duplicate_days)
    recent = db.scalars(
        select(AreaCheckPhoto.phash).where(
            AreaCheckPhoto.uploaded_by_id == user_id, AreaCheckPhoto.created_at >= since
        )
    )
    limit = settings.area_check_duplicate_distance
    return any(privacy.hash_distance(phash, other) <= limit for other in recent)


@dataclass(frozen=True)
class PreparedPhoto:
    """A picture made safe to keep: only blurred pixels in here."""

    main: bytes  # JPEG
    thumbnail: bytes  # JPEG
    width: int
    height: int
    phash: str
    faces: int
    text_regions: int


def prepare_photo(data: bytes, *, blur_text: bool, user_id: int) -> PreparedPhoto:
    """Decodes, blurs faces and re-encodes. `data` is never written anywhere.

    Needs no database - on purpose: this is the slow part (seconds of
    processor time), and at a shift change two hundred of these arrive
    together. The caller must not hold a database connection while it runs."""
    settings = get_settings()
    try:
        image = photos.load_image(data)
    except photos.InvalidImage as exc:
        raise ValidationFailed([field_error("photo", str(exc))]) from None
    image.thumbnail(
        (settings.photo_max_dimension, settings.photo_max_dimension),
        photos.Image.Resampling.LANCZOS,
    )
    try:
        safe = privacy.anonymise(image, blur_text=blur_text)
    except privacy.PrivacyError as exc:
        # Nothing about the picture goes in the log - only that it was refused.
        log.warning("area_photo_refused", user_id=user_id, reason=str(exc))
        raise ValidationFailed(
            [field_error("photo", "The photo could not be checked for faces. Take it again.")]
        ) from None
    # Hashed before blurring, so that the same picture always gives the same
    # hash however the blur fell. 64 bits of light-and-dark: nothing in it can
    # show a face.
    phash = privacy.dhash(image)
    del image
    return PreparedPhoto(
        main=photos._to_jpeg(safe.image, settings.photo_max_dimension, quality=85),
        thumbnail=photos._to_jpeg(safe.image, settings.photo_thumbnail_dimension, quality=80),
        width=safe.image.width,
        height=safe.image.height,
        phash=phash,
        faces=safe.faces,
        text_regions=safe.text_regions,
    )


def save_photo(
    db: Session, storage: Storage, prepared: PreparedPhoto, user: User
) -> AreaCheckPhoto:
    """Stores a prepared (blurred) photo, unless this person sent the same
    picture recently."""
    if _is_duplicate(db, user.id, prepared.phash):
        raise Conflict(
            "This is the same picture as one you already sent. Take a new photo of the area "
            "as it is now."
        )
    name = uuid.uuid4().hex
    storage_key = f"area-checks/{name[:2]}/{name}.jpg"
    thumbnail_key = f"area-checks/{name[:2]}/{name}_thumb.jpg"
    storage.save(storage_key, io.BytesIO(prepared.main))
    storage.save(thumbnail_key, io.BytesIO(prepared.thumbnail))

    photo = AreaCheckPhoto(
        uploaded_by_id=user.id,
        storage_key=storage_key,
        thumbnail_key=thumbnail_key,
        width=prepared.width,
        height=prepared.height,
        size_bytes=len(prepared.main),
        phash=prepared.phash,
        faces_blurred=prepared.faces,
        text_blurred=prepared.text_regions,
    )
    db.add(photo)
    db.flush()
    log.info("area_photo_stored", photo_id=photo.id, user_id=user.id, faces_blurred=prepared.faces)
    return photo


def store_photo(db: Session, storage: Storage, data: bytes, user: User) -> AreaCheckPhoto:
    """Both steps in one go, for callers with a single picture and no crowd
    behind it. The upload endpoint runs them apart (see `prepare_photo`)."""
    blur_text = area_checks.get_settings_row(db).blur_text
    return save_photo(db, storage, prepare_photo(data, blur_text=blur_text, user_id=user.id), user)


def purge_files(storage: Storage, photo: AreaCheckPhoto) -> None:
    """Deletes a photo's files for good and marks the row. The row stays."""
    for key in (photo.storage_key, photo.thumbnail_key):
        if storage.exists(key):
            storage.delete(key)
    photo.purged_at = _now()


def prune_unsubmitted(db: Session, storage: Storage, *, older_than_hours: int = 24) -> int:
    """Photos taken but never submitted: their files go after a day."""
    cutoff = _now() - timedelta(hours=older_than_hours)
    abandoned = db.scalars(
        select(AreaCheckPhoto).where(
            AreaCheckPhoto.submission_id.is_(None),
            AreaCheckPhoto.purged_at.is_(None),
            AreaCheckPhoto.created_at < cutoff,
        )
    ).all()
    for photo in abandoned:
        purge_files(storage, photo)
    return len(abandoned)


# --- rounds -----------------------------------------------------------------------


def open_assignment(db: Session, user_id: int) -> AreaCheckAssignment | None:
    """The check this person is being asked for right now, if any."""
    now = _now()
    return db.scalar(
        select(AreaCheckAssignment)
        .join(AreaCheckRound, AreaCheckRound.id == AreaCheckAssignment.round_id)
        .where(
            AreaCheckAssignment.user_id == user_id,
            AreaCheckRound.opens_at <= now,
            AreaCheckRound.closes_at > now,
        )
        .order_by(AreaCheckRound.opens_at.desc())
        .limit(1)
    )


# --- submissions ------------------------------------------------------------------


def create_submission(
    db: Session,
    user: User,
    *,
    location_id: int,
    photo_ids: list[int],
    purpose: SubmissionPurpose = SubmissionPurpose.CHECK,
) -> AreaCheckSubmission:
    settings = get_settings()
    errors = []
    location = db.get(Location, location_id)
    if location is None or not location.is_active:
        errors.append(field_error("location_id", "Location not found"))

    unique_ids = list(dict.fromkeys(photo_ids))
    if not 1 <= len(unique_ids) <= settings.area_check_max_photos:
        errors.append(
            field_error("photo_ids", f"Send between 1 and {settings.area_check_max_photos} photos")
        )
    found = {
        photo.id: photo
        for photo in db.scalars(
            select(AreaCheckPhoto)
            .where(AreaCheckPhoto.id.in_(unique_ids), AreaCheckPhoto.uploaded_by_id == user.id)
            .with_for_update()
        )
    }
    fresh_since = _now() - timedelta(minutes=settings.area_check_photo_fresh_minutes)
    for photo_id in unique_ids:
        photo = found.get(photo_id)
        if photo is None or photo.purged_at is not None:
            errors.append(field_error("photo_ids", f"Photo {photo_id} not found"))
        elif photo.submission_id is not None:
            errors.append(field_error("photo_ids", f"Photo {photo_id} was already submitted"))
        elif photo.created_at < fresh_since:
            errors.append(
                field_error(
                    "photo_ids",
                    f"Photo {photo_id} was taken more than "
                    f"{settings.area_check_photo_fresh_minutes} minutes ago. Take it again.",
                )
            )
    if errors or location is None:
        raise ValidationFailed(errors)

    submission = AreaCheckSubmission(
        user_id=user.id,
        location_id=location.id,
        area_type=location.area_type,
        purpose=purpose,
        analysis_status=AnalysisStatus.QUEUED,
    )
    if location.area_type is None and purpose == SubmissionPurpose.CHECK:
        # Kept (the person did their part), but there is no checklist to run.
        submission.analysis_status = AnalysisStatus.FAILED
        submission.error = NO_AREA_TYPE
    db.add(submission)
    db.flush()
    for photo_id in unique_ids:
        found[photo_id].submission_id = submission.id

    if purpose == SubmissionPurpose.CHECK:
        assignment = open_assignment(db, user.id)
        if assignment is not None and assignment.status == AssignmentStatus.PENDING:
            assignment.status = AssignmentStatus.SUBMITTED
            assignment.submission_id = submission.id
            submission.round_id = assignment.round_id
    db.flush()
    db.refresh(submission)
    log.info(
        "area_check_submitted",
        submission_id=submission.id,
        user_id=user.id,
        photos=len(unique_ids),
        in_round=submission.round_id is not None,
    )
    return submission


def my_submissions(
    db: Session, user_id: int, *, limit: int, offset: int
) -> tuple[list[AreaCheckSubmission], int]:
    where = (
        AreaCheckSubmission.user_id == user_id,
        AreaCheckSubmission.purpose == SubmissionPurpose.CHECK,
    )
    total = db.scalar(select(func.count()).select_from(AreaCheckSubmission).where(*where)) or 0
    rows = db.scalars(
        select(AreaCheckSubmission)
        .where(*where)
        .order_by(AreaCheckSubmission.created_at.desc(), AreaCheckSubmission.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), total
