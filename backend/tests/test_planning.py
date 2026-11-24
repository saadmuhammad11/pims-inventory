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


# --- replacement plan ---------------------------------------------------------------


def test_the_replacement_list_ranks_and_prices_what_to_replace(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    admin: User,
    department: Department,
    ct: Category,
    chairs: Category,
) -> None:
    from app.services import replacement_plan

    old_ct = register(client, admin_headers, ct, department, name="Old CT",
                      purchase_date="2016-01-01", purchase_cost="100000000.00",
                      condition_rating=6)  # fmt: skip
    poor_chair = register(client, admin_headers, chairs, department, name="Broken chair",
                          purchase_date="2024-01-01", purchase_cost="20000.00",
                          condition_rating=2)  # fmt: skip
    register(client, admin_headers, chairs, department, name="Good chair",
             purchase_date="2024-01-01", purchase_cost="20000.00", condition_rating=9)  # fmt: skip
    busy_ct = register(client, admin_headers, ct, department, name="Busy CT")  # no data at all
    for month in (2, 3, 4):
        repair(db, busy_ct, admin, date(2026, month, 1), days=2)
    costly = register(client, admin_headers, chairs, department, name="Costly chair",
                      purchase_date="2023-06-01", purchase_cost="10000.00",
                      condition_rating=7)  # fmt: skip
    repair(db, costly, admin, date(2025, 5, 1), days=1, cost="6000")

    plan = replacement_plan.replacement_plan(db, budget_year=2027, inflation_percent=12,
                                             today=TODAY)  # fmt: skip
    by_name = {row.item.name: row for row in plan.rows}
    assert set(by_name) == {"Old CT", "Broken chair", "Busy CT", "Costly chair"}  # not Good chair
    assert [row.rank for row in plan.rows] == [1, 2, 3, 4]
    assert plan.rows[0].item.name == "Old CT"
    assert [row.score for row in plan.rows] == sorted((r.score for r in plan.rows), reverse=True)

    old = by_name["Old CT"]
    assert old.reasons == ["past_useful_life"] and old.critical
    assert old.age_years == 12.0 and old.useful_life_years == 10
    # 28 (life 12/15 x 35) + 13.3 (condition 4/9 x 30) + 10 (critical)
    assert old.score == 51.3
    # Purchase cost raised 12% a year for 11 years (2016 -> 2027).
    assert old.cost_basis == "purchase_cost_inflated"
    assert old.estimated_cost == (Decimal("100000000") * Decimal(str(1.12**11))).quantize(
        Decimal("0.01")
    )
    assert by_name["Broken chair"].reasons == ["poor_condition"]
    assert by_name["Costly chair"].reasons == ["costly_repairs"]
    busy = by_name["Busy CT"]
    assert busy.reasons == ["frequent_repairs"] and busy.repairs_3y == 3
    assert busy.score == 20.0  # repaired often + critical; nothing else known adds nothing
    assert busy.missing == ["purchase date", "condition", "purchase cost"]
    assert (busy.estimated_cost, busy.cost_basis) == (None, "unknown")
    assert plan.totals.items == 4 and plan.totals.without_estimate == 1
    assert plan.totals.critical_items == 2

    # A category's own replacement cost takes precedence over the estimate.
    ct.replacement_cost = Decimal("250000000.00")
    db.commit()
    again = replacement_plan.replacement_plan(db, budget_year=2027, today=TODAY)
    priced = {row.item.name: row for row in again.rows}
    assert priced["Old CT"].estimated_cost == Decimal("250000000.00")
    assert priced["Busy CT"].cost_basis == "category_estimate"
    assert again.totals.without_estimate == 0

    # Critical equipment only; and the API (administration only).
    only = replacement_plan.replacement_plan(db, budget_year=2027, critical_only=True, today=TODAY)
    assert {row.item.name for row in only.rows} == {"Old CT", "Busy CT"}
    url = f"{API}/reports/replacement-plan"
    response = client.get(url, params={"budget_year": 2027}, headers=admin_headers)
    assert response.status_code == 200, response.text
    assert (
        response.json()["budget_year"] == 2027 and sum(response.json()["weights"].values()) == 100
    )
    assert old_ct["id"] in {row["item"]["id"] for row in response.json()["rows"]}
    assert poor_chair["id"] in {row["item"]["id"] for row in response.json()["rows"]}


def test_the_replacement_plan_is_for_the_administration(
    client: TestClient, staff_headers: dict, manager_headers: dict
) -> None:
    url = f"{API}/reports/replacement-plan"
    assert client.get(url, headers=staff_headers).status_code == 403
    assert client.get(url, headers=manager_headers).status_code == 403
    assert client.get(url, params={"inflation_percent": 500}).status_code in (401, 422)


# --- PDF and Excel ------------------------------------------------------------------


def test_both_reports_download_as_pdf_and_excel(
    client: TestClient,
    db: Session,
    admin_headers: dict,
    staff_headers: dict,
    admin: User,
    department: Department,
    ct: Category,
) -> None:
    import io

    from openpyxl import load_workbook

    from app.models import AuditLog

    scanner = register(client, admin_headers, ct, department, name="CT =1+1",
                       purchase_date="2014-03-01", purchase_cost="80000000.00",
                       condition_rating=3)  # fmt: skip
    repair(db, scanner, admin, date(2026, 1, 5), days=12, vendor="Siemens",
           called=date(2026, 1, 5), attended=date(2026, 1, 7), cost="1500")  # fmt: skip

    for path, sheets in (
        ("/exports/downtime", ["Equipment Downtime Report", "Vendor turnaround - days from"]),
        ("/exports/replacement-plan", ["Equipment Replacement Plan 2"]),
    ):
        pdf = client.get(f"{API}{path}/pdf", headers=admin_headers)
        assert pdf.status_code == 200, pdf.text
        assert (
            pdf.content.startswith(b"%PDF") and "attachment" in pdf.headers["content-disposition"]
        )
        xlsx = client.get(f"{API}{path}/xlsx", headers=admin_headers)
        assert xlsx.status_code == 200, xlsx.text
        workbook = load_workbook(io.BytesIO(xlsx.content))
        assert [name[:28] for name in workbook.sheetnames[:-1]] == [s[:28] for s in sheets]
        assert workbook.sheetnames[-1] == "About this report"
        first = workbook.worksheets[0]
        # The item's name is text, never a formula; numbers stay numbers.
        names = [cell.value for cell in first["C"]]
        assert "CT =1+1" in " ".join(str(n) for n in names)
        assert all(cell.data_type != "f" for row in first.iter_rows() for cell in row)
        assert client.get(f"{API}{path}/pdf", headers=staff_headers).status_code == 403

    downtime_sheet = load_workbook(
        io.BytesIO(client.get(f"{API}/exports/downtime/xlsx", headers=admin_headers).content)
    ).worksheets[0]
    assert downtime_sheet["F2"].value == 12 and isinstance(downtime_sheet["G2"].value, float)
    downloads = db.query(AuditLog).filter(AuditLog.entity_type == "reports").count()
    assert downloads >= 4  # each download is in the activity log
