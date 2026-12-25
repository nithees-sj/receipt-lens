"""Runs the Lambda zip inside AWS's own python3.14 Lambda image, against moto.

The image brings the runtime's Python, its bundled boto3 and botocore, and the runtime
interface emulator, so this checks what the unit tests cannot: that the zip carries every
module it imports, that the handler names resolve, and that the code works with the SDK
version the runtime ships. One guest goes all the way through: a guest session, a bill,
the photo sent with the signed form, the worker reading it, and the janitor's hourly run.

The zip is built for this machine's CPU: the arm64 build needs an arm64 machine or an
emulator. The code and the dependency versions are the same; only the wheels' CPU differs.

    api/.venv/bin/python api/scripts/lambda_image_check.py
"""

import base64
import hashlib
import json
import os
import secrets
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "api/build/lambda-host"
PHOTO = ROOT / "web/public/samples/try/01-nandini-fruits.jpg"
# AWS's base image for the python3.14 runtime, pinned by digest (an image index: every CPU).
IMAGE = "public.ecr.aws/lambda/python:3.14@sha256:ac9733382b5be786342d4b61733b9ffac44c1d8868158137052ac542b20437f7"
# moto in a container too, at the version the tests use, so the check runs the same way on
# Docker Desktop (containers in a VM) and on a Linux CI runner.
MOTO_IMAGE = (
    "motoserver/moto:5.2.7@sha256:9d6a02f85c40484818cece7a5f54cb27ca4a5eabcfe395c8da1462dcd4997219"
)
HANDLERS = ("api", "worker", "janitor")
REGION = "ap-south-1"


def say(text: str) -> None:
    print(text, flush=True)  # noqa: T201 - reports to a person


def docker(*args: str) -> str:
    return subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def post_json(url: str, payload: Any, timeout: float = 70) -> Any:
    request = urllib.request.Request(
        url, json.dumps(payload).encode(), {"content-type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read() or b"null")


@contextmanager
def containers() -> Iterator[list[str]]:
    """Every container started here, stopped and their logs kept on the way out."""
    started: list[str] = []
    try:
        yield started
    finally:
        for number, container in enumerate(started):
            logs = subprocess.run(
                ["docker", "logs", container], capture_output=True, text=True, check=False
            )
            (BUILD.parent / f"lambda-image-{number}.log").write_text(
                logs.stdout + logs.stderr, encoding="utf-8"
            )
            subprocess.run(
                ["docker", "stop", "--time=2", container], capture_output=True, check=False
            )


@contextmanager
def private_network() -> Iterator[str]:
    name = f"receipt-lens-check-{secrets.token_hex(4)}"
    docker("network", "create", name)
    try:
        yield name
    finally:
        subprocess.run(["docker", "network", "rm", name], capture_output=True, check=False)


def published(container: str, port: int) -> str:
    """The 127.0.0.1 address where a container's port was published."""
    host_port = docker("port", container, f"{port}/tcp").splitlines()[0].rsplit(":", 1)[1]
    return f"http://127.0.0.1:{host_port}"


def start_moto(network: str, started: list[str]) -> str:
    container = docker(
        "run",
        "--detach",
        "--rm",
        f"--network={network}",
        "--network-alias=moto",
        "--publish=127.0.0.1::5000",
        MOTO_IMAGE,
    )
    started.append(container)
    url = published(container, 5000)
    deadline = time.monotonic() + 60
    while True:
        try:
            with urllib.request.urlopen(f"{url}/moto-api/", timeout=2):
                return url
        except urllib.error.URLError, ConnectionError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.5)


def start_lambdas(network: str, env: dict[str, str], started: list[str]) -> dict[str, str]:
    """One container per handler, each behind the image's emulator; returns their invoke URLs."""
    urls = {}
    for name in HANDLERS:
        container = docker(
            "run",
            "--detach",
            "--rm",
            f"--network={network}",
            "--publish=127.0.0.1::8080",
            f"--volume={BUILD}:/var/task:ro",
            f"--env=AWS_LAMBDA_FUNCTION_NAME=receipt-lens-{name}",
            *[f"--env={k}={v}" for k, v in env.items()],
            IMAGE,
            f"receipt_lens.handlers.{name}.handler",
        )
        started.append(container)
        urls[name] = f"{published(container, 8080)}/2015-03-31/functions/function/invocations"
    return urls


def invoke(url: str, event: dict[str, Any]) -> Any:
    deadline = time.monotonic() + 30
    while True:
        try:
            return post_json(url, event)
        except urllib.error.URLError, ConnectionError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.5)


