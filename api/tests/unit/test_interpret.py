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
    assert result.reasons == ["total_mismatch"]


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
