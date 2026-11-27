"""Managed lists: item names, manufacturers, suppliers and contractors,
funding sources, hospital components.

Reading is open to every signed-in user (the forms offer them). Changing a
list needs `reference:manage` (administrators). The item fields themselves
stay free text: a typed value is saved in the list's spelling when the list
has it, and as typed otherwise (the "Other" choice).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import CurrentUser, DbSession, require, run_service
from app.core.permissions import Permission
from app.models import ListValue, User
from app.models.enums import ListKind
from app.schemas.lists import ListValueCreate, ListValueRead, ListValueUpdate, UnlistedValue
from app.services import lists as list_service
from app.services.reference import commit_or_conflict

router = APIRouter(prefix="/lists", tags=["lists"])

Manager = Annotated[User, Depends(require(Permission.REFERENCE_MANAGE))]


def _entry(db: DbSession, kind: ListKind, value_id: int) -> ListValue:
    entry = db.get(ListValue, value_id)
    if entry is None or entry.kind != kind:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="List value not found")
    return entry


@router.get("/{kind}", summary="List the values of a managed list")
def list_list_values(
    kind: ListKind,
    _: CurrentUser,
    db: DbSession,
    include_inactive: bool = False,
    category_id: int | None = None,
) -> list[ListValueRead]:
    """Alphabetical. Only active values unless `include_inactive=true` (the
    admin screen). For `item_name`, `category_id` gives that category's names
    plus those for any category."""
    return [
        ListValueRead.model_validate(entry)
        for entry in list_service.values(
            db, kind, include_inactive=include_inactive, category_id=category_id
        )
    ]


@router.get("/{kind}/unlisted", summary="Values in use that are not on a list")
def list_unlisted_values(kind: ListKind, _: Manager, db: DbSession) -> list[UnlistedValue]:
    """What items (or departments, for `hospital_component`) hold that matches
    no active value of the list - to add to the list, or to correct. Most used
    first, at most 200."""
    return list_service.unlisted(db, kind)


@router.post(
    "/{kind}",
    status_code=status.HTTP_201_CREATED,
    summary="Add a value to a managed list",
)
def create_list_value(
    kind: ListKind, body: ListValueCreate, _: Manager, db: DbSession
) -> ListValueRead:
    """409 if the list already has the value (capitals and spaces aside)."""
    entry = run_service(lambda: list_service.create(db, kind, body))
    run_service(lambda: commit_or_conflict(db, list_service.DUPLICATE))
    db.refresh(entry)
    return ListValueRead.model_validate(entry)


@router.patch("/{kind}/{value_id}", summary="Change or retire a list value")
def update_list_value(
    kind: ListKind, value_id: int, body: ListValueUpdate, _: Manager, db: DbSession
) -> ListValueRead:
    """Items already holding the old text keep it. `is_active: false` takes
    the value off the forms; nothing is deleted."""
    entry = _entry(db, kind, value_id)
    run_service(lambda: list_service.update(db, entry, body))
    run_service(lambda: commit_or_conflict(db, list_service.DUPLICATE))
    db.refresh(entry)
    return ListValueRead.model_validate(entry)
