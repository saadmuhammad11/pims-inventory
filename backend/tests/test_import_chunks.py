"""The import saves its rows in chunks, and every asset number it issues ends
up belonging to an item or voided with the reason - never an unexplained gap."""
# ruff: noqa: F811 (pytest fixtures imported from another test module)

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core import clock
from app.models import AuditLog, Category, Department, ImportBatch, Item, VoidedAssetNumber
from app.models.enums import ImportStatus
from app.services import asset_id as asset_ids
from app.services import imports as import_service
from app.services import items as item_service
from app.services import pdf_reports
from tests.test_imports import commit, mapping, med, preview, upload  # noqa: F401

API = "/api/v1"
YEAR = clock.today().year


def csv_of(count: int) -> bytes:
    return ("Equipment\n" + "".join(f"Bed {n}\n" for n in range(1, count + 1))).encode()


@pytest.fixture
def small_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(import_service, "IMPORT_CHUNK_ROWS", 3)


def prepared(client: TestClient, headers: dict, category: Category, department, rows: int) -> dict:
    batch = upload(client, headers, category, content=csv_of(rows), filename="beds.csv")
    preview(client, headers, batch, mapping(batch, department))
    return batch


def numbers(db: Session) -> list[int]:
    return sorted(int(asset_id.rsplit("-", 1)[1]) for asset_id in db.scalars(select(Item.asset_id)))


def test_an_import_in_chunks_numbers_every_item_without_gaps(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    med: Category,
    department: Department,
    small_chunks: None,
) -> None:
    batch = prepared(client, admin_headers, med, department, 8)
    done = commit(client, admin_headers, batch)
    assert (done["status"], done["imported_count"]) == ("imported", 8)
    assert numbers(db) == list(range(1, 9))
    assert db.scalars(select(VoidedAssetNumber)).all() == []
    row = db.get(ImportBatch, batch["id"])
    assert row is not None and row.asset_numbers_from == {f"MED:{YEAR}": 0}