class Api:
    def __init__(self, url: str, secret: str) -> None:
        self.url = url
        self.secret = secret

    def call(
        self,
        method: str,
        path: str,
        *,
        claims: dict[str, Any] | None = None,
        body: Any = None,
        from_cloudfront: bool = True,
    ) -> tuple[int, Any]:
        headers = {"cloudfront-viewer-address": "198.51.100.7:51234"}
        if from_cloudfront:
            headers["x-origin-verify"] = self.secret
        if body is not None:
            headers["content-type"] = "application/json"
        context: dict[str, Any] = {
            "accountId": "123456789012",
            "apiId": "local",
            "domainName": "localhost",
            "http": {
                "method": method,
                "path": f"/api{path}",
                "protocol": "HTTP/1.1",
                "sourceIp": "203.0.113.9",
                "userAgent": "lambda-image-check",
            },
            "requestId": str(uuid.uuid4()),
            "routeKey": "$default",
            "stage": "$default",
            "time": "25/Dec/2026:10:00:00 +0000",
            "timeEpoch": int(time.time() * 1000),
        }
        if claims is not None:
            context["authorizer"] = {"jwt": {"claims": claims, "scopes": []}}
        event = {
            "version": "2.0",
            "routeKey": "$default",
            "rawPath": f"/api{path}",
            "rawQueryString": "",
            "headers": headers,
            "requestContext": context,
            "isBase64Encoded": False,
        }
        if body is not None:
            event["body"] = json.dumps(body)
        response = invoke(self.url, event)
        if "statusCode" not in response:
            raise SystemExit(f"FAILED: {method} {path} gave no HTTP response: {response}")
        text = response.get("body") or ""
        if response.get("isBase64Encoded"):
            text = base64.b64decode(text).decode()
        return int(response["statusCode"]), json.loads(text) if text.startswith("{") else text


def token_claims(token: str) -> dict[str, Any]:
    """The access token's claims, as the API Gateway authorizer hands them to the Lambda."""
    payload = token.split(".")[1]
    claims: dict[str, Any] = json.loads(
        base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
    )
    groups = claims.get("cognito:groups")
    if isinstance(groups, list):
        claims["cognito:groups"] = "[" + " ".join(groups) + "]"  # the authorizer's string form
    return claims


