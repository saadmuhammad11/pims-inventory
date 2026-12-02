"""Gives a place to the department-register items that have none (2026-12-02).

    python -m app.scripts.place_register_items --as <admin>            # dry run
    python -m app.scripts.place_register_items --as <admin> --apply

The registers name the ward of every row ("Surgical ICU", "Endoscopy", ...)
but often a room the system did not know ("HALL"), so 444 items were saved
with no location. The ward is not a guess - the register says it - so each
item goes to its ward's place: the existing one of that name in the unit,
or a new one (the unit's block, floor "Not recorded", the ward as the room).
Items move by an ordinary recorded transfer (services.lifecycle), keeping
their department. Items whose notes name no register ward are left alone.
"""

import argparse
import re
import sys
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.models import Department, Item, Location, User
from app.models.enums import ItemStatus, Role
from app.services import lifecycle
from app.services.exports import FLOOR_NOT_RECORDED

# The register's name for a ward -> (department code, unit, block). The
# units are those load_department_registers puts each block in.
_ICU = ("D-IH", "Intensive Care Units (MICU, SICU, Liver ICU)", "Main Hospital Building")
WARDS = {
    "Surgical ICU": _ICU,
    "Medical ICU": _ICU,
    "Long Term Ventilation Unit (LTVU)": _ICU,
    "Endoscopy": ("D-IH", "Endoscopy", "Main Hospital Building"),
    "Physiotherapy OPD": ("D-IH", "Physiotherapy", "Main Hospital Building"),
    "Ophthalmology OPD": ("D-IH", "Ophthalmology", "Main Hospital Building"),
    "Maxillofacial OPD": ("D-IH", "Maxillofacial And Neuro Surgical", "Main Hospital Building"),
    "EEG OPD": ("D-IH", "NCS EEG", "Main Hospital Building"),
    "Dialysis Unit": ("D-IH", "Dialysis Center & Nephrology", "Main Hospital Building"),
    "Cardiac OT": ("D-CC", "Operation Theater", "Cardiac Center Building"),
    "Cardiac ER": ("D-CC", "Emergency", "Cardiac Center Building"),
    "CCU": ("D-CC", "Cardiac Surgery & Cardiology Wards", "Cardiac Center Building"),
    "Cardiac PFF": ("D-CC", "Cardiac Surgery & Cardiology Wards", "Cardiac Center Building"),
    "Cardiac General Ward / Surgery": (
        "D-CC", "Cardiac Surgery & Cardiology Wards", "Cardiac Center Building"),
    "Cardiac ICU": ("D-CC", "Cardiac Surgery & Cardiology Wards", "Cardiac Center Building"),
    "Angio Pre-Cath Lab": ("D-CC", "Angiography & Cath Labs", "Cardiac Center Building"),
    "EP Lab": ("D-CC", "Angiography & Cath Labs", "Cardiac Center Building"),
    "New Nursery MCH / CH Extension": (
        "D-MCH", "MCH Nursery & Kangaroo Mother Care (KMC)", "MCH Building"),
}  # fmt: skip
WARD_IN_NOTES = re.compile(r"^From the [^,]*(?:register|equipment list)[^,]*, (.+?) \(sheet ")
REASON = "Placed at the ward the department register names: {ward}"


def ward_of(notes: str | None) -> str | None:
    match = WARD_IN_NOTES.match(notes or "")
    return match[1] if match else None


def _place(db: Session, department: Department, ward: str) -> tuple[Location, bool]:
    _, unit, block = WARDS[ward]
    found = db.scalar(
        select(Location).where(
            Location.department_id == department.id,
            Location.unit == unit,
            func.lower(Location.room) == ward.lower(),
        )
    )
    if found is not None:
        if not found.is_active:
            found.is_active = True
        return found, False
    location = Location(
        department_id=department.id, block=block, unit=unit, floor=FLOOR_NOT_RECORDED, room=ward
    )
    db.add(location)
    db.flush()
    return location, True


def place(db: Session, admin: User) -> list[str]:
    counts: Counter[str] = Counter()
    unknown: Counter[str] = Counter()
    places: dict[str, Location] = {}
    items = db.scalars(
        select(Item)
        .where(
            Item.location_id.is_(None),
            Item.deleted_at.is_(None),
            Item.status != ItemStatus.DISPOSED,
            Item.import_batch_id.is_not(None),
        )
        .order_by(Item.id)
    ).all()
    for item in items:
        ward = ward_of(item.notes)
        if ward is None:
            continue
        if ward not in WARDS:
            unknown[ward] += 1
            continue
        code = WARDS[ward][0]
        department = db.scalar(select(Department).where(Department.code == code))
        if department is None or department.id != item.department_id:
            unknown[f"{ward} (item not in {code})"] += 1
            continue
        if ward not in places:
            places[ward], created = _place(db, department, ward)
            if created:
                counts["places created"] += 1
        lifecycle.request_transfer(
            db, item, item.department_id, places[ward].id, REASON.format(ward=ward), admin
        )
        counts[f"placed: {ward}"] += 1
    lines = [f"{k}: {v}" for k, v in sorted(counts.items())]
    lines += [f"NOT placed (unknown ward) {k}: {v}" for k, v in sorted(unknown.items())]
    lines.append(f"Items placed: {sum(v for k, v in counts.items() if k.startswith('placed'))}")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--as", dest="admin", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    configure_logging()
    with get_sessionmaker()() as db:
        admin = db.scalar(select(User).where(User.username == args.admin, User.is_active))
        if admin is None or admin.role != Role.ADMIN:
            sys.exit(f"{args.admin} is not an active administrator")
        db.info["actor_id"] = admin.id
        print("\n".join(place(db, admin)))
        if args.apply:
            db.commit()
            print("Applied.")
        else:
            db.rollback()
            print("Dry run: nothing kept (add --apply).")


if __name__ == "__main__":
    main()
