"""The worker's small rules: how long a busy model is waited for, and which reader is used."""

import pytest

from receipt_lens.config import AppConfig
from receipt_lens.handlers import worker
from receipt_lens.reader.bedrock import BedrockReader
from receipt_lens.reader.fake import FakeReader


def test_the_wait_grows_with_each_try_and_never_passes_the_cap() -> None:
    for _ in range(200):
        assert 1 <= worker.backoff(1, 300) <= 20
        assert 1 <= worker.backoff(3, 300) <= 80
        assert 1 <= worker.backoff(9, 300) <= 300


def test_bedrock_is_the_reader_unless_the_fake_is_asked_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("READER", raising=False)
    assert isinstance(worker.make_reader(AppConfig()), BedrockReader)
    monkeypatch.setenv("READER", "fake")
    assert isinstance(worker.make_reader(AppConfig()), FakeReader)


def test_fault_injection_picks_the_same_bills_every_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker, "fault_injection_on", lambda: True)
    picked = [n for n in range(100) if worker.faulted(f"bill-{n}", 1)]
    assert 10 <= len(picked) <= 30  # about one in five
    assert picked == [n for n in range(100) if worker.faulted(f"bill-{n}", 1)]
    assert not any(worker.faulted(f"bill-{n}", 2) for n in picked)  # first attempt only
    monkeypatch.setattr(worker, "fault_injection_on", lambda: False)
    assert not any(worker.faulted(f"bill-{n}", 1) for n in picked)
