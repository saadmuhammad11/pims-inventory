"""Category experts and condition ratings (the user, 2026-11-27 - provisional,
built before the client confirmed the hierarchy; see CLAUDE.md).

- **Only category experts rate condition** - and administrators. An expert is
  an assignment, not a role (hard rule 5): an administrator makes an active
  **manager** (only managers - the user, 2026-11-27) the expert of one or more
  categories
  (`category_experts`). Staff and managers cannot set `condition_rating` on
  an item (`items.create_item` / `update_item` refuse it with a 422).
- **Every new item without a rating is a rating request** (`request`): a
  `pending` row the experts of its category are notified about (the
  administrators while it has none). One pending row per item; it follows
  the item if its category changes.
- **Experts rate any item of their categories at any time** (`rate`): it
  fulfils the waiting request if there is one, otherwise adds a `rated` row.
  The rating is written to the item through the ORM, so it is audited. Every
  row stays: the item's condition history.
- **The scope exception** (hard rule 8, the user's say-so on 2026-11-27): an
  expert sees and rates the items of their categories in every department,
  through these endpoints only, with read-only facts about the item
  (`plan_item`: name, asset id, category, department, location, status).
  The item page and everything else stay a 404 for them.
- Notifications carry no item names (hard rule 2).
"""

from datetime import UTC, datetime

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.permissions import (
    Permission,
    can_view_item,
    department_scope,
    has_permission,
)
from app.models import Category, CategoryExpert, ConditionRating, Item, User
from app.models.enums import ConditionRatingStatus, ItemStatus, NotificationKind, Role
from app.schemas.common import PersonBrief
from app.schemas.condition_ratings import (
    CategoryExpertRead,
    ConditionAssessment,
    ConditionRatingRead,
    RateableItem,
)
from app.schemas.reference import CategoryBrief
from app.services import notifications
from app.services.custom_fields import field_error
from app.services.downtime import plan_item
from app.services.errors import Conflict, ValidationFailed

# Session info key: ids of rating requests opened in this transaction, to announce.
NEW_REQUESTS = "pims_new_rating_requests"
ONLY_EXPERTS = "Only an expert of this category rates condition"
# The user, 2026-11-27: experts are managers.
ONLY_MANAGERS = "Only an HOD (Head of Department) can be a category expert"
ITEM_LOAD = (
    selectinload(Item.category),
    selectinload(Item.department),
    selectinload(Item.location),
)
LOAD = (
    selectinload(ConditionRating.item).selectinload(Item.category),
    selectinload(ConditionRating.item).selectinload(Item.department),
    selectinload(ConditionRating.item).selectinload(Item.location),
    selectinload(ConditionRating.requested_by),
    selectinload(ConditionRating.rated_by),
)


def _person(user: User | None) -> PersonBrief | None:
    return PersonBrief.model_validate(user) if user is not None else None


# --- who rates -----------------------------------------------------------------------


def expert_category_ids(db: Session, user: User) -> list[int]:
    """The categories this user is the expert of (empty for most people)."""
    if not has_permission(user, Permission.CONDITIONS_RATE):
        return []
    return sorted(
        db.scalars(
            select(CategoryExpert.category_id).where(
                CategoryExpert.removed_at.is_(None), CategoryExpert.user_id == user.id
            )
        )
    )


def rates_everything(user: User) -> bool:
    return has_permission(user, Permission.CONDITIONS_RATE_ALL)


def can_rate(db: Session, user: User, category_id: int) -> bool:
    return rates_everything(user) or category_id in expert_category_ids(db, user)


def raters(db: Session, category_id: int) -> list[int]:
    """Who is asked to rate: the category's active experts - or, while it has
    none, the administrators."""
    experts = list(
        db.scalars(
            select(User.id)
            .join(CategoryExpert, CategoryExpert.user_id == User.id)
            .where(
                CategoryExpert.removed_at.is_(None),
                CategoryExpert.category_id == category_id,
                User.is_active,
            )
        )
    )
    if experts:
        return experts
    return list(db.scalars(select(User.id).where(User.is_active, User.role == Role.ADMIN)))


# --- managing experts ----------------------------------------------------------------


def expert_read(expert: CategoryExpert) -> CategoryExpertRead:
    user = expert.user
    return CategoryExpertRead(
        id=expert.id,
        user=PersonBrief.model_validate(user),
        username=user.username,
        department=user.department.name if user.department else None,
        is_active=user.is_active,
        category=CategoryBrief.model_validate(expert.category),
        assigned_at=expert.created_at,
    )


