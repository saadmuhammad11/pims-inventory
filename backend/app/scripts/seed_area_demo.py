"""Sample area checks, so the Area Checks pages are not empty on a new system.

    python -m app.scripts.seed_area_demo

SAMPLE DATA ONLY - for demonstrations and training, never on a system that
holds real records: nothing it adds can be deleted afterwards (issues and
decisions are kept for good, like everything else). It refuses to run twice.

Adds, for the last few days: rounds with who sent and who missed their check,
submissions with drawn placeholder pictures (marked "DEMO"), what a model
"flagged" in them, and issues at every stage. No vision model is involved;
the rows say `demo-seed` where the model's name would be.
"""

import io
import random
import sys
import uuid
from datetime import UTC, datetime, timedelta

import structlog
from PIL import Image, ImageDraw
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.models import (
    AreaCheckAssignment,
    AreaCheckFlag,
    AreaCheckPhoto,
    AreaCheckRound,
    AreaCheckSubmission,
    Location,
    User,
)
from app.models.enums import (
    AnalysisStatus,
    AreaType,
    AssignmentStatus,
    IssueStatus,
    Role,
    SubmissionOutcome,
    SubmissionPurpose,
)
from app.services import area_checks, area_issues, area_review, area_schedule
from app.storage import Storage, get_storage
from app.vision import privacy

log = structlog.get_logger(__name__)

MODEL = "demo-seed"
DAYS = 5
# What the "model" saw, per checklist code: (description, confidence).
SIGHTINGS = {
    "IPC-03": ("Waste bin filled above the rim, bags beside it.", 0.88),
    "IPC-01": ("Dust and stains along the skirting and under the bed.", 0.72),
    "IPC-08": ("Wall bracket for hand rub is empty.", 0.81),
    "SAF-02": ("Trolleys and boxes narrow the corridor.", 0.84),
    "SAF-06": ("Loose cable with bare copper near the socket.", 0.9),
    "SAF-11": ("Extension cable lying across the walkway.", 0.55),
    "SAF-13": ("Brown damp patch on the ceiling tiles.", 0.77),
    "EQP-05": ("Chair with a torn seat and a missing armrest.", 0.69),
    "EQP-04": ("Wheelchair with a broken footrest.", 0.48),
}
# A guess at the kind of place, for locations that have none yet.
GUESSES = [
    ("icu", AreaType.ICU),
    ("theatre", AreaType.OPERATING_THEATRE),
    ("emerg", AreaType.EMERGENCY),
    ("lab", AreaType.LABORATORY),
    ("pharm", AreaType.PHARMACY),
    ("store", AreaType.STORE),
    ("corridor", AreaType.CORRIDOR),
    ("office", AreaType.OFFICE),
    ("kitchen", AreaType.KITCHEN),
]


def _picture(rng: random.Random, label: str) -> Image.Image:
    """A drawn stand-in for a photo. Plainly not a real place."""
    image = Image.new("RGB", (1280, 960), (rng.randrange(170, 230),) * 3)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 640, 1280, 960), fill=(rng.randrange(120, 160),) * 3)
    for _ in range(7):
        x, y = rng.randrange(60, 1000), rng.randrange(260, 760)
        tone = (rng.randrange(60, 200), rng.randrange(60, 200), rng.randrange(60, 200))
        draw.rectangle((x, y, x + rng.randrange(80, 260), y + rng.randrange(80, 220)), fill=tone)
    draw.rectangle((0, 0, 1280, 90), fill=(40, 40, 40))
    draw.text((30, 22), f"DEMO PICTURE - not a real area - {label}", fill="white", font_size=36)
    return image


def _store(storage: Storage, image: Image.Image) -> tuple[str, str, int]:
    name = uuid.uuid4().hex
    key, thumb_key = f"area-checks/demo/{name}.jpg", f"area-checks/demo/{name}_thumb.jpg"
    main = io.BytesIO()
    image.save(main, format="JPEG", quality=82)
    storage.save(key, io.BytesIO(main.getvalue()))
    small = image.copy()
    small.thumbnail((400, 400))
    thumb = io.BytesIO()
    small.save(thumb, format="JPEG", quality=80)
    storage.save(thumb_key, io.BytesIO(thumb.getvalue()))
    return key, thumb_key, len(main.getvalue())


