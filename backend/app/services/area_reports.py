"""Area checks: compliance (who sent their checks), area health (the state of
each location), the dashboard figures, and the photo retention job.

Compliance counts only rounds whose window has closed: a check still open is
neither done nor missed. A window the scheduler slept through entirely has no
round at all, so it counts for nobody.
"""

import io
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import structlog
from openpyxl import Workbook
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.models import (
    AreaCheckAssignment,
    AreaCheckFlag,
    AreaCheckPhoto,
    AreaCheckRound,
    AreaCheckSubmission,
    AreaIssue,
    AreaIssueEvidence,
    ChecklistItem,
    Department,
    Location,
    User,
)
from app.models.enums import (
    AnalysisStatus,
    AssignmentStatus,
    ChecklistDomain,
    FlagDecision,
    IssueStatus,
    Severity,
    SubmissionPurpose,
)
from app.services import area_capture, area_checks, area_issues, area_review
from app.services.exports import CUSTOM_FILL, HEADER_FILL, _header, _write
from app.services.pdf_reports import Column, Report, Section
from app.storage import Storage

log = structlog.get_logger(__name__)

RECURRING_DAYS = 30
RECURRING_MIN = 2


def _day_bounds(day_from: date, day_to: date) -> tuple[datetime, datetime]:
    """The local days [from, to] as a UTC half-open interval."""
    zone = get_settings().timezone
    start = datetime.combine(day_from, time.min, tzinfo=zone)
    end = datetime.combine(day_to + timedelta(days=1), time.min, tzinfo=zone)
    return start.astimezone(UTC), end.astimezone(UTC)


def _local_day(moment: datetime) -> date:
    return moment.astimezone(get_settings().timezone).date()


# --- compliance -------------------------------------------------------------------


@dataclass
class Tally:
    label: str
    key: int | str | None = None
    department: str | None = None
    asked: int = 0
    submitted: int = 0
    missed: int = 0

    def add(self, status: AssignmentStatus) -> None:
        self.asked += 1
        if status == AssignmentStatus.SUBMITTED:
            self.submitted += 1
        else:
            self.missed += 1

    @property
    def rate(self) -> float | None:
        return round(self.submitted / self.asked, 3) if self.asked else None


@dataclass
class MissedCheck:
    day: date
    shift_name: str
    user_id: int
    full_name: str
    department: str | None


@dataclass
class Compliance:
    day_from: date
    day_to: date
    department_id: int | None
    total: Tally
    by_shift: list[Tally] = field(default_factory=list)
    by_department: list[Tally] = field(default_factory=list)
    by_person: list[Tally] = field(default_factory=list)
    trend: list[Tally] = field(default_factory=list)  # one per day; label = ISO date
    missed: list[MissedCheck] = field(default_factory=list)


def compliance(
    db: Session, *, day_from: date, day_to: date, department_id: int | None = None
) -> Compliance:
    start, end = _day_bounds(day_from, day_to)
    query = (
        select(AreaCheckAssignment, AreaCheckRound, User, Department.name)
        .join(AreaCheckRound, AreaCheckRound.id == AreaCheckAssignment.round_id)
        .join(User, User.id == AreaCheckAssignment.user_id)
        .outerjoin(Department, Department.id == AreaCheckAssignment.department_id)
        .where(
            AreaCheckRound.opens_at >= start,
            AreaCheckRound.opens_at < end,
            AreaCheckRound.is_test.is_(False),
            AreaCheckAssignment.status != AssignmentStatus.PENDING,
        )
        .order_by(AreaCheckRound.opens_at, User.full_name)
    )
    if department_id is not None:
        query = query.where(AreaCheckAssignment.department_id == department_id)

    report = Compliance(day_from, day_to, department_id, Tally("All"))
    shifts: dict[str, Tally] = {}
    departments: dict[str, Tally] = {}
    people: dict[int, Tally] = {}
    days: dict[date, Tally] = {}
    for assignment, current, user, department in db.execute(query):
        status = assignment.status
        day = _local_day(current.opens_at)
        report.total.add(status)
        shifts.setdefault(current.shift_name, Tally(current.shift_name)).add(status)
        name = department or "No department"
        departments.setdefault(name, Tally(name, key=assignment.department_id)).add(status)
        people.setdefault(user.id, Tally(user.full_name, key=user.id, department=department)).add(
            status
        )
        days.setdefault(day, Tally(day.isoformat())).add(status)
        if status == AssignmentStatus.MISSED:
            report.missed.append(
                MissedCheck(day, current.shift_name, user.id, user.full_name, department)
            )
    report.by_shift = list(shifts.values())
    report.by_department = sorted(departments.values(), key=lambda t: t.label)
    # Whoever misses most first: that is who the report is read for.
    report.by_person = sorted(people.values(), key=lambda t: (t.rate or 0, t.label))
    report.trend = [days[day] for day in sorted(days)]
    report.missed.sort(key=lambda m: (m.day, m.shift_name, m.full_name), reverse=True)
    return report