def list_experts(
    db: Session, *, category_id: int | None = None, user_id: int | None = None
) -> list[CategoryExpertRead]:
    query = (
        select(CategoryExpert)
        .where(CategoryExpert.removed_at.is_(None))
        .options(
            selectinload(CategoryExpert.user).selectinload(User.department),
            selectinload(CategoryExpert.category),
        )
    )
    if category_id is not None:
        query = query.where(CategoryExpert.category_id == category_id)
    if user_id is not None:
        query = query.where(CategoryExpert.user_id == user_id)
    rows = db.scalars(query.order_by(CategoryExpert.category_id, CategoryExpert.id))
    return [expert_read(row) for row in rows]


def _lock_person(db: Session, user_id: int) -> None:
    """Locks the user's row until the commit without re-reading the object
    (a refresh would drop changes the user forms have not flushed yet)."""
    db.execute(select(User.id).where(User.id == user_id).with_for_update())


def assign_expert(db: Session, actor: User, user_id: int, category_id: int) -> CategoryExpert:
    errors = []
    person = db.get(User, user_id)
    if person is None or not person.is_active:
        errors.append(field_error("user_id", "Not an active user"))
    elif person.role == Role.ADMIN:
        errors.append(field_error("user_id", "Administrators already rate every category"))
    elif person.role != Role.MANAGER:
        errors.append(field_error("user_id", ONLY_MANAGERS))
    category = db.get(Category, category_id)
    if category is None or not category.is_active:
        errors.append(field_error("category_id", "Not an active category"))
    if errors:
        raise ValidationFailed(errors)
    # Two assignments of this person at once take turns (the user forms'
    # `set_expert_categories` locks the same row): the second sees the first
    # and gets a 409, not the unique index's 500.
    _lock_person(db, user_id)
    existing = db.scalar(
        select(CategoryExpert).where(
            CategoryExpert.removed_at.is_(None),
            CategoryExpert.user_id == user_id,
            CategoryExpert.category_id == category_id,
        )
    )
    if existing is not None:
        raise Conflict("This person is already an expert of this category")
    expert = CategoryExpert(user_id=user_id, category_id=category_id, assigned_by_id=actor.id)
    db.add(expert)
    db.flush()
    return expert


def remove_expert(db: Session, actor: User, expert: CategoryExpert) -> None:
    """Taken off, not deleted. The ratings they gave keep their name."""
    if expert.removed_at is not None:
        raise Conflict("Already removed")
    expert.removed_at = datetime.now(UTC)
    expert.removed_by_id = actor.id


def check_expert_categories(db: Session, role: Role, category_ids: list[int]) -> None:
    """For the user forms: may a person of this role be the expert of these
    categories? Raises a 422 on `expert_category_ids`."""
    if not category_ids:
        return
    if role == Role.ADMIN:
        raise ValidationFailed(
            [field_error("expert_category_ids", "Administrators already rate every category")]
        )
    if role != Role.MANAGER:
        raise ValidationFailed([field_error("expert_category_ids", ONLY_MANAGERS)])
    found = set(
        db.scalars(select(Category.id).where(Category.id.in_(category_ids), Category.is_active))
    )
    missing = sorted(set(category_ids) - found)
    if missing:
        raise ValidationFailed(
            [field_error("expert_category_ids", f"Not an active category: {missing}")]
        )


def set_expert_categories(db: Session, actor: User, user: User, category_ids: list[int]) -> None:
    """Makes `user` the expert of exactly these categories: adds the missing
    assignments and ends the others (never deleted). Call
    `check_expert_categories` first; `user` must have an id."""
    wanted = set(category_ids)
    # Locks the person (see assign_expert): locking only their current rows
    # would not stop a concurrent insert of the same new category.
    _lock_person(db, user.id)
    current = db.scalars(
        select(CategoryExpert)
        .where(CategoryExpert.removed_at.is_(None), CategoryExpert.user_id == user.id)
        .with_for_update()
    ).all()
    for expert in current:
        if expert.category_id not in wanted:
            remove_expert(db, actor, expert)
    for category_id in sorted(wanted - {expert.category_id for expert in current}):
        db.add(CategoryExpert(user_id=user.id, category_id=category_id, assigned_by_id=actor.id))
    db.flush()


# --- requests and ratings (called by items.create_item / update_item, and rate_item) ---


