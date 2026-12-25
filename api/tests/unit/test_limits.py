from datetime import UTC, date, datetime

from receipt_lens.limits import (
    Kind,
    Limits,
    guest_counters,
    kind_from_groups,
    own_counter,
    read_counters,
    resets_at,
)

NOW = datetime(2026, 12, 24, 6, 30, tzinfo=UTC)
TODAY = date(2026, 12, 24)
LIMITS = Limits()


def test_kind_comes_from_cognito_groups() -> None:
    assert kind_from_groups(["guest"]) is Kind.GUEST
    assert kind_from_groups(["loadtest"]) is Kind.LOADTEST
    assert kind_from_groups([]) is Kind.MEMBER


def test_a_guest_read_counts_against_the_guest_and_the_app() -> None:
    keys = [(c.key, c.limit, c.scope) for c in read_counters(Kind.GUEST, "u1", TODAY, NOW, LIMITS)]
    assert keys == [("READS#GUEST#u1", 3, "guest"), ("READS#APP#2026-12-24", 200, "app")]


def test_a_member_has_a_daily_limit() -> None:
    counters = read_counters(Kind.MEMBER, "u2", TODAY, NOW, LIMITS)
    assert [(c.key, c.limit) for c in counters] == [
        ("READS#USER#u2#2026-12-24", 25),
        ("READS#APP#2026-12-24", 200),
    ]
    assert all(c.expires_at > NOW.timestamp() for c in counters)


def test_the_load_test_user_is_outside_the_app_limit() -> None:
    counters = read_counters(Kind.LOADTEST, "lt", TODAY, NOW, LIMITS)
    assert [(c.key, c.limit) for c in counters] == [("READS#TEST#2026-12-24", 300)]
    assert own_counter(Kind.LOADTEST, "lt", TODAY, NOW, LIMITS).scope == "loadtest"


def test_guest_creation_is_limited_per_address_and_for_the_app() -> None:
    counters = guest_counters("abc", NOW, LIMITS)
    assert [c.key for c in counters] == [
        "GUESTS#IP#abc#2026-12-24T12",
        "GUESTS#APP#2026-12-24T12",
        "GUESTS#APP#2026-12-24",
    ]


def test_limits_reset_at_midnight_in_india_except_a_guest() -> None:
    assert resets_at("guest", NOW) is None
    assert resets_at("member", NOW) == "2026-12-25T00:00:00+05:30"