def _percent(rate: float | None) -> str:
    return "-" if rate is None else f"{rate * 100:.0f}%"


def compliance_scope(db: Session, report: Compliance) -> list[str]:
    scope = [f"{report.day_from:%d %b %Y} to {report.day_to:%d %b %Y}"]
    if report.department_id is not None:
        department = db.get(Department, report.department_id)
        scope.append(f"Department: {department.name if department else report.department_id}")
    return scope


def compliance_pdf(db: Session, report: Compliance) -> Report:
    def rows(tallies: list[Tally], *, with_department: bool = False) -> list[list[Any]]:
        return [
            [
                t.label,
                (t.department or "") if with_department else "",
                t.asked,
                t.submitted,
                t.missed,
                _percent(t.rate),
            ]
            for t in tallies
        ]

    total = report.total
    return Report(
        title="Area check compliance",
        columns=[
            Column("", 5),
            Column("Department", 4),
            Column("Asked", 1.5, "RIGHT"),
            Column("Sent", 1.5, "RIGHT"),
            Column("Missed", 1.5, "RIGHT"),
            Column("Rate", 1.5, "RIGHT"),
        ],
        sections=[
            Section(rows(report.by_shift), heading="By shift"),
            Section(rows(report.by_department), heading="By department"),
            Section(
                rows(report.by_person, with_department=True),
                heading="By person (lowest rate first)",
                footer=[
                    "Total",
                    "",
                    total.asked,
                    total.submitted,
                    total.missed,
                    _percent(total.rate),
                ],
            ),
        ],
        scope=compliance_scope(db, report),
        summary=[
            f"{total.submitted:,} of {total.asked:,} checks were sent ({_percent(total.rate)}); "
            f"{total.missed:,} were missed. The Excel export lists every missed check."
        ],
        empty_message="No area checks were due in this period.",
    )


