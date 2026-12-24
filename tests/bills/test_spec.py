"""The sample catalogue must say what its photos print, and add up where intended."""

import pytest

from tests.bills.spec import GUEST_SAMPLES, TRY_SAMPLES, BillSpec, expected_total_minor

ALL = GUEST_SAMPLES + TRY_SAMPLES
# Lakeview Stationers prints a total twelve rupees too high, on purpose.
DELIBERATELY_WRONG = {"guest-04": 1200}


@pytest.mark.parametrize("spec", ALL, ids=lambda s: s.sample_id)
def test_printed_total_matches_the_lines(spec: BillSpec) -> None:
    difference = spec.printed_total_minor - expected_total_minor(spec)
    assert difference == DELIBERATELY_WRONG.get(spec.sample_id, 0)


def test_ids_and_slugs_are_unique() -> None:
    assert len({s.sample_id for s in ALL}) == len(ALL)
    assert len({s.slug for s in ALL}) == len(ALL)


def test_guest_set_shows_every_kind_of_result() -> None:
    modes = {s.tax_mode for s in GUEST_SAMPLES}
    kinds = {a.kind for s in GUEST_SAMPLES for a in s.adjustments}
    assert len(GUEST_SAMPLES) == 8
    assert modes == {"added", "included", "none"}
    assert {"discount", "round_off", "charge", "tax"} <= kinds
    assert any(s.printed_total_minor < 0 for s in GUEST_SAMPLES), "needs a refund"
    assert any(s.currency != "INR" for s in GUEST_SAMPLES), "needs a foreign currency"