def _set_area_types(db: Session) -> list[Location]:
    locations = list(db.scalars(select(Location).where(Location.is_active)))
    for location in locations:
        if location.area_type is None:
            text = f"{location.block} {location.room or ''}".lower()
            location.area_type = next(
                (kind for word, kind in GUESSES if word in text), AreaType.WARD
            )
    db.flush()
    return locations


def _submission(
    db: Session,
    storage: Storage,
    rng: random.Random,
    user: User,
    location: Location,
    when: datetime,
    round_id: int | None,
    wrong: list[str],
) -> AreaCheckSubmission:
    """One analysed check; `wrong` are the checklist codes the "model" flagged."""
    items = area_checks.list_checklist(db, area_type=location.area_type)
    by_code = {item.code: item for item in items}
    wrong = [code for code in wrong if code in by_code]
    submission = AreaCheckSubmission(
        user_id=user.id,
        round_id=round_id,
        location_id=location.id,
        area_type=location.area_type,
        purpose=SubmissionPurpose.CHECK,
        analysis_status=AnalysisStatus.COMPLETED,
        attempts=1,
        analysed_at=when + timedelta(seconds=40),
        model=MODEL,
        duration_ms=rng.randrange(9000, 24000),
        outcome=SubmissionOutcome.FLAGGED if wrong else SubmissionOutcome.NO_ISSUES,
        created_at=when,
    )
    db.add(submission)
    db.flush()
    image = _picture(rng, area_checks.AREA_TYPE_LABELS[location.area_type])
    key, thumb_key, size = _store(storage, image)
    results = {
        item.code: {
            "status": rng.choice(["ok", "ok", "not_visible"]),
            "confidence": round(rng.uniform(0.7, 0.97), 2),
            "seen": "",
            "box": None,
        }
        for item in items
    }
    photo = AreaCheckPhoto(
        submission_id=submission.id,
        uploaded_by_id=user.id,
        storage_key=key,
        thumbnail_key=thumb_key,
        width=image.width,
        height=image.height,
        size_bytes=size,
        phash=privacy.dhash(image),
        faces_blurred=0,
        results=results,
        created_at=when,
    )
    db.add(photo)
    db.flush()
    threshold = area_checks.get_settings_row(db).confidence_threshold
    for code in wrong:
        seen, confidence = SIGHTINGS[code]
        box = {
            "x": round(rng.uniform(0.08, 0.55), 3),
            "y": round(rng.uniform(0.3, 0.6), 3),
            "width": round(rng.uniform(0.18, 0.34), 3),
            "height": round(rng.uniform(0.16, 0.3), 3),
        }
        results[code] = {"status": "issue", "confidence": confidence, "seen": seen, "box": box}
        db.add(
            AreaCheckFlag(
                submission_id=submission.id,
                photo_id=photo.id,
                checklist_item_id=by_code[code].id,
                location_id=location.id,
                department_id=location.department_id,
                round_id=round_id,
                severity=by_code[code].default_severity,
                confidence=confidence,
                low_confidence=confidence < threshold,
                description=seen,
                box=box,
                model=MODEL,
                created_at=when + timedelta(seconds=40),
            )
        )
    photo.results = dict(results)
    db.flush()
    return submission


