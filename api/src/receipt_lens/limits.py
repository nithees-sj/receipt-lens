"""Read limits and guest-creation limits, as counter keys with a ceiling each.

A read is counted when the upload form is created, in the same database
transaction that creates the bill, so a limit can never be passed by racing.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum

from receipt_lens.dates import IST, next_midnight_ist

COUNTER_DAYS = 3


class Kind(StrEnum):
    GUEST = "guest"
    MEMBER = "member"
    LOADTEST = "loadtest"


@dataclass(frozen=True)
class Limits:
    guest_reads: int = 3
    member_reads_per_day: int = 25
    app_reads_per_day: int = 200
    loadtest_reads_per_day: int = 300
    guests_per_ip_per_hour: int = 5
    guests_per_hour: int = 30
    guests_per_day: int = 100


@dataclass(frozen=True)
class Counter:
    key: str
    limit: int
    scope: str
    expires_at: int


def kind_from_groups(groups: list[str]) -> Kind:
    if "guest" in groups:
        return Kind.GUEST
    if "loadtest" in groups:
        return Kind.LOADTEST
    return Kind.MEMBER


def _expiry(now: datetime, days: int = COUNTER_DAYS) -> int:
    return int((now + timedelta(days=days)).timestamp())


def read_counters(
    kind: Kind, user_id: str, today: date, now: datetime, limits: Limits
) -> list[Counter]:
    """The counters one read adds to. The load-test user has its own counter outside the app limit."""
    day = today.isoformat()
    if kind is Kind.LOADTEST:
        return [
            Counter(f"READS#TEST#{day}", limits.loadtest_reads_per_day, "loadtest", _expiry(now))
        ]
    app = Counter(f"READS#APP#{day}", limits.app_reads_per_day, "app", _expiry(now))
    if kind is Kind.GUEST:
        return [
            Counter(f"READS#GUEST#{user_id}", limits.guest_reads, "guest", _expiry(now, 2)),
            app,
        ]
    return [
        Counter(f"READS#USER#{user_id}#{day}", limits.member_reads_per_day, "member", _expiry(now)),
        app,
    ]


def own_counter(kind: Kind, user_id: str, today: date, now: datetime, limits: Limits) -> Counter:
    """The counter that says how many reads this person has left."""
    return read_counters(kind, user_id, today, now, limits)[0]


def guest_counters(ip_hash: str, now: datetime, limits: Limits) -> list[Counter]:
    """Limits on starting guest sessions: per address per hour, and for the whole app."""
    local = now.astimezone(IST)
    hour = local.strftime("%Y-%m-%dT%H")
    day = local.strftime("%Y-%m-%d")
    return [
        Counter(
            f"GUESTS#IP#{ip_hash}#{hour}", limits.guests_per_ip_per_hour, "address", _expiry(now, 1)
        ),
        Counter(f"GUESTS#APP#{hour}", limits.guests_per_hour, "hour", _expiry(now, 1)),
        Counter(f"GUESTS#APP#{day}", limits.guests_per_day, "day", _expiry(now, 2)),
    ]


def resets_at(scope: str, now: datetime) -> str | None:
    """When a used-up limit opens again. A guest's three reads never reset."""
    if scope == "guest":
        return None
    return next_midnight_ist(now).isoformat()
