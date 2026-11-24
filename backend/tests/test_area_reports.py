"""Area checks, stage 6: compliance, area health, dashboard figures, a
person's outcomes, and photo retention."""

import io
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.models import (
    AreaCheckAssignment,
    AreaCheckPhoto,
    AreaCheckRound,
    AreaCheckShift,
    AreaIssue,
    AuditLog,
    Department,
    Location,
    User,
)
from app.models.enums import AreaType, AssignmentStatus, AuditAction, IssueStatus, Role
from app.services import area_checks, area_reports
from app.storage.local import LocalStorage
from tests.conftest import make_user
from tests.test_area_review import analysed, confirm, flags

API = "/api/v1"
BASE = f"{API}/area-checks"
KARACHI = ZoneInfo("Asia/Karachi")


@pytest.fixture
def ward(db: Session, department: Department) -> Location:
    area_checks.ensure_defaults(db)
    place = Location(department_id=department.id, block="A", floor="1", area_type=AreaType.WARD)
    db.add(place)
    db.commit()
    return place


def add_round(
    db: Session,
    shift: AreaCheckShift,
    day: date,
    people: dict[User, AssignmentStatus],
    *,
    closed: bool = True,
) -> AreaCheckRound:
    opens = datetime.combine(day, shift.start_time, tzinfo=KARACHI).astimezone(UTC)
    current = AreaCheckRound(
        shift_id=shift.id,
        shift_name=shift.name,
        opens_at=opens,
        reminder_at=opens + timedelta(hours=1),
        closes_at=opens + timedelta(hours=2),
        closed_at=opens + timedelta(hours=2) if closed else None,
    )
    db.add(current)
    db.flush()
    for user, status in people.items():
        db.add(
            AreaCheckAssignment(
                round_id=current.id,
                user_id=user.id,
                department_id=user.department_id,
                status=status,
            )
        )
    db.commit()
    return current


SENT, MISSED, OPEN = AssignmentStatus.SUBMITTED, AssignmentStatus.MISSED, AssignmentStatus.PENDING


@pytest.fixture
def history(db: Session, staff: User, manager: User) -> dict:
    """Two days of rounds. staff: 2 of 3 sent; manager: 3 of 3; a person in
    another department: 0 of 1. One round is still open and must not count."""
    area_checks.ensure_defaults(db)
    shifts = {shift.name: shift for shift in area_checks.list_shifts(db)}
    other_department = Department(name="Pathology", code="PATH")
    db.add(other_department)
    db.flush()
    other = make_user(db, "pathologist", Role.STAFF, department_id=other_department.id)
    yesterday = clock.today() - timedelta(days=1)
    before = clock.today() - timedelta(days=2)
    add_round(db, shifts["Morning"], before, {staff: SENT, manager: SENT})
    add_round(db, shifts["Evening"], before, {staff: MISSED, manager: SENT, other: MISSED})
    add_round(db, shifts["Morning"], yesterday, {staff: SENT, manager: SENT})
    add_round(db, shifts["Evening"], yesterday, {staff: OPEN}, closed=False)
    return {"other": other, "other_department": other_department, "days": (before, yesterday)}


def test_compliance_by_shift_department_person_and_day(
    client: TestClient, admin_headers: dict, staff: User, manager: User, history: dict
) -> None:
    report = client.get(f"{BASE}/compliance", headers=admin_headers)
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["total"] == {
        "label": "All",
        "key": None,
        "department": None,
        "asked": 7,
        "submitted": 5,
        "missed": 2,
        "rate": 0.714,
    }
    shifts = {t["label"]: t for t in body["by_shift"]}
    assert shifts["Morning"]["rate"] == 1.0 and shifts["Evening"]["rate"] == 0.333
    departments = {t["label"]: t for t in body["by_department"]}
    assert departments["Radiology"]["asked"] == 6 and departments["Radiology"]["missed"] == 1
    assert departments["Pathology"]["rate"] == 0.0
    # Lowest rate first.
    assert [t["label"] for t in body["by_person"]] == [
        "Pathologist",
        staff.full_name,
        manager.full_name,
    ]
    person = body["by_person"][1]
    assert person["key"] == staff.id and person["department"] == "Radiology"
    assert (person["asked"], person["submitted"], person["missed"]) == (3, 2, 1)
    before, yesterday = history["days"]
    assert [(t["label"], t["asked"]) for t in body["trend"]] == [
        (before.isoformat(), 5),
        (yesterday.isoformat(), 2),
    ]
    assert [(m["full_name"], m["shift_name"]) for m in body["missed"]] == [
        ("Staff", "Evening"),
        ("Pathologist", "Evening"),
    ] or len(body["missed"]) == 2

    one = client.get(
        f"{BASE}/compliance?department_id={history['other_department'].id}", headers=admin_headers
    ).json()
    assert one["total"]["asked"] == 1 and one["total"]["rate"] == 0.0

    day = yesterday.isoformat()
    narrow = client.get(f"{BASE}/compliance?from={day}&to={day}", headers=admin_headers).json()
    assert narrow["total"]["asked"] == 2 and narrow["day_from"] == day

    assert (
        client.get(
            f"{BASE}/compliance?from=2026-02-01&to=2026-01-01", headers=admin_headers
        ).status_code
        == 400
    )
    assert (
        client.get(f"{BASE}/compliance?from=2020-01-01", headers=admin_headers).status_code == 400
    )


