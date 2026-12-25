"""A stand-in for the model, for local runs and tests. It recognises the sample photos by a
perceptual hash (which survives the browser re-saving the photo) and returns their known
answers. Other photos get a fixed demo answer that says what it is.

FAKE_READER_MODE can make it slow, busy, invalid or wrong, to test how the app copes.
"""

import os
import time
from typing import Any

from receipt_lens.imagehash import MATCH_BITS, dhash, distance
from receipt_lens.models import Category
from receipt_lens.photo_check import ModelPhoto
from receipt_lens.reader.base import ReaderBusy, ReaderFailed, ReadResult
from receipt_lens.reader.schema import ReadAnswer, ReadItem
from receipt_lens.sample_bills import answer_for_sample, sample_data

FAKE_MODEL = "fake-reader"


DEMO = ReadAnswer(
    is_bill=True,
    bill_count=1,
    shop_name="Demo answer: photo not recognised",
    date_text=None,
    currency="INR",
    currency_sure=True,
    items=[
        ReadItem(
            description="The local reader only knows the sample photos",
            quantity=None,
            amount="0.00",
        )
    ],
    adjustments=[],
    total_text="0.00",
    category=Category.OTHER,
    quality=[],
)


def match(original: bytes) -> ReadAnswer:
    data = sample_data()
    try:
        photo_hash = dhash(original)
    except OSError:
        return DEMO
    best: tuple[int, dict[str, Any]] | None = None
    for entry in [*data["samples"], *data.get("edge", [])]:
        gap = distance(photo_hash, int(str(entry["photoHash"]), 16))
        if gap <= MATCH_BITS and (best is None or gap < best[0]):
            best = (gap, entry)
    if best is None:
        return DEMO
    entry = best[1]
    if entry.get("result") == "not_bill":
        return DEMO.model_copy(
            update={
                "is_bill": False,
                "bill_count": 0,
                "shop_name": None,
                "items": [],
                "total_text": None,
                "currency": None,
            }
        )
    if entry.get("result") == "two_bills":
        first = next(s for s in data["samples"] if s["sampleId"] == "try-01")
        return answer_for_sample(first, bill_count=2)
    return answer_for_sample(entry)


class FakeReader:
    def __init__(self, mode: str | None = None) -> None:
        self.modes = set(
            (mode if mode is not None else os.environ.get("FAKE_READER_MODE", "")).split(",")
        )

    def read(self, original: bytes, photo: ModelPhoto) -> ReadResult:
        started = time.monotonic()
        if "slow" in self.modes:
            time.sleep(3)
        if "busy" in self.modes:
            raise ReaderBusy("ThrottlingException")
        if "invalid" in self.modes:
            raise ReaderFailed("total_text: not an amount")
        answer = match(original)
        if "wrong" in self.modes and answer.total_text:
            answer = answer.model_copy(update={"total_text": "99999.00"})
        return ReadResult(
            answer=answer,
            model_id=FAKE_MODEL,
            input_tokens=0,
            output_tokens=0,
            latency_ms=round((time.monotonic() - started) * 1000),
            attempts=1,
        )
