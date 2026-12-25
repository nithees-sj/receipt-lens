"""The whole backend on this machine, without AWS: `python -m receipt_lens.local.server`.

- moto, in server mode, stands in for DynamoDB, S3, SQS, Cognito and Parameter Store;
- an HTTP adapter turns each request into the event API Gateway would send, after checking
  the sign-in token the way the HTTP API's JWT authorizer does, and adds CloudFront's header;
- a loop hands queue messages to the worker, as Lambda's SQS trigger would;
- the janitor runs every 15 minutes.

The model is the fake reader unless READER=bedrock is set (which needs real AWS access).
"""

import argparse
import base64
import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import jwt
from moto.server import ThreadedMotoServer

PUBLIC = {("GET", "/api/health"), ("GET", "/api/status"), ("POST", "/api/guest")}
REGION = "ap-south-1"


@dataclass(frozen=True)
class Settings:
    port: int
    moto_port: int
    web_origin: str
    env_file: Path | None


class Authorizer:
    """What API Gateway's JWT authorizer checks: signature, expiry, issuer and app client."""

    def __init__(self, moto_url: str, pool_id: str, clients: set[str]) -> None:
        self.issuer = f"https://cognito-idp.{REGION}.amazonaws.com/{pool_id}"
        self.keys = jwt.PyJWKClient(f"{moto_url}/{pool_id}/.well-known/jwks.json")
        self.clients = clients

    def claims(self, header: str | None) -> dict[str, Any] | None:
        if not header or not header.lower().startswith("bearer "):
            return None
        token = header[7:].strip()
        try:
            key = self.keys.get_signing_key_from_jwt(token)
            claims: dict[str, Any] = jwt.decode(
                token,
                key.key,
                algorithms=["RS256"],
                issuer=self.issuer,
                options={"require": ["exp", "sub"]},
            )
        except jwt.PyJWTError:
            return None
        if claims.get("token_use") != "access" or claims.get("client_id") not in self.clients:
            return None
        # API Gateway passes list claims as text such as "[guest]".
        groups = claims.get("cognito:groups")
        if isinstance(groups, list):
            claims["cognito:groups"] = f"[{' '.join(groups)}]"
        return claims


class Context:
    function_name = "receipt-lens-local"
    memory_limit_in_mb = 512
    invoked_function_arn = f"arn:aws:lambda:{REGION}:123456789012:function:receipt-lens-local"
    aws_request_id = "local"


