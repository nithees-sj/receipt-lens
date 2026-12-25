import re
from pathlib import Path

import pytest

from receipt_lens import money
from receipt_lens.money import (
    MAX_MINOR,
    AmountError,
    allowance_minor,
    decimals_for,
    is_known_currency,
    plain,
    to_minor,
)


@pytest.mark.parametrize(
    ("text", "currency", "minor"),
    [
        ("1,23,456.50", "INR", 12345650),
        ("123,456.50", "INR", 12345650),
        ("12", "INR", 1200),
        ("0.5", "INR", 50),
        ("-450.00", "INR", -45000),
        ("−450.00", "INR", -45000),  # noqa: RUF001 - U+2212 minus
        ("450.00-", "INR", -45000),
        (" 1 915.00 ", "INR", 191500),
        ("114.50", "USD", 11450),
        ("1200", "JPY", 1200),
        ("1.250", "KWD", 1250),
    ],
)
def test_to_minor_reads_printed_amounts(text: str, currency: str, minor: int) -> None:
    assert to_minor(text, currency) == minor


@pytest.mark.parametrize("text", ["", "abc", "1.2.3", "-12.00-", "12.345", ",12", "Rs.12"])
def test_to_minor_refuses_what_is_not_an_amount(text: str) -> None:
    with pytest.raises(AmountError):
        to_minor(text, "INR")


def test_yen_has_no_decimal_places() -> None:
    with pytest.raises(AmountError):
        to_minor("12.5", "JPY")


def test_decimals_and_allowance_follow_the_currency() -> None:
    assert decimals_for("INR") == 2
    assert decimals_for("JPY") == 0
    assert decimals_for("BHD") == 3
    assert allowance_minor("INR") == 100
    assert allowance_minor("JPY") == 1
    assert allowance_minor("KWD") == 1000


@pytest.mark.parametrize(
    ("minor", "currency", "text"),
    [
        (191500, "INR", "1915.00"),
        (-169800, "INR", "-1698.00"),
        (5, "INR", "0.05"),
        (0, "INR", "0.00"),
        (1200, "JPY", "1200"),
        (-7, "KWD", "-0.007"),
    ],
)
def test_plain_writes_only_digits_minus_and_point(minor: int, currency: str, text: str) -> None:
    assert plain(minor, currency) == text


@pytest.mark.parametrize(
    "text",
    [
        "12,34",  # not a grouping: perhaps 12.34 with a decimal comma, perhaps a misread
        "10,00",  # a European decimal comma
        "1,23,4567.00",
        "1234,567",
        "1,2345",
        ",123",
    ],
)
def test_commas_only_count_where_a_grouping_puts_them(text: str) -> None:
    with pytest.raises(AmountError):
        to_minor(text, "INR")


@pytest.mark.parametrize(
    ("text", "minor"),
    [("1,234", 123400), ("12,34,567.89", 123456789), ("1,234,567.89", 123456789)],
)
def test_both_groupings_still_read(text: str, minor: int) -> None:
    assert to_minor(text, "INR") == minor


def test_an_amount_bigger_than_any_bill_is_a_misread() -> None:
    assert to_minor("100,000,000,000.00", "INR") == MAX_MINOR  # ₹10,000 crore is the most
    for text in ("100,000,000,000.01", "99999999999999.99", "-99999999999999.99"):
        with pytest.raises(AmountError):
            to_minor(text, "INR")


@pytest.mark.parametrize(
    ("currency", "places"),
    [
        ("CLP", 0),
        ("ISK", 0),
        ("XOF", 0),
        ("JOD", 3),
        ("TND", 3),
        ("LYD", 3),
        ("IQD", 3),
        ("EUR", 2),
    ],
)
def test_minor_units_follow_iso_4217(currency: str, places: int) -> None:
    assert decimals_for(currency) == places


def test_only_real_currency_codes_are_known() -> None:
    assert is_known_currency("INR") and is_known_currency("AED")
    assert not is_known_currency("ZZZ") and not is_known_currency("RS")


def test_the_web_uses_the_same_minor_units() -> None:
    # The browser formats amounts with its own copy of this table: CLP 1200 must not show as 12.00.
    source = (Path(__file__).parents[3] / "web/src/lib/money.ts").read_text(encoding="utf-8")
    table = source.split("const DECIMALS", 1)[1].split("};", 1)[0]
    web = {code: int(places) for code, places in re.findall(r"([A-Z]{3}): ([0-9])", table)}
    assert web == money._DECIMALS
