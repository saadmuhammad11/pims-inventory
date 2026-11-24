"""Area checks, stage 3: rounds open at shift times, people are told once,
reminded once, and recorded as missed when the window closes."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AreaCheckAssignment,
    AreaCheckRound,
    AreaCheckShift,
    Department,
    Notification,
    PushSubscription,
    User,
)
from app.models.enums import AssignmentStatus, NotificationKind, PushChannelName, Role
from app.notifications.push import PushMessage
from app.services import area_checks, area_schedule
from tests.conftest import make_user

KARACHI = ZoneInfo("Asia/Karachi")
ASK = "تصویر لیں / Take a photo of your area"
REMINDER = "یاد دہانی: تصویر لیں / Reminder: take a photo of your area"


def local(hour: int, minute: int = 0, day: int = 20) -> datetime:
    """A moment on 2026-11-<day>, hospital time."""
    return datetime(2026, 11, day, hour, minute, tzinfo=KARACHI).astimezone(UTC)


class FakeChannel:
    def __init__(self) -> None:
        self.sent: list[tuple[int, PushMessage]] = []

    def send(self, subscription: PushSubscription, message: PushMessage) -> None:
        self.sent.append((subscription.user_id, message))


@pytest.fixture
def shifts(db: Session) -> dict[str, AreaCheckShift]:
    area_checks.ensure_defaults(db)
    db.commit()
    return {shift.name: shift for shift in area_checks.list_shifts(db)}


@pytest.fixture
def channel() -> FakeChannel:
    return FakeChannel()


def run(db: Session, now: datetime, channel: FakeChannel) -> area_schedule.TickReport:
    return area_schedule.tick(db, now, {PushChannelName.WEBPUSH: channel})


def assignments(db: Session) -> dict[int, AreaCheckAssignment]:
    db.expire_all()
    return {a.user_id: a for a in db.scalars(select(AreaCheckAssignment))}


def inbox(db: Session, user: User) -> list[Notification]:
    return list(
        db.scalars(
            select(Notification).where(Notification.user_id == user.id).order_by(Notification.id)
        )
    )


def test_a_round_opens_and_everyone_on_shift_is_told_once(
    db: Session, shifts: dict, staff: User, manager: User, admin: User, channel: FakeChannel
) -> None:
    db.add(
        PushSubscription(
            user_id=staff.id,
            channel=PushChannelName.WEBPUSH,
            endpoint="https://fcm.googleapis.com/fcm/send/abc",
            p256dh="k",
            auth="a",
        )
    )
    db.commit()

    # Before the first shift of the day: 00:00's window (2 h) has long closed.
    early = run(db, local(7, 59), channel)
    assert early.notified == 0 and assignments(db) == {}

    report = run(
        db,
        local(
            8,
            0,
        ),
        channel,
    )
    assert report.rounds_opened == 1 and report.notified == 2
    current = db.scalar(select(AreaCheckRound).where(AreaCheckRound.closed_at.is_(None)))
    assert current.shift_name == "Morning"
    assert current.opens_at == local(8) and current.closes_at == local(10)
    assert current.reminder_at == local(9)

    # Managers and staff are asked; administrators are not.
    asked = assignments(db)
    assert set(asked) == {staff.id, manager.id}
    assert asked[staff.id].status == AssignmentStatus.PENDING
    assert asked[staff.id].department_id == staff.department_id
    assert inbox(db, admin) == []

    note = inbox(db, staff)[0]
    assert note.kind == NotificationKind.AREA_CHECK
    assert note.title == ASK
    assert note.body == "10:00 تک / Before 10:00"
    assert note.url == "/area-checks/submit?camera=1"
    # In-app for both, push to the one device.
    assert [(user_id, m.title) for user_id, m in channel.sent] == [(staff.id, ASK)]

    # Every later minute - or a restarted scheduler - repeats nothing.
    for minute in (1, 2, 30):
        again = run(db, local(8, minute), channel)
        assert not again
    assert len(inbox(db, staff)) == 1 and len(channel.sent) == 1
    assert (
        len(
            db.scalars(
                select(AreaCheckRound).where(AreaCheckRound.shift_id == current.shift_id)
            ).all()
        )
        == 1
    )


def test_reminder_goes_only_to_those_who_have_not_submitted(
    db: Session, shifts: dict, staff: User, manager: User, channel: FakeChannel
) -> None:
    run(db, local(8), channel)
    done = assignments(db)[manager.id]
    done.status = AssignmentStatus.SUBMITTED
    db.commit()

    assert run(db, local(8, 59), channel).reminded == 0
    report = run(db, local(9, 0), channel)
    assert report.reminded == 1
    notes = inbox(db, staff)
    assert [n.title for n in notes] == [ASK, REMINDER]
    assert notes[1].body == "10:00 تک / Before 10:00"
    assert len(inbox(db, manager)) == 1
    # Once.
    assert not run(db, local(9, 30), channel)
    assert len(inbox(db, staff)) == 2


def test_window_closing_marks_missed(
    db: Session, shifts: dict, staff: User, manager: User, channel: FakeChannel
) -> None:
    run(db, local(8), channel)
    done = assignments(db)[manager.id]
    done.status = AssignmentStatus.SUBMITTED
    db.commit()

    report = run(db, local(10, 0), channel)
    assert report.missed == 1
    after = assignments(db)
    assert after[staff.id].status == AssignmentStatus.MISSED
    assert after[manager.id].status == AssignmentStatus.SUBMITTED
    closed = db.scalar(select(AreaCheckRound).where(AreaCheckRound.opens_at == local(8)))
    assert closed.closed_at is not None
    assert not run(db, local(10, 1), channel)


def test_exempt_on_leave_inactive_and_off_shift_people_are_not_asked(
    db: Session, shifts: dict, department: Department, channel: FakeChannel
) -> None:
    asked = make_user(db, "asked", Role.STAFF, department_id=department.id)
    back = make_user(
        db,
        "back",
        Role.STAFF,
        department_id=department.id,
        area_check_exempt_until=date(2026, 11, 19),
    )
    morning_only = make_user(
        db, "mornings", Role.STAFF, area_check_shift_ids=[shifts["Morning"].id]
    )
    excused = make_user(db, "excused", Role.STAFF, area_check_exempt=True)
    on_leave = make_user(db, "leave", Role.STAFF, area_check_exempt_until=date(2026, 11, 20))
    inactive = make_user(db, "gone", Role.STAFF, is_active=False)
    evening_only = make_user(
        db, "evenings", Role.STAFF, area_check_shift_ids=[shifts["Evening"].id]
    )

    run(db, local(8), channel)
    assert set(assignments(db)) == {asked.id, back.id, morning_only.id}
    for nobody in (excused, on_leave, inactive, evening_only):
        assert inbox(db, nobody) == []

    # The evening round asks the evening person, not the morning-only one.
    run(db, local(16), channel)
    evening = db.scalar(select(AreaCheckRound).where(AreaCheckRound.opens_at == local(16)))
    in_evening = set(
        db.scalars(
            select(AreaCheckAssignment.user_id).where(AreaCheckAssignment.round_id == evening.id)
        )
    )
    assert evening_only.id in in_evening and morning_only.id not in in_evening


def test_someone_activated_during_the_window_is_still_asked(
    db: Session, shifts: dict, staff: User, channel: FakeChannel
) -> None:
    run(db, local(8), channel)
    late = make_user(db, "newcomer", Role.STAFF)
    report = run(db, local(8, 20), channel)
    assert report.notified == 1 and late.id in assignments(db)
    assert len(inbox(db, staff)) == 1


def test_a_scheduler_that_was_down_catches_up_or_records_the_gap(
    db: Session, shifts: dict, staff: User, channel: FakeChannel
) -> None:
    # Down from before 08:00 until 09:30: the window is still open, so people
    # are asked, late - and not reminded a moment afterwards.
    report = run(db, local(9, 30), channel)
    assert report.rounds_opened == 1 and report.notified == 1 and report.reminded == 0
    assert run(db, local(9, 31), channel).reminded == 0
    assert [n.title for n in inbox(db, staff)] == [ASK]
    assert run(db, local(10, 0), channel).missed == 1

    # Down for the whole of the evening window: no round at all. Nobody was
    # asked, so nobody is recorded as having missed it.
    report = run(db, local(19, 0), channel)
    assert not report
    assert db.scalar(select(AreaCheckRound).where(AreaCheckRound.opens_at == local(16))) is None
    assert len(db.scalars(select(AreaCheckAssignment)).all()) == 1


def test_the_midnight_shift_belongs_to_the_right_day(
    db: Session, shifts: dict, staff: User, channel: FakeChannel
) -> None:
    run(db, local(0, 5, day=21), channel)
    night = db.scalar(select(AreaCheckRound).where(AreaCheckRound.shift_name == "Night"))
    assert night.opens_at == local(0, 0, day=21)
    assert inbox(db, staff)[0].body.endswith("Before 02:00")


def test_changed_settings_apply_to_the_next_round(
    db: Session, shifts: dict, staff: User, channel: FakeChannel
) -> None:
    run(db, local(8), channel)
    row = area_checks.get_settings_row(db)
    row.window_minutes, row.reminder_minutes = 30, 10
    shifts["Evening"].start_time = time(15, 0)
    shifts["Night"].is_active = False
    db.commit()

    # The round already open keeps its times.
    morning = db.scalar(select(AreaCheckRound).where(AreaCheckRound.opens_at == local(8)))
    assert morning.closes_at == local(10)
    run(db, local(15, 0), channel)
    evening = db.scalar(select(AreaCheckRound).where(AreaCheckRound.opens_at == local(15)))
    assert evening.closes_at == local(15, 30) and evening.reminder_at == local(15, 10)
    # A switched-off shift opens nothing.
    run(db, local(0, 1, day=21), channel)
    assert db.scalar(select(AreaCheckRound).where(AreaCheckRound.shift_name == "Night")) is None


# --- test rounds --------------------------------------------------------------------


def test_a_test_round_asks_only_the_people_chosen_and_runs_like_a_real_one(
    client: TestClient,
    admin_headers: dict,
    db: Session,
    department: Department,
    shifts: dict[str, AreaCheckShift],
    channel: FakeChannel,
) -> None:
    chosen = make_user(db, "chosen", Role.STAFF, department_id=department.id)
    bystander = make_user(db, "bystander", Role.STAFF, department_id=department.id)
    excused = make_user(
        db, "excused", Role.STAFF, department_id=department.id, area_check_exempt=True
    )
    gone = make_user(db, "gone", Role.STAFF, department_id=department.id, is_active=False)
    # This test runs on the real clock: with the shifts on, running it during
    # a shift's window would open an ordinary round as well.
    for shift in shifts.values():
        shift.is_active = False
    db.commit()

    reply = client.post(
        "/api/v1/area-checks/test-rounds",
        headers=admin_headers,
        json={
            "user_ids": [chosen.id, excused.id, gone.id],
            "window_minutes": 10,
            "reminder_minutes": 4,
        },
    )
    assert reply.status_code == 201, reply.text
    body = reply.json()
    # Told at once, by the request itself - no waiting for the scheduler.
    assert [(p["user_id"], p["status"]) for p in body["people"]] == [(chosen.id, "pending")]
    assert body["people"][0]["notified_at"] is not None
    assert {p["user_id"]: p["skipped_reason"] for p in body["skipped"]} == {
        excused.id: "excused from area checks",
        gone.id: "inactive",
    }
    assert [n.title for n in inbox(db, chosen)] == [ASK + " (test)"]
    assert inbox(db, excused) == [] and inbox(db, gone) == [] and inbox(db, bystander) == []

    current = db.scalar(select(AreaCheckRound).where(AreaCheckRound.is_test))
    opened = current.opens_at
    # The ordinary tick never adds anyone else to it, and tells nobody twice.
    run(db, opened + timedelta(minutes=1), channel)
    assert [a.user_id for a in assignments(db).values() if a.round_id == current.id] == [chosen.id]
    assert len(inbox(db, chosen)) == 1
    # Reminder after the configured interval, once.
    run(db, opened + timedelta(minutes=4, seconds=5), channel)
    run(db, opened + timedelta(minutes=5), channel)
    assert [n.title for n in inbox(db, chosen)] == [
        ASK + " (test)",
        REMINDER + " (test)",
    ]
    # Missed once the window has closed.
    report = run(db, opened + timedelta(minutes=10, seconds=1), channel)
    assert report.missed == 1
    mine = next(a for a in assignments(db).values() if a.round_id == current.id)
    assert mine.status == AssignmentStatus.MISSED

    listed = client.get("/api/v1/area-checks/test-rounds", headers=admin_headers).json()
    assert listed[0]["id"] == current.id and listed[0]["closed_at"] is not None
    assert listed[0]["people"][0]["status"] == "missed"
    assert listed[0]["people"][0]["reminded_at"] is not None

    # A test round is no part of anybody's compliance record.
    day = opened.astimezone(KARACHI).date().isoformat()
    figures = client.get(
        f"/api/v1/area-checks/compliance?from={day}&to={day}",
        headers=admin_headers,
    )
    assert figures.status_code == 200, figures.text
    assert figures.json()["missed"] == [] and chosen.full_name not in figures.text


def test_test_round_rules(
    client: TestClient,
    admin_headers: dict,
    staff_headers: dict,
    staff: User,
    admin: User,
    db: Session,
    department: Department,
) -> None:
    url = "/api/v1/area-checks/test-rounds"
    assert client.post(url, headers=staff_headers, json={"user_ids": [staff.id]}).status_code == 403
    assert client.get(url, headers=staff_headers).status_code == 403
    assert client.post(url, json={"user_ids": [staff.id]}).status_code == 401
    unknown = client.post(url, headers=admin_headers, json={"user_ids": [999999]})
    assert unknown.status_code == 422
    late = client.post(
        url,
        headers=admin_headers,
        json={"user_ids": [staff.id], "window_minutes": 5, "reminder_minutes": 5},
    )
    assert late.status_code == 422
    # Administrators review checks; they are never asked for one.
    nobody = client.post(url, headers=admin_headers, json={"user_ids": [admin.id]})
    assert nobody.status_code == 409 and "role does not send" in nobody.json()["detail"]


def test_later_ticks_add_only_people_who_are_new_to_the_round(
    db: Session, shifts: dict, staff: User, manager: User, department: Department, channel
) -> None:
    run(db, local(8), channel)
    highest = max(a.id for a in assignments(db).values())
    for minute in (1, 2, 3):
        run(db, local(8, minute), channel)
    # Asking for everybody again each minute used an id per person per tick.
    newcomer = make_user(db, "newcomer", Role.STAFF, department_id=department.id)
    db.commit()
    run(db, local(8, 4), channel)
    asked = assignments(db)
    assert set(asked) == {staff.id, manager.id, newcomer.id}
    assert asked[newcomer.id].id == highest + 1
    assert len(inbox(db, newcomer)) == 1


def test_someone_switched_off_during_the_window_is_not_reminded(
    db: Session, shifts: dict, staff: User, manager: User, channel: FakeChannel
) -> None:
    run(db, local(8), channel)
    staff.is_active = False
    db.commit()
    report = run(db, local(9, 0), channel)
    assert report.reminded == 1  # the manager only
    assert [n.title for n in inbox(db, staff)] == [ASK]
    assert [n.title for n in inbox(db, manager)] == [ASK, REMINDER]
