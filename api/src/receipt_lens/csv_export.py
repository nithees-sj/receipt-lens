"""A month's bills as CSV that is safe to open in a spreadsheet."""

import csv
import io
from collections.abc import Iterable

from receipt_lens.money import plain
from receipt_lens.repo.bills import BillRecord

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
HEADER = ["Date", "Shop", "Category", "Currency", "Total"]


def safe_text(text: str) -> str:
    """A text cell a spreadsheet would run as a formula gets a leading apostrophe."""
    return f"'{text}" if text.lstrip(" ").startswith(_FORMULA_START) else text


def export(bills: Iterable[BillRecord]) -> str:
    """Newest first. Amount cells are written from integers, so they hold only digits, a minus
    and a point, and stay numbers in a spreadsheet; every text cell is made safe."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(HEADER)
    for bill in sorted(bills, key=lambda b: (b.effective_date, b.bill_id), reverse=True):
        writer.writerow(
            [
                bill.effective_date.isoformat(),
                safe_text(bill.shop_name or ""),
                safe_text(bill.category or ""),
                bill.currency,
                plain(bill.total_minor or 0, bill.currency),
            ]
        )
    return buffer.getvalue()