def make_handler(authorizer: Authorizer, origin_secret: str) -> type[BaseHTTPRequestHandler]:
    from receipt_lens.handlers.api import handler  # noqa: PLC0415 - after the environment is set

    class Adapter(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - the base class's name
            return  # the Lambda's own logs are enough

        def _serve(self) -> None:
            parts = urlsplit(self.path)
            if not parts.path.startswith("/api/"):
                self._send(404, {"Content-Type": "application/json"}, b'{"message":"Not Found"}')
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else None
            context: dict[str, Any] = {
                "accountId": "123456789012",
                "apiId": "local",
                "domainName": "localhost",
                "http": {
                    "method": self.command,
                    "path": parts.path,
                    "protocol": "HTTP/1.1",
                    "sourceIp": self.client_address[0],
                    "userAgent": self.headers.get("User-Agent", ""),
                },
                "requestId": "local",
                "routeKey": "$default",
                "stage": "$default",
                "time": time.strftime("%d/%b/%Y:%H:%M:%S +0000", time.gmtime()),
                "timeEpoch": int(time.time() * 1000),
            }
            if (self.command, parts.path) not in PUBLIC:
                claims = authorizer.claims(self.headers.get("Authorization"))
                if claims is None:
                    self._send(
                        401, {"Content-Type": "application/json"}, b'{"message":"Unauthorized"}'
                    )
                    return
                context["authorizer"] = {"jwt": {"claims": claims, "scopes": []}}
            headers = {k.lower(): v for k, v in self.headers.items()}
            headers["x-origin-verify"] = origin_secret  # CloudFront adds this in AWS
            headers["cloudfront-viewer-address"] = (
                f"{self.client_address[0]}:{self.client_address[1]}"
            )
            event: dict[str, Any] = {
                "version": "2.0",
                "routeKey": "$default",
                "rawPath": parts.path,
                "rawQueryString": parts.query,
                "headers": headers,
                "requestContext": context,
                "isBase64Encoded": False,
            }
            if parts.query:
                event["queryStringParameters"] = dict(
                    parse_qsl(parts.query, keep_blank_values=True)
                )
            if raw is not None:
                # As API Gateway does: text as it is, anything else base64-encoded.
                try:
                    event["body"] = raw.decode("utf-8")
                except UnicodeDecodeError:
                    event["body"] = base64.b64encode(raw).decode()
                    event["isBase64Encoded"] = True
            response = handler(event, Context())
            text = response.get("body") or ""
            self._send(
                int(response["statusCode"]), dict(response.get("headers") or {}), text.encode()
            )

        def _send(self, status: int, headers: dict[str, str], body: bytes) -> None:
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def __getattr__(self, name: str) -> Any:
            # Every method reaches the handler, as with API Gateway's catch-all route.
            if name.startswith("do_"):
                return self._serve
            raise AttributeError(name)

    return Adapter


def run_worker_loop(stop: threading.Event) -> None:
    from receipt_lens.aws import clients  # noqa: PLC0415
    from receipt_lens.config import environment  # noqa: PLC0415
    from receipt_lens.handlers.worker import handler  # noqa: PLC0415

    queue = environment().queue_url
    while not stop.is_set():
        try:
            found = (
                clients()
                .sqs.receive_message(
                    QueueUrl=queue,
                    MaxNumberOfMessages=5,
                    WaitTimeSeconds=1,
                    MessageSystemAttributeNames=["All"],
                )
                .get("Messages", [])
            )
            for message in found:
                record = {
                    "messageId": message["MessageId"],
                    "receiptHandle": message["ReceiptHandle"],
                    "body": message["Body"],
                    "attributes": message.get("Attributes", {}),
                }
                if not handler({"Records": [record]}, Context())["batchItemFailures"]:
                    clients().sqs.delete_message(
                        QueueUrl=queue, ReceiptHandle=message["ReceiptHandle"]
                    )
        except Exception:  # noqa: BLE001 - keep the local loop alive; the worker logs the cause
            time.sleep(1)


def run_janitor_loop(stop: threading.Event, every_seconds: int = 900) -> None:
    from receipt_lens.handlers.janitor import handler  # noqa: PLC0415

    while not stop.wait(every_seconds):
        handler({}, Context())


@dataclass
class LocalStack:
    """A running local backend, for `make dev` and for the contract test."""

    api_url: str
    moto_url: str
    env: dict[str, str]
    stop: threading.Event
    servers: tuple[ThreadedMotoServer, ThreadingHTTPServer]

    def close(self) -> None:
        self.stop.set()
        self.servers[1].shutdown()
        self.servers[0].stop()


def start(settings: Settings) -> LocalStack:
    logging.getLogger("werkzeug").setLevel(logging.ERROR)  # moto logs every request otherwise
    moto = ThreadedMotoServer(ip_address="127.0.0.1", port=settings.moto_port, verbose=False)
    moto.start()
    host, port = moto.get_host_and_port()
    moto_url = f"http://{host}:{port}"
    os.environ.update(
        {
            "AWS_ENDPOINT_URL": moto_url,
            "AWS_DEFAULT_REGION": REGION,
            "AWS_REGION": REGION,
            "AWS_ACCESS_KEY_ID": "local",
            "AWS_SECRET_ACCESS_KEY": "local",  # moto accepts any key; not a real one
            "S3_ADDRESSING_STYLE": "path",
            "POWERTOOLS_TRACE_DISABLED": "true",
            "POWERTOOLS_LOG_LEVEL": os.environ.get("POWERTOOLS_LOG_LEVEL", "WARNING"),
            "READER": os.environ.get("READER", "fake"),
        }
    )
    from receipt_lens import aws, config  # noqa: PLC0415
    from receipt_lens.local.resources import create_all  # noqa: PLC0415

    aws.reset()
    config.environment.cache_clear()
    env = create_all(browser_origin=settings.web_origin)
    secret = env.pop("ORIGIN_SECRET")
    os.environ.update(env)
    config.environment.cache_clear()
    config.parameters.clear()

    authorizer = Authorizer(
        moto_url, env["USER_POOL_ID"], {env["GUEST_CLIENT_ID"], env["MEMBER_CLIENT_ID"]}
    )
    server = ThreadingHTTPServer(("127.0.0.1", settings.port), make_handler(authorizer, secret))
    stop = threading.Event()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=run_worker_loop, args=(stop,), daemon=True).start()
    threading.Thread(target=run_janitor_loop, args=(stop,), daemon=True).start()
    api_url = f"http://127.0.0.1:{server.server_address[1]}"
    if settings.env_file:
        settings.env_file.write_text(
            "# Written by the local backend each time it starts. Not committed.\n"
            f"VITE_COGNITO_ENDPOINT={moto_url}/\n"
            f"VITE_COGNITO_MEMBER_CLIENT_ID={env['MEMBER_CLIENT_ID']}\n",
            encoding="utf-8",
        )
    return LocalStack(api_url, moto_url, env, stop, (moto, server))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=5200)
    parser.add_argument("--moto-port", type=int, default=5300)
    parser.add_argument("--web-origin", default="http://localhost:5173")
    parser.add_argument(
        "--env-file", type=Path, default=None, help="Write the web app's settings here"
    )
    args = parser.parse_args()
    stack = start(Settings(args.port, args.moto_port, args.web_origin, args.env_file))
    summary = {
        "api": stack.api_url,
        "storage_and_sign_in": stack.moto_url,
        "reader": os.environ["READER"],
    }
    print(json.dumps(summary), flush=True)  # noqa: T201 - the one line a person reads
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        stack.close()


if __name__ == "__main__":
    main()
