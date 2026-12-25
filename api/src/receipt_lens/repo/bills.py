"""Every read and write of bills, photos' fingerprints, shop rules and profiles.

Table `receipt-lens-bills`: partition key `userId` (the Cognito `sub`), sort key `sk`.
Because every query starts from the caller's own `userId`, another person's
bill is simply not found.
"""

import base64
import binascii
import json
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from pydantic import Field

from receipt_lens.aws import clients
from receipt_lens.config import environment
from receipt_lens.dates import today_ist
from receipt_lens.limits import Counter
from receipt_lens.models import Bill
from receipt_lens.repo.dynamo import from_item, to_item, value
from receipt_lens.states import UNFINISHED, BillState

BILL = "BILL#"
PHOTO = "PHOTO#"
SHOP = "SHOP#"
PROFILE = "PROFILE"


class BillRecord(Bill):
    """A bill as stored: the API fields plus bookkeeping the API never shows."""

    user_id: str
    photo_key: str | None = None
    photo_sha256: str | None = None
    photo_bytes: int | None = None
    width: int | None = None
    height: int | None = None
    shop_norm: str | None = None
    claim: dict[str, Any] | None = None
    counted: list[str] = Field(default_factory=list)
    counted_day: str | None = None
    retries: int = 0
    inflight_since: str | None = None
    expires_at: int | None = None


_HIDDEN = {"photo_url", "retries_left"}


def to_record_item(record: BillRecord) -> dict[str, Any]:
    data = record.model_dump(mode="json", by_alias=True, exclude=_HIDDEN, exclude_none=True)
    data["sk"] = BILL + record.bill_id
    data["gsi1sk"] = f"{record.effective_date.isoformat()}#{record.bill_id}"
    if record.state in UNFINISHED:
        data["inflight"] = "1"
        data["inflightSince"] = record.inflight_since or record.created_at
    else:
        data.pop("inflightSince", None)
    return to_item(data)


def from_record_item(item: dict[str, Any]) -> BillRecord:
    data = from_item(item)
    for key in ("sk", "gsi1sk", "inflight"):
        data.pop(key, None)
    return BillRecord.model_validate(data)


class DuplicatePhoto(Exception):
    def __init__(self, bill_id: str, added_at: str) -> None:
        super().__init__(bill_id)
        self.bill_id = bill_id
        self.added_at = added_at


class LimitReached(Exception):
    def __init__(self, counter: Counter) -> None:
        super().__init__(counter.scope)
        self.counter = counter


class AccountDeleted(Exception):
    pass


class VersionConflict(Exception):
    def __init__(self, current: BillRecord | None) -> None:
        super().__init__("version conflict")
        self.current = current


def _table() -> str:
    return environment().bills_table


def _counters() -> str:
    return environment().counters_table


def _key(user_id: str, sk: str) -> dict[str, Any]:
    return {"userId": value(user_id), "sk": value(sk)}


def _reasons(error: Exception) -> list[str]:
    response = getattr(error, "response", {})
    return [r.get("Code", "None") for r in response.get("CancellationReasons", [])]


def counter_update(counter: Counter) -> dict[str, Any]:
    """Add one to a counter, but only while it is below its limit."""
    return {
        "Update": {
            "TableName": _counters(),
            "Key": {"key": value(counter.key)},
            "UpdateExpression": "ADD #n :one SET expiresAt = if_not_exists(expiresAt, :exp)",
            "ConditionExpression": "attribute_not_exists(#n) OR #n < :limit",
            "ExpressionAttributeNames": {"#n": "n"},
            "ExpressionAttributeValues": {
                ":one": value(1),
                ":limit": value(counter.limit),
                ":exp": value(counter.expires_at),
            },
        }
    }


def tombstone_check(user_id: str) -> dict[str, Any]:
    return {
        "ConditionCheck": {
            "TableName": _counters(),
            "Key": {"key": value(f"TOMBSTONE#{user_id}")},
            "ConditionExpression": "attribute_not_exists(#k)",
            "ExpressionAttributeNames": {"#k": "key"},
        }
    }


