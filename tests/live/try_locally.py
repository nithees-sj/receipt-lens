"""Runs the live tests against the local stack (moto and the fake reader), to check the
tests themselves before they run against AWS. The fake reader knows only the sample
photos, so accuracy here says nothing about Bedrock: only the live run measures that.

    PYTHONPATH=api/src:. api/.venv/bin/python -m tests.live.try_locally load deletion
"""

import os
import sys

from receipt_lens.local.server import Settings, start


def main() -> None:
    os.environ["POWERTOOLS_LOG_LEVEL"] = "ERROR"
    stack = start(Settings(5211, 5311, "http://127.0.0.1:5211", None, {}))
    os.environ.update(
        {
            "SITE_URL": stack.api_url,
            "COGNITO_URL": stack.moto_url + "/",
            "FAULT_PARAMETER": "/receipt-lens/fault-injection",
        }
    )
    from tests.live import run  # noqa: PLC0415 - after the stack has set the environment

    run.RESULTS = run.RESULTS.parent / "results-local"
    sys.argv = ["run", *sys.argv[1:]]
    try:
        run.main()
    finally:
        stack.close()


if __name__ == "__main__":
    main()
