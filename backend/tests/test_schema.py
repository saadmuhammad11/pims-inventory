"""Database-level guarantees that the application relies on."""

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Category, CategoryField, Department, Item, User
from app.models.enums import FieldType
from app.scripts.seed import CATEGORIES, DEPARTMENTS, seed


@pytest.fixture
def item_factory(db: Session, staff: User, department: Department):
    category = Category(name="IT & Electronics", code="ITE")
    db.add(category)
    db.commit()
    counter = iter(range(1, 100))

    def make(**kwargs: object) -> Item:
        item = Item(
            asset_id=f"PIMS-ITE-{next(counter):06d}",
            name="Monitor",
            category_id=category.id,
            department_id=department.id,
            created_by_id=staff.id,
            **kwargs,
        )
        db.add(item)
        return item

    return make


def test_models_and_migrations_are_in_sync(engine: object) -> None:
    command.check(Config("alembic.ini"))  # raises if autogenerate would emit changes


@pytest.mark.parametrize("rating", [0, 11])
def test_condition_rating_must_be_1_to_10(db: Session, item_factory, rating: int) -> None:
    item_factory(condition_rating=rating)
    with pytest.raises(IntegrityError, match="condition_rating_range"):
        db.commit()


def test_select_fields_need_options_and_others_must_not_have_them(db: Session) -> None:
    category = Category(name="Vehicles", code="VEH")
    db.add(category)
    db.commit()
    db.add(
        CategoryField(
            category_id=category.id, key="fuel", label="Fuel", field_type=FieldType.SELECT
        )
    )
    with pytest.raises(IntegrityError, match="options_only_for_select"):
        db.commit()


def test_seed_is_complete_and_idempotent(db: Session) -> None:
    settings = get_settings().model_copy(
        update={
            "seed_admin_username": "Admin",
            "seed_admin_password": "seed-admin-password",
            "seed_staff1_username": "staff1",
            "seed_staff1_password": "seed-staff1-password",
            "seed_staff2_username": "staff2",
            "seed_staff2_password": "seed-staff2-password",
        }
    )

    def counts() -> tuple[int, ...]:
        return tuple(
            db.query(model).count() for model in (User, Department, Category, CategoryField)
        )

    seed(db, settings)
    db.commit()
    first = counts()
    assert first == (
        3,
        len(DEPARTMENTS),
        len(CATEGORIES),
        sum(len(fields) for *_, fields in CATEGORIES),
    )
    assert {u.role.value for u in db.query(User)} == {"admin", "staff"}

    seed(db, settings)
    db.commit()
    assert counts() == first


def test_the_item_filter_of_the_activity_log_and_the_scan_lookup_can_use_an_index(
    db: Session,
) -> None:
    """The conditions are written the way the indexes hold the values: if one
    side changes (a cast, an upper()), the index silently stops being used."""
    from sqlalchemy import select, text

    from app.services import audit_log

    indexes = {
        name: definition
        for name, definition in db.execute(
            text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = current_schema()")
        )
    }
    for name in (
        "ix_items_created_at",
        "ix_area_check_submissions_location_id_created_at",
        "ix_audit_log_after_item_id",
        "ix_audit_log_before_item_id",
        "uq_area_check_flags_submission_photo_item",
    ):
        assert name in indexes, name
    assert "(after ->> 'item_id'::text)" in indexes["ix_audit_log_after_item_id"]

    sql = str(audit_log.query(item_id=5).compile(compile_kwargs={"literal_binds": True}))
    assert "(audit_log.after ->> 'item_id') = '5'" in sql
    assert "(audit_log.before ->> 'item_id') = '5'" in sql and "CAST" not in sql

    # (An empty table is always read whole: take that choice away to see
    # whether the index is usable at all.)
    db.execute(text("SET LOCAL enable_seqscan = off"))
    plan = "\n".join(
        row[0]
        for row in db.execute(
            text("EXPLAIN SELECT id FROM items WHERE asset_id = 'PIMS-MED-2026-000001'")
        )
    )
    assert "items_asset_id" in plan and "Seq Scan" not in plan
    assert db.scalar(select(text("1"))) == 1


def test_every_enum_check_constraint_allows_exactly_the_enum_values(db: Session) -> None:
    """`alembic check` does not compare CHECK constraints: an enum value added
    in Python without a migration for its CHECK would pass every other test
    and fail in use (and one removed would linger in the database)."""
    import re

    from sqlalchemy import Enum, text

    from app.db.base import Base

    definitions = {
        name: definition
        for name, definition in db.execute(
            text(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE contype = 'c' AND connamespace = current_schema()::regnamespace"
            )
        )
    }
    checked, wrong = 0, []
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            kind = column.type
            if not isinstance(kind, Enum) or kind.native_enum or kind.enum_class is None:
                continue
            name = f"ck_{table.name}_{kind.name}"
            if name not in definitions:
                wrong.append(f"{table.name}.{column.name}: no CHECK constraint {name}")
                continue
            allowed = set(re.findall(r"'([^']*)'", definitions[name]))
            expected = {member.value for member in kind.enum_class}
            if allowed != expected:
                wrong.append(
                    f"{name}: database allows {sorted(allowed)}, the enum has {sorted(expected)}"
                )
            checked += 1
    assert checked > 20, checked  # the test is looking at the real columns
    assert not wrong, "\n".join(wrong)
