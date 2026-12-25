"""The known sample bills: answers for the fake reader, and the eight bills every guest starts with."""

import json
from functools import cache
from importlib import resources
from typing import Any

from receipt_lens.models import Category, ReadingInfo
from receipt_lens.money import plain
from receipt_lens.reader.schema import ReadAdjustment, ReadAnswer, ReadItem

SAMPLE_PROMPT_VERSION = "sample"


@cache
def sample_data() -> dict[str, Any]:
    text = (
        resources.files("receipt_lens").joinpath("samples/samples.json").read_text(encoding="utf-8")
    )
    data: dict[str, Any] = json.loads(text)
    return data


def guest_samples() -> list[dict[str, Any]]:
    return [s for s in sample_data()["samples"] if s["set"] == "guest"]


def answer_for_sample(sample: dict[str, Any], bill_count: int = 1) -> ReadAnswer:
    """The sample as the model would copy it: amounts as printed text, the date as printed."""
    currency = str(sample["currency"])
    return ReadAnswer(
        is_bill=True,
        bill_count=bill_count,
        shop_name=sample["shopName"],
        date_text=sample["billDateRaw"],
        currency=currency,
        currency_sure=True,
        items=[
            ReadItem(
                description=i["description"],
                quantity=i["quantity"],
                amount=plain(i["amountMinor"], currency),
            )
            for i in sample["items"]
        ],
        adjustments=[
            ReadAdjustment(
                kind=a["kind"],
                label=a["label"],
                # A discount is printed without its minus sign, the way the model is told to copy it.
                amount=plain(
                    abs(a["amountMinor"]) if a["kind"] == "discount" else a["amountMinor"], currency
                ),
            )
            for a in sample["adjustments"]
        ],
        total_text=plain(sample["totalMinor"], currency),
        category=Category(sample["category"]),
        quality=[],
    )


def sample_reading(read_at: str) -> ReadingInfo:
    return ReadingInfo(
        model_id="sample",
        prompt_version=SAMPLE_PROMPT_VERSION,
        input_tokens=0,
        output_tokens=0,
        latency_ms=0,
        attempts=0,
        read_at=read_at,
    )