def seed(db: Session, storage: Storage) -> dict[str, int]:
    rng = random.Random(20261119)
    area_checks.ensure_defaults(db)
    admin = db.scalar(select(User).where(User.role == Role.ADMIN, User.is_active).order_by(User.id))
    if admin is None:
        sys.exit("No active administrator: run the normal seed first.")
    locations = _set_area_types(db)
    if not locations:
        sys.exit("No locations: add some under Departments & locations first.")
    by_department: dict[int, list[Location]] = {}
    for location in locations:
        by_department.setdefault(location.department_id, []).append(location)

    zone = get_settings().timezone
    now = datetime.now(UTC)
    settings_row = area_checks.get_settings_row(db)
    window = timedelta(minutes=settings_row.window_minutes)
    codes = list(SIGHTINGS)
    counts = {"rounds": 0, "submissions": 0, "missed": 0, "flags": 0, "issues": 0}

    for days_back in range(DAYS, 0, -1):
        day = clock.today() - timedelta(days=days_back)
        for shift in area_checks.list_shifts(db):
            opens = datetime.combine(day, shift.start_time, tzinfo=zone).astimezone(UTC)
            if opens + window >= now:
                continue
            current = AreaCheckRound(
                shift_id=shift.id,
                shift_name=shift.name,
                opens_at=opens,
                reminder_at=opens + timedelta(minutes=settings_row.reminder_minutes),
                closes_at=opens + window,
                closed_at=opens + window,
            )
            db.add(current)
            db.flush()
            counts["rounds"] += 1
            for person in area_schedule.eligible_users(db, shift.id, day):
                # Nights are sent less reliably than days - as in life.
                sent = rng.random() < (0.72 if shift.start_time.hour < 6 else 0.9)
                assignment = AreaCheckAssignment(
                    round_id=current.id,
                    user_id=person.id,
                    department_id=person.department_id,
                    status=AssignmentStatus.SUBMITTED if sent else AssignmentStatus.MISSED,
                    notified_at=opens,
                    reminded_at=None if sent else current.reminder_at,
                )
                db.add(assignment)
                if not sent:
                    counts["missed"] += 1
                    continue
                places = by_department.get(person.department_id or 0) or locations
                location = (
                    db.get(Location, person.location_id) if person.location_id else None
                ) or rng.choice(places)
                wrong = rng.sample(codes, k=rng.choice([0] * 12 + [1, 1, 2]))
                when = opens + timedelta(minutes=rng.randrange(3, settings_row.window_minutes - 5))
                submission = _submission(
                    db, storage, rng, person, location, when, current.id, wrong
                )
                db.flush()
                assignment.submission_id = submission.id
                counts["submissions"] += 1

    # An administrator has worked through the older flags; the newest wait.
    flags = list(db.scalars(select(AreaCheckFlag).where(AreaCheckFlag.model == MODEL)))
    counts["flags"] = len(flags)
    flags.sort(key=lambda flag: flag.created_at)
    decided = flags[: max(0, len(flags) - 6)]
    people = list(db.scalars(select(User).where(User.role != Role.ADMIN, User.is_active)))
    db.info["actor_id"] = admin.id
    for index, flag in enumerate(decided):
        if flag.low_confidence and index % 2 == 0:
            area_review.reject(db, flag, admin, "Not what it looked like (demo)")
            continue
        issue, _ = area_review.confirm(db, flag, admin)
        if flag.issue_id == issue.id and issue.status == IssueStatus.OPEN and people:
            counts["issues"] += 1
            stage = index % 4
            if stage >= 1:
                area_issues.assign(db, issue, rng.choice(people).id, admin)
            if stage >= 2:
                area_issues.change_status(db, issue, IssueStatus.IN_PROGRESS, admin, None)
            if stage == 3:
                # Backdated: an overdue one for the dashboard.
                issue.due_date = clock.today() - timedelta(days=1)
    db.info.pop("actor_id", None)
    db.flush()
    return counts


def main() -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    with get_sessionmaker()() as db:
        if db.scalar(select(AreaCheckSubmission.id).where(AreaCheckSubmission.model == MODEL)):
            sys.exit("The area check demo data is already there.")
        counts = seed(db, get_storage())
        db.commit()
    log.info("area_demo_seed_complete", **counts)
    sys.stdout.write(  # a command-line summary, not a log
        "Area check demo data added: "
        + ", ".join(f"{value} {name}" for name, value in counts.items())
        + "\n"
    )


if __name__ == "__main__":
    main()
