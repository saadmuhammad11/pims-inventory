"""Seed data loader - run with `make seed`.

Idempotent: every row is matched on its natural key (username, department
code, category code, field key) and created only if missing. Existing rows -
including user passwords - are never modified, so it is safe to re-run.
"""

from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.session import get_sessionmaker
from app.models import Category, CategoryField, Department, Location, User
from app.models.enums import FieldType, Role
from app.schemas.auth import password_min_length
from app.services import area_checks

log = structlog.get_logger(__name__)

# (name, code, [(block, floor, room)]). Locations are PLACEHOLDERS, not the
# real PIMS layout - replace them through the admin UI.
DEPARTMENTS = [
    (
        "Radiology",
        "RAD",
        [("Block A", "Ground", "X-Ray Room 1"), ("Block A", "Ground", "CT Suite")],
    ),
    ("ICU", "ICU", [("Block B", "1", "Medical ICU"), ("Block B", "1", "Surgical ICU")]),
    ("Emergency", "ER", [("Block C", "Ground", "Triage"), ("Block C", "Ground", "Resus Bay")]),
    ("IT", "IT", [("Admin Block", "1", "Server Room"), ("Admin Block", "1", "IT Office")]),
    (
        "Administration",
        "ADM",
        [("Admin Block", "Ground", "Reception"), ("Admin Block", "2", "Accounts Office")],
    ),
    ("Cardiology", "CAR", [("Block D", "2", "Cath Lab"), ("Block D", "2", "CCU")]),
    ("Pathology", "PATH", [("Block E", "Ground", "Main Lab"), ("Block E", "Ground", "Blood Bank")]),
]

T, N, D, S = FieldType.TEXT, FieldType.NUMBER, FieldType.DATE, FieldType.SELECT


def field(
    key: str, label: str, field_type: FieldType = T, *, ai: bool = False, options: Any = None
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "field_type": field_type,
        "ai_extractable": ai,
        "options": options,
    }


# ai=True where a photo of the item or its label/rating plate can show the value.
CATEGORIES = [
    (
        "IT & Electronics",
        "ITE",
        "Computers, printers, displays, network and other electronic equipment",
        [
            field("processor", "Processor", ai=True),
            field("ram", "RAM (GB)", N, ai=True),
            field("storage", "Storage", ai=True),
            field("os", "Operating system"),
            field("mac_address", "MAC address", ai=True),
            field("ip_address", "IP address"),
            field("screen_size", "Screen size (inches)", N, ai=True),
        ],
    ),
    (
        "Medical Equipment",
        "MED",
        "Diagnostic, therapeutic and life-support equipment",
        [
            field(
                "criticality",
                "Criticality",
                S,
                options=["life-support", "high", "medium", "low"],
            ),
            field("last_calibration_date", "Last calibration date", D, ai=True),
            field("next_calibration_due", "Next calibration due", D, ai=True),
            field("calibration_agency", "Calibration agency"),
            field("amc_vendor", "AMC/CMC vendor"),
            field("amc_expiry", "AMC expiry", D),
        ],
    ),
    (
        "Furniture",
        "FUR",
        "Beds, chairs, desks, cabinets and other furniture",
        [
            field("material", "Material", ai=True),
            field("dimensions", "Dimensions"),
            field("colour", "Colour", ai=True),
        ],
    ),
    (
        "Electrical",
        "ELE",
        "Generators, UPS units, stabilisers and other electrical equipment",
        [
            field("power_rating", "Power rating", ai=True),
            field("voltage", "Voltage", ai=True),
            field("phase", "Phase", S, ai=True, options=["single", "three"]),
        ],
    ),
    (
        "HVAC",
        "HVC",
        "Air conditioners, chillers and ventilation equipment",
        [
            field("capacity_tons", "Capacity (tons)", N, ai=True),
            field("refrigerant_type", "Refrigerant type", ai=True),
            field("last_service_date", "Last service date", D),
            field("next_service_due", "Next service due", D),
        ],
    ),
    (
        "Vehicles",
        "VEH",
        "Ambulances and other hospital vehicles",
        [
            field("registration_number", "Registration number", ai=True),
            field("chassis_number", "Chassis number"),
            field("engine_number", "Engine number"),
            field(
                "fuel_type",
                "Fuel type",
                S,
                options=["petrol", "diesel", "cng", "hybrid", "electric"],
            ),
            field("odometer", "Odometer (km)", N),
        ],
    ),
]


def seed_departments(db: Session) -> dict[str, Department]:
    departments: dict[str, Department] = {}
    for name, code, locations in DEPARTMENTS:
        department = db.scalar(select(Department).where(Department.code == code))
        if department is None:
            department = Department(name=name, code=code)
            db.add(department)
            db.flush()
        departments[code] = department

        for block, floor, room in locations:
            exists = db.scalar(
                select(Location.id).where(
                    Location.department_id == department.id,
                    Location.block == block,
                    Location.floor == floor,
                    Location.room == room,
                )
            )
            if exists is None:
                db.add(Location(department_id=department.id, block=block, floor=floor, room=room))
    return departments


def seed_categories(db: Session) -> None:
    for name, code, description, fields in CATEGORIES:
        category = db.scalar(select(Category).where(Category.code == code))
        if category is None:
            category = Category(name=name, code=code, description=description)
            db.add(category)
            db.flush()

        existing_keys = set(
            db.scalars(select(CategoryField.key).where(CategoryField.category_id == category.id))
        )
        for order, spec in enumerate(fields, start=1):
            if spec["key"] not in existing_keys:
                db.add(CategoryField(category_id=category.id, display_order=order * 10, **spec))


# The password of every account the seed scripts create in development.
DEV_PASSWORD = "1234"


def seed_users(db: Session, settings: Settings, departments: dict[str, Department]) -> None:
    users = [
        (settings.seed_admin_username, settings.seed_admin_password, "System Administrator",
         Role.ADMIN, "ADM"),
        (settings.seed_staff1_username, settings.seed_staff1_password, "Staff User One",
         Role.STAFF, "RAD"),
        (settings.seed_staff2_username, settings.seed_staff2_password, "Staff User Two",
         Role.STAFF, "ICU"),
    ]  # fmt: skip
    for username, password, full_name, role, department_code in users:
        if username and settings.app_env == "development":
            # While the system is being built every new account gets the same
            # short password; production takes it from SEED_*_PASSWORD.
            password = DEV_PASSWORD
        if not username or not password:
            log.warning("seed_user_skipped", role=role.value, reason="SEED_* not set in .env")
            continue
        username = username.strip().lower()
        if db.scalar(select(User.id).where(User.username == username)) is not None:
            continue
        if len(password) < password_min_length():
            raise SystemExit(
                f"Seed password for {username!r} must be at least "
                f"{password_min_length()} characters"
            )
        db.add(
            User(
                full_name=full_name,
                username=username,
                password_hash=hash_password(password),
                role=role,
                department_id=departments[department_code].id,
            )
        )
        log.info("seed_user_created", username=username, role=role.value)


def seed(db: Session, settings: Settings) -> None:
    departments = seed_departments(db)
    seed_categories(db)
    seed_users(db, settings, departments)
    area_checks.ensure_defaults(db)


def main() -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    with get_sessionmaker()() as db:
        seed(db, settings)
        db.commit()
    log.info("seed_complete")


if __name__ == "__main__":
    main()
