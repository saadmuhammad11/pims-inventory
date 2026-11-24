from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import clock
from app.models.item import AssetCounter, VoidedAssetNumber


def next_asset_id(db: Session, category_code: str, *, year: int | None = None) -> str:
    """e.g. PIMS-MED-2026-000123. Numbering restarts at 000001 for every
    category code each year.

    Safe under concurrent inserts: the counter is advanced with one atomic
    INSERT ... ON CONFLICT DO UPDATE, which takes a row lock, so two
    transactions can never read the same number. The increment is part of the
    caller's transaction, so a rolled-back insert does not burn a number.
    """
    code = category_code.upper()
    # The hospital's year (APP_TIMEZONE): it decides which year an item
    # registered around midnight on 31 December belongs to.
    year = year or clock.today().year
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


# --- every number accounted for -------------------------------------------------------
#
# A number is issued and its item saved in the same transaction (above), and the
# import saves each row inside its own savepoint, so a failure takes its number
# back with it. A number that nevertheless ends up without an item is voided
# here, with the reason, so the register never shows an unexplained gap.


def series_key(category_code: str, year: int) -> str:
    return f"{category_code.upper()}:{year}"


def last_issued(db: Session, category_code: str, year: int) -> int:
    return (
        db.scalar(
            select(AssetCounter.last_value).where(
                AssetCounter.category_code == category_code.upper(), AssetCounter.year == year
            )
        )
        or 0
    )


def unaccounted(db: Session, category_code: str, year: int, *, after: int = 0) -> list[int]:
    """Numbers of the series above `after`, up to the last one issued, that no
    item (deleted ones included - their records are kept) and no voided entry
    accounts for. One statement, so it sees one consistent moment: a number and
    its item are always committed together."""
    code = category_code.upper()
    prefix = f"PIMS-{code}-{year}-"
    rows = db.execute(
        text(
            """
            SELECT n FROM asset_counters c,
                 generate_series(:after + 1, c.last_value) AS n
            WHERE c.category_code = :code AND c.year = :year
              AND NOT EXISTS (SELECT 1 FROM items i
                              WHERE i.asset_id = :prefix || lpad(n::text, 6, '0'))
              AND NOT EXISTS (SELECT 1 FROM voided_asset_numbers v
                              WHERE v.asset_id = :prefix || lpad(n::text, 6, '0'))
            ORDER BY n
            """
        ),
        {"after": after, "code": code, "year": year, "prefix": prefix},
    )
    return [row[0] for row in rows]


def void_gaps(
    db: Session,
    category_code: str,
    year: int,
    *,
    after: int,
    reason: str,
    import_batch_id: int | None = None,
) -> list[VoidedAssetNumber]:
    """Records every unaccounted number above `after` as voided. The caller
    commits (the rows are audited like any record)."""
    code = category_code.upper()
    voided = [
        VoidedAssetNumber(
            asset_id=f"PIMS-{code}-{year}-{number:06d}",
            category_code=code,
            year=year,
            number=number,
            reason=reason,
            import_batch_id=import_batch_id,
        )
        for number in unaccounted(db, code, year, after=after)
    ]
    db.add_all(voided)
    db.flush()
    return voided