def create_bill(record: BillRecord, counters: list[Counter]) -> None:
    """Count the read, claim the photo's fingerprint and create the bill, all or nothing."""
    db = clients().dynamodb
    sha = record.photo_sha256 or ""
    items: list[dict[str, Any]] = [counter_update(c) for c in counters]
    photo_index = len(items)
    items.append(
        {
            "Put": {
                "TableName": _table(),
                "Item": to_item(
                    {
                        "userId": record.user_id,
                        "sk": PHOTO + sha,
                        "billId": record.bill_id,
                        "addedAt": record.created_at,
                        "expiresAt": record.expires_at,
                    }
                ),
                "ConditionExpression": "attribute_not_exists(sk)",
            }
        }
    )
    items.append(
        {
            "Put": {
                "TableName": _table(),
                "Item": to_record_item(record),
                "ConditionExpression": "attribute_not_exists(sk)",
            }
        }
    )
    tombstone_index = len(items)
    items.append(tombstone_check(record.user_id))
    try:
        db.transact_write_items(TransactItems=items)  # type: ignore[arg-type]
    except db.exceptions.TransactionCanceledException as error:
        reasons = _reasons(error)
        if len(reasons) > tombstone_index and reasons[tombstone_index] == "ConditionalCheckFailed":
            raise AccountDeleted from error
        if len(reasons) > photo_index and reasons[photo_index] == "ConditionalCheckFailed":
            found = get_item(record.user_id, PHOTO + sha) or {}
            raise DuplicatePhoto(
                str(found.get("billId", "")), str(found.get("addedAt", ""))
            ) from error
        for index, counter in enumerate(counters):
            if index < len(reasons) and reasons[index] == "ConditionalCheckFailed":
                raise LimitReached(counter) from error
        raise


def get_item(user_id: str, sk: str) -> dict[str, Any] | None:
    found = clients().dynamodb.get_item(
        TableName=_table(), Key=_key(user_id, sk), ConsistentRead=True
    )
    return from_item(found["Item"]) if "Item" in found else None


def get_bill(user_id: str, bill_id: str) -> BillRecord | None:
    found = clients().dynamodb.get_item(
        TableName=_table(), Key=_key(user_id, BILL + bill_id), ConsistentRead=True
    )
    return from_record_item(found["Item"]) if "Item" in found else None


def get_bills(user_id: str, bill_ids: list[str]) -> list[BillRecord]:
    """Up to 25 bills by id, for polling. Missing ids are left out."""
    if not bill_ids:
        return []
    keys = [_key(user_id, BILL + b) for b in dict.fromkeys(bill_ids)][:25]
    found = clients().dynamodb.batch_get_item(
        RequestItems={_table(): {"Keys": keys, "ConsistentRead": True}}
    )
    records = [from_record_item(i) for i in found["Responses"].get(_table(), [])]
    order = {b: n for n, b in enumerate(bill_ids)}
    return sorted(records, key=lambda r: order.get(r.bill_id, 0))


@dataclass(frozen=True)
class ListFilter:
    month: str | None = None
    category: str | None = None
    state: str | None = None
    query: str | None = None


def encode_cursor(key: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(from_item(key)).encode()).decode()


class BadCursor(ValueError):
    pass


def decode_cursor(user_id: str, cursor: str) -> dict[str, Any]:
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor.encode()))
    except (binascii.Error, ValueError, UnicodeDecodeError) as error:
        raise BadCursor from error
    if (
        not isinstance(data, dict)
        or data.get("userId") != user_id
        or set(data) != {"userId", "sk", "gsi1sk"}
    ):
        raise BadCursor
    return to_item(data)


def list_bills(
    user_id: str, filters: ListFilter, cursor: str | None, limit: int
) -> tuple[list[BillRecord], str | None]:
    """Newest first by the bill's date. Filters other than month are applied by DynamoDB after reading."""
    db = clients().dynamodb
    names: dict[str, str] = {"#u": "userId"}
    values: dict[str, Any] = {":u": value(user_id)}
    condition = "#u = :u"
    if filters.month:
        condition += " AND begins_with(gsi1sk, :m)"
        values[":m"] = value(filters.month)
    parts = []
    if filters.category:
        parts.append("category = :c")
        values[":c"] = value(filters.category)
    if filters.state:
        names["#s"] = "state"
        parts.append("#s = :s")
        values[":s"] = value(filters.state)
    if filters.query:
        parts.append("contains(shopNorm, :q)")
        values[":q"] = value(normalise_shop(filters.query))
    start = decode_cursor(user_id, cursor) if cursor else None
    records: list[BillRecord] = []
    while True:
        args: dict[str, Any] = {
            "TableName": _table(),
            "IndexName": "gsi1",
            "KeyConditionExpression": condition,
            "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": values,
            "ScanIndexForward": False,
            "Limit": limit - len(records) if not parts else 100,
        }
        if parts:
            args["FilterExpression"] = " AND ".join(parts)
        if start:
            args["ExclusiveStartKey"] = start
        page = db.query(**args)
        for item in page.get("Items", []):
            records.append(from_record_item(item))
            if len(records) == limit:
                last = item
                key = {"userId": last["userId"], "sk": last["sk"], "gsi1sk": last["gsi1sk"]}
                more = "LastEvaluatedKey" in page or item is not page["Items"][-1]
                return records, encode_cursor(key) if more else None
        start = page.get("LastEvaluatedKey")
        if not start:
            return records, None


