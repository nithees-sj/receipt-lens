"""Draw the sample bills and write their known answers.

Usage: python -m tests.bills.generate

Writes the photos to web/public/samples/ and the same answer file to the API
package (to seed guest accounts and drive the fake reader) and the web app
(for the start page and mock data). Both answer files are identical; a test
keeps them that way.
"""

import hashlib
import json
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

from receipt_lens.imagehash import dhash
from tests.bills.age import age
from tests.bills.draw import render
from tests.bills.edge import handwritten_note, two_bills
from tests.bills.spec import GUEST_SAMPLES, TRY_SAMPLES, BillSpec

ROOT = Path(__file__).resolve().parents[2]
PHOTOS = ROOT / "web/public/samples"
ANSWER_FILES = (
    ROOT / "api/src/receipt_lens/samples/samples.json",
    ROOT / "web/src/fixtures/samples.json",
)
SMALL_WIDTH = 480
JPEG_QUALITY = 82


def _jpeg(image: Image.Image, quality: int = JPEG_QUALITY) -> bytes:
    buffer = BytesIO()
    image.save(buffer, "JPEG", quality=quality, optimize=True, progressive=True)
    return buffer.getvalue()


def answer(spec: BillSpec, sample_set: str, photo: str, full: bytes) -> dict[str, Any]:
    """The known answer for one bill, in the API's field names."""
    return {
        "sampleId": spec.sample_id,
        "set": sample_set,
        "photo": photo,
        "photoHash": f"{dhash(full):016x}",
        "photoSha256": hashlib.sha256(full).hexdigest(),
        "shopName": spec.shop_name,
        "billDate": spec.bill_date.isoformat(),
        "billDateRaw": f"{spec.bill_date:%d/%m/%Y}",
        "currency": spec.currency,
        "category": spec.category,
        "items": [
            {
                "description": line.description,
                "quantity": line.quantity,
                "amountMinor": line.amount_minor,
            }
            for line in spec.items
        ],
        "adjustments": [
            {"kind": a.kind, "label": a.label, "amountMinor": a.amount_minor}
            for a in spec.adjustments
        ],
        "totalMinor": spec.printed_total_minor,
        "taxMode": spec.tax_mode,
    }


def _write_photo(folder: Path, name: str, photo: Image.Image) -> bytes:
    """Save the full photo and a small copy for lists; return the full photo's bytes."""
    full = _jpeg(photo)
    (folder / f"{name}.jpg").write_bytes(full)
    small_height = round(photo.height * SMALL_WIDTH / photo.width)
    small = photo.resize((SMALL_WIDTH, small_height), Image.Resampling.LANCZOS)
    (folder / f"{name}-{SMALL_WIDTH}.jpg").write_bytes(_jpeg(small, quality=76))
    return full


def draw_set(specs: tuple[BillSpec, ...], sample_set: str, strength: float) -> list[dict[str, Any]]:
    folder = PHOTOS / sample_set
    folder.mkdir(parents=True, exist_ok=True)
    answers = []
    for number, spec in enumerate(specs, start=1):
        name = f"{number:02d}-{spec.slug}"
        photo = age(render(spec), seed=spec.seed, strength=strength)
        full = _write_photo(folder, name, photo)
        answers.append(answer(spec, sample_set, f"samples/{sample_set}/{name}.jpg", full))
    return answers


def draw_edge() -> list[dict[str, Any]]:
    """Photos that should not read as one ordinary bill, with the result expected."""
    folder = PHOTOS / "edge"
    folder.mkdir(parents=True, exist_ok=True)
    sheet, shape = two_bills()
    photos = (
        ("edge-01", "01-not-a-bill", "not_bill", age(handwritten_note(), seed=301, strength=0.5)),
        ("edge-02", "02-two-bills", "two_bills", age(sheet, seed=302, strength=0.4, shape=shape)),
    )
    answers = []
    for sample_id, name, result, photo in photos:
        full = _write_photo(folder, name, photo)
        answers.append(
            {
                "sampleId": sample_id,
                "photo": f"samples/edge/{name}.jpg",
                "photoHash": f"{dhash(full):016x}",
                "photoSha256": hashlib.sha256(full).hexdigest(),
                "result": result,
            }
        )
    return answers


def main() -> None:
    answers = draw_set(GUEST_SAMPLES, "guest", strength=0.6)
    answers += draw_set(TRY_SAMPLES, "try", strength=0.5)
    edge = draw_edge()
    text = json.dumps({"samples": answers, "edge": edge}, indent=2, ensure_ascii=False) + "\n"
    for path in ANSWER_FILES:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
