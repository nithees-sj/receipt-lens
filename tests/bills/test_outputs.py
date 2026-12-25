"""The generated answer files must agree and point at real, distinguishable photos."""

import hashlib
import json
from io import BytesIO
from itertools import combinations
from pathlib import Path

from PIL import Image

from receipt_lens.imagehash import MATCH_BITS, dhash, distance
from tests.bills.generate import ANSWER_FILES, PHOTOS
from tests.bills.spec import GUEST_SAMPLES, TRY_SAMPLES


def _answer_file() -> dict[str, list[dict[str, object]]]:
    texts = [path.read_text(encoding="utf-8") for path in ANSWER_FILES]
    assert len(set(texts)) == 1, "API and web answer files differ: rerun the generator"
    parsed: dict[str, list[dict[str, object]]] = json.loads(texts[0])
    return parsed


def _answers() -> list[dict[str, object]]:
    return _answer_file()["samples"]


def _every_photo() -> list[dict[str, object]]:
    file = _answer_file()
    return file["samples"] + file["edge"]


def test_every_spec_has_an_answer_and_a_photo() -> None:
    answers = _answers()
    assert [a["sampleId"] for a in answers] == [s.sample_id for s in GUEST_SAMPLES + TRY_SAMPLES]
    for item in answers:
        photo = Path(str(item["photo"]))
        assert (PHOTOS.parent / photo).is_file()


def test_edge_photos_exist_and_say_what_they_should_read_as() -> None:
    edge = _answer_file()["edge"]
    assert {e["result"] for e in edge} == {"not_bill", "two_bills"}
    for item in edge:
        assert (PHOTOS.parent / str(item["photo"])).is_file()


def test_photo_hashes_are_far_apart() -> None:
    hashes = [int(str(a["photoHash"]), 16) for a in _every_photo()]
    closest = min(distance(a, b) for a, b in combinations(hashes, 2))
    assert closest > MATCH_BITS * 2


def test_a_browser_style_reencode_still_matches() -> None:
    """The browser shrinks and re-saves photos; the hash must still recognise them."""
    for item in _every_photo():
        original = (PHOTOS.parent / str(item["photo"])).read_bytes()
        with Image.open(BytesIO(original)) as image:
            smaller = image.resize((900, 1200), Image.Resampling.BILINEAR)
            buffer = BytesIO()
            smaller.save(buffer, "JPEG", quality=70)
        assert distance(dhash(buffer.getvalue()), int(str(item["photoHash"]), 16)) <= MATCH_BITS


def test_sha256_matches_the_photo_file() -> None:
    """The API uses these to spot a guest adding one of their own sample photos again."""
    for item in _every_photo():
        data = (PHOTOS.parent / str(item["photo"])).read_bytes()
        assert item["photoSha256"] == hashlib.sha256(data).hexdigest()
