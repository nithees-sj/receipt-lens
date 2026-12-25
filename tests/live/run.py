"""Live tests: the deployed app, end to end, with real reads by Bedrock.

    PYTHONPATH=api/src:. api/.venv/bin/python -m tests.live.run load|faults|accuracy|deletion|cost

Settings come from the environment; the live-tests workflow fills them from Terraform's
outputs: SITE_URL, USER_POOL_ID, MEMBER_CLIENT_ID, BILLS_TABLE, COUNTERS_TABLE, PHOTO_BUCKET,
FAULT_PARAMETER and JANITOR_FUNCTION. COGNITO_URL is set only against the local stack.

Each test prints what it measured and writes it to tests/live/results/<test>.json. A
number in the docs comes from one of those files, never from here.
"""

import argparse
import base64
import difflib
import hashlib
import json
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.request
import uuid
import zlib
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

import boto3
from PIL import Image

from receipt_lens import aws
from receipt_lens.dates import today_ist
from receipt_lens.models import Accuracy, LiveTest
from receipt_lens.repo import counters
from tests.live.bills import LiveBill, accuracy_set, ordinary

RESULTS = Path(__file__).parent / "results"
FINISHED = {"done", "needs_check", "failed", "not_bill"}
LOAD_TARGET_SECONDS = 300  # the brief: 100 bills read within 5 minutes


