"""Brings the checklist in the database up to the one built from the
standards (docs/standards/CHECKLIST.md).

    python -m app.scripts.area_checklist_update            # show what would change
    python -m app.scripts.area_checklist_update --apply    # do it

Adds new items and updates the wording, area types and sources of existing
codes. Deletes nothing; keeps each item's severity and whether it is switched
on. Changes are written through the ORM, so they are in the audit log.
"""

import sys

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.services import area_checks


def main() -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    apply = "--apply" in sys.argv[1:]
    with get_sessionmaker()() as db:
        report = area_checks.apply_standard(db, dry_run=not apply)
        if apply:
            db.commit()
    for name, codes in report.items():
        sys.stdout.write(f"{name}: {len(codes)} {' '.join(codes)}\n")
    if not apply:
        sys.stdout.write("Nothing was changed. Run again with --apply to make these changes.\n")


if __name__ == "__main__":
    main()
