"""Equipment downtime and replacement planning."""
# ruff: noqa: F811 (pytest fixtures imported from another test module)

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Category, Department, Item, RepairLog, User
from app.services import downtime
from tests.test_items import create

API = "/api/v1"
TODAY = date(2026, 6, 30)  # a fixed "today" for the arithmetic


@pytest.fixture
def ct(db: Session) -> Category:
    category = Category(name="CT Scanners", code="CT", is_critical=True, useful_life_years=10)
    db.add(category)
    db.commit()
    return category


@pytest.fixture
def chairs(db: Session) -> Category:
    category = Category(name="Chairs", code="CHR", useful_life_years=8)
    db.add(category)
    db.commit()
    return category


def register(client: TestClient, headers: dict, category: Category, department, **fields) -> Item:
    body = {"category_id": category.id, "department_id": department.id, "name": "Unit"}
    return create(client, headers, {**body, **fields})


def repair(
    db: Session,
    item: dict,
    user: User,
    logged: date,
    *,
    days: int | None = None,
    vendor: str | None = None,
    called: date | None = None,
    attended: date | None = None,
    cost: str | None = None,
) -> RepairLog:
    """A repair logged on `logged`; `days` = closed after that many days
    (None = still open)."""
    row = RepairLog(
        item_id=item["id"],
        repair_date=logged,
        issue="Fault",
        logged_by_id=user.id,
        downtime_days=days,
        closed_at=datetime.combine(logged + timedelta(days=days), datetime.min.time(), UTC)
        if days is not None
        else None,
        vendor=vendor,
        vendor_called_on=called,
        vendor_attended_on=attended,
        cost=Decimal(cost) if cost else None,
    )
    db.add(row)
    db.commit()
    return row


# --- the arithmetic ---------------------------------------------------------------


def test_overlapping_spans_count_once_and_only_inside_the_period() -> None:
    d = date
    spans = [(d(2026, 1, 10), d(2026, 1, 30)), (d(2026, 1, 25), d(2026, 2, 4))]
    assert downtime.merged_days(spans, d(2026, 1, 1), d(2027, 1, 1)) == 25
    # A span from last year counts from 1 January only.
    assert (
        downtime.merged_days([(d(2025, 12, 20), d(2026, 1, 9))], d(2026, 1, 1), d(2027, 1, 1)) == 8
    )
    # Nested and touching spans.
    nested = [
        (d(2026, 3, 1), d(2026, 3, 31)),
        (d(2026, 3, 5), d(2026, 3, 6)),
        (d(2026, 3, 31), d(2026, 4, 2)),
    ]
    assert downtime.merged_days(nested, d(2026, 1, 1), d(2027, 1, 1)) == 32
    assert downtime.merged_days([], d(2026, 1, 1), d(2027, 1, 1)) == 0


def test_downtime_of_critical_equipment_worst_first(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    admin: User,
    department: Department,
    ct: Category,
    chairs: Category,
) -> None:
    scanner = register(client, admin_headers, ct, department, name="CT scanner")
    second = register(client, admin_headers, ct, department, name="CT scanner 2")
    spare = register(client, admin_headers, ct, department, name="CT scanner 3")
    chair = register(client, admin_headers, chairs, department, name="Chair")

    # Scanner: two overlapping repairs (25 days together), and one from last
    # year running into January (8 days in this year). Vendor answered in 2
    # days and fixed in 20.
    repair(db, scanner, admin, date(2026, 1, 10), days=20, vendor="Siemens",
           called=date(2026, 1, 10), attended=date(2026, 1, 12), cost="50000")  # fmt: skip
    repair(db, scanner, admin, date(2026, 1, 25), days=10, vendor="siemens ",
           called=date(2026, 1, 26))  # fmt: skip
    repair(db, scanner, admin, date(2025, 12, 20), days=20, cost="999")  # cost was last year
    # Second scanner: down for the last 5 days and still open; the vendor has
    # been called and has not come.
    repair(db, second, admin, TODAY - timedelta(days=5), vendor="GE",
           called=TODAY - timedelta(days=4))  # fmt: skip
    # The chair is not critical equipment.
    repair(db, chair, admin, date(2026, 2, 1), days=60)

    report = downtime.downtime_report(db, today=TODAY)
    assert (report.period_start, report.period_end) == (date(2026, 1, 1), TODAY)
    assert report.period_days == 181
    names = [(row.item.name, row.days_down) for row in report.items]
    assert names == [("CT scanner", 33), ("CT scanner 2", 5), ("CT scanner 3", 0)]
    first = report.items[0]
    assert first.repairs == 3 and first.repair_cost == Decimal("50000")
    assert first.availability_percent == round(100 * (181 - 33) / 181, 1)
    assert first.vendors == ["Siemens"] and not first.down_now
    assert report.items[1].down_now and report.items[1].down_since == TODAY - timedelta(days=5)
    assert report.items[2].availability_percent == 100.0
    assert report.totals.days_down == 38 and report.totals.down_now == 1
    assert report.totals.items_with_downtime == 2

    vendors = {v.vendor.lower().strip(): v for v in report.vendors}
    siemens = vendors["siemens"]  # "Siemens" and "siemens " are one vendor
    assert (siemens.repairs, siemens.calls) == (2, 2)
    assert (siemens.response_days_average, siemens.response_days_longest) == (2.0, 2)
    # Fixed 20 days after the first call, 9 after the second.
    assert (siemens.fix_days_average, siemens.fix_days_longest) == (14.5, 20)
    assert vendors["ge"].awaiting_visit == 1 and vendors["ge"].fix_days_average is None
    assert spare["id"] in {row.item.id for row in report.items}

    # Everything, not just critical equipment; and a shorter period.
    everything = downtime.downtime_report(db, today=TODAY, critical_only=False)
    assert ("Chair", 60) in [(row.item.name, row.days_down) for row in everything.items]
    january = downtime.downtime_report(
        db, today=TODAY, date_from=date(2026, 1, 1), date_to=date(2026, 1, 31)
    )
    assert january.items[0].days_down == 30  # 1-30 Jan: 8 + 25, overlapping, within January
    assert january.period_days == 31


def test_the_downtime_report_is_for_the_administration(
    client: TestClient,
    staff_headers: dict,
    manager_headers: dict,
    admin_headers: dict,
    ct: Category,
) -> None:
    url = f"{API}/reports/downtime"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=staff_headers).status_code == 403
    assert client.get(url, headers=manager_headers).status_code == 403
    report = client.get(url, params={"critical_only": "false"}, headers=admin_headers)
    assert report.status_code == 200, report.text
    assert {"period_start", "totals", "items", "vendors"} <= set(report.json())
