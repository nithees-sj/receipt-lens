"""What happens to a bill: a reading lands, a person corrects it or accepts it, it fails.
Pure functions over BillRecord, shared by the API and the worker, so both apply the same rules."""

from datetime import date, datetime, timedelta
from typing import Any

from ulid import ULID

from receipt_lens.interpret import Interpretation, checked_lines, interpret, order_reasons
from receipt_lens.models import Bill, BillCorrection, BillSummary, Failure, ReadingInfo, RepeatOf
from receipt_lens.repo.bills import BillRecord, effective_date, normalise_shop
from receipt_lens.sample_bills import answer_for_sample, guest_samples, sample_reading
from receipt_lens.states import BillState, state_for

FAILURES = {
    "bad_file": "This file is not a photo we can read.",
    "photo_missing": "The photo did not finish uploading. Delete this bill and add the photo again.",
    "reader_busy": "The reading service was too busy to read this bill.",
    "unreadable": "We could not read this bill clearly. Try again, or type the details in yourself.",
    "reader_unavailable": "The reading service could not be reached. Try again later.",
    "stuck": "Reading this bill took too long and was stopped.",
}
# Trying again cannot help when the file itself is the problem.
NO_RETRY = frozenset({"bad_file", "photo_missing"})
# Reasons a person's correction answers: they chose the currency and checked the lines.
ANSWERED_BY_CORRECTION = frozenset({"two_bills", "currency_unclear"})


def _changed(record: BillRecord, changes: dict[str, Any]) -> BillRecord:
    """A copy with some fields changed, validated like any other bill, so a wrong type cannot slip in."""
    return BillRecord.model_validate({**record.model_dump(by_alias=False), **changes})


def failure(code: str) -> Failure:
    return Failure(code=code, message=FAILURES[code])


def retries_left(record: BillRecord, manual_retries: int) -> int:
    if record.failure and record.failure.code in NO_RETRY:
        return 0
    return max(0, manual_retries - record.retries)


def summary(record: BillRecord) -> BillSummary:
    return BillSummary.model_validate(record.model_dump(include=set(BillSummary.model_fields)))


def public(record: BillRecord, photo_url: str | None, manual_retries: int) -> Bill:
    fields = record.model_dump(include=set(Bill.model_fields) - {"photo_url", "retries_left"})
    return Bill.model_validate(
        {**fields, "photo_url": photo_url, "retries_left": retries_left(record, manual_retries)}
    )


def _date_reason(bill_date: date | None, raw: str | None, today: date) -> str | None:
    if bill_date is None:
        return "date_ambiguous" if raw else "date_missing"
    return "date_future" if bill_date > today else None


def apply_reading(
    record: BillRecord,
    reading: Interpretation,
    info: ReadingInfo,
    now: datetime,
    shop_rule: str | None,
) -> BillRecord:
    """The bill after a reading. The person's own rule for this shop beats the model's category."""
    is_bill = reading.state is not BillState.NOT_BILL
    category = (shop_rule or reading.category) if is_bill else None
    shop_norm = normalise_shop(reading.shop_name) if reading.shop_name else None
    return _changed(
        record,
        {
            "state": reading.state,
            "version": record.version + 1,
            "shop_name": reading.shop_name,
            "shop_norm": shop_norm or None,
            "bill_date": reading.bill_date,
            "bill_date_raw": reading.bill_date_raw,
            "effective_date": effective_date(reading.bill_date, record.created_at),
            "currency": reading.currency,
            "total_minor": reading.total_minor,
            "category": category,
            "category_source": None if not is_bill else ("shop_rule" if shop_rule else "ai"),
            "items": reading.items,
            "adjustments": reading.adjustments,
            "check": reading.check,
            "reasons": reading.reasons,
            "quality": reading.quality,
            "reading": info,
            "failure": None,
            "claim": None,
            "repeat_of": None,
            "inflight_since": None,
            "updated_at": now.isoformat(),
        },
    )


