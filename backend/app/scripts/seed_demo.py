"""Demonstration data: a manager and two staff for every department, and a
realistic inventory for each, with repairs, due dates and a few requests
waiting for approval.

Run inside the backend container:

    DEMO_PASSWORD='<password for every demo account>' python -m app.scripts.seed_demo

- Accounts are `<department code>.manager`, `.staff1`, `.staff2` (lower case),
  e.g. `rad.manager`. Existing users are never changed.
- Items are created through the same service as the Add Item form, as the
  department's own staff, so asset ids, history and the audit trail are real.
- Safe to re-run: accounts are matched by username, and the inventory is added
  only once (it is recognised by `DEMO_NOTE`).
- This is sample data. Do not run it on a system that already holds the
  hospital's real register unless you want sample items mixed into it.
"""

import os
import random
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.history import allow_backdating
from app.db.session import get_sessionmaker
from app.models import Category, Department, Item, Location, StatusHistory, User
from app.models.enums import ItemStatus, Role
from app.schemas.auth import password_min_length
from app.schemas.item import ItemCreate
from app.schemas.lifecycle import RepairCreate
from app.scripts.seed import DEV_PASSWORD
from app.services import alerts as alert_service
from app.services import condition_ratings, lifecycle
from app.services import items as item_service

log = structlog.get_logger(__name__)

DEMO_NOTE = "Sample record (demonstration data)"

# First names for the demo accounts, by department code.
PEOPLE = {
    "RAD": ("Dr Ayesha Khan", "Bilal Ahmed", "Sana Tariq"),
    "ICU": ("Dr Imran Qureshi", "Nadia Hussain", "Usman Ali"),
    "ER": ("Dr Farah Siddiqui", "Hamza Raza", "Maryam Iqbal"),
    "IT": ("Kamran Sheikh", "Zainab Malik", "Faisal Mehmood"),
    "ADM": ("Rubina Aslam", "Tahir Javed", "Hina Shah"),
    "CAR": ("Dr Salman Butt", "Rabia Anwar", "Adnan Yousaf"),
    "PATH": ("Dr Uzma Farooq", "Waqas Latif", "Amna Riaz"),
}

