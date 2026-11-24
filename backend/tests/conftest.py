"""Test setup.

Tests run against a dedicated `<db>_test` database, created on first use and
migrated with Alembic (so the migrations themselves are exercised). Each test
runs inside a transaction that is rolled back afterwards.
"""

import os

# Must happen before anything imports app settings.
os.environ["POSTGRES_DB"] = os.environ.get("POSTGRES_DB", "pims") + "_test"
os.environ["APP_ENV"] = "test"
os.environ["LOG_LEVEL"] = "WARNING"
# Most tests register a bare item; tests/test_required_fields.py switches the rule on.
os.environ["ITEM_REQUIRED_FIELDS"] = "[]"
# Tests never talk to a real push service, whatever .env says: no keys = push
# off. tests/test_notifications.py passes fake channels where it needs them.
os.environ["VAPID_PUBLIC_KEY"] = ""
os.environ["VAPID_PRIVATE_KEY"] = ""

from collections.abc import Iterator  # noqa: E402
from contextlib import contextmanager  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine, create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.ai import get_chat_model, get_ocr_engine, get_vision_extractor  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import get_db, get_session_factory  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Department, User  # noqa: E402
from app.models.enums import Role  # noqa: E402
from app.storage import get_storage  # noqa: E402
from app.storage.local import LocalStorage  # noqa: E402

PASSWORD = "correct-horse-battery"
# Hashing is deliberately slow; do it once.
PASSWORD_HASH = hash_password(PASSWORD)


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    settings = get_settings()
    assert settings.postgres_db.endswith("_test"), "refusing to run tests on a non-test database"
    # Never against the live database server, even its `_test` database: the
    # tests run in the isolated stack (docker-compose.test.yml), which sets this.
    assert os.environ.get("PIMS_ISOLATED_TEST_DB") == "1", (
        "refusing to run outside the isolated test stack: "
        "docker compose -f docker-compose.test.yml run --rm backend"
    )

    admin_engine = create_engine(
        settings.database_url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    with admin_engine.connect() as conn:
        exists = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": settings.postgres_db}
        )
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{settings.postgres_db}"'))
    admin_engine.dispose()

    command.upgrade(Config("alembic.ini"), "head")

    engine = create_engine(settings.database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        autoflush=False,
        expire_on_commit=False,
    )
    yield session
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def storage(tmp_path: Path) -> LocalStorage:
    return LocalStorage(tmp_path / "photos")


@pytest.fixture
def client(db: Session, storage: LocalStorage) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_storage] = lambda: storage

    def override_get_db() -> Iterator[Session]:
        # One session is shared by every request in a test; reset per-request state.
        db.info.pop("actor_id", None)
        db.info["request_id"] = "test-request"
        yield db

    @contextmanager
    def shared_session() -> Iterator[Session]:
        yield db  # background jobs must see this test's uncommitted data

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_session_factory] = lambda: shared_session
    # Tests never talk to real model servers, whatever .env says.
    app.dependency_overrides[get_vision_extractor] = lambda: None
    app.dependency_overrides[get_ocr_engine] = lambda: None
    app.dependency_overrides[get_chat_model] = lambda: None
    with TestClient(app) as test_client:
        yield test_client


def make_user(db: Session, username: str, role: Role, **kwargs: object) -> User:
    user = User(
        full_name=username.title(),
        username=username,
        password_hash=PASSWORD_HASH,
        role=role,
        **kwargs,
    )
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def department(db: Session) -> Department:
    dept = Department(name="Radiology", code="RAD")
    db.add(dept)
    db.commit()
    return dept


@pytest.fixture
def admin(db: Session) -> User:
    return make_user(db, "admin", Role.ADMIN)


@pytest.fixture
def staff(db: Session, department: Department) -> User:
    # Staff see and register items for their own department only.
    return make_user(db, "staff", Role.STAFF, department_id=department.id)


@pytest.fixture
def manager(db: Session, department: Department) -> User:
    return make_user(db, "manager", Role.MANAGER, department_id=department.id)


@pytest.fixture
def manager_headers(client: TestClient, manager: User) -> dict[str, str]:
    return auth_headers(client, manager)


def login(client: TestClient, username: str, password: str = PASSWORD) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def auth_headers(client: TestClient, user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {login(client, user.username)['access_token']}"}


@pytest.fixture
def admin_headers(client: TestClient, admin: User) -> dict[str, str]:
    return auth_headers(client, admin)


@pytest.fixture
def staff_headers(client: TestClient, staff: User) -> dict[str, str]:
    return auth_headers(client, staff)
