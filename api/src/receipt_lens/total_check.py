"""Do the lines add up to the printed total? The code does this arithmetic, never the model."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from receipt_lens.money import allowance_minor

TaxMode = Literal["added", "included", "none"]
AdjustmentKind = Literal["tax", "charge", "discount", "round_off"]


@dataclass(frozen=True)
class Line:
    kind: AdjustmentKind
    amount_minor: int


@dataclass(frozen=True)
class TotalCheck:
    matched: bool
    tax_mode: TaxMode
    items_minor: int
    expected_minor: int
    difference_minor: int


def check_total(
    item_amounts: Sequence[int], adjustments: Sequence[Line], total_minor: int, currency: str
) -> TotalCheck:
    """Compare the printed total with the lines.

    Items, plus charges, minus discounts (stored as positive amounts taken
    away), plus round-off (signed). Tax is tried both ways: added on top, or
    already inside the prices. The closer reading wins; ties go to "added".
    The bill matches when it is within one major unit of the currency.

    A refund (items that add up below zero) runs the other way: tax and
    charges make the refund bigger and a discount makes it smaller, whatever
    sign the slip prints them with.
    """

    def total_of(kind: AdjustmentKind) -> int:
        return sum(line.amount_minor for line in adjustments if line.kind == kind)

    def size_of(kind: AdjustmentKind) -> int:
        return sum(abs(line.amount_minor) for line in adjustments if line.kind == kind)

    items = sum(item_amounts)
    if items < 0:
        base = items - size_of("charge") + size_of("discount") + total_of("round_off")
        tax = -size_of("tax")
    else:
        base = items + total_of("charge") - total_of("discount") + total_of("round_off")
        tax = total_of("tax")
    options: list[tuple[TaxMode, int]] = (
        [("none", base)] if tax == 0 else [("added", base + tax), ("included", base)]
    )
    mode, expected = min(options, key=lambda option: abs(total_minor - option[1]))
    difference = total_minor - expected
    return TotalCheck(
        matched=abs(difference) <= allowance_minor(currency),
        tax_mode=mode,
        items_minor=items,
        expected_minor=expected,
        difference_minor=difference,
    )