# (category code, name, manufacturer, model, cost in PKR)
MED, ITE, FUR, ELE, HVC, VEH = "MED", "ITE", "FUR", "ELE", "HVC", "VEH"
COMMON = [
    (ITE, "Desktop computer", "Dell", "OptiPlex 7010", 185_000),
    (ITE, "Laser printer", "HP", "LaserJet Pro M404", 95_000),
    (FUR, "Office chair", "Interwood", "Ergo 200", 28_000),
    (FUR, "Filing cabinet", "Master", "MC-4D", 42_000),
    (HVC, "Split air conditioner", "Gree", "GS-18 Fairy", 210_000),
    (ELE, "UPS 3 kVA", "APC", "Smart-UPS 3000", 320_000),
]
CATALOGUE = {
    "RAD": [
        (MED, "Digital X-ray system", "Siemens", "Multix Impact", 28_500_000),
        (MED, "CT scanner", "GE", "Revolution ACT", 96_000_000),
        (MED, "Ultrasound machine", "GE", "Logiq P9", 9_800_000),
        (MED, "Mobile X-ray unit", "Shimadzu", "MobileArt Evolution", 14_200_000),
        (MED, "Lead apron rack", "Infab", "LAR-10", 85_000),
        (ITE, "PACS workstation", "Dell", "Precision 5820", 640_000),
        (ITE, "Diagnostic monitor", "Barco", "Coronis 5MP", 1_450_000),
    ],
    "ICU": [
        (MED, "Ventilator", "Hamilton", "C3", 6_400_000),
        (MED, "Ventilator", "Draeger", "Evita V300", 7_100_000),
        (MED, "Patient monitor", "Philips", "IntelliVue MX450", 1_250_000),
        (MED, "Infusion pump", "B. Braun", "Infusomat Space", 310_000),
        (MED, "Syringe pump", "B. Braun", "Perfusor Space", 240_000),
        (MED, "Defibrillator", "Zoll", "R Series", 1_850_000),
        (FUR, "ICU bed", "Paramount", "PB-900 Electric", 780_000),
    ],
    "ER": [
        (MED, "Defibrillator", "Philips", "HeartStart XL+", 1_600_000),
        (MED, "Patient monitor", "Mindray", "BeneVision N12", 980_000),
        (MED, "ECG machine", "GE", "MAC 2000", 720_000),
        (MED, "Suction machine", "Medela", "Basic 30", 260_000),
        (MED, "Pulse oximeter", "Nellcor", "PM10N", 95_000),
        (FUR, "Emergency stretcher", "Stryker", "Prime Series", 540_000),
        (VEH, "Ambulance", "Toyota", "HiAce", 9_500_000),
    ],
    "IT": [
        (ITE, "Rack server", "Dell", "PowerEdge R750", 3_200_000),
        (ITE, "Network switch", "Cisco", "Catalyst 9300", 1_150_000),
        (ITE, "Firewall", "Fortinet", "FortiGate 100F", 890_000),
        (ITE, "Laptop", "Lenovo", "ThinkPad E14", 245_000),
        (ITE, "Wireless access point", "Ubiquiti", "UniFi U6 Pro", 62_000),
        (ELE, "UPS 10 kVA", "APC", "Smart-UPS SRT 10000", 1_450_000),
        (HVC, "Precision air conditioner", "Vertiv", "Liebert PEX", 2_300_000),
    ],
    "ADM": [
        (ITE, "Multifunction copier", "Canon", "imageRUNNER 2630", 520_000),
        (ITE, "Laptop", "HP", "ProBook 450 G9", 235_000),
        (FUR, "Executive desk", "Interwood", "Crown 180", 96_000),
        (FUR, "Conference table", "Interwood", "Summit 12", 310_000),
        (ELE, "Diesel generator 100 kVA", "Cummins", "C110D5", 6_800_000),
        (ELE, "Voltage stabiliser", "Homage", "HVS-5000", 68_000),
        (VEH, "Staff van", "Suzuki", "Every", 3_200_000),
    ],
    "CAR": [
        (MED, "Echocardiography machine", "Philips", "EPIQ CVx", 21_000_000),
        (MED, "ECG machine", "Schiller", "Cardiovit AT-102", 680_000),
        (MED, "Treadmill stress system", "GE", "CASE", 4_900_000),
        (MED, "Holter monitor", "Mortara", "H3+", 420_000),
        (MED, "Defibrillator", "Zoll", "R Series", 1_850_000),
        (MED, "Patient monitor", "Philips", "IntelliVue MX550", 1_600_000),
        (HVC, "Chiller unit", "Carrier", "30XA", 12_500_000),
    ],
    "PATH": [
        (MED, "Haematology analyser", "Sysmex", "XN-1000", 8_700_000),
        (MED, "Chemistry analyser", "Roche", "cobas c 311", 11_400_000),
        (MED, "Centrifuge", "Eppendorf", "5810 R", 1_350_000),
        (MED, "Microscope", "Olympus", "CX23", 310_000),
        (MED, "Blood bank refrigerator", "Haier", "HXC-608", 1_900_000),
        (MED, "Biosafety cabinet", "Esco", "Airstream AC2", 1_650_000),
        (ITE, "Label printer", "Zebra", "ZD421", 88_000),
    ],
}
ISSUES = [
    ("Display fault", "Display panel replaced and tested"),
    ("Does not power on", "Power supply board replaced"),
    ("Battery not holding charge", "Battery pack replaced"),
    ("Intermittent alarm", "Sensor cable replaced, recalibrated"),
    ("Noisy fan / overheating", "Fan cleaned and replaced"),
    ("Paper jam and feed error", "Feed rollers replaced"),
    ("Leaking / not cooling", "Gas refilled, leak sealed"),
    ("Wheel / caster broken", "Casters replaced"),
]
VENDORS = [
    "Biomed Services Islamabad",
    "Medequips Pvt Ltd",
    "TechCare Engineers",
    "In-house workshop",
]
SUPPLIERS = ["Al-Hamd Enterprises", "Medisys Pakistan", "Hospital Supply Corporation", "IT Vision"]


def _user(
    db: Session, username: str, name: str, role: Role, department: Department, pw: str
) -> User:
    user = db.scalar(select(User).where(func.lower(User.username) == username))
    if user is None:
        user = User(
            full_name=name,
            username=username,
            password_hash=pw,
            role=role,
            department_id=department.id,
        )
        db.add(user)
        db.flush()
        log.info("demo_user_created", username=username, role=role.value)
    return user


