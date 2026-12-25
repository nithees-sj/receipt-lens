"""The worker: one storage event in, one read bill out.

SQS delivers at least once, sometimes out of order, so every step is safe to repeat:
the claim lets one attempt at a time read a bill, and the final write only succeeds
for the attempt that holds the claim.
"""

import json
import os
import random
import zlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, NoReturn
from urllib.parse import unquote_plus

from aws_lambda_powertools.metrics import MetricUnit
from aws_lambda_powertools.utilities.typing import LambdaContext
from ulid import ULID

from receipt_lens import bill_rules, storage
from receipt_lens.aws import clients
from receipt_lens.config import AppConfig, app_config, environment, fault_injection_on
from receipt_lens.dates import now_utc, today_ist
from receipt_lens.interpret import interpret
from receipt_lens.models import ReadingInfo
from receipt_lens.observability import log_failure, logger, metrics, publish_metrics, tracer
from receipt_lens.photo_check import NotAPhoto, prepare
from receipt_lens.reader.base import Reader, ReaderBroken, ReaderBusy, ReaderFailed
from receipt_lens.reader.bedrock import BedrockReader
from receipt_lens.reader.fake import FakeReader
from receipt_lens.repo import bills as repo
from receipt_lens.states import FINISHED, BillState

LEASE_SECONDS = 90
STATS_DAYS = 8


class Retry(Exception):
    """Put the message back on the queue, visible again after `delay` seconds."""

    def __init__(self, delay: int) -> None:
        super().__init__(delay)
        self.delay = delay


@dataclass(frozen=True)
class Job:
    user_id: str
    bill_id: str
    key: str
    receive_count: int


def make_reader(config: AppConfig) -> Reader:
    if os.environ.get("READER", "bedrock") == "fake":
        return FakeReader()
    return BedrockReader(config)


def backoff(receive_count: int, cap: int) -> int:
    """Full jitter: anywhere from 1 second up to an exponentially growing ceiling."""
    ceiling = min(cap, 10 * 2**receive_count)
    return max(1, int(random.uniform(0, ceiling)))  # noqa: S311 - jitter, not security


def faulted(bill_id: str, receive_count: int) -> bool:
    """With fault injection on, every fifth bill's first attempt fails once, as if the model were busy."""
    return receive_count == 1 and zlib.crc32(bill_id.encode()) % 5 == 0 and fault_injection_on()


def jobs_in(record: dict[str, Any]) -> list[Job]:
    """The photo keys in one queue message: a storage event, or the API's retry message."""
    try:
        body = json.loads(record["body"])
    except KeyError, json.JSONDecodeError:
        logger.warning("message is not JSON")
        return []
    count = int(record.get("attributes", {}).get("ApproximateReceiveCount", "1"))
    found = []
    for entry in body.get("Records", []) if isinstance(body, dict) else []:
        key = unquote_plus(str(entry.get("s3", {}).get("object", {}).get("key", "")))
        parts = storage.parse_photo_key(key)
        if parts is None:
            logger.warning("message names an unexpected key")
            continue
        found.append(Job(user_id=parts[0], bill_id=parts[1], key=key, receive_count=count))
    return found


def _finish(record: repo.BillRecord, token: str, now: datetime, read_ms: int | None) -> None:
    stats_expire = int((now + timedelta(days=STATS_DAYS)).timestamp())
    if not repo.finish(record, token, today_ist(now).isoformat(), read_ms, stats_expire):
        # The claim was lost: the bill was deleted while it was read, or its account was.
        logger.info("bill gone before the result was written", extra={"bill_id": record.bill_id})
        if repo.get_bill(record.user_id, record.bill_id) is None:
            storage.delete_photo(record.photo_key or "")
        return
    metrics.add_metric(name="BillsFinished", unit=MetricUnit.Count, value=1)
    if record.state is BillState.FAILED:
        metrics.add_metric(name="BillsFailed", unit=MetricUnit.Count, value=1)
    logger.info(
        "bill finished",
        extra={"bill_id": record.bill_id, "state": record.state, "read_ms": read_ms},
    )