def compliance_workbook(db: Session, report: Compliance, generated_by: User) -> bytes:
    workbook = Workbook()

    def sheet(title: str, headers: list[tuple[str, float]], rows: list[list[Any]]) -> None:
        page = workbook.create_sheet(title)
        for column, (heading, width) in enumerate(headers, start=1):
            _header(page, column, heading, width, HEADER_FILL)
        for index, row in enumerate(rows, start=2):
            for column, value in enumerate(row, start=1):
                _write(page, index, column, value)
        page.freeze_panes = "A2"

    counts = [("Asked", 10.0), ("Sent", 10.0), ("Missed", 10.0), ("Rate", 10.0)]

    def tally_row(t: Tally, *lead: Any) -> list[Any]:
        return [*lead, t.asked, t.submitted, t.missed, _percent(t.rate)]

    sheet(
        "By person",
        [("Person", 30.0), ("Department", 28.0), *counts],
        [tally_row(t, t.label, t.department) for t in report.by_person],
    )
    sheet(
        "By department",
        [("Department", 30.0), *counts],
        [tally_row(t, t.label) for t in report.by_department],
    )
    sheet("By shift", [("Shift", 20.0), *counts], [tally_row(t, t.label) for t in report.by_shift])
    sheet(
        "By day",
        [("Day", 14.0), *counts],
        [tally_row(t, date.fromisoformat(t.label)) for t in report.trend],
    )
    sheet(
        "Missed checks",
        [("Day", 14.0), ("Shift", 16.0), ("Person", 30.0), ("Department", 28.0)],
        [[m.day, m.shift_name, m.full_name, m.department] for m in report.missed],
    )
    about = workbook.active
    about.title = "About"
    _header(about, 1, "Area check compliance", 28.0, CUSTOM_FILL)
    _header(about, 2, "", 60.0, CUSTOM_FILL)
    lines = [
        ("Period and scope", "; ".join(compliance_scope(db, report))),
        ("Generated", clock.now().strftime("%d %b %Y %H:%M")),
        ("Generated by", f"{generated_by.full_name} ({generated_by.username})"),
        ("Checks asked for", report.total.asked),
        ("Sent", report.total.submitted),
        ("Missed", report.total.missed),
        ("Rate", _percent(report.total.rate)),
        ("Note", "Only rounds whose window has closed are counted."),
    ]
    for index, (label, value) in enumerate(lines, start=2):
        _write(about, index, 1, label)
        _write(about, index, 2, value)
    workbook.move_sheet("About", offset=-len(workbook.sheetnames))
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


# --- area health ------------------------------------------------------------------


@dataclass
class RecurringIssue:
    code: str
    title: str
    times: int  # confirmed flags in the last RECURRING_DAYS days


@dataclass
class LocationHealth:
    location: Location
    department_name: str
    open_issues: dict[str, int]  # by severity
    open_total: int
    overdue: int
    recurring: list[RecurringIssue]
    last_check_at: datetime | None


def _recurring_rows(db: Session) -> list[tuple[int, str, str, int]]:
    """(location id, code, title, times) for problems confirmed more than once
    at one location in the last RECURRING_DAYS days."""
    since = datetime.now(UTC) - timedelta(days=RECURRING_DAYS)
    times = func.count(AreaCheckFlag.id)
    return list(
        db.execute(
            select(AreaCheckFlag.location_id, ChecklistItem.code, ChecklistItem.title, times)
            .join(ChecklistItem, ChecklistItem.id == AreaCheckFlag.checklist_item_id)
            .where(AreaCheckFlag.decision.in_(area_review.REAL), AreaCheckFlag.created_at >= since)
            .group_by(AreaCheckFlag.location_id, ChecklistItem.code, ChecklistItem.title)
            .having(times >= RECURRING_MIN)
            .order_by(times.desc(), ChecklistItem.code)
        ).all()
    )


