"""Helpers for driving a whole Receipt Lens backend on moto through the real Lambda handlers.

API calls are API Gateway HTTP API events, with the claims the JWT authorizer would pass.
Photos go into the moto bucket, which sends its storage events to the moto queue; the
worker is then given those queue messages the way Lambda's SQS trigger would.
"""

import base64
import hashlib
import json
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any

import jwt
from PIL import Image

from receipt_lens import aws, config

ROOT = Path(__file__).resolve().parents[3]
SAMPLES = json.loads(
    (ROOT / "api/src/receipt_lens/samples/samples.json").read_text(encoding="utf-8")
)


def sample(sample_id: str) -> dict[str, Any]:
    entries: list[dict[str, Any]] = [*SAMPLES["samples"], *SAMPLES["edge"]]
    return next(s for s in entries if s["sampleId"] == sample_id)


def photo_bytes(sample_id: str, reencode: bool = False) -> bytes:
    """A sample photo's file, or a browser-style smaller re-save of it (different bytes, same picture)."""
    data = (ROOT / "web/public" / str(sample(sample_id)["photo"])).read_bytes()
    if not reencode:
        return data
    with Image.open(BytesIO(data)) as image:
        smaller = image.resize((image.width * 3 // 4, image.height * 3 // 4))
        buffer = BytesIO()
        smaller.save(buffer, "JPEG", quality=80)
    return buffer.getvalue()


@dataclass
class Context:
    function_name: str = "receipt-lens-test"
    memory_limit_in_mb: int = 512
    invoked_function_arn: str = "arn:aws:lambda:ap-south-1:123456789012:function:receipt-lens-test"
    aws_request_id: str = "test-request"


@dataclass
class User:
    user_id: str
    groups: list[str] = field(default_factory=list)

    @property
    def claims(self) -> dict[str, Any]:
        return {
            "sub": self.user_id,
            "token_use": "access",
            "cognito:groups": f"[{' '.join(self.groups)}]",
        }


@dataclass
class Result:
    status: int
    headers: dict[str, str]
    text: str

    @property
    def json(self) -> Any:
        return json.loads(self.text) if self.text else None


class Stack:
    def __init__(self, env: dict[str, str]) -> None:
        self.env = env
        self.secret = env["ORIGIN_SECRET"]

    # ---------------------------------------------------------------- API

    def call(
        self,
        method: str,
        path: str,
        *,
        user: User | None = None,
        body: Any = None,
        headers: dict[str, str] | None = None,
        query: dict[str, str] | None = None,
        from_cloudfront: bool = True,
        claims: dict[str, Any] | None = None,
        raw_body: bytes | None = None,
    ) -> Result:
        from receipt_lens.handlers.api import handler  # noqa: PLC0415 - imported after moto starts

        sent = {k.lower(): v for k, v in (headers or {}).items()}
        if from_cloudfront:
            sent["x-origin-verify"] = self.secret
        if body is not None:
            sent.setdefault("content-type", "application/json")
        context: dict[str, Any] = {
            "accountId": "123456789012",
            "apiId": "local",
            "domainName": "localhost",
            "http": {
                "method": method,
                "path": f"/api{path}",
                "protocol": "HTTP/1.1",
                "sourceIp": "203.0.113.9",
                "userAgent": "pytest",
            },
            "requestId": "test",
            "routeKey": "$default",
            "stage": "$default",
            "time": "25/Dec/2026:10:00:00 +0000",
            "timeEpoch": 0,
        }
        claim_set = claims if claims is not None else (user.claims if user else None)
        if claim_set is not None:
            context["authorizer"] = {"jwt": {"claims": claim_set, "scopes": []}}
        event: dict[str, Any] = {
            "version": "2.0",
            "routeKey": "$default",
            "rawPath": f"/api{path}",
            "rawQueryString": "&".join(f"{k}={v}" for k, v in (query or {}).items()),
            "headers": sent,
            "requestContext": context,
            "isBase64Encoded": False,
        }
        if query:
            event["queryStringParameters"] = query
        if body is not None:
            event["body"] = body if isinstance(body, str) else json.dumps(body)
        if raw_body is not None:  # API Gateway sends a body that is not text base64-encoded
            sent["content-type"] = "application/json"
            event["body"] = base64.b64encode(raw_body).decode()
            event["isBase64Encoded"] = True
        response = handler(event, Context())
        text = response.get("body") or ""
        if response.get("isBase64Encoded"):
            text = base64.b64decode(text).decode()
        return Result(int(response["statusCode"]), dict(response.get("headers") or {}), text)

    # ---------------------------------------------------------------- people

    def member(self, groups: tuple[str, ...] = ()) -> User:
        cognito = aws.clients().cognito
        email = f"person{len(cognito.list_users(UserPoolId=self.env['USER_POOL_ID'])['Users'])}@example.com"
        created = cognito.admin_create_user(
            UserPoolId=self.env["USER_POOL_ID"],
            Username=email,
            MessageAction="SUPPRESS",
            UserAttributes=[
                {"Name": "email", "Value": email},
                {"Name": "email_verified", "Value": "true"},
            ],
        )
        user_id = next(a["Value"] for a in created["User"]["Attributes"] if a["Name"] == "sub")
        for group in groups:
            cognito.admin_add_user_to_group(
                UserPoolId=self.env["USER_POOL_ID"], Username=user_id, GroupName=group
            )
        return User(user_id, list(groups))

    def guest(self) -> tuple[User, dict[str, Any]]:
        started = self.call("POST", "/guest")
        assert started.status == 200, started.text
        claims = jwt.decode(started.json["accessToken"], options={"verify_signature": False})
        assert "guest" in claims["cognito:groups"]
        return User(claims["sub"], ["guest"]), started.json

    # ---------------------------------------------------------------- bills

    def start_bill(self, user: User, data: bytes, source: str = "upload") -> Result:
        with Image.open(BytesIO(data)) as image:
            width, height = image.size
        body = {
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "width": width,
            "height": height,
            "source": source,
        }
        return self.call("POST", "/bills", user=user, body=body)

    def upload(self, user: User, bill_id: str, data: bytes) -> None:
        aws.clients().s3.put_object(
            Bucket=self.env["PHOTO_BUCKET"],
            Key=f"photos/{user.user_id}/{bill_id}.jpg",
            Body=data,
            ContentType="image/jpeg",
        )

    def add_photo(self, user: User, data: bytes, *, say_uploaded: bool = True) -> str:
        created = self.start_bill(user, data)
        assert created.status == 201, created.text
        bill_id = str(created.json["bill"]["billId"])
        self.upload(user, bill_id, data)
        if say_uploaded:
            assert self.call("POST", f"/bills/{bill_id}/uploaded", user=user).status == 200
        return bill_id

    def bill(self, user: User, bill_id: str) -> dict[str, Any]:
        found = self.call("GET", f"/bills/{bill_id}", user=user)
        assert found.status == 200, found.text
        result: dict[str, Any] = found.json
        return result

    # ---------------------------------------------------------------- worker

    def receive(self) -> list[dict[str, Any]]:
        """Queue messages as Lambda's SQS trigger hands them over."""
        sqs = aws.clients().sqs
        found: list[Any] = []
        while True:
            batch = sqs.receive_message(
                QueueUrl=self.env["QUEUE_URL"],
                MaxNumberOfMessages=10,
                MessageSystemAttributeNames=["All"],
            ).get("Messages", [])
            if not batch:
                break
            found.extend(batch)
        return [
            {
                "messageId": m["MessageId"],
                "receiptHandle": m["ReceiptHandle"],
                "body": m["Body"],
                "attributes": m.get("Attributes", {}),
                "eventSource": "aws:sqs",
            }
            for m in found
        ]

    def run_worker(self, rounds: int = 3) -> list[dict[str, Any]]:
        """Hand every waiting message to the worker; delete the ones it finished, as Lambda does."""
        from receipt_lens.handlers.worker import handler  # noqa: PLC0415

        sqs = aws.clients().sqs
        results = []
        for _ in range(rounds):
            messages = self.receive()
            if not messages:
                break
            for message in messages:
                result = handler({"Records": [message]}, Context())
                results.append(result)
                if not result["batchItemFailures"]:
                    sqs.delete_message(
                        QueueUrl=self.env["QUEUE_URL"], ReceiptHandle=message["receiptHandle"]
                    )
                else:
                    # Stands in for time passing: the message's wait is over.
                    sqs.change_message_visibility(
                        QueueUrl=self.env["QUEUE_URL"],
                        ReceiptHandle=message["receiptHandle"],
                        VisibilityTimeout=0,
                    )
        return results

    # ---------------------------------------------------------------- settings

    def set_config(self, **values: Any) -> None:
        aws.clients().ssm.put_parameter(
            Name="/receipt-lens/config", Type="String", Value=json.dumps(values), Overwrite=True
        )
        config.parameters.clear()

    def set_fault_injection(self, on: bool) -> None:
        aws.clients().ssm.put_parameter(
            Name="/receipt-lens/fault-injection",
            Type="String",
            Value="on" if on else "off",
            Overwrite=True,
        )
        config.parameters.clear()

    def queue_depth(self, url_key: str = "QUEUE_URL") -> int:
        found = aws.clients().sqs.get_queue_attributes(
            QueueUrl=self.env[url_key],
            AttributeNames=["ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"],
        )["Attributes"]
        return int(found["ApproximateNumberOfMessages"]) + int(
            found["ApproximateNumberOfMessagesNotVisible"]
        )


def failures(results: list[dict[str, Any]]) -> int:
    return sum(len(r["batchItemFailures"]) for r in results)
