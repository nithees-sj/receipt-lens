import csv
import io
from datetime import date

import pytest

from receipt_lens.csv_export import export, safe_text
from receipt_lens.models import Category
from receipt_lens.repo.bills import BillRecord
from receipt_lens.states import BillState


@pytest.mark.parametrize(
    ("text", "safe"),
    [
        ("=SUM(A1:A2)", "'=SUM(A1:A2)"),
        ("+91 shop", "'+91 shop"),
        ("-minus", "'-minus"),
        ("@import", "'@import"),
        ("\tTab", "'\tTab"),
        ("\rReturn", "'\rReturn"),
        ("Kaveri Medicals", "Kaveri Medicals"),
        ("", ""),
    ],
)
def test_text_a_spreadsheet_would_run_gets_an_apostrophe(text: str, safe: str) -> None:
    assert safe_text(text) == safe


def bill(
    bill_id: str, day: int, shop: str | None, total: int | None, currency: str = "INR"
) -> BillRecord:
    return BillRecord(
        bill_id=bill_id,
        user_id="u",
        state=BillState.DONE,
        version=1,
        effective_date=date(2026, 12, day),
        shop_name=shop,
        currency=currency,
        total_minor=total,
        category=Category.FOOD if shop else None,
        source="upload",
        created_at="2026-12-01T00:00:00+00:00",
        updated_at="2026-12-01T00:00:00+00:00",
    )


def test_rows_are_newest_first_with_numeric_amounts() -> None:
    text = export(
        [
            bill("A", 3, "=cmd|' /C calc'!A0", -45000),
            bill("B", 9, None, None),
            bill("C", 5, "Yen shop", 1200, "JPY"),
        ]
    )
    rows = list(csv.reader(io.StringIO(text)))
    assert rows == [
        ["Date", "Shop", "Category", "Currency", "Total"],
        ["2026-12-09", "", "", "INR", "0.00"],
        ["2026-12-05", "Yen shop", "Food", "JPY", "1200"],
        ["2026-12-03", "'=cmd|' /C calc'!A0", "Food", "INR", "-450.00"],
    ]
    assert text.endswith("\r\n")


def test_a_formula_after_leading_spaces_is_made_harmless_too() -> None:
    assert safe_text("  =1+1") == "'  =1+1"
    assert safe_text("  Shop") == "  Shop"
