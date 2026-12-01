"""Service contracts: AMC / CMC / warranty with a vendor, the items they
cover, and the vendor's promises against what happened.

- Status: not started, active, expiring (ends within 60 days), expired, or
  cancelled (`is_active` false). Nothing is deleted; an item taken off a
  contract keeps its row (`removed_at`).
- Response: repairs of covered items logged in the contract period with the
  day the vendor was called. Within promise = came within `response_days`;
  a breach = came later, or still not come and already past the promise.
- Uptime: each covered item's availability over the contract period so far,
  from the repair log exactly as the downtime report counts it
  (`downtime.repair_span` / `merged_days`), against `uptime_percent`.
- The daily check notifies the administrators once at 60 days, once at 30
  days and once on expiry - counts only (`contract_notices`).
"""

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

import structlog
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.core import clock
from app.models import Contract, ContractItem, ContractNotice, Item, RepairLog, User
from app.models.enums import NotificationKind, Role
from app.schemas.contracts import (
    ContractCreate,
    ContractDetail,
    ContractPerformance,
    ContractRead,
    ContractUpdate,
    ItemContract,
    ResponseRecord,
    UptimeRow,
)
from app.services import notifications
from app.services.custom_fields import field_error
from app.services.downtime import merged_days, plan_item, repair_span
from app.services.errors import ValidationFailed

log = structlog.get_logger(__name__)
EXPIRING_DAYS = 60


def status_of(contract: Contract, today: date) -> str:
    if not contract.is_active:
        return "cancelled"
    if contract.start_date > today:
        return "not_started"
    if contract.end_date < today:
        return "expired"
    if contract.end_date <= today + timedelta(days=EXPIRING_DAYS):
        return "expiring"
    return "active"


def _current_items(db: Session, contract_ids: list[int]) -> dict[int, list[Item]]:
    rows = db.execute(
        select(ContractItem.contract_id, Item)
        .join(Item, Item.id == ContractItem.item_id)
        .where(ContractItem.contract_id.in_(contract_ids), ContractItem.removed_at.is_(None))
        .options(
            selectinload(Item.category),
            selectinload(Item.department),
            selectinload(Item.location),
        )  # fmt: skip
        .order_by(Item.asset_id)
    ).all()
    out: dict[int, list[Item]] = defaultdict(list)
    for contract_id, item in rows:
        out[contract_id].append(item)
    return out


def read(contract: Contract, item_count: int, today: date) -> ContractRead:
    return ContractRead(
        **{
            key: getattr(contract, key)
            for key in ContractRead.model_fields
            if key not in ("status", "days_left", "item_count")
        },
        status=status_of(contract, today),  # type: ignore[arg-type]
        days_left=(contract.end_date - today).days,
        item_count=item_count,
    )


def list_contracts(
    db: Session,
    *,
    status: str | None = None,
    q: str | None = None,
    item_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ContractRead], int]:
    today = clock.today()
    query = select(Contract)
    if q:
        literal = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(Contract.vendor.ilike(f"%{literal}%", escape="\\"))
    if item_id is not None:
        query = query.where(
            Contract.id.in_(
                select(ContractItem.contract_id).where(
                    ContractItem.item_id == item_id, ContractItem.removed_at.is_(None)
                )
            )
        )
    contracts = list(db.scalars(query.order_by(Contract.end_date, Contract.id)))
    contracts = [c for c in contracts if status is None or status_of(c, today) == status]
    page = contracts[offset : offset + limit]
    counts = dict(
        db.execute(
            select(ContractItem.contract_id, func.count())
            .where(
                ContractItem.contract_id.in_([c.id for c in page] or [0]),
                ContractItem.removed_at.is_(None),
            )
            .group_by(ContractItem.contract_id)
        ).all()
    )
    return [read(c, counts.get(c.id, 0), today) for c in page], len(contracts)


def _check_items(db: Session, item_ids: list[int]) -> list[int]:
    wanted = sorted(set(item_ids))
    found = set(
        db.scalars(select(Item.id).where(Item.id.in_(wanted or [0]), Item.deleted_at.is_(None)))
    )
    unknown = [i for i in wanted if i not in found]
    if unknown:
        raise ValidationFailed(
            [field_error("item_ids", f"No such item: {', '.join(map(str, unknown[:10]))}")]
        )
    return wanted


def create(db: Session, body: ContractCreate, user: User) -> Contract:
    item_ids = _check_items(db, body.item_ids)
    contract = Contract(**body.model_dump(exclude={"item_ids"}), created_by_id=user.id)
    db.add(contract)
    db.flush()
    for item_id in item_ids:
        db.add(ContractItem(contract_id=contract.id, item_id=item_id))
    db.flush()
    return contract


def update(db: Session, contract: Contract, body: ContractUpdate) -> None:
    changes = body.model_dump(exclude_unset=True)
    for required in ("vendor", "contract_type", "start_date", "end_date", "pm_included",
                     "is_active"):  # fmt: skip
        if required in changes and changes[required] is None:
            raise ValidationFailed([field_error(required, "Cannot be null")])
    start = changes.get("start_date", contract.start_date)
    end = changes.get("end_date", contract.end_date)
    if end < start:
        raise ValidationFailed([field_error("end_date", "Cannot be before the start date")])
    for field, value in changes.items():
        setattr(contract, field, value)


def add_items(db: Session, contract: Contract, item_ids: list[int]) -> None:
    wanted = _check_items(db, item_ids)
    # Two additions to one contract at once take turns, so the second sees
    # the first's links instead of hitting the unique index (a 500).
    db.execute(select(Contract.id).where(Contract.id == contract.id).with_for_update())
    already = set(
        db.scalars(
            select(ContractItem.item_id).where(
                ContractItem.contract_id == contract.id, ContractItem.removed_at.is_(None)
            )
        )
    )
    for item_id in wanted:
        if item_id not in already:
            db.add(ContractItem(contract_id=contract.id, item_id=item_id))
    db.flush()