def bills_in_month(user_id: str, month: str) -> list[BillRecord]:
    db = clients().dynamodb
    records: list[BillRecord] = []
    start: dict[str, Any] | None = None
    while True:
        args: dict[str, Any] = {
            "TableName": _table(),
            "IndexName": "gsi1",
            "KeyConditionExpression": "userId = :u AND begins_with(gsi1sk, :m)",
            "ExpressionAttributeValues": {":u": value(user_id), ":m": value(month)},
        }
        if start:
            args["ExclusiveStartKey"] = start
        page = db.query(**args)
        records.extend(from_record_item(i) for i in page.get("Items", []))
        start = page.get("LastEvaluatedKey")
        if not start:
            return records


def save_bill(record: BillRecord, expected_version: int) -> None:
    """Replace a finished bill, but only if nobody changed it since `expected_version`."""
    db = clients().dynamodb
    try:
        db.put_item(
            TableName=_table(),
            Item=to_record_item(record),
            ConditionExpression="#v = :v",
            ExpressionAttributeNames={"#v": "version"},
            ExpressionAttributeValues={":v": value(expected_version)},
        )
    except db.exceptions.ConditionalCheckFailedException as error:
        raise VersionConflict(get_bill(record.user_id, record.bill_id)) from error


def delete_bill(record: BillRecord, refund: list[Counter]) -> bool:
    """Delete the bill and its fingerprint; give the read back if it was never used.

    The read goes back only in the same transaction that deletes a bill still waiting for its
    photo. Two deletes sent at once, or a delete racing the worker's claim or the janitor, can
    never give one read back twice. Returns whether the read was given back.
    """
    db = clients().dynamodb
    bill_key = _key(record.user_id, BILL + record.bill_id)
    deletes: list[dict[str, Any]] = [{"Delete": {"TableName": _table(), "Key": bill_key}}]
    if record.photo_sha256:
        deletes.append(
            {
                "Delete": {
                    "TableName": _table(),
                    "Key": _key(record.user_id, PHOTO + record.photo_sha256),
                }
            }
        )
    guarded = {
        "Delete": {
            "TableName": _table(),
            "Key": bill_key,
            "ConditionExpression": "#s = :uploading",
            "ExpressionAttributeNames": {"#s": "state"},
            "ExpressionAttributeValues": {":uploading": value(BillState.UPLOADING.value)},
        }
    }
    counters = list(refund)
    while counters:
        items = [guarded, *deletes[1:], *(_give_back(c) for c in counters)]
        try:
            db.transact_write_items(TransactItems=items)  # type: ignore[arg-type]
        except db.exceptions.TransactionCanceledException as error:
            codes = [r.get("Code") for r in error.response.get("CancellationReasons", [])]
            if len(codes) != len(items) or codes[0] != "None":
                break  # the bill moved on or is gone: give nothing back
            first = len(items) - len(counters)
            # Drop counters already at zero (expired) and try again with the rest.
            remaining = [
                c for c, code in zip(counters, codes[first:], strict=True) if code == "None"
            ]
            if len(remaining) == len(counters):
                break  # cancelled for some other reason: never risk a second refund
            counters = remaining
        else:
            return True
    db.transact_write_items(TransactItems=deletes)  # type: ignore[arg-type]
    return False


def _give_back(counter: Counter) -> dict[str, Any]:
    return {
        "Update": {
            "TableName": _counters(),
            "Key": {"key": value(counter.key)},
            "UpdateExpression": "ADD #n :minus",
            "ConditionExpression": "#n > :zero",
            "ExpressionAttributeNames": {"#n": "n"},
            "ExpressionAttributeValues": {":minus": value(-1), ":zero": value(0)},
        }
    }


