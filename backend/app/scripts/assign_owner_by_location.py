"""Give items to the department whose place they sit in.

The engineering lists were loaded with Islamabad Hospital (Main) owning every
item, wherever it stands. This hands each item at another department's place
to that department, through services.lifecycle (one recorded transfer each,
location unchanged), so its history says what happened.

Deleted and disposed items are left alone (read-only for everyone).

    python -m app.scripts.assign_owner_by_location --as <admin> [--from D-IH] [--apply]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.models import Department, Item, Location, User
from app.models.enums import ItemStatus, Role
from app.services import lifecycle

REASON = "Owned by the department where it is placed ({new}); loaded under {old}"


def assign(db: Session, admin: User, from_code: str) -> list[str]:
    source = db.scalar(select(Department).where(Department.code == from_code))
    if source is None:
        raise SystemExit(f"No department {from_code}")
    rows = db.execute(
        select(Item, Department)
        .join(Location, Location.id == Item.location_id)
        .join(Department, Department.id == Location.department_id)
        .where(
            Item.department_id == source.id,
            Item.deleted_at.is_(None),
            Department.id != source.id,
            Department.is_active,
        )
        .order_by(Department.code, Item.id)
    ).all()
    counts: Counter[str] = Counter()
    for item, into in rows:
        if item.status == ItemStatus.DISPOSED:
            counts[f"{into.code} left (disposed)"] += 1
            continue
        reason = REASON.format(new=into.name, old=source.name)
        lifecycle.request_transfer(db, item, into.id, item.location_id, reason, admin)
        counts[into.code] += 1
    db.flush()
    return [f"{code}: {n} items" for code, n in sorted(counts.items())]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--as", dest="admin", required=True, help="administrator's username")
    parser.add_argument("--from", dest="source", default="D-IH", help="current owner's code")
    parser.add_argument("--apply", action="store_true", help="keep the changes")
    args = parser.parse_args()
    configure_logging()
    with get_sessionmaker()() as db:
        admin = db.scalar(select(User).where(User.username == args.admin, User.is_active))
        if admin is None or admin.role != Role.ADMIN:
            sys.exit(f"{args.admin} is not an active administrator")
        db.info["actor_id"] = admin.id
        lines = assign(db, admin, args.source)
        print("\n".join(lines) or "Nothing to move.")
        if args.apply:
            db.commit()
            print("Applied.")
        else:
            db.rollback()
            print("Dry run: nothing kept (add --apply).")


if __name__ == "__main__":
    main()
