"""Read limits and guest-session limits. A read is counted before any AI call, in the same
transaction that creates the bill, so a limit cannot be passed."""

from datetime import datetime

import pytest

from api.tests.integration.support import Stack, User, photo_bytes
from receipt_lens.dates import IST, next_midnight_ist
from receipt_lens.repo import counters


def different_photo(number: int) -> bytes:
    """Same picture, different file: bytes after a JPEG's end are ignored by decoders."""
    return photo_bytes("try-01") + number.to_bytes(2, "big")


def start(stack: Stack, user: User, number: int) -> int:
    return stack.start_bill(user, different_photo(number)).status


def test_a_guest_has_three_reads_for_the_whole_session(stack: Stack) -> None:
    guest, _ = stack.guest()
    assert [start(stack, guest, n) for n in range(3)] == [201, 201, 201]
    refused = stack.start_bill(guest, different_photo(3))
    assert refused.status == 429
    assert refused.json["code"] == "limit_reached"
    assert refused.json["details"] == {"scope": "guest", "limit": 3, "resetsAt": None}
    assert refused.json["message"].startswith("You have used the 3 free reads")
    me = stack.call("GET", "/me", user=guest).json
    assert me["reads"] == {"used": 3, "limit": 3, "scope": "guest", "resetsAt": None}


def test_a_member_has_a_daily_limit_that_resets_at_midnight_in_india(stack: Stack) -> None:
    stack.set_config(member_reads_per_day=2)
    person = stack.member()
    assert [start(stack, person, n) for n in range(2)] == [201, 201]
    refused = stack.start_bill(person, different_photo(2))
    assert refused.status == 429
    details = refused.json["details"]
    assert (details["scope"], details["limit"]) == ("member", 2)
    resets = datetime.fromisoformat(details["resetsAt"])
    assert resets == next_midnight_ist()
    assert resets.astimezone(IST).hour == 0


def test_the_whole_app_has_a_daily_limit(stack: Stack) -> None:
    stack.set_config(app_reads_per_day=2)
    first, second = stack.member(), stack.member()
    assert start(stack, first, 0) == 201
    assert start(stack, second, 1) == 201
    refused = stack.start_bill(first, different_photo(2))
    assert refused.json["details"]["scope"] == "app"
    # The refused attempt took nothing from the person's own allowance.
    assert stack.call("GET", "/me", user=first).json["reads"]["used"] == 1


def test_the_load_test_account_has_its_own_limit_outside_the_apps(stack: Stack) -> None:
    stack.set_config(app_reads_per_day=1, loadtest_reads_per_day=3)
    tester = stack.member(groups=("loadtest",))
    assert [start(stack, tester, n) for n in range(3)] == [201, 201, 201]
    assert stack.start_bill(tester, different_photo(3)).json["details"]["scope"] == "loadtest"
    person = stack.member()
    assert start(stack, person, 9) == 201  # the app's one read was not used by the load test
    assert stack.call("GET", "/me", user=tester).json["reads"]["scope"] == "loadtest"


def test_removing_an_upload_that_never_arrived_gives_the_read_back(stack: Stack) -> None:
    guest, _ = stack.guest()
    created = stack.start_bill(guest, different_photo(0))
    assert stack.call("GET", "/me", user=guest).json["reads"]["used"] == 1
    stack.call("DELETE", f"/bills/{created.json['bill']['billId']}", user=guest)
    assert stack.call("GET", "/me", user=guest).json["reads"]["used"] == 0


def test_deleting_a_bill_that_was_read_does_not_give_the_read_back(stack: Stack) -> None:
    guest, _ = stack.guest()
    bill_id = stack.add_photo(guest, different_photo(0))
    stack.run_worker()
    stack.call("DELETE", f"/bills/{bill_id}", user=guest)
    assert stack.call("GET", "/me", user=guest).json["reads"]["used"] == 1


def test_a_refused_bill_leaves_no_trace(stack: Stack) -> None:
    stack.set_config(member_reads_per_day=1)
    person = stack.member()
    start(stack, person, 0)
    stack.start_bill(person, different_photo(1))
    listed = stack.call("GET", "/bills", user=person).json["bills"]
    assert len(listed) == 1
    # Its photo was never claimed either: the same file can be added tomorrow.
    stack.set_config(member_reads_per_day=5)
    assert start(stack, person, 1) == 201


def test_guest_sessions_are_limited_per_address_and_for_the_whole_app(stack: Stack) -> None:
    stack.set_config(guests_per_ip_per_hour=2, guests_per_hour=3)
    home = {"CloudFront-Viewer-Address": "198.51.100.7:51234"}
    assert [stack.call("POST", "/guest", headers=home).status for _ in range(2)] == [200, 200]
    refused = stack.call("POST", "/guest", headers=home)
    assert refused.status == 429
    assert refused.json["code"] == "guests_full"
    other = {"CloudFront-Viewer-Address": "2001:db8::42:443"}
    assert stack.call("POST", "/guest", headers=other).status == 200
    assert stack.call("POST", "/guest", headers=other).json["details"] == {"scope": "hour"}


def test_addresses_are_stored_only_as_a_keyed_hash(stack: Stack) -> None:
    stack.call("POST", "/guest", headers={"CloudFront-Viewer-Address": "198.51.100.7:51234"})
    from receipt_lens import aws  # noqa: PLC0415

    keys = [
        i["key"]["S"]
        for i in aws.clients().dynamodb.scan(TableName=stack.env["COUNTERS_TABLE"])["Items"]
    ]
    assert not any("198.51.100.7" in k for k in keys)
    assert any(k.startswith("GUESTS#IP#") for k in keys)
    assert counters.count(next(k for k in keys if k.startswith("GUESTS#IP#"))) == 1


def test_a_missing_viewer_address_is_logged_without_the_address(
    stack: Stack, caplog: pytest.LogCaptureFixture
) -> None:
    assert stack.call("POST", "/guest").status == 200
    assert "viewer address header missing" in caplog.text
    assert "203.0.113.9" not in caplog.text
    caplog.clear()
    stack.call("POST", "/guest", headers={"CloudFront-Viewer-Address": "198.51.100.7:51234"})
    assert "viewer address header missing" not in caplog.text
    assert "198.51.100.7" not in caplog.text
