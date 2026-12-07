"""Applies a checked list of corrections to the inventory (2026-12-07).

    python -m app.scripts.apply_data_fixes --as <admin> --items - [--apply] < fixes.csv
    ... --stores FILE        # the store catalogue's list (with or without --items)

The hospital's lists were checked line by line against the loaded items
(both client zips, 2026-12-07). Each row of the fix list names one change and
the source line that proves it. Nothing here decides anything: it only
carries out the list, through the same services the app uses, so every
change is audited and status / place changes are recorded with their reason:

- set           a descriptive field (name, manufacturer, model, serial_number)
                or a custom field (`cf:<key>`; an empty value removes it) -
                services.items.update_item;
- move          a recorded transfer to a place (created when missing); the
                item keeps its owning department - services.lifecycle;
- status        a recorded status change - services.lifecycle;
- repair_open   a repair with the list's remark (the item goes under repair);
- repair_remove removes the item's open repairs logged from a wrong remark;
- delete        soft-deletes a unit loaded twice (the kept one is named);
- create        a unit the list names that was never loaded - items.create_item.

Every changed item gets one line in its notes: "Corrected 2026-12-07: <reason>
(<source>)". The store list (--stores) creates a store, adds, renames or
retires catalogue materials through services.stores.

Every row runs in its own savepoint: a row that fails is reported and the
rest carry on. Without --apply everything is rolled back (a dry run).
"""

import argparse
import csv
import io
import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.models import Category, Department, Item, Location, RepairLog, User
from app.models.enums import ItemStatus, PriceControl, Role
from app.models.stores import Store, StoreMaterial
from app.schemas.item import ItemCreate, ItemUpdate
from app.schemas.lifecycle import RepairCreate
from app.schemas.stores import StoreCreate, StoreMaterialCreate, StoreMaterialUpdate
from app.services import items as item_service
from app.services import lifecycle
from app.services import stores as store_service
from app.services.custom_fields import validate_custom_fields

NOTE_LIMIT = 5000
SEPARATOR = " / "
SET_FIELDS = {"name", "manufacturer", "model", "serial_number"}
STATUSES = {ItemStatus.IN_STORE, ItemStatus.IN_USE, ItemStatus.CONDEMNED}


class FixError(Exception):
    pass


@dataclass
class Result:
    done: Counter[str] = field(default_factory=Counter)
    failed: list[str] = field(default_factory=list)
    places_created: list[str] = field(default_factory=list)


def _place(db: Session, target: str, result: Result) -> Location:
    parts = [p.strip() for p in target.split(SEPARATOR)]
    if len(parts) < 5:
        raise FixError(f"place needs DEPT / block / unit / floor / room, got {target!r}")
    # A unit's own name may contain " / " ("Pediatric & Neonatal ICUs (PICU / NICU)").
    middle = SEPARATOR.join(parts[2:-2])
    code, block, unit, floor, room = (
        p or None for p in (parts[0], parts[1], middle, parts[-2], parts[-1])
    )
    department = db.scalar(select(Department).where(Department.code == code, Department.is_active))
    if department is None or not block or not floor:
        raise FixError(f"no active department {code!r}, or block/floor missing in {target!r}")
    found = db.scalar(
        select(Location).where(
            Location.department_id == department.id,
            Location.block == block,
            Location.unit.is_not_distinct_from(unit),
            Location.floor == floor,
            func.lower(Location.room).is_not_distinct_from(room.lower() if room else None),
        )
    )
    if found is not None:
        if not found.is_active:
            raise FixError(f"the place {target!r} is switched off")
        return found
    location = Location(department_id=department.id, block=block, unit=unit, floor=floor, room=room)
    db.add(location)
    db.flush()
    result.places_created.append(target)
    return location


def _item(db: Session, asset_id: str) -> Item:
    item = db.scalar(select(Item).where(Item.asset_id == asset_id.strip().upper()))
    if item is None or item.deleted_at is not None:
        raise FixError(f"no live item {asset_id!r}")
    return item


def _note(item: Item, reason: str, source: str) -> None:
    line = f"Corrected {clock.today().isoformat()}: {reason}"
    if source:
        line += f" ({source})"
    notes = f"{item.notes}\n{line}" if item.notes else line
    if len(notes) > NOTE_LIMIT:
        raise FixError("the item's notes would exceed 5000 characters")
    item.notes = notes


def _update(db: Session, item: Item, admin: User, **changes: Any) -> None:
    item_service.update_item(db, item, ItemUpdate(**changes), admin)


def _set(db: Session, item: Item, target: str, value: str, admin: User) -> None:
    value = value.strip()
    if target.startswith("cf:"):
        _set_custom_field(item, target.removeprefix("cf:"), value)
    elif target in SET_FIELDS:
        _update(db, item, admin, **{target: value or None})
    else:
        raise FixError(f"cannot set {target!r}")