def claim(
    user_id: str, bill_id: str, token: str, now: datetime, lease_seconds: int
) -> BillRecord | None:
    """Start reading a bill, unless someone else is reading it. Returns the claimed bill or None."""
    db = clients().dynamodb
    now_iso = now.isoformat()
    try:
        found = db.update_item(
            TableName=_table(),
            Key=_key(user_id, BILL + bill_id),
            UpdateExpression=(
                "SET #s = :reading, claim = :claim, updatedAt = :now, inflight = :one, "
                "inflightSince = if_not_exists(inflightSince, :now)"
            ),
            ConditionExpression="#s IN (:uploading, :waiting) OR (#s = :reading AND claim.expiresAt < :epoch)",
            ExpressionAttributeNames={"#s": "state"},
            ExpressionAttributeValues={
                ":reading": value(BillState.READING.value),
                ":uploading": value(BillState.UPLOADING.value),
                ":waiting": value(BillState.WAITING.value),
                ":claim": value(
                    {"token": token, "expiresAt": int(now.timestamp()) + lease_seconds}
                ),
                ":now": value(now_iso),
                ":one": value("1"),
                ":epoch": value(int(now.timestamp())),
            },
            ReturnValues="ALL_NEW",
        )
    except db.exceptions.ConditionalCheckFailedException:
        return None
    return from_record_item(found["Attributes"])


def release(user_id: str, bill_id: str, token: str) -> None:
    """Put a claimed bill back in the queue's hands, for a later attempt."""
    db = clients().dynamodb
    try:
        db.update_item(
            TableName=_table(),
            Key=_key(user_id, BILL + bill_id),
            UpdateExpression="SET #s = :waiting REMOVE claim",
            ConditionExpression="claim.#t = :t",
            ExpressionAttributeNames={"#s": "state", "#t": "token"},
            ExpressionAttributeValues={
                ":waiting": value(BillState.WAITING.value),
                ":t": value(token),
            },
        )
    except db.exceptions.ConditionalCheckFailedException:
        return


def stats_update(day: str, state: BillState, read_ms: int | None) -> dict[str, Any]:
    names = {"#state": state.value}
    values: dict[str, Any] = {":one": value(1), ":exp": value(0)}
    expression = "ADD #state :one"
    if read_ms is not None:
        expression += ", readMsTotal :ms, readCount :one"
        values[":ms"] = value(read_ms)
    expression += " SET expiresAt = if_not_exists(expiresAt, :exp)"
    return {
        "Update": {
            "TableName": _counters(),
            "Key": {"key": value(f"STATS#{day}")},
            "UpdateExpression": expression,
            "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": values,
        }
    }


def finish(
    record: BillRecord, token: str, day: str, read_ms: int | None, stats_expire: int
) -> bool:
    """Write the read bill and count it in the day's stats, once. False if the claim was lost
    (the bill was deleted, or another attempt finished it)."""
    db = clients().dynamodb
    stats = stats_update(day, record.state, read_ms)
    stats["Update"]["ExpressionAttributeValues"][":exp"] = value(stats_expire)
    try:
        db.transact_write_items(
            TransactItems=[
                {
                    "Put": {
                        "TableName": _table(),
                        "Item": to_record_item(record),
                        "ConditionExpression": "claim.#t = :t",
                        "ExpressionAttributeNames": {"#t": "token"},
                        "ExpressionAttributeValues": {":t": value(token)},
                    }
                },
                stats,  # type: ignore[list-item]
            ]
        )
    except db.exceptions.TransactionCanceledException:
        return False
    return True


def find_repeat(record: BillRecord) -> BillRecord | None:
    """Another bill with the same shop, date and total: a likely second photo of the same bill."""
    if not (record.shop_norm and record.bill_date and record.total_minor is not None):
        return None
    page = clients().dynamodb.query(
        TableName=_table(),
        IndexName="gsi1",
        KeyConditionExpression="userId = :u AND begins_with(gsi1sk, :d)",
        FilterExpression="shopNorm = :s AND totalMinor = :t AND currency = :c AND billId <> :b",
        ExpressionAttributeValues={
            ":u": value(record.user_id),
            ":d": value(record.bill_date.isoformat()),
            ":s": value(record.shop_norm),
            ":t": value(record.total_minor),
            ":c": value(record.currency),
            ":b": value(record.bill_id),
        },
    )
    items = page.get("Items", [])
    return from_record_item(items[0]) if items else None


