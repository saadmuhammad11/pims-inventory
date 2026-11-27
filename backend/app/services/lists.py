"""Managed lists: item names, manufacturers, suppliers and contractors,
funding sources and hospital components.

A form offers the list; whatever is typed is matched to the list's own
spelling when saved ("hp" -> "HP", a known alias -> the value). A value that
is on no list is still accepted - the "Other" choice - so the list never
blocks registering an item, and the API stays what it was (free text). The
administrator sees those values with `unlisted` and adds or corrects them.

Items hold the text, not a link: renaming or retiring a list value changes
no record.
"""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Category, Department, Item, ListValue
from app.models.enums import ListKind
from app.schemas.lists import ListValueCreate, ListValueUpdate, UnlistedValue
from app.services.custom_fields import field_error
from app.services.errors import Conflict, ValidationFailed

# The column each list fills in.
ITEM_COLUMNS = {
    ListKind.ITEM_NAME: Item.name,
    ListKind.MANUFACTURER: Item.manufacturer,
    ListKind.SUPPLIER: Item.supplier,
    ListKind.FUNDING_SOURCE: Item.funding_source,
}
# Item fields matched to a list when an item is saved.
ITEM_FIELDS = {
    "name": ListKind.ITEM_NAME,
    "manufacturer": ListKind.MANUFACTURER,
    "supplier": ListKind.SUPPLIER,
    "funding_source": ListKind.FUNDING_SOURCE,
}
DUPLICATE = "This list already has that value"


def _key(text: str) -> str:
    return " ".join(text.split()).casefold()


def values(
    db: Session,
    kind: ListKind,
    *,
    include_inactive: bool = False,
    category_id: int | None = None,
) -> list[ListValue]:
    """In alphabetical order. With `category_id` (item names), the names of
    that category and those for any category."""
    query = select(ListValue).where(ListValue.kind == kind).order_by(func.lower(ListValue.value))
    if not include_inactive:
        query = query.where(ListValue.is_active)
    if category_id is not None:
        query = query.where(
            (ListValue.category_id == category_id) | ListValue.category_id.is_(None)
        )
    return list(db.scalars(query))


class Matcher:
    """Finds the list's spelling for typed text. Built once, used for many
    values (an import of thousands of rows asks the database once per list)."""

    def __init__(self, db: Session) -> None:
        self._db = db
        self._tables: dict[ListKind, dict[str, str]] = {}

    def _table(self, kind: ListKind) -> dict[str, str]:
        if kind not in self._tables:
            exact: dict[str, str] = {}
            aliases: dict[str, set[str]] = {}
            for entry in values(self._db, kind):
                exact[_key(entry.value)] = entry.value
                for alias in (entry.aliases or "").split(","):
                    if alias.strip():
                        aliases.setdefault(_key(alias), set()).add(entry.value)
            table = {
                alias: next(iter(owners))
                for alias, owners in aliases.items()
                if len(owners) == 1  # an alias two values share decides nothing
            }
            table.update(exact)  # a value's own spelling always wins
            self._tables[kind] = table
        return self._tables[kind]

    def canonical(self, kind: ListKind, text: str | None) -> str | None:
        if text is None or not text.strip():
            return text
        return self._table(kind).get(_key(text), text.strip())


def canonical(db: Session, kind: ListKind, text: str | None) -> str | None:
    """`text` in the list's spelling, or as given when the list lacks it."""
    return Matcher(db).canonical(kind, text)


def canonical_item_fields(
    db: Session, fields: dict[str, Any], matcher: Matcher | None = None
) -> dict[str, Any]:
    """The item fields of `fields` that have a list, in the list's spelling."""
    matcher = matcher or Matcher(db)
    return {
        name: matcher.canonical(kind, fields[name])
        for name, kind in ITEM_FIELDS.items()
        if isinstance(fields.get(name), str)
    }


def _check_category(db: Session, kind: ListKind, category_id: int | None) -> None:
    if category_id is None:
        return
    if kind != ListKind.ITEM_NAME:
        raise ValidationFailed([field_error("category_id", "Only item names have a category")])
    if db.get(Category, category_id) is None:
        raise ValidationFailed([field_error("category_id", "No such category")])


def _taken(db: Session, kind: ListKind, value: str, except_id: int | None = None) -> bool:
    query = select(ListValue.id).where(
        ListValue.kind == kind, func.lower(ListValue.value) == value.lower()
    )
    if except_id is not None:
        query = query.where(ListValue.id != except_id)
    return db.scalar(query) is not None


def create(db: Session, kind: ListKind, body: ListValueCreate) -> ListValue:
    _check_category(db, kind, body.category_id)
    if _taken(db, kind, body.value):
        raise Conflict(DUPLICATE)
    entry = ListValue(kind=kind, **body.model_dump())
    db.add(entry)
    return entry


def update(db: Session, entry: ListValue, body: ListValueUpdate) -> None:
    changes = body.model_dump(exclude_unset=True)
    for required in ("value", "is_active"):
        if required in changes and changes[required] is None:
            raise ValidationFailed([field_error(required, "Cannot be null")])
    if "category_id" in changes:
        _check_category(db, entry.kind, changes["category_id"])
    if "value" in changes and _taken(db, entry.kind, changes["value"], except_id=entry.id):
        raise Conflict(DUPLICATE)
    for name, value in changes.items():
        setattr(entry, name, value)


def unlisted(db: Session, kind: ListKind, limit: int = 200) -> list[UnlistedValue]:
    """Values in use (on items not deleted, or on departments) that match no
    active value of the list, most used first."""
    if kind == ListKind.HOSPITAL_COMPONENT:
        column: Any = Department.hospital_component
        query = select(column, func.count()).where(column.is_not(None))
    else:
        column = ITEM_COLUMNS[kind]
        query = select(column, func.count()).where(Item.deleted_at.is_(None), column.is_not(None))
    known = {_key(entry.value) for entry in values(db, kind)}
    counted: dict[str, int] = {}
    for value, count in db.execute(query.group_by(column)):
        if value.strip() and _key(value) not in known:
            counted[value] = count
    ranked = sorted(counted.items(), key=lambda pair: (-pair[1], pair[0].lower()))
    return [UnlistedValue(value=value, items=count) for value, count in ranked[:limit]]
