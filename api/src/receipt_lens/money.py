"""Money as whole minor units (paise for rupees). Floating point never touches an amount."""

import re
from decimal import Decimal, InvalidOperation

# Currencies whose minor unit is not hundredths (ISO 4217). Everything else uses 2.
_DECIMALS = {
    "JPY": 0,
    "KRW": 0,
    "VND": 0,
    "CLP": 0,
    "ISK": 0,
    "BHD": 3,
    "KWD": 3,
    "OMR": 3,
    "JOD": 3,
    "TND": 3,
}
_AMOUNT = re.compile(
    r"^(?P<sign>[-−]?)(?P<digits>[0-9][0-9,]*)(?:\.(?P<fraction>[0-9]+))?(?P<trailing>-?)$"  # noqa: RUF001 - U+2212 minus is printed on bills
)


class AmountError(ValueError):
    """The text is not an amount this currency can hold."""


def decimals_for(currency: str) -> int:
    return _DECIMALS.get(currency, 2)


def allowance_minor(currency: str) -> int:
    """The total check allows one major unit of difference: ₹1, $1 or ¥1."""
    return int(10 ** decimals_for(currency))


def to_minor(text: str, currency: str) -> int:
    """Turn a printed amount such as "1,23,456.50" or "-12.00" into minor units.

    Commas are thousands separators in either grouping. A minus sign may lead
    or trail, as some refund slips print "450.00-".
    """
    cleaned = text.strip().replace(" ", "")
    match = _AMOUNT.match(cleaned)
    if not match or (match["sign"] and match["trailing"]):
        raise AmountError(f"not an amount: {text!r}")
    fraction = match["fraction"] or ""
    places = decimals_for(currency)
    if len(fraction) > places:
        raise AmountError(f"too many decimal places for {currency}")
    try:
        value = Decimal(match["digits"].replace(",", "") + "." + (fraction or "0"))
    except InvalidOperation as error:  # pragma: no cover - the pattern only lets digits through
        raise AmountError(f"not an amount: {text!r}") from error
    minor = int(value.scaleb(places))
    return -minor if match["sign"] or match["trailing"] else minor


def plain(minor: int, currency: str) -> str:
    """An amount for a spreadsheet: digits, an optional minus and a point, nothing else."""
    places = decimals_for(currency)
    sign = "-" if minor < 0 else ""
    digits = str(abs(minor)).rjust(places + 1, "0")
    if places == 0:
        return f"{sign}{digits}"
    return f"{sign}{digits[:-places]}.{digits[-places:]}"
