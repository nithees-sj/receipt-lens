"""Properties of the total check that must hold for any bill, not just the samples."""

from hypothesis import given
from hypothesis import strategies as st

from receipt_lens.total_check import Line, check_total

amounts = st.integers(min_value=-10_000_000, max_value=10_000_000)
lines = st.lists(
    st.builds(
        Line, st.sampled_from(["tax", "charge", "discount", "round_off"]), st.integers(0, 1_000_000)
    ),
    max_size=6,
)


@given(st.lists(amounts, max_size=30), lines)
def test_a_total_printed_from_the_lines_always_matches(
    items: list[int], adjustments: list[Line]
) -> None:
    tax = sum(a.amount_minor for a in adjustments if a.kind == "tax")
    base = sum(items) + sum(
        a.amount_minor if a.kind != "discount" else -a.amount_minor
        for a in adjustments
        if a.kind != "tax"
    )
    for printed in (base + tax, base):
        result = check_total(items, adjustments, printed, "INR")
        assert result.matched
        assert abs(result.difference_minor) <= 100


@given(st.lists(amounts, min_size=1, max_size=30), lines, amounts)
def test_the_difference_is_the_total_minus_what_was_expected(
    items: list[int], adjustments: list[Line], total: int
) -> None:
    result = check_total(items, adjustments, total, "INR")
    assert result.difference_minor == total - result.expected_minor
    assert result.matched == (abs(result.difference_minor) <= 100)
    assert result.items_minor == sum(items)


@given(st.lists(amounts, max_size=10), st.integers(min_value=101, max_value=10_000_000))
def test_more_than_one_rupee_off_never_matches_without_tax(items: list[int], gap: int) -> None:
    assert not check_total(items, [], sum(items) + gap, "INR").matched
