"""A fresh moto account with every Receipt Lens resource, for each test."""

from collections.abc import Iterator

import pytest
from moto import mock_aws

from api.tests.integration.support import Stack
from receipt_lens import aws, config
from receipt_lens.local.resources import create_all


@pytest.fixture
def stack(monkeypatch: pytest.MonkeyPatch) -> Iterator[Stack]:
    # A busy model's wait is skipped: the message is visible again at once.
    monkeypatch.setattr("receipt_lens.handlers.worker.backoff", lambda count, cap: 0)
    with mock_aws():
        aws.reset()
        config.environment.cache_clear()
        config.parameters.clear()
        env = create_all()
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        config.environment.cache_clear()
        yield Stack(env)
        aws.reset()
        config.environment.cache_clear()
        config.parameters.clear()
