from receipt_lens.states import (
    FINISHED,
    READABLE,
    UNFINISHED,
    BillState,
    can_accept,
    can_edit,
    can_retry,
    state_for,
)


def test_every_state_is_finished_or_not() -> None:
    assert frozenset(BillState) == FINISHED | UNFINISHED
    assert not FINISHED & UNFINISHED
    assert BillState.READING not in READABLE


def test_reasons_decide_done_or_needs_check() -> None:
    assert state_for([]) is BillState.DONE
    assert state_for(["date_missing"]) is BillState.NEEDS_CHECK


def test_only_finished_bills_can_be_edited() -> None:
    assert can_edit(BillState.DONE)
    assert can_edit(BillState.NOT_BILL)
    assert not can_edit(BillState.READING)


def test_retry_needs_a_failed_bill_and_retries_left() -> None:
    assert can_retry(BillState.FAILED, 1)
    assert not can_retry(BillState.FAILED, 0)
    assert not can_retry(BillState.DONE, 2)


def test_accept_is_for_mismatches_and_repeats() -> None:
    assert can_accept(BillState.NEEDS_CHECK, ["total_mismatch"])
    assert can_accept(BillState.NEEDS_CHECK, ["possible_repeat"])
    assert not can_accept(BillState.NEEDS_CHECK, ["date_missing"])
    assert not can_accept(BillState.DONE, ["total_mismatch"])
