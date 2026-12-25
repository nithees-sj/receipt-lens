"""The model only copies what is printed; these rules turn its copy into a checked bill."""

from datetime import date
from typing import Any

from receipt_lens.interpret import interpret
from receipt_lens.models import Category
from receipt_lens.reader.schema import ReadAdjustment, ReadAnswer, ReadItem
from receipt_lens.states import BillState

TODAY = date(2026, 12, 25)


def answer(**changes: Any) -> ReadAnswer:
    base: dict[str, Any] = {
        "is_bill": True,
        "bill_count": 1,
        "shop_name": "Gulmohar Sweets",
        "date_text": "19/12/2026",
        "currency": "INR",
        "currency_sure": True,
        "items": [ReadItem(description="Kaju katli", quantity="1", amount="1,000.00")],
        "adjustments": [
            ReadAdjustment(kind="tax", label="CGST 2.5%", amount="25.00"),
            ReadAdjustment(kind="tax", label="SGST 2.5%", amount="25.00"),
        ],
        "total_text": "1,050.00",
        "category": Category.FOOD,
        "quality": [],
    }
    return ReadAnswer(**{**base, **changes})


def test_a_clean_bill_is_done() -> None:
    result = interpret(answer(), TODAY)
    assert result.state is BillState.DONE
    assert result.total_minor == 105000
    assert result.bill_date == date(2026, 12, 19)
    assert result.check is not None
    assert result.check.tax_mode == "added"
    assert result.category == "Food"


def test_not_a_bill() -> None:
    result = interpret(answer(is_bill=False, quality=["dark"]), TODAY)
    assert result.state is BillState.NOT_BILL
    assert result.items == []
    assert result.quality == ["dark"]


def test_two_bills_in_one_photo() -> None:
    assert interpret(answer(bill_count=2), TODAY).reasons == ["two_bills"]


def test_no_printed_currency_means_rupees() -> None:
    assert interpret(answer(currency=None, currency_sure=False), TODAY).currency == "INR"
    assert interpret(answer(currency=None, currency_sure=False), TODAY).reasons == []


def test_an_unsure_currency_needs_a_check() -> None:
    result = interpret(answer(currency="USD", currency_sure=False), TODAY)
    assert (result.currency, result.reasons) == ("USD", ["currency_unclear"])


def test_an_amount_that_cannot_be_read_counts_as_zero_so_the_total_check_flags_it() -> None:
    bad = ReadItem.model_construct(description="Smudged", quantity=None, amount="1,0,0.0.0")
    result = interpret(answer(items=[bad]), TODAY)
    assert result.items[0].amount_minor == 0
    assert result.reasons == ["total_mismatch", "amount_unreadable"]


def test_a_discount_is_taken_off_whichever_way_it_was_printed() -> None:
    for printed in ("100.00", "-100.00"):
        lines = [ReadAdjustment(kind="discount", label="Offer", amount=printed)]
        result = interpret(answer(adjustments=lines, total_text="900.00"), TODAY)
        assert result.adjustments[0].amount_minor == 10000
        assert result.state is BillState.DONE


def test_a_total_that_cannot_be_read() -> None:
    assert interpret(answer(total_text=None), TODAY).reasons == ["total_unreadable"]
    smudged = answer().model_copy(update={"total_text": "1.0.5"})
    result = interpret(smudged, TODAY)
    assert (result.total_minor, result.check, result.reasons) == (None, None, ["total_unreadable"])


def test_date_problems_need_a_check() -> None:
    assert interpret(answer(date_text=None), TODAY).reasons == ["date_missing"]
    assert interpret(answer(date_text="04/25/2026"), TODAY).reasons == ["date_ambiguous"]
    assert interpret(answer(date_text="01/01/2027"), TODAY).reasons == ["date_future"]


def test_reasons_come_in_a_fixed_order() -> None:
    result = interpret(answer(bill_count=2, date_text=None, total_text="5.00"), TODAY)
    assert result.reasons == ["total_mismatch", "date_missing", "two_bills"]


def test_a_blank_shop_name_is_no_shop_name() -> None:
    assert interpret(answer(shop_name=""), TODAY).shop_name is None


def test_an_amount_too_big_for_any_bill_goes_to_the_person_and_never_crashes() -> None:
    # A bill whose printed text pushes an absurd number must not crash the worker (which would
    # call the model again on every retry) or reach the app as an unsafe number.
    huge = "99,99,99,99,99,999.99"
    result = interpret(
        answer(items=[ReadItem(description="Anything", quantity=None, amount=huge)]), TODAY
    )
    assert result.state is BillState.NEEDS_CHECK
    assert "amount_unreadable" in result.reasons
    huge_total = interpret(answer(total_text=huge), TODAY)
    assert huge_total.total_minor is None
    assert "total_unreadable" in huge_total.reasons


def test_a_line_that_cannot_be_read_needs_a_check_even_when_the_rest_adds_up() -> None:
    # "0.995" has three decimals, which rupees cannot hold. Counting it as zero would leave
    # the bill within ₹1 and mark it done.
    lines = [
        ReadItem(description="Kaju katli", quantity="1", amount="1,000.00"),
        ReadItem(description="Bag", quantity="1", amount="0.995"),
    ]
    result = interpret(answer(items=lines), TODAY)
    assert result.check is not None and result.check.matched
    assert result.reasons == ["amount_unreadable"]
    assert result.state is BillState.NEEDS_CHECK


def test_a_currency_code_that_does_not_exist_is_unclear() -> None:
    result = interpret(answer(currency="ZZZ"), TODAY)
    assert result.reasons == ["currency_unclear"]


def test_a_refund_with_a_discount_adds_up() -> None:
    # A credit note for ₹1,000 of goods bought with ₹100 off gives back ₹900.
    for printed in ("100.00", "-100.00"):
        result = interpret(
            answer(
                items=[ReadItem(description="Returned saree", quantity="1", amount="-1,000.00")],
                adjustments=[ReadAdjustment(kind="discount", label="Discount", amount=printed)],
                total_text="-900.00",
            ),
            TODAY,
        )
        assert result.state is BillState.DONE, printed
        assert result.total_minor == -90000


def test_a_refund_with_tax_adds_up_whatever_sign_the_tax_is_printed_with() -> None:
    for printed in ("50.00", "-50.00"):
        result = interpret(
            answer(
                items=[ReadItem(description="Returned sweets", quantity="1", amount="-1,000.00")],
                adjustments=[ReadAdjustment(kind="tax", label="GST 5%", amount=printed)],
                total_text="-1,050.00",
            ),
            TODAY,
        )
        assert result.state is BillState.DONE, printed
        assert result.check is not None and result.check.tax_mode == "added"


def test_a_category_in_another_case_or_outside_the_list_never_fails_the_bill() -> None:
    assert answer(category="food").category is Category.FOOD
    assert answer(category=" BILLS AND UTILITIES ").category is Category.BILLS
    assert answer(category="Crypto").category is Category.OTHER  # e.g. text printed on the bill


def test_photo_notes_outside_the_list_are_dropped() -> None:
    assert answer(quality=["dark", "sticky", "dark"]).quality == ["dark"]
