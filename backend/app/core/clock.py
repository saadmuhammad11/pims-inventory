"""The current date and time in the hospital's time zone (APP_TIMEZONE).

The containers run in UTC; "today" for due dates, alerts and report headers
must be the local day, or everything is a day out for the first hours of it.
"""

from datetime import date, datetime

from app.core.config import get_settings


def now() -> datetime:
    return datetime.now(get_settings().timezone)


def today() -> date:
    return now().date()


def local_date(moment: datetime) -> date:
    """The hospital's calendar day of a stored timestamp (stored in UTC: its
    own `.date()` is a day early for the first hours of the local day). A
    naive value is taken as already local."""
    if moment.tzinfo is None:
        return moment.date()
    return moment.astimezone(get_settings().timezone).date()