def remove_item(db: Session, contract: Contract, item_id: int) -> bool:
    link = db.scalar(
        select(ContractItem).where(
            ContractItem.contract_id == contract.id,
            ContractItem.item_id == item_id,
            ContractItem.removed_at.is_(None),
        )
    )
    if link is None:
        return False
    link.removed_at = datetime.now(UTC)
    return True


def performance(
    db: Session, contract: Contract, items: list[Item], today: date
) -> ContractPerformance | None:
    """None before the contract starts."""
    if contract.start_date > today:
        return None
    start = contract.start_date
    end = min(contract.end_date, today)
    end_exclusive = end + timedelta(days=1)
    item_ids = [item.id for item in items]
    repairs = list(
        db.scalars(
            select(RepairLog).where(
                RepairLog.item_id.in_(item_ids or [0]),
                RepairLog.deleted_at.is_(None),
                RepairLog.repair_date <= end,
                or_(
                    RepairLog.closed_at.is_(None),
                    RepairLog.repair_date + func.coalesce(RepairLog.downtime_days, 0)
                    >= start - timedelta(days=1),
                    RepairLog.closed_at >= datetime.combine(start, datetime.min.time(), UTC),
                ),
            )
        )
    )

    promise = contract.response_days
    calls = attended = within = breaches = 0
    response_days: list[int] = []
    for repair in repairs:
        called = repair.vendor_called_on
        if called is None or not (start <= called <= end):
            continue
        calls += 1
        if repair.vendor_attended_on is not None:
            attended += 1
            days = (repair.vendor_attended_on - called).days
            response_days.append(days)
            if promise is not None:
                if days <= promise:
                    within += 1
                else:
                    breaches += 1
        elif promise is not None and repair.closed_at is None and (today - called).days > promise:
            breaches += 1

    spans: dict[int, list[tuple[date, date]]] = defaultdict(list)
    for repair in repairs:
        spans[repair.item_id].append(repair_span(repair, today))
    period_days = (end_exclusive - start).days
    uptime = []
    for item in items:
        down = merged_days(spans.get(item.id, []), start, end_exclusive)
        availability = round(100 * (period_days - down) / period_days, 1)
        uptime.append(
            UptimeRow(
                item=plan_item(item),
                days_down=down,
                availability_percent=availability,
                meets_promise=None
                if contract.uptime_percent is None
                else availability >= float(contract.uptime_percent),
            )
        )
    uptime.sort(key=lambda row: (row.availability_percent, row.item.asset_id))
    return ContractPerformance(
        period_start=start,
        period_end=end,
        period_days=period_days,
        response=ResponseRecord(
            calls=calls,
            attended=attended,
            within_promise=within,
            breaches=breaches,
            response_days_average=round(sum(response_days) / len(response_days), 1)
            if response_days
            else None,
            response_days_longest=max(response_days, default=None),
        ),
        uptime=uptime,
        items_below_promise=sum(row.meets_promise is False for row in uptime),
    )


def detail(db: Session, contract: Contract) -> ContractDetail:
    today = clock.today()
    items = _current_items(db, [contract.id]).get(contract.id, [])
    return ContractDetail(
        **read(contract, len(items), today).model_dump(),
        items=[plan_item(item) for item in items],
        performance=performance(db, contract, items, today),
    )


def item_contracts(db: Session, item: Item) -> list[ItemContract]:
    today = clock.today()
    contracts = db.scalars(
        select(Contract)
        .join(ContractItem, ContractItem.contract_id == Contract.id)
        .where(ContractItem.item_id == item.id, ContractItem.removed_at.is_(None))
        .order_by(Contract.end_date.desc())
    )
    return [
        ItemContract(
            **{key: getattr(contract, key) for key in ItemContract.model_fields if key != "status"},
            status=status_of(contract, today),  # type: ignore[arg-type]
        )
        for contract in contracts
    ]


def notify_expiring(db: Session, today: date | None = None) -> int:
    """Once at 60 days, once at 30, once when it has ended (up to 30 days
    after - an old contract is not news). Counts only, to administrators."""
    today = today or clock.today()
    new: dict[str, int] = defaultdict(int)
    for contract in db.scalars(
        select(Contract).where(
            Contract.is_active,
            Contract.end_date >= today - timedelta(days=30),
            Contract.end_date <= today + timedelta(days=EXPIRING_DAYS),
        )
    ):
        left = (contract.end_date - today).days
        level = "expired" if left < 0 else "30" if left <= 30 else "60"
        inserted = db.execute(
            insert(ContractNotice)
            .values(contract_id=contract.id, end_date=contract.end_date, level=level)
            .on_conflict_do_nothing()
            .returning(ContractNotice.id)
        ).scalar()
        if inserted is not None:
            new[level] += 1
    db.commit()
    total = sum(new.values())
    if not total:
        return 0
    parts = []
    if new["expired"]:
        parts.append(f"{new['expired']} ended")
    if new["30"]:
        parts.append(f"{new['30']} end within 30 days")
    if new["60"]:
        parts.append(f"{new['60']} end within 60 days")
    admins = [u.id for u in db.scalars(select(User).where(User.is_active, User.role == Role.ADMIN))]
    if admins:
        notifications.send(
            db, admins, kind=NotificationKind.CONTRACT, title="Service contracts",
            body=", ".join(parts), url="/admin/contracts",
        )  # fmt: skip
    log.info("contracts_notified", new=total)
    return total
