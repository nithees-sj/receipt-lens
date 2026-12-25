"""Bill dates. Indian bills print the day first, so DD/MM is read before anything else."""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Literal

# India has kept one fixed offset with no daylight saving since 1945, so a fixed zone is exact
# and needs no time zone files, which a Lambda image may not carry.
IST = timezone(timedelta(hours=5, minutes=30), "IST")
DateReason = Literal["date_missing", "date_ambiguous", "date_future"]

_MONTHS = {
    name: number
    for number, names in enumerate(
        (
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
        ),
        start=1,
    )
    for name in names
}
_NUMERIC = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2}|\d{4})$")
_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_DAY_MONTH_NAME = re.compile(
    r"^(\d{1,2})(?:st|nd|rd|th)?[\s\-/.,]*([a-z]+)[\s\-/.,']*(\d{2}|\d{4})$"
)
# Something must stand between the day and the year: "apr 2026" is a month and a year, never
# the 20th of April 2026.
_MONTH_NAME_DAY = re.compile(
    r"^([a-z]+)[\s\-/.]*(\d{1,2})(?:st|nd|rd|th)?[\s,\-/.']+(\d{2}|\d{4})$"
)
# A time printed after the date, such as "14:32" or "2:32 pm", is not part of it.
_TIME = re.compile(r"[\s,]+\d{1,2}[:.]\d{2}(?:[:.]\d{2})?\s*(?:am|pm|hrs)?$")
# Receipt Lens reads bills from this century. An earlier year is a misread.
_FIRST_YEAR = 2000


@dataclass(frozen=True)
class ReadDate:
    value: date | None
    reason: DateReason | None


def now_utc() -> datetime:
    return datetime.now(UTC)


def today_ist(now: datetime | None = None) -> date:
    return (now or now_utc()).astimezone(IST).date()


def next_midnight_ist(now: datetime | None = None) -> datetime:
    """When today's daily limits reset."""
    today = today_ist(now)
    return datetime.combine(today + timedelta(days=1), datetime.min.time(), IST)


def _year(text: str) -> int:
    return 2000 + int(text) if len(text) == 2 else int(text)


def _make(year: int, month: int, day: int) -> date | None:
    if year < _FIRST_YEAR:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _parse(text: str) -> tuple[date | None, bool]:
    """Return (date, ambiguous). ambiguous means the text looks like a date but cannot be read safely."""
    if match := _NUMERIC.match(text):
        first, second, year = int(match[1]), int(match[2]), _year(match[3])
        # DD/MM first. A month above 12 means the bill used MM/DD, which we never guess.
        if second > 12:
            return None, True
        found = _make(year, second, first)
        return found, found is None
    if match := _ISO.match(text):
        found = _make(int(match[1]), int(match[2]), int(match[3]))
        return found, found is None
    for pattern, day_group, month_group in ((_DAY_MONTH_NAME, 1, 2), (_MONTH_NAME_DAY, 2, 1)):
        if match := pattern.match(text):
            month = _MONTHS.get(match[month_group])
            if month is None:
                return None, True
            found = _make(_year(match[3]), month, int(match[day_group]))
            return found, found is None
    return None, True


def read_printed_date(raw: str | None, today: date) -> ReadDate:
    """Read the date exactly as printed on the bill and say what, if anything, is wrong with it."""
    text = _TIME.sub("", (raw or "").strip().lower())
    if not text:
        return ReadDate(None, "date_missing")
    found, ambiguous = _parse(text)
    if ambiguous or found is None:
        return ReadDate(None, "date_ambiguous")
    if found > today:
        return ReadDate(found, "date_future")
    return ReadDate(found, None)
