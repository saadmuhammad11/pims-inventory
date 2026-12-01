"""Text Postgres cannot store, and calendar days taken in the hospital's time zone."""
# ruff: noqa: F811 (pytest fixtures imported from another test module)

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core import clock
from app.models import Category, Department
from app.services.import_parsing import _cell
from tests.test_lifecycle import category  # noqa: F401

API = "/api/v1"


def test_a_nul_character_in_submitted_text_is_a_422_not_a_500(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    category: Category,
    department: Department,
) -> None:
    item = {"category_id": category.id, "department_id": department.id}
    for body in (
        {**item, "name": "Moni\u0000tor"},  # a text column
        {**item, "name": "Monitor", "custom_fields": {}, "notes": "a\u0000b"},
    ):
        refused = client.post(f"{API}/items", headers=admin_headers, json=body)
        assert refused.status_code == 422, refused.text
        assert "NUL" in refused.json()["detail"][0]["msg"]
        assert refused.json()["detail"][0]["type"] == "value_error"
        # (The test client shares one session between requests; the app gives
        # each request its own, so a failed one leaves nothing behind there.)
        db.rollback()
    assert (
        client.post(f"{API}/items", headers=admin_headers, json={**item, "name": "M"}).status_code
        == 201
    )


def test_spreadsheet_cells_postgres_cannot_hold_are_made_safe() -> None:
    assert _cell("Ven\x00tilator") == "Ventilator"
    assert _cell(float("inf")) == "inf"  # text: reported as unreadable, not guessed
    assert _cell(float("nan")) == "nan"
    assert _cell(2.0) == 2


def test_a_stored_timestamp_gives_the_hospitals_day(monkeypatch: pytest.MonkeyPatch) -> None:
    zone = ZoneInfo("Asia/Karachi")
    monkeypatch.setattr(clock, "get_settings", lambda: type("S", (), {"timezone": zone})())
    # 21:30 UTC on 1 March is 02:30 on 2 March in Islamabad.
    assert clock.local_date(datetime(2026, 3, 1, 21, 30, tzinfo=UTC)).isoformat() == "2026-03-02"
    assert clock.local_date(datetime(2026, 3, 1, 21, 30)).isoformat() == "2026-03-01"  # naive