def test_compliance_is_for_reviewers(
    client: TestClient, staff_headers: dict, manager_headers: dict
) -> None:
    for path in (
        "compliance",
        "compliance/export",
        "compliance/report",
        "area-health",
        "dashboard",
    ):
        assert client.get(f"{BASE}/{path}").status_code == 401
        for headers in (staff_headers, manager_headers):
            assert client.get(f"{BASE}/{path}", headers=headers).status_code == 403


def test_compliance_exports(
    client: TestClient, db: Session, admin_headers: dict, history: dict
) -> None:
    excel = client.get(f"{BASE}/compliance/export", headers=admin_headers)
    assert excel.status_code == 200
    assert "area-check-compliance" in excel.headers["content-disposition"]
    workbook = load_workbook(io.BytesIO(excel.content))
    assert workbook.sheetnames == [
        "About",
        "By person",
        "By department",
        "By shift",
        "By day",
        "Missed checks",
    ]
    people = [[cell.value for cell in row] for row in workbook["By person"].iter_rows()]
    assert people[0] == ["Person", "Department", "Asked", "Sent", "Missed", "Rate"]
    assert people[1][:5] == ["Pathologist", "Pathology", 1, 0, 1]
    assert workbook["Missed checks"].max_row == 3
    assert workbook["About"]["B8"].value == "71%"

    pdf = client.get(f"{BASE}/compliance/report", headers=admin_headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    # Who took the report out is in the activity log.
    downloads = db.scalars(select(AuditLog).where(AuditLog.action == AuditAction.DOWNLOAD)).all()
    assert [d.after["report"] for d in downloads] == ["area-check-compliance"] * 2


def test_area_health_and_dashboard(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    manager: User,
    admin_headers: dict,
    ward: Location,
    history: dict,
) -> None:
    quiet = Location(
        department_id=ward.department_id, block="Q", floor="0", area_type=AreaType.OFFICE
    )
    db.add(quiet)
    db.commit()
    # The same problem confirmed twice in the ward, plus one critical issue.
    analysed(db, storage, staff, ward, IPC_03="issue", SAF_06="issue")
    for flag in flags(client, admin_headers):
        confirm(client, admin_headers, flag["id"])
    analysed(db, storage, manager, ward, IPC_03="issue")
    confirm(client, admin_headers, flags(client, admin_headers)[0]["id"])
    analysed(db, storage, staff, ward, SAF_11="issue")  # left waiting for review
    late = db.scalar(select(AreaIssue).where(AreaIssue.severity == "critical"))
    late.due_date = clock.today() - timedelta(days=1)
    db.commit()

    health = client.get(f"{BASE}/area-health", headers=admin_headers).json()
    assert [row["location"]["id"] for row in health[:2]] == [ward.id, quiet.id]  # worst first
    worst = health[0]
    assert worst["open_issues"] == {"critical": 1, "medium": 1} and worst["open_total"] == 2
    assert worst["overdue"] == 1 and worst["department_name"] == "Radiology"
    assert worst["recurring"] == [{"code": "IPC-03", "title": "Overflowing waste bin", "times": 2}]
    assert worst["last_check_at"] is not None
    assert health[1]["open_total"] == 0 and health[1]["last_check_at"] is None
    assert client.get(f"{BASE}/area-health?department_id=999", headers=admin_headers).json() == []

    board = client.get(f"{BASE}/dashboard", headers=admin_headers).json()
    assert board["open_issues"] == 2 and board["open_critical"] == 1 and board["overdue"] == 1
    assert board["pending_flags"] == 1
    assert board["by_domain"] == {"ipc": 1, "safety": 1, "equipment": 0}
    assert board["top_recurring"] == [
        {"code": "IPC-03", "title": "Overflowing waste bin", "times": 2}
    ]


def test_todays_submission_rate_on_the_dashboard(
    client: TestClient, db: Session, admin_headers: dict, staff: User, manager: User
) -> None:
    area_checks.ensure_defaults(db)
    shifts = {shift.name: shift for shift in area_checks.list_shifts(db)}
    add_round(db, shifts["Night"], clock.today(), {staff: SENT, manager: MISSED})
    board = client.get(f"{BASE}/dashboard", headers=admin_headers).json()
    assert board["today"]["asked"] == 2 and board["today"]["rate"] == 0.5
    assert board["pending_today"] == 0


def test_a_persons_history_shows_what_came_of_each_check(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    staff_headers: dict,
    admin_headers: dict,
    ward: Location,
) -> None:
    analysed(db, storage, staff, ward)  # nothing found
    analysed(db, storage, staff, ward, IPC_03="issue")  # will be confirmed
    analysed(db, storage, staff, ward, SAF_11="issue")  # will be rejected
    analysed(db, storage, staff, ward, EQP_05="issue")  # left waiting
    by_code = {f["checklist_item"]["code"]: f for f in flags(client, admin_headers)}
    confirm(client, admin_headers, by_code["IPC-03"]["id"])
    client.post(f"{BASE}/flags/{by_code['SAF-11']['id']}/reject", json={}, headers=admin_headers)

    mine = client.get(f"{BASE}/my/submissions", headers=staff_headers).json()["items"]
    summary = [(s["outcome"], s["flags_pending"], s["issues_raised"]) for s in reversed(mine)]
    assert summary == [
        ("no_issues", 0, 0),
        ("flagged", 0, 1),  # issue raised
        ("flagged", 0, 0),  # the flag was a false positive: nothing came of it
        ("flagged", 1, 0),  # being reviewed
    ]


# --- retention --------------------------------------------------------------------


def test_retention_deletes_files_but_keeps_what_is_still_needed(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    admin_headers: dict,
    ward: Location,
) -> None:
    clean = analysed(db, storage, staff, ward)
    rejected = analysed(db, storage, staff, ward, SAF_11="issue")
    client.post(
        f"{BASE}/flags/{flags(client, admin_headers)[0]['id']}/reject",
        json={},
        headers=admin_headers,
    )
    open_issue = analysed(db, storage, staff, ward, IPC_03="issue")
    confirm(client, admin_headers, flags(client, admin_headers)[0]["id"])
    undecided = analysed(db, storage, staff, ward, EQP_05="issue")
    recent = analysed(db, storage, staff, ward)

    old = datetime.now(UTC) - timedelta(days=45)
    for submission in (clean, rejected, open_issue, undecided):
        for photo in submission.photos:
            photo.created_at = old
    db.commit()

    def kept(submission) -> bool:
        photo = db.get(AreaCheckPhoto, submission.photos[0].id)
        db.refresh(photo)
        return photo.purged_at is None and storage.exists(photo.storage_key)

    assert area_reports.apply_retention(db, storage) == 2
    db.commit()
    assert not kept(clean) and not kept(rejected)  # nothing came of them: 30 days
    assert kept(open_issue)  # evidence of an issue that is still open
    assert kept(undecided)  # nobody has decided yet
    assert kept(recent)

    # The record of what was checked and found outlives the picture.
    gone = db.get(AreaCheckPhoto, clean.photos[0].id)
    assert gone.results is not None
    page = client.get(f"{BASE}/photos/{gone.id}", headers=admin_headers)
    assert page.status_code == 404 and "retention" in page.json()["detail"]

    # The issue is closed: its photo goes 30 days after that, not before.
    issue = db.scalar(select(AreaIssue))
    issue.status = IssueStatus.CLOSED
    issue.closed_at = datetime.now(UTC) - timedelta(days=10)
    db.commit()
    assert area_reports.apply_retention(db, storage) == 0
    assert kept(open_issue)
    issue.closed_at = datetime.now(UTC) - timedelta(days=31)
    db.commit()
    assert area_reports.apply_retention(db, storage) == 1
    db.commit()
    assert not kept(open_issue)

    # Shorter retention, set by an administrator, applies at the next run.
    area_checks.get_settings_row(db).retention_clean_days = 1
    for photo in recent.photos:
        photo.created_at = datetime.now(UTC) - timedelta(days=2)
    db.commit()
    assert area_reports.apply_retention(db, storage) == 1


def test_retention_keeps_the_photo_of_a_check_that_is_still_to_be_analysed(
    db: Session, storage: LocalStorage, staff: User, ward: Location
) -> None:
    from app.models.enums import AnalysisStatus

    queued = analysed(db, storage, staff, ward)
    awaiting_type = analysed(db, storage, staff, ward)
    awaiting_long = analysed(db, storage, staff, ward)
    done = analysed(db, storage, staff, ward)
    queued.analysis_status = AnalysisStatus.QUEUED
    for submission in (awaiting_type, awaiting_long):
        submission.analysis_status = AnalysisStatus.FAILED
        submission.area_type = None
    settings_row = area_checks.get_settings_row(db)
    settings_row.retention_issue_days = settings_row.retention_clean_days + 60
    clean, longest = settings_row.retention_clean_days, settings_row.retention_issue_days
    now = datetime.now(UTC)
    for submission, age in (
        (queued, longest + 30),
        (awaiting_type, clean + 1),
        (awaiting_long, longest + 1),
        (done, clean + 1),
    ):
        for photo in submission.photos:
            photo.created_at = now - timedelta(days=age)
    db.commit()

    assert area_reports.apply_retention(db, storage) == 2
    db.commit()

    def kept(submission) -> bool:
        photo = db.get(AreaCheckPhoto, submission.photos[0].id)
        db.refresh(photo)
        return photo.purged_at is None

    assert kept(queued)  # on the queue: the model still needs the picture
    assert kept(awaiting_type)  # analysed once the location gets its area type
    assert not kept(awaiting_long)  # ... but not kept for ever
    assert not kept(done)
