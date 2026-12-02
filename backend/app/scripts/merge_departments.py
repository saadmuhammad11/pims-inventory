"""Merges the earlier departments into the hospital's six (PIMS, 2026-12-02).

    python -m app.scripts.merge_departments --as <admin>            # dry run
    python -m app.scripts.merge_departments --as <admin> --apply

For every active department that is not one of the six
(app/scripts/hospital_departments.py):

- its places move to the new department and get its name as their unit
  (a place that already has a unit keeps it);
- its items are transferred through services.lifecycle, one recorded
  transfer each, so every item's history says what happened;
- its people move (at most one active manager per department, as always -
  the run stops if two managers would meet);
- its stores belong to the new department from now on;
- it is switched off (never deleted): past transfers, requests and
  area-check rounds keep pointing at it, which is what happened then.

Everything goes through the ORM in one transaction, so it is in the activity
log, and a failure changes nothing. Re-running finds nothing left to move.
"""

import argparse
import sys
from collections import Counter, defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.models import Department, Item, ListValue, Location, Store, User
from app.models.enums import ItemStatus, ListKind, Role
from app.scripts import hospital_departments as six
from app.services import lifecycle

REASON = "Departments merged into the hospital's six (2026-12-02): {old} is now a unit of {new}"


class MergeError(Exception):
    pass


def _ensure_departments(db: Session, out: list[str]) -> dict[str, Department]:
    components = {
        v.value
        for v in db.scalars(
            select(ListValue).where(
                ListValue.kind == ListKind.HOSPITAL_COMPONENT, ListValue.is_active
            )
        )
    }
    found: dict[str, Department] = {}
    for code, name in six.DEPARTMENTS.items():
        if name not in components:
            raise MergeError(f"'{name}' is not an active value of the hospital_component list")
        department = db.scalar(select(Department).where(Department.code == code))
        if department is None:
            department = Department(code=code, name=name, hospital_component=name)
            db.add(department)
            out.append(f"Created department {code} {name}")
        elif not department.is_active:
            department.is_active = True
            out.append(f"Switched department {code} {name} back on")
        found[code] = department
    db.flush()
    return found


def merge(db: Session, admin: User) -> list[str]:
    out: list[str] = []
    new = _ensure_departments(db, out)
    new_ids = {d.id for d in new.values()}
    old = db.scalars(
        select(Department)
        .where(Department.is_active, Department.id.not_in(new_ids))
        .order_by(Department.code)
    ).all()
    counts: Counter[str] = Counter()

    # Managers first: the run stops before anything moves.
    managers: dict[str, list[str]] = defaultdict(list)
    for department in [*new.values(), *old]:
        code = (
            department.code
            if department.id in new_ids
            else six.target(department.hospital_component)
        )
        for user in db.scalars(
            select(User).where(
                User.department_id == department.id, User.role == Role.MANAGER, User.is_active
            )
        ):
            managers[code].append(user.username)
    clash = {code: names for code, names in managers.items() if len(names) > 1}
    if clash:
        raise MergeError(f"More than one active manager would share a department: {clash}")

    for department in old:
        code = six.target(department.hospital_component)
        into = new[code]
        unit = six.unit_name(department.name)
        reason = REASON.format(old=department.name, new=into.name)
        out.append(f"{department.code} {department.name} -> {code}, unit '{unit}'")

        for location in db.scalars(select(Location).where(Location.department_id == department.id)):
            location.department_id = into.id
            if location.unit is None:
                location.unit = unit
            counts["places"] += 1
        db.flush()  # a place clashing with one already there stops the run here

        items = db.scalars(
            select(Item).where(Item.department_id == department.id).order_by(Item.id)
        ).all()
        for item in items:
            if item.deleted_at is not None or item.status == ItemStatus.DISPOSED:
                # Read-only for everyone (lifecycle.ensure_mutable): stays where it was.
                counts["items left (deleted or disposed)"] += 1
                continue
            lifecycle.request_transfer(db, item, into.id, item.location_id, reason, admin)
            counts["items"] += 1

        for user in db.scalars(select(User).where(User.department_id == department.id)):
            user.department_id = into.id
            counts["people"] += 1

        for store in db.scalars(select(Store).where(Store.department_id == department.id)):
            store.department_id = into.id
            store.name = six.STORE_NAMES.get(store.code, store.name)
            counts["stores"] += 1

        department.is_active = False
        counts["departments switched off"] += 1
        db.flush()

    out.append("Totals: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--as", dest="admin", required=True, help="administrator's username")
    parser.add_argument("--apply", action="store_true", help="keep the changes")
    args = parser.parse_args()
    configure_logging()
    with get_sessionmaker()() as db:
        admin = db.scalar(select(User).where(User.username == args.admin, User.is_active))
        if admin is None or admin.role != Role.ADMIN:
            sys.exit(f"{args.admin} is not an active administrator")
        db.info["actor_id"] = admin.id
        try:
            lines = merge(db, admin)
        except MergeError as error:
            db.rollback()
            sys.exit(f"Stopped, nothing changed: {error}")
        print("\n".join(lines))
        if args.apply:
            db.commit()
            print("Applied.")
        else:
            db.rollback()
            print("Dry run: nothing kept (add --apply).")


if __name__ == "__main__":
    main()