def seed_people(db: Session, password: str) -> dict[int, tuple[User, list[User]]]:
    """department id -> (manager, [staff]). A department that already has a
    manager keeps them."""
    hashed = hash_password(password)
    teams: dict[int, tuple[User, list[User]]] = {}
    for department in db.scalars(
        select(Department).where(Department.is_active).order_by(Department.id)
    ):
        code = department.code.lower()
        names = PEOPLE.get(
            department.code, (f"{department.name} Manager", "Staff One", "Staff Two")
        )
        manager = db.scalar(
            select(User).where(
                User.role == Role.MANAGER, User.is_active, User.department_id == department.id
            )
        ) or _user(db, f"{code}.manager", names[0], Role.MANAGER, department, hashed)
        staff = [
            _user(db, f"{code}.staff{n}", names[n], Role.STAFF, department, hashed) for n in (1, 2)
        ]
        teams[department.id] = (manager, staff)
    return teams


def _custom(code: str, rng: random.Random, today: date) -> dict[str, object]:
    day = lambda low, high: str(today + timedelta(days=rng.randint(low, high)))  # noqa: E731
    if code == MED:
        values: dict[str, object] = {
            "criticality": rng.choice(["life-support", "high", "medium", "low"])
        }
        if rng.random() < 0.75:
            values["last_calibration_date"] = day(-340, -30)
            values["next_calibration_due"] = day(-12, 200)
            values["calibration_agency"] = "PSQCA accredited lab"
        if rng.random() < 0.45:
            values["amc_vendor"] = rng.choice(VENDORS[:3])
            values["amc_expiry"] = day(-20, 300)
        return values
    if code == ITE:
        return {
            "ram": rng.choice([8, 16, 32]),
            "os": rng.choice(["Windows 11 Pro", "Ubuntu 24.04"]),
        }
    if code == FUR:
        return {
            "material": rng.choice(["Steel", "Wood", "Steel and fabric"]),
            "colour": rng.choice(["Grey", "Black", "Beige"]),
        }
    if code == ELE:
        return {"voltage": "220 V", "phase": rng.choice(["single", "three"])}
    if code == HVC:
        return {
            "capacity_tons": rng.choice([1.5, 2, 4]),
            "last_service_date": day(-200, -20),
            "next_service_due": day(-10, 150),
        }
    if code == VEH:
        return {
            "fuel_type": rng.choice(["petrol", "diesel"]),
            "odometer": rng.randint(18_000, 140_000),
        }
    return {}