def area_health(db: Session, *, department_id: int | None = None) -> list[LocationHealth]:
    locations = select(Location, Department.name).join(
        Department, Department.id == Location.department_id
    )
    locations = locations.where(Location.is_active)
    if department_id is not None:
        locations = locations.where(Location.department_id == department_id)
    today = clock.today()

    issues: dict[int, dict[str, int]] = {}
    overdue: dict[int, int] = {}
    for location_id, severity, status, due in db.execute(
        select(
            AreaIssue.location_id, AreaIssue.severity, AreaIssue.status, AreaIssue.due_date
        ).where(AreaIssue.status != IssueStatus.CLOSED)
    ):
        by_severity = issues.setdefault(location_id, {})
        by_severity[severity.value] = by_severity.get(severity.value, 0) + 1
        if status in area_issues.ACTIVE and due < today:
            overdue[location_id] = overdue.get(location_id, 0) + 1

    recurring: dict[int, list[RecurringIssue]] = {}
    for location_id, code, title, times in _recurring_rows(db):
        recurring.setdefault(location_id, []).append(RecurringIssue(code, title, times))

    last = dict(
        db.execute(
            select(AreaCheckSubmission.location_id, func.max(AreaCheckSubmission.created_at))
            .where(AreaCheckSubmission.purpose == SubmissionPurpose.CHECK)
            .group_by(AreaCheckSubmission.location_id)
        ).all()
    )

    rows = [
        LocationHealth(
            location=location,
            department_name=name,
            open_issues=issues.get(location.id, {}),
            open_total=sum(issues.get(location.id, {}).values()),
            overdue=overdue.get(location.id, 0),
            recurring=recurring.get(location.id, []),
            last_check_at=last.get(location.id),
        )
        for location, name in db.execute(locations)
    ]
    weight = {Severity.CRITICAL.value: 1000, Severity.HIGH.value: 100, Severity.MEDIUM.value: 10}
    # Worst first.
    rows.sort(
        key=lambda r: (
            -sum(weight.get(severity, 1) * n for severity, n in r.open_issues.items()),
            -len(r.recurring),
            r.department_name,
            r.location.block,
            r.location.floor,
            r.location.room or "",
        )
    )
    return rows


# --- dashboard --------------------------------------------------------------------


@dataclass
class AreaDashboard:
    today: Tally  # rounds opened today whose window has closed
    pending_today: int  # asked today, window still open
    open_issues: int
    open_critical: int
    overdue: int
    pending_flags: int
    by_domain: dict[str, int]
    top_recurring: list[RecurringIssue]


def dashboard(db: Session) -> AreaDashboard:
    today = clock.today()
    start, end = _day_bounds(today, today)
    counts = dict(
        db.execute(
            select(AreaCheckAssignment.status, func.count())
            .join(AreaCheckRound, AreaCheckRound.id == AreaCheckAssignment.round_id)
            .where(
                AreaCheckRound.opens_at >= start,
                AreaCheckRound.opens_at < end,
                AreaCheckRound.is_test.is_(False),
            )
            .group_by(AreaCheckAssignment.status)
        ).all()
    )
    tally = Tally("Today")
    tally.submitted = counts.get(AssignmentStatus.SUBMITTED, 0)
    tally.missed = counts.get(AssignmentStatus.MISSED, 0)
    tally.asked = tally.submitted + tally.missed

    open_issues = db.execute(
        select(AreaIssue.severity, AreaIssue.status, AreaIssue.due_date, ChecklistItem.domain)
        .join(ChecklistItem, ChecklistItem.id == AreaIssue.checklist_item_id)
        .where(AreaIssue.status != IssueStatus.CLOSED)
    ).all()
    by_domain = {domain.value: 0 for domain in ChecklistDomain}
    for _, _, _, domain in open_issues:
        by_domain[domain.value] += 1

    # The same problem, counted across every location.
    totals: dict[str, RecurringIssue] = {}
    for _, code, title, times in _recurring_rows(db):
        entry = totals.setdefault(code, RecurringIssue(code, title, 0))
        entry.times += times
    top = sorted(totals.values(), key=lambda r: (-r.times, r.code))[:5]

    return AreaDashboard(
        today=tally,
        pending_today=counts.get(AssignmentStatus.PENDING, 0),
        open_issues=len(open_issues),
        open_critical=sum(1 for severity, *_ in open_issues if severity == Severity.CRITICAL),
        overdue=sum(
            1 for _, status, due, _ in open_issues if status in area_issues.ACTIVE and due < today
        ),
        pending_flags=db.scalar(
            select(func.count())
            .select_from(AreaCheckFlag)
            .where(AreaCheckFlag.decision == FlagDecision.PENDING)
        )
        or 0,
        by_domain=by_domain,
        top_recurring=top,
    )


# --- outcomes for a person's history ----------------------------------------------


