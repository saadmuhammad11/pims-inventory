"""Area checks, the clock side: opening a round at each shift time, telling
people, reminding them, and recording who did not answer.

`tick` is run every minute by the scheduler service. Everything it decides
comes from rows in the database, and every step leaves a mark in the same
transaction as its effect (a round's unique `opens_at`, an assignment's
`notified_at` / `reminded_at`, a round's `closed_at`). So it can be stopped
and started at any moment, or run twice at once, and nobody is asked twice
and no round is opened twice. A window the scheduler slept through entirely
opens no round: nobody was asked, so nobody is recorded as having missed it.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import structlog
from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.permissions import ROLE_PERMISSIONS, Permission
from app.models import AreaCheckAssignment, AreaCheckRound, AreaCheckShift, Notification, User
from app.models.enums import AssignmentStatus, NotificationKind
from app.services import area_checks, area_issues, notifications
from app.services.custom_fields import field_error
from app.services.errors import Conflict, ValidationFailed

log = structlog.get_logger(__name__)

# Straight into the full-screen camera (the web app opens it on `camera=1`).
SUBMIT_URL = "/area-checks/submit?camera=1"
# Short on purpose, Urdu first: many of the people asked read little English.
ASK_TITLE = "تصویر لیں / Take a photo of your area"
REMINDER_TITLE = "یاد دہانی: تصویر لیں / Reminder: take a photo of your area"


@dataclass
class TickReport:
    rounds_opened: int = 0
    notified: int = 0
    reminded: int = 0
    missed: int = 0
    overdue: int = 0  # notifications about issues past their due date

    def __bool__(self) -> bool:
        return bool(
            self.rounds_opened or self.notified or self.reminded or self.missed or self.overdue
        )


def _latest_start(shift: AreaCheckShift, now: datetime) -> datetime:
    """The most recent moment this shift started, at or before `now`."""
    zone = get_settings().timezone
    local = now.astimezone(zone)
    start = datetime.combine(local.date(), shift.start_time, tzinfo=zone)
    if start > local:
        start = datetime.combine(local.date() - timedelta(days=1), shift.start_time, tzinfo=zone)
    return start.astimezone(UTC)


def _clock(moment: datetime) -> str:
    return moment.astimezone(get_settings().timezone).strftime("%H:%M")


def asked_roles() -> list:
    """Roles that send checks but do not review them: managers and staff."""
    return [
        role
        for role, granted in ROLE_PERMISSIONS.items()
        if Permission.AREA_CHECKS_SUBMIT in granted and Permission.AREA_CHECKS_REVIEW not in granted
    ]


def eligible_users(db: Session, shift_id: int, today: date) -> list[User]:
    """Who is asked in a round of this shift: active managers and staff who
    are not excused, not on leave today, and work this shift."""
    people = db.scalars(
        select(User).where(
            User.role.in_(asked_roles()),
            User.is_active,
            User.area_check_exempt.is_(False),
            or_(User.area_check_exempt_until.is_(None), User.area_check_exempt_until < today),
        )
    )
    return [
        person
        for person in people
        if person.area_check_shift_ids is None or shift_id in person.area_check_shift_ids
    ]


def _excused(person: User, today: date) -> bool:
    return person.area_check_exempt or (
        person.area_check_exempt_until is not None and person.area_check_exempt_until >= today
    )


@dataclass(frozen=True)
class TestRoundStart:
    round: AreaCheckRound
    asked: list[User]
    skipped: list[tuple[User, str]]  # who was left out, and why


def start_test_round(
    db: Session,
    user_ids: list[int],
    *,
    window_minutes: int,
    reminder_minutes: int,
    now: datetime | None = None,
) -> TestRoundStart:
    """Opens a round right now for the chosen people only, so the flow can be
    tried without waiting for a shift. From here on it is an ordinary round:
    the same `tick` notifies, reminds and closes it, so what is tested is the
    real thing. The rules about who is never asked hold here too - an inactive
    or excused person is skipped (and the answer says so), as is anyone whose
    role does not send checks."""
    now = now or datetime.now(UTC)
    if reminder_minutes >= window_minutes:
        raise ValidationFailed(
            [field_error("reminder_minutes", "The reminder must come before the window closes")]
        )
    today = now.astimezone(get_settings().timezone).date()
    found = {u.id: u for u in db.scalars(select(User).where(User.id.in_(user_ids)))}
    missing = [user_id for user_id in user_ids if user_id not in found]
    if missing:
        raise ValidationFailed([field_error("user_ids", f"User {missing[0]} not found")])
    roles = asked_roles()
    asked: list[User] = []
    skipped: list[tuple[User, str]] = []
    for user_id in dict.fromkeys(user_ids):
        person = found[user_id]
        if not person.is_active:
            skipped.append((person, "inactive"))
        elif person.role not in roles:
            skipped.append((person, "role does not send area checks"))
        elif _excused(person, today):
            skipped.append((person, "excused from area checks"))
        else:
            asked.append(person)
    if not asked:
        raise Conflict(
            "None of the people chosen can be asked: "
            + "; ".join(f"{person.full_name} - {reason}" for person, reason in skipped)
        )
    current = AreaCheckRound(
        shift_id=None,
        shift_name="Test",
        is_test=True,
        opens_at=now,
        reminder_at=now + timedelta(minutes=reminder_minutes),
        closes_at=now + timedelta(minutes=window_minutes),
    )
    db.add(current)
    db.flush()
    for person in asked:
        db.add(
            AreaCheckAssignment(
                round_id=current.id,
                user_id=person.id,
                department_id=person.department_id,
                status=AssignmentStatus.PENDING,
            )
        )
    db.flush()
    log.info("area_check_test_round_opened", round_id=current.id, asked=len(asked))
    return TestRoundStart(current, asked, skipped)


def test_rounds(db: Session, limit: int = 10) -> list[tuple[AreaCheckRound, list]]:
    """The latest test rounds with everyone asked in each, newest first."""
    rounds = db.scalars(
        select(AreaCheckRound)
        .where(AreaCheckRound.is_test)
        .order_by(AreaCheckRound.opens_at.desc())
        .limit(limit)
    ).all()
    result = []
    for current in rounds:
        rows = db.execute(
            select(AreaCheckAssignment, User)
            .join(User, User.id == AreaCheckAssignment.user_id)
            .where(AreaCheckAssignment.round_id == current.id)
            .order_by(User.full_name)
        ).all()
        result.append((current, [(a, u) for a, u in rows]))
    return result


def _open_rounds(db: Session, now: datetime) -> int:
    settings_row = area_checks.get_settings_row(db)
    window = timedelta(minutes=settings_row.window_minutes)
    reminder = timedelta(minutes=settings_row.reminder_minutes)
    opened = 0
    for shift in area_checks.list_shifts(db):
        opens_at = _latest_start(shift, now)
        if now >= opens_at + window:
            # Either this shift's window closed normally, or the scheduler was
            # not running during all of it. Then nobody was asked, so nobody
            # missed it: no round, and nothing counted against anyone.
            continue
        created = db.scalar(
            insert(AreaCheckRound)
            .values(
                shift_id=shift.id,
                shift_name=shift.name,
                opens_at=opens_at,
                reminder_at=opens_at + reminder,
                closes_at=opens_at + window,
            )
            .on_conflict_do_nothing(index_elements=[AreaCheckRound.opens_at])
            .returning(AreaCheckRound.id)
        )
        if created is not None:
            opened += 1
            log.info("area_check_round_opened", round_id=created, shift=shift.name)
    return opened


def _assign(db: Session, now: datetime) -> None:
    """Everyone who should be asked in an open round has an assignment. Run
    every tick, so someone activated during the window is still asked."""
    today = now.astimezone(get_settings().timezone).date()
    for current in db.scalars(
        select(AreaCheckRound).where(
            AreaCheckRound.opens_at <= now,
            AreaCheckRound.closes_at > now,
            AreaCheckRound.closed_at.is_(None),
            # A test round asks only the people chosen when it was started.
            AreaCheckRound.is_test.is_(False),
        )
    ):
        # Only those not yet in the round: asking for everybody again every
        # minute cost an insert per person per tick (and an id each).
        already = set(
            db.scalars(
                select(AreaCheckAssignment.user_id).where(
                    AreaCheckAssignment.round_id == current.id
                )
            )
        )
        people = [
            person
            for person in eligible_users(db, current.shift_id, today)
            if person.id not in already
        ]
        if not people:
            continue
        db.execute(
            insert(AreaCheckAssignment)
            .values(
                [
                    {
                        "round_id": current.id,
                        "user_id": person.id,
                        "department_id": person.department_id,
                        "status": AssignmentStatus.PENDING,
                    }
                    for person in people
                ]
            )
            .on_conflict_do_nothing(constraint="uq_area_check_assignments_round_user")
        )


def _pending(db: Session, now: datetime, *conditions: object) -> list[AreaCheckAssignment]:
    return list(
        db.scalars(
            select(AreaCheckAssignment)
            .join(AreaCheckRound, AreaCheckRound.id == AreaCheckAssignment.round_id)
            .join(User, User.id == AreaCheckAssignment.user_id)
            .where(
                AreaCheckAssignment.status == AssignmentStatus.PENDING,
                # Someone switched off during the window is not told or reminded.
                User.is_active,
                AreaCheckRound.closes_at > now,
                AreaCheckRound.closed_at.is_(None),
                *conditions,
            )
            # Two schedulers at once must not both pick the same person.
            .with_for_update(of=AreaCheckAssignment, skip_locked=True)
        )
    )


def _tell(db: Session, now: datetime, *, reminder: bool) -> list[Notification]:
    """Writes the in-app notification and the "told" mark together. The push
    goes out after the commit, so a crash in between can lose a push but can
    never send one twice."""
    if reminder:
        rows = _pending(
            db,
            now,
            AreaCheckRound.reminder_at <= now,
            # Someone told late (the scheduler was down, or they were added
            # during the window) is not reminded moments afterwards.
            AreaCheckAssignment.notified_at < AreaCheckRound.reminder_at,
            AreaCheckAssignment.reminded_at.is_(None),
        )
    else:
        rows = _pending(db, now, AreaCheckAssignment.notified_at.is_(None))
    saved: list[Notification] = []
    for assignment in rows:
        current = assignment.round
        mark = " (test)" if current.is_test else ""
        closes = _clock(current.closes_at)
        body = f"{closes} تک / Before {closes}"
        if reminder:
            title = f"{REMINDER_TITLE}{mark}"
            assignment.reminded_at = now
        else:
            title = f"{ASK_TITLE}{mark}"
            assignment.notified_at = now
        saved += notifications.notify(
            db,
            [assignment.user_id],
            kind=NotificationKind.AREA_CHECK,
            title=title,
            body=body,
            url=SUBMIT_URL,
        )
    return saved


def _close(db: Session, now: datetime) -> int:
    missed = 0
    for current in db.scalars(
        select(AreaCheckRound)
        .where(AreaCheckRound.closes_at <= now, AreaCheckRound.closed_at.is_(None))
        .with_for_update(skip_locked=True)
    ):
        result = db.execute(
            update(AreaCheckAssignment)
            .where(
                AreaCheckAssignment.round_id == current.id,
                AreaCheckAssignment.status == AssignmentStatus.PENDING,
            )
            .values(status=AssignmentStatus.MISSED)
        )
        current.closed_at = now
        missed += result.rowcount or 0
        log.info("area_check_round_closed", round_id=current.id, missed=result.rowcount)
    return missed


def tick(db: Session, now: datetime | None = None, channels: object = None) -> TickReport:
    """One pass. Commits as it goes. `now` and `channels` are for tests."""
    now = now or datetime.now(UTC)
    report = TickReport()

    report.rounds_opened = _open_rounds(db, now)
    _assign(db, now)
    first = _tell(db, now, reminder=False)
    reminders = _tell(db, now, reminder=True)
    report.notified, report.reminded = len(first), len(reminders)
    report.missed = _close(db, now)
    overdue = area_issues.notify_overdue(db)
    report.overdue = len(overdue)
    db.commit()

    # Only now, with everything recorded, do the pushes go out.
    if first or reminders or overdue:
        notifications.deliver(db, [*first, *reminders, *overdue], channels)
    return report