def send_form(form: dict[str, Any], photo: bytes) -> int:
    """Send the photo with the signed form, field by field, as the browser does."""
    boundary = secrets.token_hex(16)
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
        for key, value in form["fields"].items()
    ]
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="bill.jpg"\r\n'
        "Content-Type: image/jpeg\r\n\r\n".encode()
        + photo
        + f"\r\n--{boundary}--\r\n".encode()
    )
    request = urllib.request.Request(
        form["url"], b"".join(parts), {"content-type": f"multipart/form-data; boundary={boundary}"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return int(response.status)


def check(condition: bool, what: str) -> None:
    if not condition:
        raise SystemExit(f"FAILED: {what}")
    say(f"ok   {what}")


def main() -> None:
    subprocess.run([str(ROOT / "api/scripts/build_lambda.sh"), "--host"], check=True)
    # Containers stop before their network is removed.
    with private_network() as network, containers() as started:
        moto_url = start_moto(network, started)
        local = {
            "AWS_DEFAULT_REGION": REGION,
            "AWS_REGION": REGION,
            "AWS_ACCESS_KEY_ID": "local",
            "AWS_SECRET_ACCESS_KEY": "local",  # moto accepts any key; not a real one
            "S3_ADDRESSING_STYLE": "path",
        }
        os.environ.update({**local, "AWS_ENDPOINT_URL": moto_url})
        from receipt_lens import aws  # noqa: PLC0415
        from receipt_lens.local.resources import create_all  # noqa: PLC0415

        aws.reset()
        secret = secrets.token_urlsafe(32)
        env = create_all(origin_secret=secret, browser_origin="http://localhost:5173")
        env.pop("ORIGIN_SECRET")
        urls = start_lambdas(
            network,
            {
                **local,
                **env,
                "AWS_ENDPOINT_URL": "http://moto:5000",
                "PUBLIC_STORAGE_URL": moto_url,  # where this script, as the browser, sends photos
                "READER": "fake",
                "POWERTOOLS_SERVICE_NAME": "receipt-lens",
                "POWERTOOLS_METRICS_NAMESPACE": "ReceiptLens",
                "POWERTOOLS_LOG_LEVEL": "INFO",
                "POWERTOOLS_TRACE_DISABLED": "true",  # no X-Ray daemon here
            },
            started,
        )
        run_guest(urls, env, secret, aws.clients().sqs)
    logs = "".join(p.read_text(encoding="utf-8") for p in BUILD.parent.glob("lambda-image-*.log"))
    check(TOKENS[0] not in logs and TOKENS[1] not in logs, "no token appears in the Lambda logs")
    check("Traceback" not in logs, "no Python errors in the Lambda logs")


TOKENS: list[str] = []


def run_guest(urls: dict[str, str], env: dict[str, str], secret: str, sqs: Any) -> None:
    api = Api(urls["api"], secret)
    status, body = api.call("GET", "/health")
    check(status == 200, f"GET /api/health in the Lambda image: {status} {body}")
    status, _ = api.call("GET", "/health", from_cloudfront=False)
    check(status == 403, f"a request that skips CloudFront is refused: {status}")

    status, started = api.call("POST", "/guest")
    check(status == 200, f"POST /api/guest makes a guest: {status}")
    TOKENS.extend((started["accessToken"], started["refreshToken"]))
    claims = token_claims(started["accessToken"])
    status, listed = api.call("GET", "/bills", claims=claims)
    check(status == 200 and len(listed["bills"]) == 8, "the guest has 8 sample bills")

    photo = PHOTO.read_bytes()
    with Image.open(PHOTO) as image:
        width, height = image.size
    status, created = api.call(
        "POST",
        "/bills",
        claims=claims,
        body={
            "sha256": hashlib.sha256(photo).hexdigest(),
            "bytes": len(photo),
            "width": width,
            "height": height,
            "source": "upload",
        },
    )
    check(status == 201, f"POST /api/bills gives a signed upload form: {status}")
    bill_id = created["bill"]["billId"]
    check(
        created["upload"]["fields"].get("tagging", "").find("guest") > 0,
        "the guest's form tags the photo for the 1-day expiry rule",
    )
    check(send_form(created["upload"], photo) in (200, 204), "the photo is sent with the form")
    status, _ = api.call("POST", f"/bills/{bill_id}/uploaded", claims=claims)
    check(status == 200, f"POST /uploaded moves the bill to waiting: {status}")

    # Every message goes to the worker, as Lambda's queue trigger hands them over; the first
    # is storage's own test event, which the worker skips.
    handled = 0
    bill: dict[str, Any] = {"state": "waiting"}
    deadline = time.monotonic() + 30
    while bill.get("state") in ("waiting", "reading") and time.monotonic() < deadline:
        for message in sqs.receive_message(
            QueueUrl=env["QUEUE_URL"], MessageSystemAttributeNames=["All"], WaitTimeSeconds=1
        ).get("Messages", []):
            record = {
                "messageId": message["MessageId"],
                "receiptHandle": message["ReceiptHandle"],
                "body": message["Body"],
                "attributes": message.get("Attributes", {}),
                "messageAttributes": {},
                "eventSource": "aws:sqs",
                "eventSourceARN": f"arn:aws:sqs:{REGION}:123456789012:receipt-lens-bills",
                "awsRegion": REGION,
            }
            result = invoke(urls["worker"], {"Records": [record]})
            check(result == {"batchItemFailures": []}, f"the worker takes message {handled + 1}")
            sqs.delete_message(QueueUrl=env["QUEUE_URL"], ReceiptHandle=message["ReceiptHandle"])
            handled += 1
        status, bill = api.call("GET", f"/bills/{bill_id}", claims=claims)
    check(
        bill["state"] in ("done", "needs_check"),
        f"the bill is read: {bill['state']}, {bill.get('shopName')}, {bill.get('totalMinor')} paise",
    )

    result = invoke(urls["janitor"], {"source": "aws.events", "detail-type": "Scheduled Event"})
    check(isinstance(result, dict) and "errorMessage" not in result, f"the janitor runs: {result}")


if __name__ == "__main__":
    main()
