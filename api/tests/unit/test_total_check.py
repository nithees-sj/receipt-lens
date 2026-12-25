from receipt_lens.total_check import Line, check_total


def test_tax_added_on_top() -> None:
    result = check_total(
        [44500], [Line("tax", 1113), Line("tax", 1113), Line("round_off", -26)], 46700, "INR"
    )
    assert result.matched
    assert result.tax_mode == "added"
    assert result.expected_minor == 46700
    assert result.difference_minor == 0


def test_tax_already_inside_the_prices() -> None:
    result = check_total(
        [191550], [Line("round_off", -50), Line("tax", 4561), Line("tax", 4560)], 191500, "INR"
    )
    assert result.matched
    assert result.tax_mode == "included"


def test_discount_is_taken_away_and_charges_added() -> None:
    assert check_total(
        [50000], [Line("discount", 5000), Line("charge", 4000)], 49000, "INR"
    ).matched


def test_no_tax_lines() -> None:
    result = check_total([20000, 24000], [], 44000, "INR")
    assert result.tax_mode == "none"
    assert result.items_minor == 44000


def test_off_by_twelve_rupees_is_reported() -> None:
    result = check_total([92000], [], 93200, "INR")
    assert not result.matched
    assert result.difference_minor == 1200


def test_one_rupee_is_allowed_but_not_more() -> None:
    assert check_total([10000], [], 10100, "INR").matched
    assert not check_total([10000], [], 10101, "INR").matched
    assert check_total([10000], [], 9900, "INR").matched


def test_refund_is_negative() -> None:
    assert check_total([-169800], [], -169800, "INR").matched


def test_foreign_currency_uses_its_own_unit() -> None:
    assert check_total([1000], [], 1001, "JPY").matched
    assert not check_total([1000], [], 1002, "JPY").matched


def test_ties_go_to_tax_added() -> None:
    # Items 100, tax 2: added expects 102, included expects 100; a total of 101 is equally close.
    assert check_total([10000], [Line("tax", 200)], 10100, "INR").tax_mode == "added"
