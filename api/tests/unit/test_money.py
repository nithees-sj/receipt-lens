import pytest

from receipt_lens.money import AmountError, allowance_minor, decimals_for, plain, to_minor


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