def flag_counts(db: Session, submission_ids: list[int]) -> dict[int, tuple[int, int]]:
    """Per submission: (flags still waiting for a decision, flags confirmed)."""
    if not submission_ids:
        return {}
    rows = db.execute(
        select(
            AreaCheckFlag.submission_id,
            func.count().filter(AreaCheckFlag.decision == FlagDecision.PENDING),
            func.count().filter(AreaCheckFlag.decision.in_(area_review.REAL)),
        )
        .where(AreaCheckFlag.submission_id.in_(submission_ids))
        .group_by(AreaCheckFlag.submission_id)
    ).all()
    return {submission_id: (pending, real) for submission_id, pending, real in rows}


# --- retention --------------------------------------------------------------------


def apply_retention(db: Session, storage: Storage, now: datetime | None = None) -> int:
    """Deletes the files of photos that have been kept long enough. The rows,
    the model's verdicts, the flags and the decisions all stay.

    - A photo that is evidence of an issue is kept while any such issue is not
      closed, and then for `retention_issue_days` after the last one closed.
    - A photo with a flag nobody has decided yet is kept.
    - Any other photo (nothing found, or everything found was rejected) goes
      `retention_clean_days` after it was taken.
    """
    now = now or datetime.now(UTC)
    settings_row = area_checks.get_settings_row(db)
    clean_before = now - timedelta(days=settings_row.retention_clean_days)
    issue_before = now - timedelta(days=settings_row.retention_issue_days)

    undecided = set(
        db.scalars(
            select(AreaCheckFlag.photo_id).where(AreaCheckFlag.decision == FlagDecision.PENDING)
        )
    )
    # photo -> (an issue still open?, when the last of its issues closed)
    evidence: dict[int, tuple[bool, datetime | None]] = {}
    for photo_id, status, closed_at in db.execute(
        select(AreaIssueEvidence.photo_id, AreaIssue.status, AreaIssue.closed_at).join(
            AreaIssue, AreaIssue.id == AreaIssueEvidence.issue_id
        )
    ):
        still_open, last_closed = evidence.get(photo_id, (False, None))
        if status != IssueStatus.CLOSED or closed_at is None:
            still_open = True
        elif last_closed is None or closed_at > last_closed:
            last_closed = closed_at
        evidence[photo_id] = (still_open, last_closed)

    # Checks the model has not looked at yet. One still on the queue keeps its
    # photo; one kept as failed for want of an area type (it is analysed once
    # the location gets one) keeps it for the longer of the two periods.
    waiting: dict[int, AnalysisStatus] = dict(
        db.execute(
            select(AreaCheckPhoto.id, AreaCheckSubmission.analysis_status)
            .join(AreaCheckSubmission, AreaCheckSubmission.id == AreaCheckPhoto.submission_id)
            .where(
                AreaCheckPhoto.purged_at.is_(None),
                or_(
                    AreaCheckSubmission.analysis_status.in_(
                        [AnalysisStatus.QUEUED, AnalysisStatus.RUNNING]
                    ),
                    and_(
                        AreaCheckSubmission.analysis_status == AnalysisStatus.FAILED,
                        AreaCheckSubmission.area_type.is_(None),
                    ),
                ),
            )
        ).all()
    )

    purged = 0
    for photo in db.scalars(
        select(AreaCheckPhoto).where(
            AreaCheckPhoto.purged_at.is_(None),
            AreaCheckPhoto.submission_id.is_not(None),
            AreaCheckPhoto.created_at < max(clean_before, issue_before),
        )
    ):
        if photo.id in undecided:
            continue
        if photo.id in waiting:
            unanalysed = waiting[photo.id] != AnalysisStatus.FAILED
            if unanalysed or photo.created_at >= min(clean_before, issue_before):
                continue
        if photo.id in evidence:
            still_open, last_closed = evidence[photo.id]
            if still_open or last_closed is None or last_closed >= issue_before:
                continue
        elif photo.created_at >= clean_before:
            continue
        area_capture.purge_files(storage, photo)
        purged += 1
    if purged:
        log.info("area_photos_purged", photos=purged)
    return purged
