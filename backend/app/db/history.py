"""The history tables (status_history, transfers, ...) are append-only: a
trigger rejects UPDATE, DELETE and TRUNCATE (migration c4e9a2f6b813)."""

from sqlalchemy import text
from sqlalchemy.orm import Session


def allow_backdating(db: Session) -> None:
    """Let this transaction change history rows - for demo data and tests
    that make records look older. Ends with the transaction. Never call it
    from the API, the scheduler or the worker: history is never rewritten."""
    db.execute(text("SET LOCAL pims.backdate_history = 'on'"))
