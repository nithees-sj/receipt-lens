"""Runs every hour: removes guests whose 24 hours are up, fails bills stuck in the
pipeline, and removes uploads that never arrived (giving their reads back)."""

from datetime import datetime, timedelta
from typing import Any

from aws_lambda_powertools.metrics import MetricUnit
from aws_lambda_powertools.utilities.typing import LambdaContext

from receipt_lens import bill_rules, storage
from receipt_lens.config import AppConfig, app_config
from receipt_lens.dates import now_utc, today_ist
from receipt_lens.handlers.api import delete_user_data
from receipt_lens.limits import Counter
from receipt_lens.observability import logger, metrics, publish_metrics, tracer
from receipt_lens.repo import bills as repo
from receipt_lens.repo import counters
from receipt_lens.states import BillState

STATS_DAYS = 8


def remove_expired_guests(now: datetime) -> int:
    removed = 0
    for user_id in repo.expired_guests(int(now.timestamp())):
        delete_user_data(user_id, now)
        removed += 1
    return removed


def sweep(now: datetime, config: AppConfig) -> tuple[int, int]:
    """Fail bills waiting or being read for too long; remove uploads abandoned for an hour."""
    stuck = abandoned = 0
    stuck_before = (now - timedelta(minutes=config.stuck_minutes)).isoformat()
    abandoned_before = (now - timedelta(minutes=config.abandoned_upload_minutes)).isoformat()
    stats_expire = int((now + timedelta(days=STATS_DAYS)).timestamp())
    for item in repo.in_flight():
        since = str(item.get("inflightSince", ""))
        state = item.get("state")
        if state == BillState.UPLOADING and since < abandoned_before:
            record = repo.get_bill(str(item["userId"]), str(item["billId"]))
            if record is not None and record.state is BillState.UPLOADING:
                repo.delete_bill(record, [Counter(key, 0, "", 0) for key in record.counted])
                storage.delete_photo(record.photo_key or "")
                abandoned += 1
        elif state in (BillState.WAITING, BillState.READING) and since < stuck_before:
            failure = bill_rules.failure("stuck").model_dump()
            if repo.fail_stuck(item, failure, now, today_ist(now).isoformat(), stats_expire):
                stuck += 1
    return stuck, abandoned


def app_reads_used(now: datetime) -> int:
    return counters.count(f"READS#APP#{today_ist(now).isoformat()}")


@logger.inject_lambda_context(clear_state=True)
@tracer.capture_lambda_handler(capture_response=False)
@publish_metrics
def handler(event: dict[str, Any], context: LambdaContext) -> dict[str, int]:
    now = now_utc()
    config = app_config()
    guests = remove_expired_guests(now)
    stuck, abandoned = sweep(now, config)
    used = app_reads_used(now)
    metrics.add_metric(name="GuestsRemoved", unit=MetricUnit.Count, value=guests)
    metrics.add_metric(name="StuckBillsFailed", unit=MetricUnit.Count, value=stuck)
    metrics.add_metric(
        name="AppReadsUsedPercent",
        unit=MetricUnit.Percent,
        value=100 * used / config.app_reads_per_day,
    )
    result = {
        "guests_removed": guests,
        "stuck_failed": stuck,
        "uploads_removed": abandoned,
        "app_reads_used": used,
    }
    logger.info("janitor finished", extra=result)
    return result
