"""Turning a spreadsheet cell into a typed value. Pure.

Strict where it matters: a value that cannot be read with confidence is
refused with a reason (the row becomes an error the admin can fix) - never
guessed, rounded or silently dropped.
"""

import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from app.core import clock
from app.models.enums import ItemStatus

Cell = str | int | float | bool | None

# What registers write when they mean "nothing".
BLANKS = {"", "-", "--", "---", "n/a", "na", "n.a", "n.a.", "nil", "none", "null", "not available"}
EXCEL_EPOCH = date(1899, 12, 30)
MONTHS = {
    name: number
    for number, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ],
        start=1,
    )
    for name in names
}
_NUMERIC_DATE = re.compile(r"(\d{1,4})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{1,4})")
_DAY_MONTH_NAME = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?[\s/.\-]*([A-Za-z]+)[\s/.\-,]*(\d{2,4})")
_MONTH_NAME_DAY = re.compile(r"([A-Za-z]+)\s*(\d{1,2})(?:st|nd|rd|th)?\s*,?\s*(\d{4})")
_TIME_SUFFIX = re.compile(r"[ T]\d{1,2}:\d{2}(:\d{2})?(\.\d+)?\s*([ap]m)?$", re.IGNORECASE)
_MONEY_NOISE = re.compile(r"(?i)\b(rs|pkr|rupees)\b\.?|/[-=]|,|\s")

STATUS_WORDS: dict[str, ItemStatus] = {
    **dict.fromkeys(
        ("in use", "inuse", "working", "functional", "ok", "active", "operational", "serviceable"),
        ItemStatus.IN_USE,
    ),
    **dict.fromkeys(("in store", "instore", "store", "stored", "spare"), ItemStatus.IN_STORE),
    **dict.fromkeys(
        ("under repair", "repair", "out of order", "faulty", "not working", "unserviceable"),
        ItemStatus.UNDER_REPAIR,
    ),
    **dict.fromkeys(("condemned", "condemn", "written off"), ItemStatus.CONDEMNED),
    **dict.fromkeys(("disposed", "disposed off", "auctioned", "scrapped"), ItemStatus.DISPOSED),
}


class BadValue(ValueError):
    """Carries a short reason, shown beside the row."""


def is_blank(value: Cell) -> bool:
    return value is None or (isinstance(value, str) and value.strip().lower() in BLANKS)


def as_text(value: Cell) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))  # a serial number typed into a number cell: 12345.0
    return str(value).strip()


def as_number(value: Cell) -> int | float:
    """Numbers, including ones stored as text: " 1,200 ", "16.0"."""
    if isinstance(value, bool):
        raise BadValue("is not a number")
    if isinstance(value, int | float):
        return value
    text = str(value).replace(",", "").replace(" ", "")
    if not re.fullmatch(r"-?\d+(\.\d+)?", text):
        raise BadValue(f"'{value}' is not a number")
    number = float(text)
    return int(number) if number.is_integer() else number


def as_money(value: Cell) -> Decimal:
    """ "Rs. 1,25,000/-" -> 125000.00"""
    if isinstance(value, bool):
        raise BadValue("is not an amount")
    text = str(value) if isinstance(value, int | float) else _MONEY_NOISE.sub("", str(value))
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise BadValue(f"'{value}' is not an amount") from None
    if not amount.is_finite() or amount < 0:
        raise BadValue(f"'{value}' is not a valid amount")
    return amount.quantize(Decimal("0.01"))


def as_rating(value: Cell) -> int:
    """Condition 1-10. "8/10" is accepted; words are not."""
    text = as_text(value)
    match = re.fullmatch(r"(\d{1,2})(?:\s*/\s*10)?", text)
    if not match or not 1 <= int(match.group(1)) <= 10:
        raise BadValue(f"'{value}' is not a rating from 1 to 10")
    return int(match.group(1))


def as_boolean(value: Cell) -> bool:
    if isinstance(value, bool):
        return value
    text = as_text(value).lower()
    if text in {"yes", "y", "true", "1"}:
        return True
    if text in {"no", "n", "false", "0"}:
        return False
    raise BadValue(f"'{value}' is not yes or no")


def as_choice(value: Cell, options: list[str]) -> str:
    text = as_text(value).lower()
    for option in options:
        if option.lower() == text:
            return option
    raise BadValue(f"'{value}' is not one of: {', '.join(options)}")


def as_status(value: Cell) -> ItemStatus:
    text = re.sub(r"[\s_\-]+", " ", as_text(value).lower())
    if text in STATUS_WORDS:
        return STATUS_WORDS[text]
    raise BadValue(
        f"'{value}' is not a status (use: in use, in store, under repair, condemned, disposed)"
    )


def _year(text: str) -> int:
    year = int(text)
    if len(text) <= 2:
        # 25 -> 2025, 98 -> 1998: no register lists items bought far in the future.
        year += 2000 if year <= (clock.today().year % 100) + 10 else 1900
    return year


def _build(year: int, month: int, day: int, original: Cell) -> date:
    try:
        result = date(year, month, day)
    except ValueError:
        raise BadValue(f"'{original}' is not a real date") from None
    if not 1950 <= result.year <= 2100:
        raise BadValue(f"'{original}' has an unlikely year ({result.year})")
    return result


def as_date(value: Cell, order: str = "dmy") -> tuple[date, str | None]:
    """(the date, a warning or None). `order` settles 03/04/2021: "dmy" reads
    it as 3 April (the convention in Pakistan), "mdy" as 4 March. A date that
    only makes sense the other way round (13/25/2021 has no month 25) is read
    that way, with a warning."""
    if isinstance(value, bool):
        raise BadValue("is not a date")
    if isinstance(value, int | float):
        # A date cell that lost its formatting shows Excel's day count.
        if 20000 <= value <= 80000:
            result = EXCEL_EPOCH + timedelta(days=int(value))
            return result, f"{value} read as the Excel date {result.isoformat()}"
        if 1900 <= value <= 2100:
            raise BadValue(f"'{value}' is only a year; a full date is needed")
        raise BadValue(f"'{value}' is not a date")

    text = _TIME_SUFFIX.sub("", str(value).strip())
    if re.fullmatch(r"\d{4}", text):
        raise BadValue(f"'{value}' is only a year; a full date is needed")

    if match := _NUMERIC_DATE.fullmatch(text):
        first, second, third = match.groups()
        if len(first) == 4:  # 2021-03-25
            return _build(int(first), int(second), int(third), value), None
        if len(third) == 3 or len(first) > 2:
            raise BadValue(f"'{value}' is not a date")
        a, b, year = int(first), int(second), _year(third)
        day, month = (a, b) if order == "dmy" else (b, a)
        if month > 12 >= day:
            other = "month/day/year" if order == "dmy" else "day/month/year"
            result = _build(year, day, month, value)
            return result, f"'{value}' read as {other}: {result.isoformat()}"
        return _build(year, month, day, value), None

    for pattern, day_group, month_group in ((_DAY_MONTH_NAME, 1, 2), (_MONTH_NAME_DAY, 2, 1)):
        if match := pattern.fullmatch(text):
            month = MONTHS.get(match.group(month_group).lower())
            if month:
                return _build(
                    _year(match.group(3)), month, int(match.group(day_group)), value
                ), None
    raise BadValue(f"'{value}' is not a date")
