"""Money as whole minor units (paise for rupees). Floating point never touches an amount."""

import re
from decimal import Decimal, InvalidOperation

# The largest amount stored, in minor units. 10^13 paise is ₹10,000 crore, far above any bill, so
# anything bigger is a misread. It also stays a safe integer in JavaScript (below 2^53).
MAX_MINOR = 10**13

# Currencies whose minor unit is not hundredths (ISO 4217). Everything else uses 2. The web
# keeps the same table in web/src/lib/money.ts; a test keeps the two in step.
_DECIMALS = {
    **dict.fromkeys(
        (
            "BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW",
            "PYG", "RWF", "UGX", "UYI", "VND", "VUV", "XAF", "XOF", "XPF",
        ),
        0,
    ),
    **dict.fromkeys(("BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"), 3),
}  # fmt: skip

# ISO 4217 codes in use. A code outside this list is a misread: the bill gets "currency_unclear".
KNOWN_CURRENCIES = frozenset(
    [
        "AED",
        "AFN",
        "ALL",
        "AMD",
        "AOA",
        "ARS",
        "AUD",
        "AWG",
        "AZN",
        "BAM",
        "BBD",
        "BDT",
        "BGN",
        "BHD",
        "BIF",
        "BMD",
        "BND",
        "BOB",
        "BOV",
        "BRL",
        "BSD",
        "BTN",
        "BWP",
        "BYN",
        "BZD",
        "CAD",
        "CDF",
        "CHE",
        "CHF",
        "CHW",
        "CLF",
        "CLP",
        "CNY",
        "COP",
        "COU",
        "CRC",
        "CUP",
        "CVE",
        "CZK",
        "DJF",
        "DKK",
        "DOP",
        "DZD",
        "EGP",
        "ERN",
        "ETB",
        "EUR",
        "FJD",
        "FKP",
        "GBP",
        "GEL",
        "GHS",
        "GIP",
        "GMD",
        "GNF",
        "GTQ",
        "GYD",
        "HKD",
        "HNL",
        "HTG",
        "HUF",
        "IDR",
        "ILS",
        "INR",
        "IQD",
        "IRR",
        "ISK",
        "JMD",
        "JOD",
        "JPY",
        "KES",
        "KGS",
        "KHR",
        "KMF",
        "KPW",
        "KRW",
        "KWD",
        "KYD",
        "KZT",
        "LAK",
        "LBP",
        "LKR",
        "LRD",
        "LSL",
        "LYD",
        "MAD",
        "MDL",
        "MGA",
        "MKD",
        "MMK",
        "MNT",
        "MOP",
        "MRU",
        "MUR",
        "MVR",
        "MWK",
        "MXN",
        "MXV",
        "MYR",
        "MZN",
        "NAD",
        "NGN",
        "NIO",
        "NOK",
        "NPR",
        "NZD",
        "OMR",
        "PAB",
        "PEN",
        "PGK",
        "PHP",
        "PKR",
        "PLN",
        "PYG",
        "QAR",
        "RON",
        "RSD",
        "RUB",
        "RWF",
        "SAR",
        "SBD",
        "SCR",
        "SDG",
        "SEK",
        "SGD",
        "SHP",
        "SLE",
        "SOS",
        "SRD",
        "SSP",
        "STN",
        "SVC",
        "SYP",
        "SZL",
        "THB",
        "TJS",
        "TMT",
        "TND",
        "TOP",
        "TRY",
        "TTD",
        "TWD",
        "TZS",
        "UAH",
        "UGX",
        "USD",
        "USN",
        "UYI",
        "UYU",
        "UYW",
        "UZS",
        "VED",
        "VES",
        "VND",
        "VUV",
        "WST",
        "XAF",
        "XCD",
        "XCG",
        "XOF",
        "XPF",
        "YER",
        "ZAR",
        "ZMW",
        "ZWG",
    ]
)

_AMOUNT = re.compile(
    r"^(?P<sign>[-−]?)(?P<digits>[0-9][0-9,]*)(?:\.(?P<fraction>[0-9]+))?(?P<trailing>-?)$"  # noqa: RUF001 - U+2212 minus is printed on bills
)
# Commas only where a grouping puts them: 1,234,567 (thousands) or 12,34,567 (Indian lakhs).
# Anything else, such as 12,34 or a decimal comma in 10,00, is a misread we must not guess at.
_GROUPED = re.compile(r"^[0-9]+$|^[0-9]{1,3}(,[0-9]{3})+$|^[0-9]{1,2}(,[0-9]{2})*,[0-9]{3}$")


class AmountError(ValueError):
    """The text is not an amount this currency can hold."""


def decimals_for(currency: str) -> int:
    return _DECIMALS.get(currency, 2)


def is_known_currency(code: str) -> bool:
    return code in KNOWN_CURRENCIES


def allowance_minor(currency: str) -> int:
    """The total check allows one major unit of difference: ₹1, $1 or ¥1."""
    return int(10 ** decimals_for(currency))


def to_minor(text: str, currency: str) -> int:
    """Turn a printed amount such as "1,23,456.50" or "-12.00" into minor units.

    Commas are thousands separators, in either grouping and nowhere else. A
    minus sign may lead or trail, as some refund slips print "450.00-". An
    amount above MAX_MINOR is refused as a misread.
    """
    cleaned = text.strip().replace(" ", "")
    match = _AMOUNT.match(cleaned)
    if not match or (match["sign"] and match["trailing"]) or not _GROUPED.match(match["digits"]):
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
    if minor > MAX_MINOR:
        raise AmountError("larger than any bill")
    return -minor if match["sign"] or match["trailing"] else minor


def plain(minor: int, currency: str) -> str:
    """An amount for a spreadsheet: digits, an optional minus and a point, nothing else."""
    places = decimals_for(currency)
    sign = "-" if minor < 0 else ""
    digits = str(abs(minor)).rjust(places + 1, "0")
    if places == 0:
        return f"{sign}{digits}"
    return f"{sign}{digits[:-places]}.{digits[-places:]}"
