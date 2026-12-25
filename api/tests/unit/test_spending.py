from datetime import date

from receipt_lens.models import Category
from receipt_lens.repo.bills import BillRecord
from receipt_lens.spending import previous_month, summarise
from receipt_lens.states import BillState


def bill(
    shop: str | None,
    total: int,
    day: int = 1,
    *,
    currency: str = "INR",
    state: BillState = BillState.DONE,
    category: Category | None = Category.FOOD,
    month: int = 12,
) -> BillRecord:
    return BillRecord(
        bill_id=f"{shop}{day}{total}",
        user_id="u",
        state=state,
        version=1,
        effective_date=date(2026, month, day),
        shop_name=shop,
        currency=currency,
        total_minor=total,
        category=category,
        source="upload",
        created_at="2026-12-01T00:00:00+00:00",
        updated_at="2026-12-01T00:00:00+00:00",
    )


def test_previous_month_wraps_the_year() -> None:
    assert previous_month("2026-12") == "2026-11"
    assert previous_month("2027-01") == "2026-12"


def test_only_done_bills_count_and_currencies_are_kept_apart() -> None:
    this_month = [
        bill("Kirana", 50000, 1),
        bill("Kirana", 25000, 3),
        bill("Pharmacy", 12000, 3, category=Category.HEALTH),
        bill("Duty free", 1145, 5, currency="USD"),
        bill("Shop", 99999, 6, state=BillState.NEEDS_CHECK),
        bill("Shop", 99999, 7, state=BillState.FAILED),
    ]
    result = summarise("2026-12", this_month, [bill("Kirana", 1000, 20, month=11)])
    assert [c.currency for c in result.currencies] == ["INR", "USD"]
    inr = result.currencies[0]
    assert (inr.total_minor, inr.bill_count, inr.previous_total_minor) == (87000, 3, 1000)
    assert [(c.category, c.total_minor) for c in inr.by_category] == [
        (Category.FOOD, 75000),
        (Category.HEALTH, 12000),
    ]
    assert [(d.date.day, d.total_minor) for d in inr.by_day] == [(1, 50000), (3, 37000)]
    assert result.currencies[1].previous_total_minor is None
    assert result.not_counted_count == 1


def test_a_refund_lowers_the_total_but_is_never_a_biggest_shop() -> None:
    result = summarise(
        "2026-12",
        [
            bill("Home Centre", 20000, 1),
            bill("Home Centre", -169800, 2),
            bill(None, 500, 3, category=None),
        ],
        [],
    )
    inr = result.currencies[0]
    assert inr.total_minor == 20000 - 169800 + 500
    assert [s.shop_name for s in inr.top_shops] == ["Unknown shop"]
    # Sorted by total: the refund leaves Food below zero, so the bill with no category comes first.
    assert [(c.category, c.total_minor) for c in inr.by_category] == [
        (Category.OTHER, 500),
        (Category.FOOD, -149800),
    ]


def test_at_most_five_top_shops() -> None:
    shops = [bill(f"Shop {n}", 1000 * (n + 1), n + 1) for n in range(7)]
    top = summarise("2026-12", shops, []).currencies[0].top_shops
    assert [s.shop_name for s in top] == ["Shop 6", "Shop 5", "Shop 4", "Shop 3", "Shop 2"]


def test_an_empty_month() -> None:
    result = summarise("2026-12", [], [])
    assert (result.currencies, result.not_counted_count) == ([], 0)
