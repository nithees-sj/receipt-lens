"""Write api/openapi.json from the code. CI runs this with --check to fail on a stale file."""

import json
import sys
from pathlib import Path

from receipt_lens.handlers.api import openapi_json

TARGET = Path(__file__).resolve().parents[1] / "openapi.json"


def render() -> str:
    return (
        json.dumps(json.loads(openapi_json()), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    )


def main() -> int:
    text = render()
    if "--check" in sys.argv:
        if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != text:
            sys.stderr.write("api/openapi.json is out of date: run `make openapi`\n")
            return 1
        return 0
    TARGET.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
