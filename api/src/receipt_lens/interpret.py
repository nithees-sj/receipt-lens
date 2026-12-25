"""Turn the model's copy of a bill into checked bill fields. All arithmetic happens here."""

from dataclasses import dataclass, field
from datetime import date

from receipt_lens.dates import read_printed_date
from receipt_lens.models import Adjustment, Item, Quality, Reason, TotalCheck
from receipt_lens.money import AmountError, is_known_currency, to_minor
from receipt_lens.reader.schema import ReadAnswer
from receipt_lens.states import REASONS, BillState, state_for
from receipt_lens.total_check import Line, check_total


@dataclass
class Interpretation:
    state: BillState
    shop_name: str | None = None
    bill_date: date | None = None
    bill_date_raw: str | None = None
    currency: str = "INR"
    category: str | None = None
    items: list[Item] = field(default_factory=list)
    adjustments: list[Adjustment] = field(default_factory=list)
    total_minor: int | None = None
    check: TotalCheck | None = None
    reasons: list[Reason] = field(default_factory=list)
    quality: list[Quality] = field(default_factory=list)


def _amount(text: str, currency: str, unreadable: list[str]) -> int:
    """The line's amount; an amount that cannot be read counts as zero and is noted, so the bill
    always goes to the person, even when the rest happens to add up."""
    try:
        return to_minor(text, currency)
    except AmountError:
        unreadable.append(text)
        return 0


def order_reasons(reasons: set[str]) -> list[Reason]:
    return [r for r in REASONS if r in reasons]  # type: ignore[misc]


def checked_lines(
    items: list[Item],
    adjustments: list[Adjustment],
    total_minor: int | None,
    currency: str,
    accepted: bool,
) -> tuple[TotalCheck | None, set[str]]:
    """The total check for some lines, and the reason it adds, if any."""
    if total_minor is None:
        return None, {"total_unreadable"}
    result = check_total(
        [i.amount_minor for i in items],
        [Line(a.kind, a.amount_minor) for a in adjustments],
        total_minor,
        currency,
    )
    check = TotalCheck(
        matched=result.matched,
        tax_mode=result.tax_mode,
        items_minor=result.items_minor,
        expected_minor=result.expected_minor,
        difference_minor=result.difference_minor,
        accepted_by_person=accepted and not result.matched,
    )
    return check, set() if result.matched or check.accepted_by_person else {"total_mismatch"}


def interpret(answer: ReadAnswer, today: date) -> Interpretation:
    if not answer.is_bill:
        return Interpretation(state=BillState.NOT_BILL, quality=list(answer.quality))
    reasons: set[str] = set()
    if answer.bill_count > 1:
        reasons.add("two_bills")
    currency = answer.currency or "INR"
    if answer.currency is not None and not (
        answer.currency_sure and is_known_currency(answer.currency)
    ):
        reasons.add("currency_unclear")
    unreadable: list[str] = []
    items = [
        Item(
            description=i.description,
            quantity=i.quantity,
            amount_minor=_amount(i.amount, currency, unreadable),
        )
        for i in answer.items
    ]
    adjustments = []
    for line in answer.adjustments:
        amount = _amount(line.amount, currency, unreadable)
        adjustments.append(
            Adjustment(
                kind=line.kind,
                label=line.label,
                amount_minor=abs(amount) if line.kind == "discount" else amount,
            )
        )
    total: int | None = None
    if answer.total_text is not None:
        try:
            total = to_minor(answer.total_text, currency)
        except AmountError:
            total = None
    check, check_reasons = checked_lines(items, adjustments, total, currency, accepted=False)
    reasons |= check_reasons
    if unreadable:
        reasons.add("amount_unreadable")
    printed = read_printed_date(answer.date_text, today)
    if printed.reason:
        reasons.add(printed.reason)
    ordered = order_reasons(reasons)
    return Interpretation(
        state=state_for(list(ordered)),
        shop_name=answer.shop_name or None,
        bill_date=printed.value,
        bill_date_raw=answer.date_text,
        currency=currency,
        category=answer.category.value,
        items=items,
        adjustments=adjustments,
        total_minor=total,
        check=check,
        reasons=ordered,
        quality=list(answer.quality),
    )
