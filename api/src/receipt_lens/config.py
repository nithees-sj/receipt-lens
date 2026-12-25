"""Settings. Names of resources come from the environment (set by Terraform); tunable
values come from one JSON parameter in Parameter Store, cached for a minute."""

import json
import os
import time
from dataclasses import dataclass, field
from functools import cache
from typing import Any, Literal

from pydantic import BaseModel, Field

from receipt_lens.aws import clients
from receipt_lens.limits import Limits


class AppConfig(BaseModel):
    """The `/receipt-lens/config` parameter. Every field has a safe default."""

    model_id: str = "global.amazon.nova-2-lite-v1:0"
    prompt_version: str = "2026-12-25.1"
    tool_choice: Literal["tool", "any"] = "tool"
    max_output_tokens: int = Field(default=4000, ge=500, le=10000)
    guest_reads: int = 3
    member_reads_per_day: int = 25
    app_reads_per_day: int = 200
    loadtest_reads_per_day: int = 300
    guests_per_ip_per_hour: int = 5
    guests_per_hour: int = 30
    guests_per_day: int = 100
    guest_hours: int = 24
    manual_retries: int = 2
    max_receives: int = 5
    backoff_cap_seconds: int = 300
    stuck_minutes: int = 15
    abandoned_upload_minutes: int = 60

    def limits(self) -> Limits:
        return Limits(
            guest_reads=self.guest_reads,
            member_reads_per_day=self.member_reads_per_day,
            app_reads_per_day=self.app_reads_per_day,
            loadtest_reads_per_day=self.loadtest_reads_per_day,
            guests_per_ip_per_hour=self.guests_per_ip_per_hour,
            guests_per_hour=self.guests_per_hour,
            guests_per_day=self.guests_per_day,
        )


@dataclass(frozen=True)
class Environment:
    bills_table: str
    counters_table: str
    photo_bucket: str
    queue_url: str
    dlq_url: str
    user_pool_id: str
    guest_client_id: str
    member_client_id: str
    config_parameter: str
    fault_parameter: str
    origin_secret_parameter: str
    # Only set locally: where the browser reaches photo storage, if not AWS.
    public_storage_url: str | None = None
    extra: dict[str, str] = field(default_factory=dict)


@cache
def environment() -> Environment:
    get = os.environ.get
    return Environment(
        bills_table=get("BILLS_TABLE", "receipt-lens-bills"),
        counters_table=get("COUNTERS_TABLE", "receipt-lens-counters"),
        photo_bucket=get("PHOTO_BUCKET", "receipt-lens-photos"),
        queue_url=get("QUEUE_URL", ""),
        dlq_url=get("DLQ_URL", ""),
        user_pool_id=get("USER_POOL_ID", ""),
        guest_client_id=get("GUEST_CLIENT_ID", ""),
        member_client_id=get("MEMBER_CLIENT_ID", ""),
        config_parameter=get("CONFIG_PARAMETER", "/receipt-lens/config"),
        fault_parameter=get("FAULT_PARAMETER", "/receipt-lens/fault-injection"),
        origin_secret_parameter=get("ORIGIN_SECRET_PARAMETER", "/receipt-lens/origin-secret"),
        public_storage_url=get("PUBLIC_STORAGE_URL") or None,
    )


class _Cached:
    """A value read from Parameter Store, kept for `seconds`, so a change takes effect within a minute."""

    def __init__(self, seconds: float = 60) -> None:
        self.seconds = seconds
        self.values: dict[str, tuple[float, Any]] = {}

    def get(self, name: str, decrypt: bool, default: str) -> str:
        now = time.monotonic()
        held = self.values.get(name)
        if held and now - held[0] < self.seconds:
            return str(held[1])
        try:
            value = clients().ssm.get_parameter(Name=name, WithDecryption=decrypt)["Parameter"][
                "Value"
            ]
        except clients().ssm.exceptions.ParameterNotFound:
            value = default
        self.values[name] = (now, value)
        return value

    def clear(self) -> None:
        self.values.clear()


parameters = _Cached()


def app_config() -> AppConfig:
    text = parameters.get(environment().config_parameter, decrypt=False, default="{}")
    return AppConfig.model_validate(json.loads(text))


def fault_injection_on() -> bool:
    return (
        parameters.get(environment().fault_parameter, decrypt=False, default="off").strip() == "on"
    )


def origin_secret() -> str:
    return parameters.get(environment().origin_secret_parameter, decrypt=True, default="")
