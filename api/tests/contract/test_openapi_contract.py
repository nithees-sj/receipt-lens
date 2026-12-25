"""The running API against its own OpenAPI file, with Schemathesis generating the requests.

The local backend runs in its own process (moto, the HTTP adapter with the JWT check, the
worker), so this is the real handler behind a real HTTP port.
"""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import schemathesis
from hypothesis import HealthCheck, settings
from schemathesis.specs.openapi.checks import (
    negative_data_rejection,
    positive_data_acceptance,
    unsupported_method,
)

ROOT = Path(__file__).resolve().parents[3]
schema = schemathesis.openapi.from_path(ROOT / "api/openapi.json").exclude(
    method="DELETE",
    path="/account",  # would end the session mid-run; covered in test_account.py
)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


@pytest.fixture(scope="module")
def local_api(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, str]]:
    port, moto_port = free_port(), free_port()
    log = tmp_path_factory.mktemp("local-api") / "server.log"
    base = f"http://127.0.0.1:{port}/api"
    with log.open("wb") as output:
        process = subprocess.Popen(  # noqa: S603 - our own module, fixed arguments
            [
                sys.executable,
                "-m",
                "receipt_lens.local.server",
                "--port",
                str(port),
                "--moto-port",
                str(moto_port),
            ],
            cwd=ROOT,
            stdout=output,
            stderr=subprocess.STDOUT,
            env={**os.environ, "PYTHONPATH": str(ROOT / "api/src")},
        )
        try:
            for _ in range(60):
                try:
                    with urllib.request.urlopen(f"{base}/health", timeout=1):  # noqa: S310 - local only
                        break
                except OSError:
                    time.sleep(0.5)
            else:
                pytest.fail(f"the local API did not start: {log.read_text(errors='replace')}")
            request = urllib.request.Request(f"{base}/guest", method="POST")  # noqa: S310
            with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
                token = json.loads(response.read())["accessToken"]
            yield base, token
        finally:
            process.terminate()
            process.wait(timeout=10)


@schema.parametrize()
@settings(max_examples=25, deadline=None, suppress_health_check=list(HealthCheck))
def test_the_api_keeps_to_its_openapi_contract(
    case: schemathesis.Case[Any], local_api: tuple[str, str]
) -> None:
    base, token = local_api
    skipped = [
        # A method the API does not define is answered by API Gateway itself (404), before this
        # code runs, so a 405 is not this code's to send.
        unsupported_method,
        # Every request here carries a sign-in token, so a generated "no Authorization header"
        # case is not really one; and unknown query parameters are ignored on purpose. Invalid
        # requests still run and are checked for server errors and response shape; refusals are
        # tested directly in test_bills_api.py and test_permissions.py.
        negative_data_rejection,
    ]
    if case.query and "cursor" in case.query:
        # A list cursor is opaque: only the ones the API handed out are valid, which no schema
        # can say. Any other is refused with 400 "bad_cursor" (tested in test_bills_api.py).
        skipped.append(positive_data_acceptance)
    case.call_and_validate(
        base_url=base, headers={"Authorization": f"Bearer {token}"}, excluded_checks=skipped
    )