def process(job: Job, config: AppConfig, reader: Reader) -> None:
    record = repo.get_bill(job.user_id, job.bill_id)
    if record is None:
        # Uploaded after the bill (or the account) was deleted: keep nothing.
        storage.delete_photo(job.key)
        logger.info("photo without a bill removed", extra={"bill_id": job.bill_id})
        return
    if record.state in FINISHED:
        logger.info("bill already finished", extra={"bill_id": job.bill_id})
        return
    now = now_utc()
    token = str(ULID())
    claimed = repo.claim(job.user_id, job.bill_id, token, now, LEASE_SECONDS)
    if claimed is None:
        # Another attempt holds a live claim. Look again once its lease is over.
        raise Retry(LEASE_SECONDS)

    if faulted(job.bill_id, job.receive_count):
        logger.info("fault injected", extra={"bill_id": job.bill_id})
        _busy(claimed, token, job, config, "FaultInjection")

    try:
        original = storage.read_photo(job.key)
        photo = prepare(original)
    except storage.PhotoMissing:
        _finish(
            bill_rules.apply_failure(claimed, "photo_missing", now_utc()), token, now_utc(), None
        )
        return
    except NotAPhoto:
        _finish(bill_rules.apply_failure(claimed, "bad_file", now_utc()), token, now_utc(), None)
        return

    try:
        result = reader.read(original, photo)
    except ReaderBusy as error:
        _busy(claimed, token, job, config, str(error))
    except ReaderFailed:
        logger.warning("model answer not valid twice", extra={"bill_id": job.bill_id})
        _finish(bill_rules.apply_failure(claimed, "unreadable", now_utc()), token, now_utc(), None)
        return
    except ReaderBroken as error:
        logger.error("model cannot be called", extra={"bill_id": job.bill_id, "code": str(error)})
        _finish(
            bill_rules.apply_failure(claimed, "reader_unavailable", now_utc()),
            token,
            now_utc(),
            None,
        )
        return

    done_at = now_utc()
    reading = interpret(result.answer, today_ist(done_at))
    info = ReadingInfo(
        model_id=result.model_id,
        prompt_version=config.prompt_version,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        latency_ms=result.latency_ms,
        attempts=result.attempts,
        read_at=done_at.isoformat(),
    )
    shop_norm = repo.normalise_shop(reading.shop_name) if reading.shop_name else ""
    shop_rule = repo.shop_category(job.user_id, shop_norm) if shop_norm else None
    read = bill_rules.apply_reading(claimed, reading, info, done_at, shop_rule)
    if read.state is not BillState.NOT_BILL:
        original_bill = repo.find_repeat(read)
        if original_bill is not None:
            read = bill_rules.mark_repeat(read, original_bill)
    metrics.add_metric(name="ReadMs", unit=MetricUnit.Milliseconds, value=result.latency_ms)
    _finish(read, token, done_at, result.latency_ms)


def _busy(claimed: repo.BillRecord, token: str, job: Job, config: AppConfig, code: str) -> NoReturn:
    """The model is busy. Wait in the queue, not in a billed Lambda; give up after the last receive."""
    metrics.add_metric(name="ReaderBusy", unit=MetricUnit.Count, value=1)
    logger.warning(
        "model busy", extra={"bill_id": job.bill_id, "code": code, "receive": job.receive_count}
    )
    if job.receive_count >= config.max_receives:
        _finish(bill_rules.apply_failure(claimed, "reader_busy", now_utc()), token, now_utc(), None)
        raise _Handled
    repo.release(job.user_id, job.bill_id, token)
    raise Retry(backoff(job.receive_count, config.backoff_cap_seconds))


class _Handled(Exception):
    """The message is dealt with; stop processing it."""


def handle_record(record: dict[str, Any], config: AppConfig, reader: Reader) -> bool:
    """True when the message is done with; False to have the queue deliver it again."""
    for job in jobs_in(record):
        try:
            process(job, config, reader)
        except _Handled:
            continue
        except Retry as wait:
            clients().sqs.change_message_visibility(
                QueueUrl=environment().queue_url,
                ReceiptHandle=record["receiptHandle"],
                VisibilityTimeout=wait.delay,
            )
            return False
    return True


@logger.inject_lambda_context(clear_state=True)
@tracer.capture_lambda_handler(capture_response=False)
@publish_metrics
def handler(event: dict[str, Any], context: LambdaContext) -> dict[str, Any]:
    config = app_config()
    reader = make_reader(config)
    failures = []
    for record in event.get("Records", []):
        try:
            done = handle_record(record, config, reader)
        except Exception as error:  # noqa: BLE001 - one bad message must not fail the others
            log_failure("bill could not be processed", error)
            done = False
        if not done:
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
