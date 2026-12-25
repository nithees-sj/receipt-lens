"""The local stand-in for the model: it recognises the sample photos and says so when it does not."""

import json
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from receipt_lens.photo_check import prepare
from receipt_lens.reader.base import ReaderBusy, ReaderFailed
from receipt_lens.reader.fake import DEMO, FakeReader, match

ROOT = Path(__file__).resolve().parents[3]
SAMPLES = json.loads(
    (ROOT / "api/src/receipt_lens/samples/samples.json").read_text(encoding="utf-8")
)


def photo(path: str) -> bytes:
    return (ROOT / "web/public" / path).read_bytes()


def test_every_sample_is_recognised_with_its_known_answer() -> None:
    for sample in SAMPLES["samples"]:
        answer = match(photo(sample["photo"]))
        assert answer.shop_name == sample["shopName"]
        assert answer.date_text == sample["billDateRaw"]


def test_edge_photos_read_as_what_they_are() -> None:
    edge = {e["result"]: e for e in SAMPLES["edge"]}
    assert match(photo(edge["not_bill"]["photo"])).is_bill is False
    assert match(photo(edge["two_bills"]["photo"])).bill_count == 2


def test_an_unknown_photo_gets_a_labelled_demo_answer() -> None:
    buffer = BytesIO()
    Image.new("RGB", (300, 300), (10, 200, 30)).save(buffer, "JPEG")
    assert match(buffer.getvalue()) == DEMO
    assert DEMO.shop_name is not None
    assert DEMO.shop_name.startswith("Demo answer")
    assert match(b"not an image") == DEMO


def test_modes_for_testing_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    data = photo(SAMPLES["samples"][0]["photo"])
    model_copy = prepare(data)
    with pytest.raises(ReaderBusy):
        FakeReader("busy").read(data, model_copy)
    with pytest.raises(ReaderFailed):
        FakeReader("invalid").read(data, model_copy)
    assert FakeReader("wrong").read(data, model_copy).answer.total_text == "99999.00"
    monkeypatch.setenv("FAKE_READER_MODE", "busy")
    with pytest.raises(ReaderBusy):
        FakeReader().read(data, model_copy)
