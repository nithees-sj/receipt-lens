"""Counters table `receipt-lens-counters`: limits, daily stats, tombstones and the last live test.

Limit counters only change through conditional updates, so two requests at the
same moment can never both take the last read.
"""

from typing import Any

from receipt_lens.aws import clients
from receipt_lens.config import environment
from receipt_lens.limits import Counter
from receipt_lens.repo.bills import LimitReached, counter_update
from receipt_lens.repo.dynamo import from_item, to_item, value


def _table() -> str:
    return environment().counters_table


def get(key: str) -> dict[str, Any] | None:
    found = clients().dynamodb.get_item(
        TableName=_table(), Key={"key": value(key)}, ConsistentRead=True
    )
    return from_item(found["Item"]) if "Item" in found else None


def count(key: str) -> int:
    found = get(key)
    return int(found.get("n", 0)) if found else 0


def take(counters: list[Counter]) -> None:
    """Add one to each counter, all or nothing. Raises LimitReached naming the first full one."""
    db = clients().dynamodb
    try:
        db.transact_write_items(TransactItems=[counter_update(c) for c in counters])  # type: ignore[misc]
    except db.exceptions.TransactionCanceledException as error:
        reasons = [r.get("Code", "None") for r in error.response.get("CancellationReasons", [])]
        for index, counter in enumerate(counters):
            if index < len(reasons) and reasons[index] == "ConditionalCheckFailed":
                raise LimitReached(counter) from error
        raise


def put_tombstone(user_id: str, expires_at: int) -> None:
    """Marks a deleted account for longer than an access token lives, so no bill can appear for it."""
    clients().dynamodb.put_item(
        TableName=_table(), Item=to_item({"key": f"TOMBSTONE#{user_id}", "expiresAt": expires_at})
    )


def delete(keys: list[str]) -> None:
    db = clients().dynamodb
    for key in keys:
        db.delete_item(TableName=_table(), Key={"key": value(key)})


def stats(day: str) -> dict[str, Any]:
    return get(f"STATS#{day}") or {}


def put_live_test(result: dict[str, Any]) -> None:
    clients().dynamodb.put_item(
        TableName=_table(), Item=to_item({"key": "LIVETEST#latest", **result})
    )


def live_test() -> dict[str, Any] | None:
    found = get("LIVETEST#latest")
    if found:
        found.pop("key", None)
    return found