def seed_inventory(db: Session, teams: dict[int, tuple[User, list[User]]], admin: User) -> int:
    if db.scalar(select(func.count()).select_from(Item).where(Item.notes == DEMO_NOTE)):
        log.info("demo_inventory_already_present")
        return 0
    rng = random.Random(2026)
    today = clock.today()
    categories = {c.code: c for c in db.scalars(select(Category).where(Category.is_active))}
    created = 0
    for department in db.scalars(
        select(Department).where(Department.is_active).order_by(Department.id)
    ):
        manager, staff = teams[department.id]
        places = list(
            db.scalars(
                select(Location).where(Location.department_id == department.id, Location.is_active)
            )
        )
        rows = [*CATALOGUE.get(department.code, []), *COMMON]
        # Wards hold several of the same thing: repeat some lines.
        rows += [row for row in rows[:6] for _ in range(rng.randint(0, 2))]
        for index, (code, name, maker, model, cost) in enumerate(rows):
            if code not in categories:
                continue
            author = staff[index % len(staff)]
            db.info["actor_id"] = author.id  # for the audit trail
            age_days = rng.randint(40, 1700)
            bought = today - timedelta(days=age_days + rng.randint(5, 60))
            rated = rng.random() > 0.08
            condition = (
                max(1, min(10, round(rng.gauss(8.6 - age_days / 420, 1.5)))) if rated else None
            )
            warranty = bought + timedelta(days=365 * rng.choice([1, 2, 3]))
            if rng.random() < 0.12:  # a few about to lapse, so the dashboard has something to show
                warranty = today + timedelta(days=rng.randint(-25, 45))
            item = item_service.create_item(
                db,
                ItemCreate(
                    category_id=categories[code].id,
                    name=name,
                    department_id=department.id,
                    location_id=rng.choice(places).id if places else None,
                    manufacturer=maker,
                    model=model,
                    serial_number=f"{maker[:3].upper()}{rng.randint(100000, 999999)}",
                    # Rated by an expert below - staff do not rate condition.
                    manufacture_date=(bought - timedelta(days=rng.randint(30, 300))).replace(day=1),
                    purchase_date=bought,
                    purchase_cost=Decimal(cost),
                    supplier=rng.choice(SUPPLIERS),
                    warranty_expiry=warranty,
                    custodian_name=rng.choice([manager.full_name, *(s.full_name for s in staff)]),
                    custom_fields=_custom(code, rng, today),
                    notes=DEMO_NOTE,
                ),
                author,
            )
            db.flush()
            if condition is not None:
                # Condition is rated by category experts; the demo has none, so
                # the administrator rates it (fulfilling the item's request).
                condition_ratings.rate_item(db, item, admin, condition, None)
            # Registered some time ago, not all this afternoon.
            registered = datetime.now(UTC) - timedelta(days=min(age_days, rng.randint(3, 400)))
            item.created_at = registered
            allow_backdating(db)
            for row in db.scalars(select(StatusHistory).where(StatusHistory.item_id == item.id)):
                row.changed_at = registered
            db.flush()
            created += 1

            # Repairs: older and worse items break more.
            chance = 0.18 + (0.35 if (condition or 7) <= 5 else 0) + min(age_days / 4000, 0.25)
            repairs = sum(rng.random() < chance for _ in range(4))
            for number in range(repairs):
                issue, action = rng.choice(ISSUES)
                still_open = number == repairs - 1 and rng.random() < 0.18
                lifecycle.log_repair(
                    db,
                    item,
                    RepairCreate(
                        repair_date=today - timedelta(days=rng.randint(2, 330)),
                        issue=issue,
                        action_taken=None if still_open else action,
                        technician=rng.choice(VENDORS),
                        cost=None if still_open else Decimal(rng.randint(4, 90) * 1000),
                        downtime_days=None if still_open else rng.randint(1, 14),
                        set_under_repair=still_open,
                        completed=not still_open,
                    ),
                    author,
                )
            db.flush()

            # A spread of statuses, and some requests left waiting for the manager.
            roll = rng.random()
            if item.status == ItemStatus.IN_USE and roll < 0.09:
                lifecycle.request_status_change(
                    db, item, ItemStatus.IN_STORE, "Spare unit kept in store", author
                )
            elif item.status == ItemStatus.IN_USE and (condition or 9) <= 3 and roll < 0.7:
                db.info["actor_id"] = manager.id
                lifecycle.request_status_change(
                    db, item, ItemStatus.CONDEMNED, "Beyond economical repair", manager
                )
                if rng.random() < 0.35:
                    db.info["actor_id"] = admin.id
                    lifecycle.request_status_change(
                        db, item, ItemStatus.DISPOSED, "Auctioned as scrap", admin
                    )
            elif item.status == ItemStatus.IN_USE and (condition or 9) <= 5 and roll < 0.45:
                lifecycle.request_status_change(
                    db,
                    item,
                    ItemStatus.CONDEMNED,
                    "Repeated faults; parts no longer available",
                    author,
                )  # staff: waits for the manager
            db.flush()
    db.info.pop("actor_id", None)
    return created


def main() -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    password = os.environ.get("DEMO_PASSWORD", "")
    if settings.app_env == "development":
        password = DEV_PASSWORD  # every account is created with it in development
    if len(password) < password_min_length():
        sys.exit("Set DEMO_PASSWORD (at least 8 characters): the password for every demo account.")
    with get_sessionmaker()() as db:
        admin = db.scalar(
            select(User).where(User.role == Role.ADMIN, User.is_active).order_by(User.id)
        )
        if admin is None:
            sys.exit("No active administrator: run the normal seed first.")
        teams = seed_people(db, password)
        created = seed_inventory(db, teams, admin)
        db.commit()
        raised = alert_service.check(db)
        db.commit()
        log.info(
            "demo_seed_complete", items=created, departments=len(teams), alerts=len(raised.created)
        )
        lines = [
            f"Departments: {len(teams)}  items added: {created}  alerts: {len(raised.created)}"
        ]
        for manager, staff in teams.values():
            people = ", ".join(member.username for member in staff)
            lines.append(f"  {manager.department.name:<16} {manager.username:<14} {people}")
        sys.stdout.write("\n".join(lines) + "\n")  # a command-line summary, not a log


if __name__ == "__main__":
    main()
