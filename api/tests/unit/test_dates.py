from datetime import UTC, date, datetime

import pytest

from receipt_lens.dates import ReadDate, next_midnight_ist, read_printed_date, today_ist

TODAY = date(2026, 12, 24)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("03/04/2026", date(2026, 4, 3)),
        ("03-04-26", date(2026, 4, 3)),
        ("21.12.2026", date(2026, 12, 21)),
        ("2026-12-05", date(2026, 12, 5)),
        ("21 Dec 2026", date(2026, 12, 21)),
        ("21-Dec-26", date(2026, 12, 21)),
        ("5th September, 2026", date(2026, 9, 5)),
        ("Dec 21, 2026", date(2026, 12, 21)),
        ("December 1st 2026", date(2026, 12, 1)),
        ("24/12/2026", TODAY),
    ],
)
def test_reads_day_first(raw: str, expected: date) -> None:
    result = read_printed_date(raw, TODAY)
    assert result.value == expected
    assert result.reason is None


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_a_missing_date_says_so(raw: str | None) -> None:
    assert read_printed_date(raw, TODAY).reason == "date_missing"


@pytest.mark.parametrize(
    "raw",
    [
        "04/25/2026",  # month first: never guessed
        "31/02/2026",  # no such day
        "2026-13-01",
        "32 Dec 2026",
        "21 Smarch 2026",
        "Smarch 21, 2026",
        "yesterday",
    ],
)
def test_dates_that_cannot_be_read_safely_need_a_check(raw: str) -> None:
    result = read_printed_date(raw, TODAY)
    assert result.value is None
    assert result.reason == "date_ambiguous"


def test_a_future_date_keeps_its_value_and_needs_a_check() -> None:
    result = read_printed_date("25/12/2026", TODAY)
    assert result.value == date(2026, 12, 25)
    assert result.reason == "date_future"


def test_today_and_midnight_are_in_india() -> None:
    late_utc = datetime(2026, 12, 24, 19, 0, tzinfo=UTC)  # 00:30 on the 25th in India
    assert today_ist(late_utc) == date(2026, 12, 25)
    assert next_midnight_ist(late_utc).isoformat() == "2026-12-26T00:00:00+05:30"
    assert isinstance(today_ist(), date)


@pytest.mark.parametrize("raw", ["Apr 2026", "Dec 2025", "November 2026", "dec2026", "12/2026"])
def test_a_month_and_year_without_a_day_needs_a_check(raw: str) -> None:
    assert read_printed_date(raw, TODAY) == ReadDate(None, "date_ambiguous")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Apr 5 2026", date(2026, 4, 5)),
        ("April 5, 2026", date(2026, 4, 5)),
        ("03/04/2026 14:32", date(2026, 4, 3)),
        ("03/04/2026, 2:32 PM", date(2026, 4, 3)),
        ("03.04.26 14.32", date(2026, 4, 3)),
        ("5 Apr 2026 10:05:59", date(2026, 4, 5)),
    ],
)
def test_a_time_after_the_date_is_left_out(raw: str, expected: date) -> None:
    assert read_printed_date(raw, TODAY) == ReadDate(expected, None)


@pytest.mark.parametrize("raw", ["01/01/0026", "0026-01-01", "5 Apr 1999"])
def test_a_year_before_2000_is_a_misread(raw: str) -> None:
    assert read_printed_date(raw, TODAY) == ReadDate(None, "date_ambiguous")