def _set_custom_field(item: Item, key: str, value: str) -> None:
    """Checks the one value against its field and saves it. Not through
    update_item: that re-checks every compulsory field of the category, and
    the imported items predate those (the bulk import's own allowance) - a
    correction of one value must not wait for the rest."""
    if key not in {f.key for f in item.category.fields}:
        raise FixError(f"{item.category.code} has no field {key!r}")
    fields = dict(item.custom_fields or {})
    if value == "":
        fields.pop(key, None)
    else:
        typed: Any = json.loads(value) if _is_number(value) else value
        errors: list[dict[str, Any]] = []
        clean = validate_custom_fields(item.category, {key: typed}, errors)
        own = [e for e in errors if e["loc"][-1] == key]
        if own or key not in clean:
            raise FixError(f"{key}: {own[0]['msg'] if own else 'not accepted'}")
        fields[key] = clean[key]
    item.custom_fields = fields  # reassigned, so the audit log sees the change


def _is_number(value: str) -> bool:
    try:
        float(value)
    except ValueError:
        return False
    return True


def _open_repairs(db: Session, item: Item) -> list[RepairLog]:
    return list(
        db.scalars(
            select(RepairLog).where(
                RepairLog.item_id == item.id,
                RepairLog.closed_at.is_(None),
                RepairLog.deleted_at.is_(None),
            )
        )
    )


def _create(db: Session, target: str, value: str, admin: User, result: Result) -> Item:
    spec = json.loads(value)
    department = db.scalar(select(Department).where(Department.code == spec["department"]))
    category = db.scalar(select(Category).where(Category.code == spec["category"]))
    if department is None or category is None:
        raise FixError(f"unknown department or category in {value!r}")
    location = _place(db, target, result)
    body = ItemCreate(
        category_id=category.id,
        name=spec["name"],
        department_id=department.id,
        location_id=location.id,
        manufacturer=spec.get("manufacturer"),
        model=spec.get("model"),
        serial_number=spec.get("serial_number"),
        notes=spec.get("notes"),
        custom_fields=spec.get("custom_fields") or {},
        status=ItemStatus(spec.get("status") or ItemStatus.IN_USE),
    )
    item = item_service.create_item(db, body, admin)
    db.flush()
    return item


def apply_item_fix(db: Session, row: dict[str, str], admin: User, result: Result) -> str:
    action = row["action"].strip()
    target = (row.get("target") or "").strip()
    value = row.get("value") or ""
    reason = (row.get("reason") or "").strip()
    source = (row.get("source") or "").strip()
    if not reason:
        raise FixError("every row needs a reason")
    if action == "create":
        item = _create(db, target, value, admin, result)
        return f"created {item.asset_id}"
    item = _item(db, row["asset_id"])
    # Locks the item for the rest of the transaction - the order every write takes.
    lifecycle.ensure_mutable(item, viewer=admin)
    if action == "set":
        _set(db, item, target, value, admin)
    elif action == "move":
        location = _place(db, target, result)
        if location.id == item.location_id:
            return "already there"
        lifecycle.request_transfer(db, item, item.department_id, location.id, reason, admin)
    elif action == "status":
        status = ItemStatus(value.strip())
        if status not in STATUSES:
            raise FixError(f"status {status} is not allowed here")
        if item.status == status:
            return "already so"
        if item.status == ItemStatus.UNDER_REPAIR:
            raise FixError("the item is under repair: remove or close its repair first")
        lifecycle.request_status_change(db, item, status, reason, admin)
    elif action == "repair_open":
        if _open_repairs(db, item):
            return "already has an open repair"
        lifecycle.log_repair(
            db,
            item,
            RepairCreate(repair_date=clock.today(), issue=value.strip(), set_under_repair=True),
            admin,
        )
    elif action == "repair_remove":
        repairs = _open_repairs(db, item)
        if not repairs:
            return "no open repair"
        for repair in repairs:
            lifecycle.delete_repair(db, repair, admin)
    elif action == "delete":
        kept = _item(db, value)
        if kept.id == item.id:
            raise FixError("an item cannot be the duplicate of itself")
        lifecycle.ensure_mutable(kept, viewer=admin)
        _note(item, f"{reason} Loaded twice: the same unit is {kept.asset_id}", source)
        _note(kept, f"{item.asset_id} was the same unit loaded twice and was removed", source)
        lifecycle.delete_item(db, item)
        return f"deleted, kept {kept.asset_id}"
    else:
        raise FixError(f"unknown action {action!r}")
    _note(item, reason, source)
    return "done"


def _store(db: Session, code: str) -> Store:
    store = db.scalar(select(Store).where(Store.code == code))
    if store is None:
        raise FixError(f"no store {code!r}")
    return store


