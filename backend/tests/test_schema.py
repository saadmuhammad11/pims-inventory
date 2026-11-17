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