def shop_category(user_id: str, shop_norm: str) -> str | None:
    found = get_item(user_id, SHOP + shop_norm)
    return str(found["category"]) if found else None


def remember_shop_category(
    user_id: str, shop_norm: str, category: str, expires_at: int | None
) -> None:
    clients().dynamodb.put_item(
        TableName=_table(),
        Item=to_item(
            {
                "userId": user_id,
                "sk": SHOP + shop_norm,
                "category": category,
                "expiresAt": expires_at,
            }
        ),
    )


def put_profile(user_id: str, is_guest: bool, created_at: str, expires_at: int | None) -> None:
    clients().dynamodb.put_item(
        TableName=_table(),
        Item=to_item(
            {
                "userId": user_id,
                "sk": PROFILE,
                "isGuest": is_guest,
                "createdAt": created_at,
                "expiresAt": expires_at,
                "guestExpiresAt": expires_at,
            }
        ),
    )


def _write_batches(requests: list[dict[str, Any]]) -> None:
    """Batch writes of 25, sending again whatever DynamoDB could not take the first time."""
    db = clients().dynamodb
    for start in range(0, len(requests), 25):
        pending: dict[str, Any] = {_table(): requests[start : start + 25]}
        for _ in range(5):
            result = db.batch_write_item(RequestItems=pending)
            pending = dict(result.get("UnprocessedItems") or {})
            if not pending:
                break
        else:
            raise RuntimeError("DynamoDB kept refusing a batch write")


def put_records(records: list[BillRecord]) -> None:
    """Write bills, with the fingerprint of each one's photo, such as a guest's sample bills."""
    requests: list[dict[str, Any]] = []
    for record in records:
        requests.append({"PutRequest": {"Item": to_record_item(record)}})
        if record.photo_sha256:
            mark = {
                "userId": record.user_id,
                "sk": PHOTO + record.photo_sha256,
                "billId": record.bill_id,
                "addedAt": record.created_at,
                "expiresAt": record.expires_at,
            }
            requests.append({"PutRequest": {"Item": to_item(mark)}})
    _write_batches(requests)


def all_keys(user_id: str) -> Iterator[dict[str, Any]]:
    db = clients().dynamodb
    start: dict[str, Any] | None = None
    while True:
        args: dict[str, Any] = {
            "TableName": _table(),
            "KeyConditionExpression": "userId = :u",
            "ExpressionAttributeValues": {":u": value(user_id)},
            "ProjectionExpression": "userId, sk",
        }
        if start:
            args["ExclusiveStartKey"] = start
        page = db.query(**args)
        yield from page.get("Items", [])
        start = page.get("LastEvaluatedKey")
        if not start:
            return


def delete_everything(user_id: str) -> int:
    keys = list(all_keys(user_id))
    _write_batches([{"DeleteRequest": {"Key": k}} for k in keys])
    return len(keys)


def in_flight() -> list[dict[str, Any]]:
    """Bills not finished yet, oldest first, from the sparse index."""
    db = clients().dynamodb
    found: list[dict[str, Any]] = []
    start: dict[str, Any] | None = None
    while True:
        args: dict[str, Any] = {
            "TableName": _table(),
            "IndexName": "gsi2",
            "KeyConditionExpression": "inflight = :one",
            "ExpressionAttributeValues": {":one": value("1")},
        }
        if start:
            args["ExclusiveStartKey"] = start
        page = db.query(**args)
        found.extend(from_item(i) for i in page.get("Items", []))
        start = page.get("LastEvaluatedKey")
        if not start:
            return found


def expired_guests(now_epoch: int) -> list[str]:
    """Guest profiles whose 24 hours are up. A scan is fine at this size; see docs/ARCHITECTURE.md."""
    db = clients().dynamodb
    users: list[str] = []
    start: dict[str, Any] | None = None
    while True:
        args: dict[str, Any] = {
            "TableName": _table(),
            "FilterExpression": "sk = :p AND isGuest = :t AND guestExpiresAt < :now",
            "ExpressionAttributeValues": {
                ":p": value(PROFILE),
                ":t": value(True),
                ":now": value(now_epoch),
            },
            "ProjectionExpression": "userId",
        }
        if start:
            args["ExclusiveStartKey"] = start
        page = db.scan(**args)
        users.extend(str(from_item(i)["userId"]) for i in page.get("Items", []))
        start = page.get("LastEvaluatedKey")
        if not start:
            return users