def env(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise SystemExit(f"{name} is not set")
    return value


def say(text: str) -> None:
    print(text, flush=True)  # noqa: T201 - reports to a person


def request(
    method: str, url: str, body: bytes | None = None, headers: dict[str, str] | None = None
) -> tuple[int, dict[str, str], bytes]:
    if not url.startswith(("https://", "http://")):
        raise SystemExit(f"not a web address: {url}")
    req = urllib.request.Request(url, body, headers or {}, method=method)  # noqa: S310 - checked above
    try:
        with urllib.request.urlopen(req, timeout=30) as response:  # noqa: S310
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


class Person:
    """One signed-in user of the app, through the same doors a browser uses."""

    def __init__(self, site: str, token: str) -> None:
        self.site = site.rstrip("/")
        self.token = token

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        headers = {"Authorization": f"Bearer {self.token}"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        for attempt in range(8):  # the API's throttle answers 429; wait and try again
            status, _, raw = request(method, f"{self.site}/api{path}", data, headers)
            if status != 429:
                break
            time.sleep(min(8.0, 0.5 * 2**attempt) * (0.5 + secrets.randbelow(100) / 100))
        return status, json.loads(raw) if raw[:1] in (b"{", b"[") else raw.decode()

    def add(self, photo: bytes) -> tuple[int, str]:
        """Start a bill, send the photo with its signed form, say it was sent."""
        with Image.open(BytesIO(photo)) as image:
            width, height = image.size
        status, created = self.call(
            "POST",
            "/bills",
            {
                "sha256": hashlib.sha256(photo).hexdigest(),
                "bytes": len(photo),
                "width": width,
                "height": height,
                "source": "upload",
            },
        )
        if status != 201:
            return status, created.get("code", "") if isinstance(created, dict) else ""
        bill_id = str(created["bill"]["billId"])
        send_form(created["upload"], photo)
        status, _ = self.call("POST", f"/bills/{bill_id}/uploaded")
        if status != 200:
            raise SystemExit(f"POST /uploaded answered {status}")
        return 201, bill_id

    def wait(self, ids: list[str], timeout: float) -> dict[str, dict[str, Any]]:
        """Poll as the app does until every bill is finished or time is up."""
        latest: dict[str, dict[str, Any]] = {}
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for start in range(0, len(ids), 25):
                status, listed = self.call("GET", f"/bills?ids={','.join(ids[start : start + 25])}")
                if status == 200:
                    latest.update({b["billId"]: b for b in listed["bills"]})
            if len(latest) == len(ids) and all(b["state"] in FINISHED for b in latest.values()):
                break
            time.sleep(3)
        return latest


def send_form(form: dict[str, Any], photo: bytes) -> None:
    boundary = secrets.token_hex(16)
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        for k, v in form["fields"].items()
    ]
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="bill.jpg"\r\n'
        "Content-Type: image/jpeg\r\n\r\n".encode()
        + photo
        + f"\r\n--{boundary}--\r\n".encode()
    )
    status, _, raw = request(
        "POST",
        form["url"],
        b"".join(parts),
        {"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    if status not in (200, 204):
        raise SystemExit(f"storage refused the photo: {status} {raw[:200]!r}")


def cognito(target: str, body: dict[str, Any]) -> dict[str, Any]:
    url = os.environ.get("COGNITO_URL") or f"https://cognito-idp.{env('AWS_REGION')}.amazonaws.com/"
    status, _, raw = request(
        "POST",
        url,
        json.dumps(body).encode(),
        {
            "Content-Type": "application/x-amz-json-1.1",
            "X-Amz-Target": f"AWSCognitoIdentityProviderService.{target}",
        },
    )
    if status != 200:
        raise SystemExit(f"Cognito {target} answered {status}")
    result: dict[str, Any] = json.loads(raw)
    return result


@contextmanager
def member(group: str | None = None) -> Iterator[tuple[Person, str]]:
    """A member made for this test, signed in like the website signs in; removed after."""
    pool = env("USER_POOL_ID")
    idp = aws.clients().cognito
    email = f"live-{uuid.uuid4().hex[:12]}@receipt-lens.invalid"  # .invalid never gets mail
    password = secrets.token_urlsafe(24)
    created = idp.admin_create_user(
        UserPoolId=pool,
        Username=email,
        MessageAction="SUPPRESS",
        UserAttributes=[
            {"Name": "email", "Value": email},
            {"Name": "email_verified", "Value": "true"},
        ],
    )
    user_id = next(a["Value"] for a in created["User"]["Attributes"] if a["Name"] == "sub")
    idp.admin_set_user_password(UserPoolId=pool, Username=email, Password=password, Permanent=True)
    if group:
        idp.admin_add_user_to_group(UserPoolId=pool, Username=email, GroupName=group)
    signed = cognito(
        "InitiateAuth",
        {
            "AuthFlow": "USER_PASSWORD_AUTH",
            "ClientId": env("MEMBER_CLIENT_ID"),
            "AuthParameters": {"USERNAME": email, "PASSWORD": password},
        },
    )
    person = Person(env("SITE_URL"), signed["AuthenticationResult"]["AccessToken"])
    try:
        yield person, user_id
    finally:
        person.call("DELETE", "/account")  # removes the bills, photos and the user


def details(person: Person, ids: list[str]) -> list[dict[str, Any]]:
    found = []
    for bill_id in ids:
        status, bill = person.call("GET", f"/bills/{bill_id}")
        if status == 200:
            found.append(bill)
    return found


def percentile(values: list[float], share: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(share * (len(ordered) - 1)))]


def save(name: str, result: dict[str, Any]) -> dict[str, Any]:
    RESULTS.mkdir(exist_ok=True)
    result = {"test": name, "ranAt": datetime.now(UTC).isoformat(timespec="seconds"), **result}
    (RESULTS / f"{name}.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    say(json.dumps(result, indent=2))
    return result


def send_all(person: Person, bills: list[LiveBill]) -> tuple[list[str], Counter[str], float]:
    """Send every bill at once (6 at a time, as fast as the API's throttle lets us)."""
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=6) as pool:
        answers = list(pool.map(lambda b: person.add(b.photo), bills))
    refused = Counter(code for status, code in answers if status != 201)
    return [code for status, code in answers if status == 201], refused, started


# ------------------------------------------------------------------ the tests


def load(count: int = 100) -> bool:
    bills = ordinary(seed=7, count=count)
    with member("loadtest") as (person, _):
        ids, refused, started = send_all(person, bills)
        sent_seconds = time.monotonic() - started
        finished = person.wait(ids, timeout=15 * 60)
        seconds = time.monotonic() - started
        states = Counter(b["state"] for b in finished.values())
        read = details(person, ids)
    read_ms = [b["reading"]["latencyMs"] for b in read if b.get("reading")]
    attempts = [b["reading"]["attempts"] for b in read if b.get("reading")]
    done = sum(states[s] for s in FINISHED)
    passed = done == count and not refused and states["failed"] == 0
    result = save(
        "load",
        {
            "billsSent": count,
            "refused": dict(refused),
            "secondsToSendAll": round(sent_seconds, 1),
            "secondsUntilAllFinished": round(seconds, 1),
            "targetSeconds": LOAD_TARGET_SECONDS,
            "withinTarget": seconds <= LOAD_TARGET_SECONDS,
            "states": dict(states),
            "readMs": {
                "p50": percentile(read_ms, 0.5),
                "p95": percentile(read_ms, 0.95),
                "max": max(read_ms, default=None),
            },
            "billsReadMoreThanOnce": sum(1 for a in attempts if a > 1),
            "tokens": {
                "input": sum(b["reading"]["inputTokens"] for b in read if b.get("reading")),
                "output": sum(b["reading"]["outputTokens"] for b in read if b.get("reading")),
            },
            "passed": passed,
        },
    )
    publish(result, count, done, seconds)
    return passed


def faults() -> bool:
    """Every fifth bill's first read fails once (the worker's own rule, from its id); five
    photos are sent twice. Every bill must still finish, and the duplicates be refused."""
    ssm = aws.clients().ssm
    parameter = env("FAULT_PARAMETER")
    bills = ordinary(seed=11, count=25)
    ssm.put_parameter(Name=parameter, Value="on", Type="String", Overwrite=True)
    began_ms = int(time.time() * 1000)
    try:
        time.sleep(65)  # the app caches settings for a minute
        with member("loadtest") as (person, _):
            ids, refused, _ = send_all(person, bills)
            again = [person.add(b.photo) for b in bills[:5]]
            finished = person.wait(ids, timeout=10 * 60)
    finally:
        ssm.put_parameter(Name=parameter, Value="off", Type="String", Overwrite=True)
    states = Counter(b["state"] for b in finished.values())
    to_fault = {i for i in ids if zlib.crc32(i.encode()) % 5 == 0}
    faulted_finished = sum(1 for i in to_fault if finished.get(i, {}).get("state") in FINISHED)
    injected = fault_log(began_ms)
    duplicates = Counter(code for _, code in again)
    passed = (
        len(ids) == len(bills)
        and states["failed"] == 0
        and sum(states[s] for s in FINISHED) == len(bills)
        and len(to_fault) >= 1
        and faulted_finished == len(to_fault)
        and (injected is None or injected == to_fault)
        and duplicates == Counter({"duplicate_photo": 5})
    )
    save(
        "faults",
        {
            "billsSent": len(bills),
            "refused": dict(refused),
            "states": dict(states),
            "billsMeantToFailFirst": len(to_fault),
            "ofThoseFinished": faulted_finished,
            "faultsInTheWorkerLog": "not readable on the local stack"
            if injected is None
            else len(injected),
            "duplicatesSent": 5,
            "duplicateAnswers": dict(duplicates),
            "passed": passed,
        },
    )
    return passed


def fault_log(since_ms: int) -> set[str] | None:
    """Bill ids from the worker's "fault injected" log lines (AWS only)."""
    group = os.environ.get("WORKER_LOG_GROUP")
    if not group:
        return None
    time.sleep(30)  # log delivery lags a little
    logs = boto3.client("logs")
    found: set[str] = set()
    for page in logs.get_paginator("filter_log_events").paginate(
        logGroupName=group, startTime=since_ms, filterPattern='"fault injected"'
    ):
        for event in page["events"]:
            message = event["message"]
            found.update(re.findall(r'"bill_id":\s*"([0-9A-Z]{26})"', message))
    return found


def _shop(name: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", name.casefold()).strip()


def accuracy() -> bool:
    bills = accuracy_set()
    with member("loadtest") as (person, _):
        ids, refused, _ = send_all(person, bills)
        person.wait(ids, timeout=10 * 60)
        read = {b["billId"]: b for b in details(person, ids)}
    rows = []
    for bill, bill_id in zip(bills, ids, strict=True):
        got = read.get(bill_id, {})
        truth = bill.truth
        row: dict[str, Any] = {"photo": bill.name, "state": got.get("state")}
        if "result" in truth:
            row["expected"] = truth["result"]
            row["right"] = got.get("state") == truth["result"] and (
                "reason" not in truth or truth["reason"] in got.get("reasons", [])
            )
        else:
            row["total"] = got.get("totalMinor") == truth["totalMinor"]
            row["date"] = got.get("billDate") == truth["billDate"]
            ratio = difflib.SequenceMatcher(
                None, _shop(got.get("shopName") or ""), _shop(truth["shopName"])
            ).ratio()
            row["shop"] = ratio >= 0.85
            row["right"] = row["total"] and row["date"] and row["shop"]
        rows.append(row)
    bills_with_answers = [r for r in rows if "total" in r]

    def share(key: str, of: list[dict[str, Any]]) -> float:
        return round(100 * sum(1 for r in of if r[key]) / len(of), 1)

    summary = {
        "photos": len(rows),
        "refused": dict(refused),
        "totalPercent": share("total", bills_with_answers),
        "datePercent": share("date", bills_with_answers),
        "shopPercent": share("shop", bills_with_answers),
        "hardCasesRight": sum(1 for r in rows if "expected" in r and r["right"]),
        "hardCases": sum(1 for r in rows if "expected" in r),
        "rows": rows,
    }
    save("accuracy", summary)
    return not refused


def cost() -> bool:
    """Cost per bill from the load test's tokens and the price per token in prices.json."""
    measured = json.loads((RESULTS / "load.json").read_text(encoding="utf-8"))
    prices = json.loads((Path(__file__).parent / "prices.json").read_text(encoding="utf-8"))
    tokens = measured["tokens"]
    per_million_in = prices.get("inputUsdPerMillionTokens")
    per_million_out = prices.get("outputUsdPerMillionTokens")
    usd = None
    if per_million_in is not None and per_million_out is not None:
        usd = round(
            tokens["input"] / 1e6 * per_million_in + tokens["output"] / 1e6 * per_million_out, 4
        )
    save(
        "cost",
        {
            "bills": measured["billsSent"],
            "tokens": tokens,
            "prices": prices,
            "bedrockUsdForTheseBills": usd,
            "note": "Bedrock only; other services' cost is read from Cost Explorer by hand"
            if usd is not None
            else "prices.json has no price yet: fill it from the Bedrock pricing page",
        },
    )
    return True


def deletion() -> bool:
    """After 'Delete my account' and after a guest's 24 hours, nothing of theirs is left."""
    s3 = aws.clients().s3
    db = aws.clients().dynamodb
    idp = aws.clients().cognito

    def left_behind(user_id: str) -> dict[str, int]:
        items = db.query(
            TableName=env("BILLS_TABLE"),
            KeyConditionExpression="userId = :u",
            ExpressionAttributeValues={":u": {"S": user_id}},
        )["Count"]
        photos = s3.list_objects_v2(Bucket=env("PHOTO_BUCKET"), Prefix=f"photos/{user_id}/")
        reads = db.get_item(
            TableName=env("COUNTERS_TABLE"),
            Key={"key": {"S": f"READS#USER#{user_id}#{today_ist(datetime.now(UTC)).isoformat()}"}},
        )
        try:
            idp.admin_get_user(UserPoolId=env("USER_POOL_ID"), Username=user_id)
            users = 1
        except idp.exceptions.UserNotFoundException:
            users = 0
        return {
            "items": items,
            "photos": photos.get("KeyCount", 0),
            "readCounters": 1 if "Item" in reads else 0,
            "users": users,
        }

    with member() as (person, user_id):
        ids = [person.add(b.photo)[1] for b in ordinary(seed=21, count=3)]
        person.wait(ids, timeout=5 * 60)
        before = left_behind(user_id)
        status, _ = person.call("DELETE", "/account")
    after_member = left_behind(user_id)

    status_guest, _, started = request("POST", f"{env('SITE_URL').rstrip('/')}/api/guest")
    guest_token = json.loads(started)["accessToken"]
    payload = guest_token.split(".")[1]
    guest_id = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["sub"]
    guest = Person(env("SITE_URL"), guest_token)
    guest.wait([guest.add(ordinary(seed=22, count=1)[0].photo)[1]], timeout=5 * 60)
    db.update_item(  # the guest's 24 hours are up
        TableName=env("BILLS_TABLE"),
        Key={"userId": {"S": guest_id}, "sk": {"S": "PROFILE"}},
        UpdateExpression="SET guestExpiresAt = :past",
        ExpressionAttributeValues={":past": {"N": str(int(time.time()) - 60)}},
    )
    run_janitor()
    after_guest = left_behind(guest_id)
    nothing = {"items": 0, "photos": 0, "readCounters": 0, "users": 0}
    passed = status == 204 and after_member == nothing and after_guest == nothing
    save(
        "deletion",
        {
            "memberBefore": before,
            "deleteAnswer": status,
            "memberAfter": after_member,
            "guestStarted": status_guest,
            "guestAfterItsTime": after_guest,
            "passed": passed,
        },
    )
    return passed


def run_janitor() -> None:
    function = os.environ.get("JANITOR_FUNCTION")
    if function:
        answer = boto3.client("lambda").invoke(FunctionName=function)
        if answer.get("FunctionError"):
            raise SystemExit("the janitor failed")
        return
    from receipt_lens.handlers.janitor import handler  # noqa: PLC0415 - local stack only

    class Context:
        function_name = "receipt-lens-janitor"
        memory_limit_in_mb = 256
        invoked_function_arn = "arn:aws:lambda:ap-south-1:123456789012:function:local"
        aws_request_id = "live-test"

    handler({}, Context())


def publish(result: dict[str, Any], sent: int, finished: int, seconds: float) -> None:
    """The latest load test, for the Behind the scenes page."""
    accuracy_file = RESULTS / "accuracy.json"
    cost_file = RESULTS / "cost.json"
    accuracy_result = json.loads(accuracy_file.read_text()) if accuracy_file.exists() else None
    cost_result = json.loads(cost_file.read_text()) if cost_file.exists() else None
    summary = LiveTest(
        ran_at=result["ranAt"],
        passed=result["passed"],
        summary=f"{finished} of {sent} bills read in {round(seconds)} s",
        bills_sent=sent,
        bills_finished=finished,
        duration_seconds=round(seconds, 1),
        accuracy=None
        if not accuracy_result
        else Accuracy(
            total_percent=accuracy_result["totalPercent"],
            date_percent=accuracy_result["datePercent"],
            shop_percent=accuracy_result["shopPercent"],
        ),
        cost_for_100_bills_usd=(cost_result or {}).get("bedrockUsdForTheseBills"),
    )
    counters.put_live_test(
        json.loads(json.dumps(summary.model_dump(by_alias=True)), parse_float=Decimal)
    )


TESTS: dict[str, Callable[[], bool]] = {
    "load": load,
    "faults": faults,
    "accuracy": accuracy,
    "cost": cost,
    "deletion": deletion,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("tests", nargs="+", choices=[*TESTS, "all"])
    chosen = parser.parse_args().tests
    order = list(TESTS) if "all" in chosen else chosen
    if "all" in chosen:  # accuracy before load, so the status page shows both
        order = ["accuracy", "load", "cost", "faults", "deletion"]
    failed = [name for name in order if not TESTS[name]()]
    if failed:
        say(f"FAILED: {', '.join(failed)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