def mark_repeat(record: BillRecord, original: BillRecord) -> BillRecord:
    reasons = order_reasons({*record.reasons, "possible_repeat"})
    return _changed(
        record,
        {
            "reasons": reasons,
            "state": state_for(list(reasons)),
            "repeat_of": RepeatOf(
                bill_id=original.bill_id, shop_name=original.shop_name, bill_date=original.bill_date
            ),
        },
    )


def apply_failure(record: BillRecord, code: str, now: datetime) -> BillRecord:
    return _changed(
        record,
        {
            "state": BillState.FAILED,
            "version": record.version + 1,
            "failure": failure(code),
            "claim": None,
            "inflight_since": None,
            "updated_at": now.isoformat(),
        },
    )


def apply_correction(
    record: BillRecord, change: BillCorrection, today: date, now: datetime
) -> BillRecord:
    """The person's corrections, checked again with the same rules as a reading."""
    accepted = bool(record.check and record.check.accepted_by_person)
    check, check_reasons = checked_lines(
        change.items, change.adjustments, change.total_minor, change.currency, accepted
    )
    reasons = {r for r in record.reasons if r == "possible_repeat"} | check_reasons
    date_reason = _date_reason(change.bill_date, record.bill_date_raw, today)
    if date_reason:
        reasons.add(date_reason)
    ordered = order_reasons(reasons)
    category_source = record.category_source if change.category == record.category else "person"
    return _changed(
        record,
        {
            "state": state_for(list(ordered)),
            "version": record.version + 1,
            "shop_name": change.shop_name or None,
            "shop_norm": normalise_shop(change.shop_name) if change.shop_name else None,
            "bill_date": change.bill_date,
            "effective_date": effective_date(change.bill_date, record.created_at),
            "category": change.category,
            "category_source": category_source if change.category else None,
            "currency": change.currency,
            "items": change.items,
            "adjustments": change.adjustments,
            "total_minor": change.total_minor,
            "check": check,
            "reasons": ordered,
            "failure": None,
            "updated_at": now.isoformat(),
        },
    )


def apply_accept(record: BillRecord, now: datetime) -> BillRecord:
    """Accept as it is: the total stays as printed, and a likely repeat is kept."""
    had_mismatch = "total_mismatch" in record.reasons
    reasons = [r for r in record.reasons if r not in ("total_mismatch", "possible_repeat")]
    check = record.check
    if check is not None and had_mismatch:
        check = check.model_copy(update={"accepted_by_person": True})
    return _changed(
        record,
        {
            "state": state_for(reasons),
            "version": record.version + 1,
            "reasons": reasons,
            "repeat_of": None,
            "check": check,
            "updated_at": now.isoformat(),
        },
    )


def guest_sample_records(
    user_id: str, now: datetime, today: date, expires_at: int
) -> list[BillRecord]:
    """The eight sample bills a guest starts with, read by the same rules as a real bill."""
    records: list[BillRecord] = []
    for index, sample in enumerate(guest_samples()):
        created = now + timedelta(seconds=index)
        reading = interpret(answer_for_sample(sample), today)
        base = BillRecord(
            bill_id=str(ULID.from_datetime(created)),
            user_id=user_id,
            state=BillState.WAITING,
            version=0,
            effective_date=today,
            source="sample",
            created_at=created.isoformat(),
            updated_at=created.isoformat(),
            photo_key="/" + str(sample["photo"]),
            photo_sha256=str(sample["photoSha256"]),
            expires_at=expires_at,
        )
        record = apply_reading(base, reading, sample_reading(created.isoformat()), created, None)
        records.append(record)
    return records


def new_upload(
    user_id: str, request: Any, now: datetime, today: date, expires_at: int | None
) -> BillRecord:
    return BillRecord(
        bill_id=str(ULID.from_datetime(now)),
        user_id=user_id,
        state=BillState.UPLOADING,
        version=1,
        effective_date=today,
        source=request.source,
        created_at=now.isoformat(),
        updated_at=now.isoformat(),
        photo_sha256=request.sha256,
        photo_bytes=request.bytes,
        width=request.width,
        height=request.height,
        inflight_since=now.isoformat(),
        expires_at=expires_at,
    )
