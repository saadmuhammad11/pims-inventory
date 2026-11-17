from datetime import datetime, timedelta, timezone

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.item import AssetCounter

# Pakistan Standard Time: UTC+5, no daylight saving. Decides which year an
# item registered around midnight on 31 December belongs to.
PKT = timezone(timedelta(hours=5))


def next_asset_id(db: Session, category_code: str, *, year: int | None = None) -> str:
    """e.g. PIMS-MED-2026-000123. Numbering restarts at 000001 for every
    category code each year.

    Safe under concurrent inserts: the counter is advanced with one atomic
    INSERT ... ON CONFLICT DO UPDATE, which takes a row lock, so two
    transactions can never read the same number. The increment is part of the
    caller's transaction, so a rolled-back insert does not burn a number.
    """
    code = category_code.upper()
    year = year or datetime.now(PKT).year
    statement = (
        insert(AssetCounter)
        .values(category_code=code, year=year, last_value=1)
        .on_conflict_do_update(
            index_elements=[AssetCounter.category_code, AssetCounter.year],
            set_={"last_value": AssetCounter.last_value + 1},
        )
        .returning(AssetCounter.last_value)
    )
    number = db.execute(statement).scalar_one()
    return f"PIMS-{code}-{year}-{number:06d}"