def _pending(db: Session, item_id: int) -> ConditionRating | None:
    return db.scalar(
        select(ConditionRating)
        .where(
            ConditionRating.item_id == item_id,
            ConditionRating.status == ConditionRatingStatus.PENDING,
        )
        .with_for_update()
    )


def request(db: Session, item: Item, user: User) -> ConditionRating | None:
    """A new item with no rating: ask the experts of its category. Announced
    after the commit (`notify_new`)."""
    if item.status == ItemStatus.DISPOSED or _pending(db, item.id) is not None:
        return None
    row = ConditionRating(
        item_id=item.id,
        category_id=item.category_id,
        status=ConditionRatingStatus.PENDING,
        requested_by_id=user.id,
        previous_rating=item.condition_rating,
    )
    db.add(row)
    db.flush()
    db.info.setdefault(NEW_REQUESTS, []).append(row.id)
    return row


def record(
    db: Session, item: Item, user: User, previous: int | None, note: str | None = None
) -> ConditionRating:
    """The item's `condition_rating` has just been set by someone who may rate
    it (the caller checked `can_rate`): fulfils the waiting request, or adds
    a rating of its own."""
    row = _pending(db, item.id)
    if row is None:
        row = ConditionRating(
            item_id=item.id, category_id=item.category_id, previous_rating=previous
        )
        db.add(row)
    row.status = ConditionRatingStatus.RATED
    row.category_id = item.category_id
    row.rating = item.condition_rating
    row.note = note
    row.rated_by = user  # the relationship: read back at once
    row.rated_at = datetime.now(UTC)
    db.flush()
    return row


def category_changed(db: Session, item: Item) -> None:
    """A waiting request follows the item to its new category's experts."""
    row = _pending(db, item.id)
    if row is not None:
        row.category_id = item.category_id


def rate_item(
    db: Session, item: Item, user: User, rating: int, note: str | None
) -> ConditionRating:
    """An expert rates an item (a request or not). The caller has locked the
    item (`lifecycle.ensure_mutable`) and checked `can_rate`."""
    previous = item.condition_rating
    item.condition_rating = rating
    return record(db, item, user, previous, note)


# --- reading -----------------------------------------------------------------------


def read(db: Session, row: ConditionRating, user: User) -> ConditionRatingRead:
    return ConditionRatingRead(
        id=row.id,
        status=row.status,
        item=plan_item(row.item),
        category_id=row.category_id,
        requested_by=_person(row.requested_by),
        requested_at=row.created_at,
        previous_rating=row.previous_rating,
        rating=row.rating,
        note=row.note,
        rated_by=_person(row.rated_by),
        rated_at=row.rated_at,
        can_rate=can_rate(db, user, row.item.category_id)
        and row.item.status != ItemStatus.DISPOSED,
        can_open_item=can_view_item(user, row.item),
    )


def assessment(db: Session, item: Item, user: User) -> ConditionAssessment:
    """For ItemDetail: the latest rating and whether one is awaited."""
    rows = db.scalars(
        select(ConditionRating)
        .where(ConditionRating.item_id == item.id)
        .options(selectinload(ConditionRating.rated_by))
        .order_by(ConditionRating.id.desc())
    ).all()
    pending = any(row.status == ConditionRatingStatus.PENDING for row in rows)
    latest = next((row for row in rows if row.status == ConditionRatingStatus.RATED), None)
    return ConditionAssessment(
        pending=pending,
        rated_by=_person(latest.rated_by) if latest else None,
        rated_at=latest.rated_at if latest else None,
        note=latest.note if latest else None,
        can_rate=can_rate(db, user, item.category_id)
        and item.deleted_at is None
        and item.status != ItemStatus.DISPOSED,
    )


def item_history(db: Session, item: Item, user: User) -> list[ConditionRatingRead]:
    rows = db.scalars(
        select(ConditionRating)
        .where(ConditionRating.item_id == item.id)
        .options(*LOAD)
        .order_by(ConditionRating.id.desc())
    )
    return [read(db, row, user) for row in rows]


def _rateable(db: Session, user: User) -> Select[tuple[Item]]:
    """Items in service of the categories this user rates, every department."""
    stmt = select(Item).where(Item.deleted_at.is_(None), Item.status != ItemStatus.DISPOSED)
    if not rates_everything(user):
        stmt = stmt.where(Item.category_id.in_(expert_category_ids(db, user)))
    return stmt


