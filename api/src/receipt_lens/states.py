"""The states a bill moves through, and what a person may do in each."""

from collections.abc import Sequence
from enum import StrEnum


class BillState(StrEnum):
    UPLOADING = "uploading"
    WAITING = "waiting"
    READING = "reading"
    DONE = "done"
    NEEDS_CHECK = "needs_check"
    FAILED = "failed"
    NOT_BILL = "not_bill"


UNFINISHED = frozenset({BillState.UPLOADING, BillState.WAITING, BillState.READING})
FINISHED = frozenset(BillState) - UNFINISHED
# The worker may start on a bill in these states. "uploading" is allowed because
# the storage event can arrive before the browser says the upload finished.
READABLE = frozenset({BillState.UPLOADING, BillState.WAITING})

REASONS = (
    "total_mismatch",
    "date_missing",
    "date_future",
    "date_ambiguous",
    "total_unreadable",
    "amount_unreadable",
    "two_bills",
    "possible_repeat",
    "currency_unclear",
)


def state_for(reasons: Sequence[str]) -> BillState:
    """A read bill with nothing to check is done; anything else needs the person's check."""
    return BillState.NEEDS_CHECK if reasons else BillState.DONE


def can_edit(state: BillState) -> bool:
    return state in FINISHED


def can_retry(state: BillState, retries_left: int) -> bool:
    return state is BillState.FAILED and retries_left > 0


def can_accept(state: BillState, reasons: Sequence[str]) -> bool:
    """Accept as it is: for a total that truly does not add up, or a bill that only looks like a repeat."""
    return state is BillState.NEEDS_CHECK and bool(
        {"total_mismatch", "possible_repeat"} & set(reasons)
    )
