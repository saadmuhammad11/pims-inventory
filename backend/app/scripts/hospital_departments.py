"""The hospital's six departments (PIMS, 2026-12-02) and how the earlier
departments - wards, units and stores loaded from the hospital's files - map
onto them. Shared by merge_departments and the loaders.

An earlier department becomes a *unit* of one of the six: its places keep
their rooms and get the unit's name (`locations.unit`), its items are
transferred, and a store it ran stays a store (`stores`) of the new
department.
"""

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Department

# Code -> name. A department's name is also its hospital_component value.
DEPARTMENTS = {
    "D-IH": "Islamabad Hospital (Main)",
    "D-CH": "Children Hospital",
    "D-MCH": "Mother & Child Health (MCH)",
    "D-CC": "Cardiac Center",
    "D-BCC": "Burn Care Center (BCC)",
    "D-NBE": "New 200 Bedded Emergency",
}
BY_COMPONENT = {name: code for code, name in DEPARTMENTS.items()}
# Earlier departments with no hospital component: the campus stores. They
# are looked after from the main hospital; the Children Hospital Store has
# its component.
DEFAULT = "D-IH"

# A store's name where the earlier department's name does not read as one.
STORE_NAMES = {
    "D-IH-06": "Radiology Store",
    "D-IH-40": "Electromedical Engineering Store",
    "D-IH-45": "Islamabad Hospital Main Store",
    "D-IH-47": "Civil Store",
}

_SUFFIX = re.compile(r"\s*\((IH|CH|CC|MCH|BCC)\)\s*$")


def target(hospital_component: str | None) -> str:
    """The new department's code for an earlier department of this component."""
    return BY_COMPONENT.get(hospital_component or "", DEFAULT)


def unit_name(department_name: str) -> str:
    """'Pharmacy (IH)' -> 'Pharmacy': the hospital suffix says nothing once
    the unit sits inside that hospital's department."""
    return _SUFFIX.sub("", department_name).strip()


def ensure_departments(db: Session) -> tuple[dict[str, Department], dict[str, str]]:
    """The six departments by code, created (hospital_component = name) or
    switched back on when needed - never any other department. Returns them,
    and what was done to each one changed ("created" / "switched back on"),
    for a loader's report."""
    found: dict[str, Department] = {}
    changes: dict[str, str] = {}
    for code, name in DEPARTMENTS.items():
        department = db.scalar(select(Department).where(Department.code == code))
        if department is None:
            department = Department(code=code, name=name, hospital_component=name)
            db.add(department)
            changes[code] = "created"
        elif not department.is_active:
            department.is_active = True
            changes[code] = "switched back on"
        found[code] = department
    db.flush()
    return found, changes


def still_active(db: Session, old_codes: set[str]) -> list[str]:
    """Earlier departments of these codes that are still switched on: the
    database has not been merged yet (run merge_departments first), and a
    loader writing the six-department layout beside them would double the
    places."""
    old_codes = old_codes - set(DEPARTMENTS)
    if not old_codes:
        return []
    return sorted(
        db.scalars(
            select(Department.code).where(Department.code.in_(old_codes), Department.is_active)
        )
    )
