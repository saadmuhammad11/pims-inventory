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
