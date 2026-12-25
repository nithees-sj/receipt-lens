import pytest
from pydantic import ValidationError

from receipt_lens.local.server import config_changes


def test_settings_can_be_changed_for_a_local_run() -> None:
    assert config_changes(["guests_per_ip_per_hour=100", "model_id=fake"]) == {
        "guests_per_ip_per_hour": 100,
        "model_id": "fake",
    }


@pytest.mark.parametrize("pair", ["guests_per_ip_per_hour", "no_such_setting=1"])
def test_an_unknown_or_malformed_setting_stops_the_server(pair: str) -> None:
    with pytest.raises(SystemExit, match="NAME=VALUE"):
        config_changes([pair])


def test_a_value_of_the_wrong_kind_is_refused() -> None:
    with pytest.raises(ValidationError):
        config_changes(["guest_reads=many"])
