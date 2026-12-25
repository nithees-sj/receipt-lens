"""The whole backend on this machine, without AWS: `python -m receipt_lens.local.server`.

- moto, in server mode, stands in for DynamoDB, S3, SQS, Cognito and Parameter Store;
- an HTTP adapter turns each request into the event API Gateway would send, after checking
  the sign-in token the way the HTTP API's JWT authorizer does, and adds CloudFront's header;
- five worker processes take queue messages one at a time, as Lambda's SQS trigger does with
  batch size 1 and maximum concurrency 5;
- the janitor runs every 15 minutes.

Powertools keeps each event's state on shared objects (the resolver, Logger, Metrics), which is
safe because a Lambda instance handles one event at a time. So here too: API and janitor calls take
turns, and each worker is its own process, like its own Lambda instance.

The model is the fake reader unless READER=bedrock is set (which needs real AWS access).
"""

import argparse
import base64
import contextlib
import json
import logging
import multiprocessing
import os
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from multiprocessing.process import BaseProcess
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import jwt
from moto.server import ThreadedMotoServer

PUBLIC = {("GET", "/api/health"), ("GET", "/api/status"), ("POST", "/api/guest")}
REGION = "ap-south-1"
WORKERS = 5  # the SQS trigger's maximum concurrency in AWS
ONE_EVENT_AT_A_TIME = threading.Lock()  # as in one Lambda instance


@dataclass(frozen=True)
class Settings:
    port: int
    moto_port: int
    web_origin: str
    env_file: Path | None
    config: dict[str, Any] = field(default_factory=dict)


def config_changes(pairs: list[str]) -> dict[str, Any]:
    """Turn `--set name=value` options into settings for /receipt-lens/config, checked."""
    from receipt_lens.config import AppConfig  # noqa: PLC0415

    changes: dict[str, Any] = {}
    for pair in pairs:
        name, sep, text = pair.partition("=")
        if not sep or name not in AppConfig.model_fields:
            raise SystemExit(f"--set needs NAME=VALUE with a setting from AppConfig, not {pair!r}")
        try:
            changes[name] = json.loads(text)
        except json.JSONDecodeError:
            changes[name] = text
    AppConfig.model_validate(changes)
    return changes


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
            with ONE_EVENT_AT_A_TIME:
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
            # A browser may give up on a request (a cancelled poll, a closed tab) before the answer.
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                self.wfile.write(body)

        def __getattr__(self, name: str) -> Any:
            # Every method reaches the handler, as with API Gateway's catch-all route.
            if name.startswith("do_"):
                return self._serve
            raise AttributeError(name)

    return Adapter


def run_worker(parent: int) -> None:
    """One worker process. It stops when the local server that started it is gone."""
    from receipt_lens.aws import clients  # noqa: PLC0415
    from receipt_lens.config import environment  # noqa: PLC0415
    from receipt_lens.handlers.worker import handler  # noqa: PLC0415

    queue = environment().queue_url
    while os.getppid() == parent:
        try:
            found = (
                clients()
                .sqs.receive_message(
                    QueueUrl=queue,
                    MaxNumberOfMessages=1,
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
        with ONE_EVENT_AT_A_TIME:
            handler({}, Context())


@dataclass
class LocalStack:
    """A running local backend, for `make dev` and for the contract test."""

    api_url: str
    moto_url: str
    env: dict[str, str]
    stop: threading.Event
    servers: tuple[ThreadedMotoServer, ThreadingHTTPServer]
    workers: Sequence[BaseProcess]

    def close(self) -> None:
        self.stop.set()
        for worker in self.workers:
            worker.terminate()
            worker.join()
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
    env = create_all(config=settings.config, browser_origin=settings.web_origin)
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
    spawn = multiprocessing.get_context("spawn")  # a fresh interpreter, as a new Lambda instance
    workers = [
        spawn.Process(target=run_worker, args=(os.getpid(),), daemon=True) for _ in range(WORKERS)
    ]
    for worker in workers:
        worker.start()
    threading.Thread(target=run_janitor_loop, args=(stop,), daemon=True).start()
    api_url = f"http://127.0.0.1:{server.server_address[1]}"
    if settings.env_file:
        settings.env_file.write_text(
            "# Written by the local backend each time it starts. Not committed.\n"
            "# Sign-in calls go through the website's own server (vite.config.ts) to moto, whose\n"
            "# Cognito does not answer the browser's CORS check as AWS does.\n"
            "VITE_COGNITO_ENDPOINT=/local-sign-in/\n"
            f"VITE_COGNITO_MEMBER_CLIENT_ID={env['MEMBER_CLIENT_ID']}\n"
            f"LOCAL_AWS_URL={moto_url}\n",
            encoding="utf-8",
        )
    return LocalStack(api_url, moto_url, env, stop, (moto, server), workers)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=5200)
    parser.add_argument("--moto-port", type=int, default=5300)
    parser.add_argument("--web-origin", default="http://localhost:5173")
    parser.add_argument(
        "--env-file", type=Path, default=None, help="Write the web app's settings here"
    )
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="Change one app setting, such as guests_per_ip_per_hour=100",
    )
    args = parser.parse_args()
    settings = Settings(
        args.port, args.moto_port, args.web_origin, args.env_file, config_changes(args.set)
    )
    stack = start(settings)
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
