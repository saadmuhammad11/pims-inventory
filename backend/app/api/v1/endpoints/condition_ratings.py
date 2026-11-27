"""Category experts and condition ratings: only an expert of an item's
category (or an administrator) rates its condition. New items are rating
requests for the experts; experts may rate any item of their categories.
See services/condition_ratings.py."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import DbSession, require, run_service
from app.core.permissions import Permission, can_view_item, has_permission
from app.models import CategoryExpert, Item, User
from app.schemas.common import Page
from app.schemas.condition_ratings import (
    CategoryExpertCreate,
    CategoryExpertRead,
    ConditionRatingCreate,
    ConditionRatingRead,
    ConditionRatingSummary,
    RateableItem,
)
from app.services import condition_ratings as service
from app.services import items as item_service
from app.services import lifecycle

router = APIRouter(tags=["condition ratings"])

Viewer = Annotated[User, Depends(require(Permission.INVENTORY_VIEW))]
Manager = Annotated[User, Depends(require(Permission.REFERENCE_MANAGE))]


def _item(db: Session, item_id: int, user: User) -> Item:
    """Visible to people of its department (as usual) and to the experts of
    its category; anyone else gets a 404."""
    item = item_service.get_item(
        db, item_id, include_deleted=has_permission(user, Permission.ITEMS_DELETE)
    )
    if item is None or not (
        can_view_item(user, item) or service.can_rate(db, user, item.category_id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Item not found")
    return item


# --- experts (administrators) ---------------------------------------------------------


@router.get("/category-experts", summary="List category experts")
def list_category_experts(
    user: Manager,
    db: DbSession,
    category_id: int | None = None,
    user_id: int | None = None,
) -> list[CategoryExpertRead]:
    """Who rates the condition of which category's items (current
    assignments only)."""
    return service.list_experts(db, category_id=category_id, user_id=user_id)


@router.post(
    "/category-experts",
    status_code=status.HTTP_201_CREATED,
    summary="Make someone a category expert",
)
def create_category_expert(
    body: CategoryExpertCreate, user: Manager, db: DbSession
) -> CategoryExpertRead:
    """An active manager (only managers can be experts), of any department: they will rate
    the condition of that category's items in every department. 409 if they
    already are."""
    expert = run_service(lambda: service.assign_expert(db, user, body.user_id, body.category_id))
    db.commit()
    db.refresh(expert)
    return service.expert_read(expert)


@router.delete(
    "/category-experts/{expert_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Stop someone being a category expert",
)
def delete_category_expert(expert_id: int, user: Manager, db: DbSession) -> None:
    """The assignment is ended, not erased: ratings already given keep who
    gave them."""
    expert = db.get(CategoryExpert, expert_id, with_for_update=True)
    if expert is None or expert.removed_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Category expert not found")
    run_service(lambda: service.remove_expert(db, user, expert))
    db.commit()


# --- ratings ------------------------------------------------------------------------


@router.get("/condition-ratings", summary="List rating requests and ratings")
def list_condition_ratings(
    user: Viewer,
    db: DbSession,
    status_: Annotated[
        str | None,
        Query(
            alias="status",
            pattern="^(pending|rated)$",
            description="pending (default) = new items waiting for this user's rating, "
            "oldest first; rated = ratings given, newest first",
        ),
    ] = None,
    category_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[ConditionRatingRead]:
    """A category expert gets the requests of their categories in **every
    department** (read-only facts about the item only - its page stays
    closed to them); administrators get all. `rated` also lists the ratings
    of the user's own department's items."""
    rows, total = service.requests_page(db, user, status_, category_id, limit, offset)
    return Page(items=rows, total=total, limit=limit, offset=offset)


@router.get("/condition-ratings/summary", summary="Rating requests waiting for this user")
def get_condition_rating_summary(user: Viewer, db: DbSession) -> ConditionRatingSummary:
    """For a badge: new items waiting for this user's condition rating."""
    return ConditionRatingSummary(pending=service.pending_count(db, user))


@router.get("/condition-ratings/items", summary="Items this user may rate")
def list_rateable_items(
    user: Viewer,
    db: DbSession,
    category_id: int | None = None,
    q: Annotated[
        str | None, Query(max_length=100, description="Name, asset id or serial number")
    ] = None,
    unrated: Annotated[bool, Query(description="Only items never rated")] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[RateableItem]:
    """Every item in service of the categories this user is the expert of, in
    every department (administrators: every item) - to rate items registered
    earlier. Empty for someone who is not an expert."""
    rows, total = service.rateable_page(
        db, user, category_id=category_id, q=q, unrated=unrated, limit=limit, offset=offset
    )
    return Page(items=rows, total=total, limit=limit, offset=offset)


@router.post(
    "/items/{item_id}/condition-rating",
    status_code=status.HTTP_201_CREATED,
    summary="Rate an item's condition",
)
def rate_item_condition(
    item_id: int,
    body: ConditionRatingCreate,
    user: Viewer,
    db: DbSession,
) -> ConditionRatingRead:
    """An expert of the item's category, or an administrator: any item of
    that category, in any department, whether or not a request is waiting
    (a waiting request is fulfilled). The rating is written to the item.
    403 for someone of the item's department who is not an expert; disposed
    and deleted items are read-only (409)."""
    item = _item(db, item_id, user)
    run_service(lambda: lifecycle.ensure_mutable(item))
    if not service.can_rate(db, user, item.category_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=service.ONLY_EXPERTS)
    row = service.rate_item(db, item, user, body.condition_rating, body.note)
    db.commit()
    db.refresh(row)
    return service.read(db, row, user)


@router.get("/items/{item_id}/condition-ratings", summary="An item's condition history")
def list_item_condition_ratings(
    item_id: int, user: Viewer, db: DbSession
) -> list[ConditionRatingRead]:
    """Every rating the item was given (and a waiting request), newest first."""
    return service.item_history(db, _item(db, item_id, user), user)