def normalise_shop(name: str) -> str:
    """Case folded, "&" as "and", punctuation dropped, single spaces.

    Vowel signs and viramas are marks, not punctuation: dropping them would make "राम" and "रोम"
    the same shop. NFKC first, so the same letters typed two ways compare equal.
    """
    text = unicodedata.normalize("NFKC", name).casefold().replace("&", " and ")
    cleaned = "".join(ch if unicodedata.category(ch)[0] in "LMN" else " " for ch in text)
    return " ".join(cleaned.split())


def effective_date(bill_date: date | None, created_at: str) -> date:
    return bill_date or today_ist(datetime.fromisoformat(created_at))


def mark_uploaded(user_id: str, bill_id: str, now: str) -> None:
    """uploading → waiting. Doing it twice, or after the worker has started, changes nothing."""
    db = clients().dynamodb
    try:
        db.update_item(
            TableName=_table(),
            Key=_key(user_id, BILL + bill_id),
            UpdateExpression="SET #s = :waiting, updatedAt = :now",
            ConditionExpression="#s = :uploading",
            ExpressionAttributeNames={"#s": "state"},
            ExpressionAttributeValues={
                ":waiting": value(BillState.WAITING.value),
                ":uploading": value(BillState.UPLOADING.value),
                ":now": value(now),
            },
        )
    except db.exceptions.ConditionalCheckFailedException:
        return


def start_retry(record: BillRecord, now: str) -> bool:
    """failed → waiting, counting one of the person's retries. False if the bill changed meanwhile."""
    db = clients().dynamodb
    try:
        db.update_item(
            TableName=_table(),
            Key=_key(record.user_id, BILL + record.bill_id),
            UpdateExpression=(
                "SET #s = :waiting, retries = :retries, version = :next, updatedAt = :now, "
                "inflight = :one, inflightSince = :now REMOVE failure, claim"
            ),
            ConditionExpression="#s = :failed AND version = :version",
            ExpressionAttributeNames={"#s": "state"},
            ExpressionAttributeValues={
                ":waiting": value(BillState.WAITING.value),
                ":failed": value(BillState.FAILED.value),
                ":retries": value(record.retries + 1),
                ":version": value(record.version),
                ":next": value(record.version + 1),
                ":now": value(now),
                ":one": value("1"),
            },
        )
    except db.exceptions.ConditionalCheckFailedException:
        return False
    return True


def fail_stuck(
    item: dict[str, Any], failure: dict[str, str], now: datetime, day: str, stats_expire: int
) -> bool:
    """Mark a bill that has waited or been read for too long as failed, unless it moved on."""
    db = clients().dynamodb
    stats = stats_update(day, BillState.FAILED, None)
    stats["Update"]["ExpressionAttributeValues"][":exp"] = value(stats_expire)
    try:
        db.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": _table(),
                        "Key": _key(str(item["userId"]), str(item["sk"])),
                        "UpdateExpression": (
                            "SET #s = :failed, failure = :failure, updatedAt = :now, version = version + :one "
                            "REMOVE inflight, inflightSince, claim"
                        ),
                        "ConditionExpression": (
                            "#s = :state AND inflightSince = :since AND "
                            "(attribute_not_exists(claim) OR claim.expiresAt < :epoch)"
                        ),
                        "ExpressionAttributeNames": {"#s": "state"},
                        "ExpressionAttributeValues": {
                            ":failed": value(BillState.FAILED.value),
                            ":failure": value(failure),
                            ":now": value(now.isoformat()),
                            ":one": value(1),
                            ":state": value(str(item["state"])),
                            ":since": value(str(item["inflightSince"])),
                            ":epoch": value(int(now.timestamp())),
                        },
                    }
                },
                stats,  # type: ignore[list-item]
            ]
        )
    except db.exceptions.TransactionCanceledException:
        return False
    return True


def newest_month(user_id: str) -> str | None:
    """The month of the person's most recent bill, such as "2026-12"."""
    page = clients().dynamodb.query(
        TableName=_table(),
        IndexName="gsi1",
        KeyConditionExpression="userId = :u",
        ExpressionAttributeValues={":u": value(user_id)},
        ScanIndexForward=False,
        Limit=1,
        ProjectionExpression="gsi1sk",
    )
    items = page.get("Items", [])
    return str(from_item(items[0])["gsi1sk"])[:7] if items else None