def test_a_stopped_import_keeps_what_it_did_and_carries_on(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    med: Category,
    department: Department,
    small_chunks: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    batch = prepared(client, admin_headers, med, department, 8)
    real = item_service.create_item
    calls = {"n": 0}

    def lose_the_connection_at_row_5(*args: Any, **kwargs: Any) -> Item:
        calls["n"] += 1
        if calls["n"] == 5:
            raise OperationalError("INSERT", {}, Exception("server closed the connection"))
        return real(*args, **kwargs)

    monkeypatch.setattr(item_service, "create_item", lose_the_connection_at_row_5)
    stopped = commit(client, admin_headers, batch, expect=409)
    # The first chunk (3 rows) was committed; the second was undone whole.
    assert stopped["detail"].startswith("The import stopped after 3 rows.")
    row = db.get(ImportBatch, batch["id"])
    assert row is not None
    db.refresh(row)
    assert row.status == ImportStatus.IMPORTING and len(row.outcomes or []) == 3
    assert numbers(db) == [1, 2, 3]
    # Previewing (changing the mapping) is closed while it is half done.
    preview(client, admin_headers, batch, mapping(batch, department), expect=409)

    monkeypatch.setattr(item_service, "create_item", real)
    # Carrying on uses the choices it started with, whatever is sent now.
    done = commit(client, admin_headers, batch, include_warnings=True, skip_duplicates=False)
    assert (done["status"], done["imported_count"]) == ("imported", 8)
    assert numbers(db) == list(range(1, 9))  # no row twice, no number lost
    assert db.scalars(select(VoidedAssetNumber)).all() == []
    commit(client, admin_headers, batch, expect=409)


def test_a_row_the_database_refuses_gives_its_number_back(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    med: Category,
    department: Department,
    small_chunks: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    batch = prepared(client, admin_headers, med, department, 5)
    real = item_service.create_item

    def refuse_bed_2(db: Session, body: Any, *args: Any, **kwargs: Any) -> Item:
        item = real(db, body, *args, **kwargs)  # the number is drawn here
        if body.name == "Bed 2":
            raise IntegrityError("INSERT", {}, Exception("check constraint"))
        return item

    monkeypatch.setattr(item_service, "create_item", refuse_bed_2)
    done = commit(client, admin_headers, batch)
    assert (done["imported_count"], done["failed_count"]) == (4, 1)
    assert numbers(db) == [1, 2, 3, 4]  # the savepoint took number 2 back
    assert db.scalars(select(VoidedAssetNumber)).all() == []


def test_a_number_issued_without_an_item_is_voided_with_the_reason(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    med: Category,
    department: Department,
    small_chunks: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    batch = prepared(client, admin_headers, med, department, 4)
    real = import_service._outcome

    def burn_a_number_at_row_3(db: Session, batch: Any, user: Any, row: Any, options: Any):
        # Whatever the cause, a number taken outside the row's savepoint and
        # committed with no item - the case the safety net exists for.
        if row.row == 4:
            asset_ids.next_asset_id(db, "MED")
        return real(db, batch, user, row, options)

    monkeypatch.setattr(import_service, "_outcome", burn_a_number_at_row_3)
    commit(client, admin_headers, batch)
    [voided] = db.scalars(select(VoidedAssetNumber)).all()
    assert voided.asset_id == f"PIMS-MED-{YEAR}-000003" and voided.number == 3
    assert voided.import_batch_id == batch["id"]
    assert voided.reason == (
        f"Issued during import #{batch['id']} (beds.csv) but no item was saved"
    )
    assert asset_ids.unaccounted(db, "MED", YEAR) == []

    # The activity log says so in words...
    log = client.get(
        f"{API}/audit-log", params={"entity_type": "voided_asset_numbers"}, headers=admin_headers
    ).json()["items"]
    assert [entry["summary"] for entry in log] == [
        f"Voided asset number PIMS-MED-{YEAR}-000003: {voided.reason}"
    ]
    assert db.scalar(select(AuditLog.user_id).where(AuditLog.entity_type == "voided_asset_numbers"))

    # ... and so does the asset register.
    pdf_reports.PAGE_COMPRESSION = 0
    try:
        register = client.get(f"{API}/exports/asset-register", headers=admin_headers)
    finally:
        pdf_reports.PAGE_COMPRESSION = 1
    assert register.status_code == 200
    content = register.content
    assert b"Asset numbers not listed above, and why" in content
    assert f"PIMS-MED-{YEAR}-000003".encode() in content and b"Voided" in content
    assert b"Every asset number issued is accounted for." in content


def test_the_register_explains_deleted_items_and_flags_any_unexplained_gap(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    med: Category,
    department: Department,
) -> None:
    def register() -> bytes:
        pdf_reports.PAGE_COMPRESSION = 0
        try:
            return client.get(f"{API}/exports/asset-register", headers=admin_headers).content
        finally:
            pdf_reports.PAGE_COMPRESSION = 1

    body = {"category_id": med.id, "department_id": department.id, "name": "Trolley"}
    first = client.post(f"{API}/items", json=body, headers=admin_headers).json()
    client.post(f"{API}/items", json=body, headers=admin_headers)
    assert client.delete(f"{API}/items/{first['id']}", headers=admin_headers).status_code == 204
    content = register()
    assert first["asset_id"].encode() in content and b"Deleted: Trolley - record kept" in content
    assert b"Every asset number issued is accounted for." in content

    # A number with neither an item nor a reason (it cannot happen through the
    # app) is shown for what it is.
    db.execute(text("UPDATE asset_counters SET last_value = last_value + 1"))
    content = register()
    assert f"PIMS-MED-{YEAR}-000003".encode() in content and b"NOT EXPLAINED" in content
    # (PDF text escapes brackets: "number\\(s\\)".)
    assert b"issued with no item and no recorded reason." in content
