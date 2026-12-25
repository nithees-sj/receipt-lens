"""What every reader returns, and the ways reading can fail."""

from dataclasses import dataclass
from typing import Protocol

from receipt_lens.photo_check import ModelPhoto
from receipt_lens.reader.schema import ReadAnswer


@dataclass(frozen=True)
class ReadResult:
    answer: ReadAnswer
    model_id: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    attempts: int


class ReaderBusy(Exception):
    """The model service is throttling or briefly unavailable. Try again later from the queue."""


class ReaderFailed(Exception):
    """The model answered, twice, with something that is not a valid bill form."""


class ReaderBroken(Exception):
    """The model cannot be called at all (no access, wrong id). Needs a person, not a retry."""


class Reader(Protocol):
    def read(self, original: bytes, photo: ModelPhoto) -> ReadResult: ...
