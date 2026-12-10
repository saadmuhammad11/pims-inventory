"""Share the items that have no location equally between departments.

The hospital's lists give no place for these items (700 exchange telephones,
a few plant items), so nothing says which department has which. The owner
asked (2026-12-10) for them to be divided between the departments, New 200
Bedded Emergency left out. Items are taken in asset-id order, each kind of
item dealt out in turn, and moved through services.lifecycle (one recorded
transfer each; they still have no location).

    python -m app.scripts.divide_unplaced_items --as <admin> [--apply]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.models import Department, Item, User
from app.models.enums import ItemStatus, Role
from app.services import lifecycle

DEPARTMENTS = ["D-IH", "D-CH", "D-MCH", "D-CC", "D-BCC"]
REASON = (
    "No location on the hospital's lists: divided equally between the five "
    "departments at the owner's instruction, 2026-12-10"
)


def divide(db: Session, admin: User) -> list[str]:
    targets = [
        db.scalars(select(Department).where(Department.code == code, Department.is_active)).one()
        for code in DEPARTMENTS
    ]
    items = db.scalars(
        select(Item)
        .where(
            Item.location_id.is_(None),
            Item.deleted_at.is_(None),
            Item.status != ItemStatus.DISPOSED,
        )
        .order_by(Item.name, Item.asset_id)
    ).all()
    counts: Counter[str] = Counter()
    for turn, item in enumerate(items):
        into = targets[turn % len(targets)]
        if item.department_id != into.id:
            lifecycle.request_transfer(db, item, into.id, None, REASON, admin)
            counts[f"{into.code} moved"] += 1
        counts[into.code] += 1
    db.flush()
    return [f"{key}: {n}" for key, n in sorted(counts.items())]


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
        print("\n".join(divide(db, admin)) or "Nothing to divide.")
        if args.apply:
            db.commit()
            print("Applied.")
        else:
            db.rollback()
            print("Dry run: nothing kept (add --apply).")


if __name__ == "__main__":
    main()
