"""Area checks: the checklist, the shifts and the settings.

Reading the checklist, the area types and the shifts is open to every
signed-in user. Changing anything needs `area_checks:manage` (administrators).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import CurrentUser, DbSession, require, run_service
from app.core.config import get_settings
from app.core.permissions import Permission
from app.models import AreaCheckRound, AreaCheckShift, ChecklistItem, User
from app.models.enums import AreaType, ChecklistDomain
from app.schemas.area_checks import (
    AreaCheckSettingsRead,
    AreaCheckSettingsUpdate,
    AreaTypeRead,
    ChecklistItemCreate,
    ChecklistItemRead,
    ChecklistItemUpdate,
    ShiftCreate,
    ShiftRead,
    ShiftUpdate,
    TestRoundCreate,
    TestRoundPerson,
    TestRoundRead,
)
from app.services import area_checks as service
from app.services import area_schedule

router = APIRouter(prefix="/area-checks", tags=["area-checks"])

Manager = Annotated[User, Depends(require(Permission.AREA_CHECKS_MANAGE))]


def _settings_read(row: object) -> AreaCheckSettingsRead:
    return AreaCheckSettingsRead.model_validate(row).model_copy(
        update={"timezone": get_settings().app_timezone}
    )


@router.get("/area-types", summary="List the kinds of area a location can be")
def list_area_types(_: CurrentUser) -> list[AreaTypeRead]:
    """A location's `area_type` decides which checklist items are checked in
    photos taken there. Set it with `PATCH /locations/{id}`."""
    return [AreaTypeRead(value=a, label=service.AREA_TYPE_LABELS[a]) for a in AreaType]


@router.get("/checklist", summary="List checklist items")
def list_checklist_items(
    _: CurrentUser,
    db: DbSession,
    include_inactive: bool = False,
    area_type: AreaType | None = None,
    domain: ChecklistDomain | None = None,
) -> list[ChecklistItemRead]:
    """What the vision model checks in each photo. `area_type` returns only
    the items that apply to that kind of area."""
    return service.list_checklist(
        db, include_inactive=include_inactive, area_type=area_type, domain=domain
    )


@router.post("/checklist", status_code=status.HTTP_201_CREATED, summary="Add a checklist item")
def create_checklist_item(
    body: ChecklistItemCreate, _: Manager, db: DbSession
) -> ChecklistItemRead:
    """Only add things that can be judged from a photograph."""
    item = run_service(lambda: service.create_checklist_item(db, body))
    db.commit()
    return item


@router.patch("/checklist/{item_id}", summary="Update or deactivate a checklist item")
def update_checklist_item(
    item_id: int, body: ChecklistItemUpdate, _: Manager, db: DbSession
) -> ChecklistItemRead:
    item = db.get(ChecklistItem, item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Checklist item not found")
    run_service(lambda: service.update_checklist_item(db, item, body))
    db.commit()
    db.refresh(item)
    return item


@router.get("/shifts", summary="List the shift times at which checks are due")
def list_shifts(_: CurrentUser, db: DbSession, include_inactive: bool = False) -> list[ShiftRead]:
    return service.list_shifts(db, include_inactive=include_inactive)


@router.post("/shifts", status_code=status.HTTP_201_CREATED, summary="Add a shift time")
def create_shift(body: ShiftCreate, _: Manager, db: DbSession) -> ShiftRead:
    shift = run_service(lambda: service.create_shift(db, body))
    db.commit()
    return shift


@router.patch("/shifts/{shift_id}", summary="Update or deactivate a shift time")
def update_shift(shift_id: int, body: ShiftUpdate, _: Manager, db: DbSession) -> ShiftRead:
    """A change applies from the next round; a round already open keeps its times."""
    shift = db.get(AreaCheckShift, shift_id)
    if shift is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Shift not found")
    run_service(lambda: service.update_shift(db, shift, body))
    db.commit()
    db.refresh(shift)
    return shift


@router.get("/settings", summary="Get the area check settings")
def get_area_check_settings(_: Manager, db: DbSession) -> AreaCheckSettingsRead:
    row = service.get_settings_row(db)
    db.commit()
    return _settings_read(row)


@router.patch("/settings", summary="Change the area check settings")
def update_area_check_settings(
    body: AreaCheckSettingsUpdate, _: Manager, db: DbSession
) -> AreaCheckSettingsRead:
    row = run_service(lambda: service.update_settings(db, body))
    db.commit()
    db.refresh(row)
    return _settings_read(row)


# --- trying the flow without waiting for a shift ----------------------------------


def _test_round_read(current: object, rows: list, skipped: list | None = None) -> TestRoundRead:
    return TestRoundRead(
        id=current.id,
        opens_at=current.opens_at,
        reminder_at=current.reminder_at,
        closes_at=current.closes_at,
        closed_at=current.closed_at,
        people=[
            TestRoundPerson(
                user_id=person.id,
                full_name=person.full_name,
                status=assignment.status,
                notified_at=assignment.notified_at,
                reminded_at=assignment.reminded_at,
                submission_id=assignment.submission_id,
            )
            for assignment, person in rows
        ],
        skipped=[
            TestRoundPerson(user_id=person.id, full_name=person.full_name, skipped_reason=reason)
            for person, reason in (skipped or [])
        ],
    )


@router.post(
    "/test-rounds",
    status_code=status.HTTP_201_CREATED,
    summary="Start a test area check now for chosen people",
)
def start_test_area_check_round(body: TestRoundCreate, _: Manager, db: DbSession) -> TestRoundRead:
    """For trying the whole flow without waiting for a shift: the people
    chosen are notified at once (in the app and by push), reminded after
    `reminder_minutes` and marked missed after `window_minutes`, by the same
    scheduler that runs the real rounds. Inactive and excused people are not
    asked - they come back under `skipped`. A test round is left out of the
    compliance figures; a photo sent in answer to it is analysed like any other."""
    started = run_service(
        lambda: area_schedule.start_test_round(
            db,
            body.user_ids,
            window_minutes=body.window_minutes,
            reminder_minutes=body.reminder_minutes,
        )
    )
    db.commit()
    round_id = started.round.id
    skipped = started.skipped
    # Tell them now rather than at the scheduler's next minute. Safe alongside
    # the scheduler: whoever marks an assignment as told first is the only one to tell.
    area_schedule.tick(db)
    rows = next(r for current, r in area_schedule.test_rounds(db) if current.id == round_id)
    return _test_round_read(db.get(AreaCheckRound, round_id), rows, skipped)


@router.get("/test-rounds", summary="List the latest test area checks and how each person fared")
def list_test_area_check_rounds(_: Manager, db: DbSession) -> list[TestRoundRead]:
    """Newest first, at most ten. Poll it to watch `notified_at`, `reminded_at`
    and `status` change as the round runs."""
    return [_test_round_read(current, rows) for current, rows in area_schedule.test_rounds(db)]