def requests_query(
    db: Session, user: User, status: str | None, category_id: int | None
) -> Select[tuple[ConditionRating]]:
    """status: pending (default) = requests this user may fulfil; rated =
    ratings given for items this user rates or may see."""
    stmt = (
        select(ConditionRating)
        .join(Item, Item.id == ConditionRating.item_id)
        .where(Item.deleted_at.is_(None))
    )
    mine = Item.category_id.in_(expert_category_ids(db, user))
    if status in (None, "pending"):
        stmt = stmt.where(
            ConditionRating.status == ConditionRatingStatus.PENDING,
            Item.status != ItemStatus.DISPOSED,
        )
        if not rates_everything(user):
            stmt = stmt.where(mine)
    else:
        stmt = stmt.where(ConditionRating.status == ConditionRatingStatus.RATED)
        if not rates_everything(user):
            scope = department_scope(user)
            stmt = stmt.where(or_(mine, Item.department_id == scope))
    if category_id is not None:
        stmt = stmt.where(Item.category_id == category_id)
    return stmt


def requests_page(
    db: Session, user: User, status: str | None, category_id: int | None, limit: int, offset: int
) -> tuple[list[ConditionRatingRead], int]:
    stmt = requests_query(db, user, status, category_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order = (
        (ConditionRating.created_at, ConditionRating.id)  # the oldest request waits longest
        if status in (None, "pending")
        else (ConditionRating.rated_at.desc(), ConditionRating.id.desc())
    )
    rows = db.scalars(stmt.options(*LOAD).order_by(*order).limit(limit).offset(offset))
    return [read(db, row, user) for row in rows], total


def pending_count(db: Session, user: User) -> int:
    stmt = requests_query(db, user, "pending", None)
    return db.scalar(select(func.count()).select_from(stmt.subquery())) or 0


def rateable_page(
    db: Session,
    user: User,
    *,
    category_id: int | None,
    q: str | None,
    unrated: bool,
    limit: int,
    offset: int,
) -> tuple[list[RateableItem], int]:
    from app.services.items import like_pattern  # items imports this module

    stmt = _rateable(db, user)
    if category_id is not None:
        stmt = stmt.where(Item.category_id == category_id)
    if q and q.strip():
        pattern = like_pattern(q.strip())
        stmt = stmt.where(
            or_(
                Item.name.ilike(pattern),
                Item.asset_id.ilike(pattern),
                Item.serial_number.ilike(pattern),
            )
        )
    if unrated:
        stmt = stmt.where(Item.condition_rating.is_(None))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.options(*ITEM_LOAD).order_by(Item.name, Item.id).limit(limit).offset(offset)
    ).all()
    ids = [item.id for item in items]
    latest: dict[int, ConditionRating] = {}
    pending: set[int] = set()
    if ids:
        for row in db.scalars(
            select(ConditionRating)
            .where(ConditionRating.item_id.in_(ids))
            .options(selectinload(ConditionRating.rated_by))
            .order_by(ConditionRating.id)
        ):
            if row.status == ConditionRatingStatus.PENDING:
                pending.add(row.item_id)
            else:
                latest[row.item_id] = row
    rows = [
        RateableItem(
            item=plan_item(item),
            condition_rating=item.condition_rating,
            rated_by=_person(latest[item.id].rated_by) if item.id in latest else None,
            rated_at=latest[item.id].rated_at if item.id in latest else None,
            pending=item.id in pending,
            can_open_item=can_view_item(user, item),
        )
        for item in items
    ]
    return rows, total


# --- telling people (after the commit) --------------------------------------------------


def notify_new(db: Session) -> None:
    """After the commit: tells the experts about the rating requests opened in
    the transaction just committed. Counts only, per person."""
    per_person: dict[int, int] = {}
    for row_id in db.info.pop(NEW_REQUESTS, []):
        row = db.get(ConditionRating, row_id)
        if row is None or row.status != ConditionRatingStatus.PENDING:
            continue
        for person in raters(db, row.category_id):
            if person != row.requested_by_id:
                per_person[person] = per_person.get(person, 0) + 1
    by_count: dict[int, list[int]] = {}
    for person, count in per_person.items():
        by_count.setdefault(count, []).append(person)
    for count, people in by_count.items():
        notifications.send(
            db, people, kind=NotificationKind.CONDITION_RATING, title="Condition rating",
            body="A new item is waiting for your condition rating."
            if count == 1
            else f"{count} new items are waiting for your condition rating.",
            url="/condition-ratings",
        )  # fmt: skip
