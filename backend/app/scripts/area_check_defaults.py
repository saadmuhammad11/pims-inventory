"""Fills the area-check checklist, shifts and settings if they are empty.

    python -m app.scripts.area_check_defaults

`./run.sh` runs this at every start (the main seed only runs on an empty
database). It never changes anything an administrator has already set up.
"""

import structlog

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.services import area_checks

log = structlog.get_logger(__name__)


def main() -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    with get_sessionmaker()() as db:
        area_checks.ensure_defaults(db)
        db.commit()
    log.info("area_check_defaults_ready")


if __name__ == "__main__":
    main()
