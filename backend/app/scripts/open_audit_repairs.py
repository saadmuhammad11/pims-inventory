"""Opens a repair record for every item the master workbook loaded as out of
order (status "under repair" from the audit, with no repair logged), so it
shows in Maintenance > Open repairs, on the item's Repairs tab and in the
downtime report.

    python -m app.scripts.open_audit_repairs --as <admin> [--apply]

The fault is the audit's own remark (the item's "Remarks (audit):" note),
dated today: the audit gives no date. Each item was in use before it broke,
so closing the repair returns it to "in use". Items that already have an
open repair are left alone, so running it again does nothing. Without
--apply nothing is saved.
"""

import argparse
import sys

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.models import Item, RepairLog, User
from app.models.enums import ItemStatus, Role
from app.schemas.lifecycle import RepairCreate
from app.services import lifecycle

REMARK = "Remarks (audit): "


def fault(item: Item) -> str:
    for line in (item.notes or "").splitlines():
        if line.startswith(REMARK):
            return f"From the master inventory audit: {line.removeprefix(REMARK)}"
    status = (item.custom_fields or {}).get("operational_status", "out of order")
    return f"From the master inventory audit: {status}"


def open_repairs(db: Session, user: User) -> list[Item]:
    items = list(
        db.scalars(
            select(Item)
            .where(
                Item.deleted_at.is_(None),
                Item.import_batch_id.is_not(None),
                Item.status == ItemStatus.UNDER_REPAIR,
                ~exists().where(
                    RepairLog.item_id == Item.id,
                    RepairLog.deleted_at.is_(None),
                    RepairLog.closed_at.is_(None),
                ),
            )
            .order_by(Item.asset_id)
        )
    )
    for item in items:
        repair = lifecycle.log_repair(
            db,
            item,
            RepairCreate(repair_date=clock.today(), issue=fault(item)[:2000]),
            user,
        )
        repair.previous_status = ItemStatus.IN_USE  # closing puts it back in service
    return items


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--as", dest="username", required=True, help="An administrator")
    parser.add_argument("--apply", action="store_true", help="Keep the result (default: dry run)")
    args = parser.parse_args()
    configure_logging()
    with get_sessionmaker()() as db:
        user = db.scalar(select(User).where(User.username == args.username, User.is_active))
        if user is None or user.role != Role.ADMIN:
            sys.exit(f"'{args.username}' is not an active administrator")
        db.info["actor_id"] = user.id
        items = open_repairs(db, user)
        for item in items:
            print(f"  {item.asset_id}  {item.name}: {fault(item)}")
        if args.apply:
            db.commit()
            print(f"Opened {len(items)} repairs.")
        else:
            db.rollback()
            print(f"Dry run - would open {len(items)} repairs.")


if __name__ == "__main__":
    main()
