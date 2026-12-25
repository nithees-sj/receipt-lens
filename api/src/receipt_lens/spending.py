"""A month's spending, worked out from the bills when asked. Only bills that are done count;
bills that need a check are counted separately so the person knows what is missing.
Currencies are never added together."""

from collections import defaultdict
from collections.abc import Callable

from receipt_lens.models import (
    Category,
    CategoryTotal,
    CurrencySpending,
    DayTotal,
    ShopTotal,
    Spending,
)
from receipt_lens.repo.bills import BillRecord
from receipt_lens.states import BillState

TOP_SHOPS = 5


def previous_month(month: str) -> str:
    year, number = int(month[:4]), int(month[5:7])
    return f"{year - 1}-12" if number == 1 else f"{year}-{number - 1:02d}"


def _sum(bills: list[BillRecord]) -> int:
    return sum(b.total_minor or 0 for b in bills)


def _group(
    bills: list[BillRecord], key: Callable[[BillRecord], str]
) -> dict[str, list[BillRecord]]:
    groups: dict[str, list[BillRecord]] = defaultdict(list)
    for bill in bills:
        groups[key(bill)].append(bill)
    return groups


def _currency_order(currency: str) -> tuple[int, str]:
    return (0 if currency == "INR" else 1, currency)


def summarise(month: str, this_month: list[BillRecord], last_month: list[BillRecord]) -> Spending:
    def counted(bills: list[BillRecord]) -> list[BillRecord]:
        return [b for b in bills if b.state is BillState.DONE and b.total_minor is not None]

    now, before = counted(this_month), counted(last_month)
    currencies: list[CurrencySpending] = []
    for currency in sorted({b.currency for b in now}, key=_currency_order):
        bills = [b for b in now if b.currency == currency]
        earlier = [b for b in before if b.currency == currency]
        categories = [
            CategoryTotal(category=Category(name), total_minor=_sum(group), bill_count=len(group))
            for name, group in _group(bills, lambda b: b.category or Category.OTHER).items()
        ]
        days = [
            DayTotal(date=group[0].effective_date, total_minor=_sum(group))
            for group in _group(bills, lambda b: b.effective_date.isoformat()).values()
        ]
        shops = [
            ShopTotal(shop_name=name, total_minor=_sum(group), bill_count=len(group))
            for name, group in _group(bills, lambda b: b.shop_name or "Unknown shop").items()
        ]
        currencies.append(
            CurrencySpending(
                currency=currency,
                total_minor=_sum(bills),
                previous_total_minor=_sum(earlier) if earlier else None,
                bill_count=len(bills),
                by_category=sorted(categories, key=lambda c: (-c.total_minor, c.category.value)),
                by_day=sorted(days, key=lambda d: d.date),
                # A refund can leave a shop at zero or below; that is not a "biggest shop".
                top_shops=sorted(
                    (s for s in shops if s.total_minor > 0),
                    key=lambda s: (-s.total_minor, s.shop_name),
                )[:TOP_SHOPS],
            )
        )
    waiting_for_check = sum(1 for b in this_month if b.state is BillState.NEEDS_CHECK)
    return Spending(month=month, currencies=currencies, not_counted_count=waiting_for_check)