def _material(db: Session, store: Store, name: str) -> StoreMaterial:
    material = db.scalar(
        select(StoreMaterial).where(
            StoreMaterial.store_id == store.id,
            func.lower(StoreMaterial.name) == name.strip().lower(),
        )
    )
    if material is None:
        raise FixError(f"no material {name!r} in {store.code}")
    return material


def _with_note(notes: str | None, reason: str, source: str) -> str:
    line = f"Corrected {clock.today().isoformat()}: {reason}" + (f" ({source})" if source else "")
    text = f"{notes}\n{line}" if notes else line
    if len(text) > 2000:
        raise FixError("the material's notes would be too long")
    return text


def apply_store_fix(db: Session, row: dict[str, str], admin: User) -> str:
    action = row["action"].strip()
    code = row["store_code"].strip()
    name = (row.get("name") or "").strip()
    value = (row.get("value") or "").strip()
    reason = (row.get("reason") or "").strip()
    source = (row.get("source") or "").strip()
    if action == "store_create":
        if db.scalar(select(Store).where(Store.code == code)) is not None:
            return "already exists"
        department = db.scalar(select(Department).where(Department.code == value))
        if department is None:
            raise FixError(f"no department {value!r}")
        store_service.create_store(
            db, StoreCreate(code=code, name=name, department_id=department.id)
        )
        db.flush()
        return "store created"
    store = _store(db, code)
    if action == "mat_create":
        spec = json.loads(value)
        existing = db.scalar(
            select(StoreMaterial).where(
                StoreMaterial.store_id == store.id, func.lower(StoreMaterial.name) == name.lower()
            )
        )
        if existing is not None:
            return "already there"
        price = spec.get("price_control")
        store_service.create(
            db,
            admin,
            StoreMaterialCreate(
                store_id=store.id,
                name=name,
                code=spec.get("code"),
                material_type=spec.get("material_type"),
                material_group=spec.get("material_group"),
                unit=spec.get("unit"),
                price_control=PriceControl(price) if price else None,
                notes=spec.get("notes"),
            ),
        )
        db.flush()
        return "added"
    material = _material(db, store, name)
    if action == "mat_retire":
        if not material.is_active:
            return "already retired"
        body = StoreMaterialUpdate(
            is_active=False, notes=_with_note(material.notes, reason, source)
        )
    elif action == "mat_rename":
        body = StoreMaterialUpdate(name=value, notes=_with_note(material.notes, reason, source))
    else:
        raise FixError(f"unknown action {action!r}")
    store_service.update(db, admin, material, body)
    db.flush()
    return "done"


def run(db: Session, rows: list[dict[str, str]], apply_one: Any, result: Result) -> None:
    for number, row in enumerate(rows, start=2):
        name = row.get("asset_id") or row.get("name") or ""
        label = f"line {number} {row.get('action', '')} {name}"
        savepoint = db.begin_nested()
        try:
            outcome = apply_one(db, row)
            savepoint.commit()
            result.done[f"{row['action']}: {outcome}"] += 1
        except Exception as error:  # noqa: BLE001 - every failure is reported, the rest go on
            savepoint.rollback()
            detail = getattr(error, "errors", None) or error
            result.failed.append(f"{label}: {type(error).__name__}: {detail}")


def _read(path: str) -> list[dict[str, str]]:
    if path == "-":
        text = sys.stdin.read()
    else:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    return list(csv.DictReader(io.StringIO(text)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--as", dest="admin", required=True)
    parser.add_argument("--items", help="Item fix list (CSV; - for stdin)")
    parser.add_argument("--stores", help="Store fix list (CSV; - for stdin)")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.items and not args.stores:
        sys.exit("Give --items and/or --stores")
    configure_logging()
    with get_sessionmaker()() as db:
        admin = db.scalar(select(User).where(User.username == args.admin, User.is_active))
        if admin is None or admin.role != Role.ADMIN:
            sys.exit(f"{args.admin} is not an active administrator")
        db.info["actor_id"] = admin.id
        result = Result()
        if args.items:
            run(
                db,
                _read(args.items),
                lambda s, r: apply_item_fix(s, r, admin, result),
                result,
            )
        if args.stores:
            run(db, _read(args.stores), lambda s, r: apply_store_fix(s, r, admin), result)
        for key, count in sorted(result.done.items()):
            print(f"{count:5}  {key}")
        for place in result.places_created:
            print(f"place created: {place}")
        for failure in result.failed:
            print(f"FAILED {failure}")
        print(f"{sum(result.done.values())} rows done, {len(result.failed)} failed")
        if args.apply:
            db.commit()
            print(f"Applied at {datetime.now(UTC).isoformat(timespec='seconds')}.")
        else:
            db.rollback()
            print("Dry run: nothing kept (add --apply).")


if __name__ == "__main__":
    main()
