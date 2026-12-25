"""Guests, members, deleting an account, and the hourly janitor."""

from datetime import datetime, timedelta

import pytest

from api.tests.integration.support import Stack, photo_bytes
from receipt_lens import aws
from receipt_lens.config import AppConfig
from receipt_lens.dates import IST, now_utc
from receipt_lens.handlers import janitor
from receipt_lens.repo import bills as repo
from receipt_lens.repo import counters


def cognito_users(stack: Stack) -> int:
    return len(aws.clients().cognito.list_users(UserPoolId=stack.env["USER_POOL_ID"])["Users"])


def test_a_guest_session_lasts_24_hours_and_has_no_email(stack: Stack) -> None:
    guest, session = stack.guest()
    assert session["clientId"] == stack.env["GUEST_CLIENT_ID"]
    assert session["refreshToken"]
    me = stack.call("GET", "/me", user=guest).json
    assert (me["isGuest"], me["email"]) == (True, None)
    expires = datetime.fromisoformat(me["guestExpiresAt"])
    assert timedelta(hours=23, minutes=59) < expires - now_utc() <= timedelta(hours=24)
    assert expires.utcoffset() == timedelta(hours=5, minutes=30)


def test_a_member_sees_their_email_and_daily_reads(stack: Stack) -> None:
    person = stack.member()
    me = stack.call("GET", "/me", user=person).json
    assert me["isGuest"] is False
    assert me["email"].endswith("@example.com")
    assert me["reads"]["limit"] == 25
    assert me["guestExpiresAt"] is None


def test_deleting_an_account_removes_everything_and_is_safe_to_repeat(stack: Stack) -> None:
    guest, _ = stack.guest()
    stack.add_photo(guest, photo_bytes("try-01"))
    stack.run_worker()
    before = cognito_users(stack)
    assert stack.call("DELETE", "/account", user=guest).status == 204
    assert list(repo.all_keys(guest.user_id)) == []
    assert aws.clients().s3.list_objects_v2(Bucket=stack.env["PHOTO_BUCKET"]).get("KeyCount") == 0
    assert counters.count(f"READS#GUEST#{guest.user_id}") == 0
    assert cognito_users(stack) == before - 1
    assert stack.call("DELETE", "/account", user=guest).status == 204


def test_a_deleted_account_cannot_add_a_bill_while_its_token_still_works(stack: Stack) -> None:
    person = stack.member()
    stack.call("DELETE", "/account", user=person)
    refused = stack.start_bill(person, photo_bytes("try-01"))
    assert (refused.status, refused.json["code"]) == (401, "account_deleted")
    assert list(repo.all_keys(person.user_id)) == []


def test_a_failed_guest_setup_leaves_no_user_behind(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(repo, "put_records", broken)
    before = cognito_users(stack)
    failed = stack.call("POST", "/guest")
    assert (failed.status, failed.json["code"]) == (500, "server_error")
    assert "database" not in failed.text  # the cause stays in our logs, not in the answer
    assert cognito_users(stack) == before


def test_the_janitor_removes_guests_whose_24_hours_are_up(stack: Stack) -> None:
    guest, _ = stack.guest()
    stack.add_photo(guest, photo_bytes("try-01"))
    stack.run_worker()
    person = stack.member()
    assert janitor.remove_expired_guests(now_utc()) == 0

    later = now_utc() + timedelta(hours=25)
    assert janitor.remove_expired_guests(later) == 1
    assert list(repo.all_keys(guest.user_id)) == []
    assert aws.clients().s3.list_objects_v2(Bucket=stack.env["PHOTO_BUCKET"]).get("KeyCount") == 0
    assert stack.call("GET", "/me", user=person).status == 200  # members are untouched


def test_an_expired_guests_bills_are_hidden_even_before_the_janitor_runs(stack: Stack) -> None:
    guest, _ = stack.guest()
    bill_id = stack.call("GET", "/bills", user=guest).json["bills"][0]["billId"]
    record = repo.get_bill(guest.user_id, bill_id)
    assert record is not None
    record.expires_at = int((now_utc() - timedelta(minutes=1)).timestamp())
    repo.put_records([record])
    assert stack.call("GET", f"/bills/{bill_id}", user=guest).status == 404
    assert bill_id not in [
        b["billId"] for b in stack.call("GET", "/bills", user=guest).json["bills"]
    ]


def test_the_janitor_removes_uploads_that_never_arrived_and_gives_the_read_back(
    stack: Stack,
) -> None:
    guest, _ = stack.guest()
    stack.start_bill(guest, photo_bytes("try-01"))
    assert janitor.sweep(now_utc(), AppConfig()) == (0, 0)
    assert janitor.sweep(now_utc() + timedelta(minutes=61), AppConfig()) == (0, 1)
    assert stack.call("GET", "/me", user=guest).json["reads"]["used"] == 0
    assert len(stack.call("GET", "/bills", user=guest).json["bills"]) == 8


def test_the_janitor_handler_reports_what_it_did(stack: Stack) -> None:
    from api.tests.integration.support import Context  # noqa: PLC0415

    result = janitor.handler({}, Context())
    assert result == {
        "guests_removed": 0,
        "stuck_failed": 0,
        "uploads_removed": 0,
        "app_reads_used": 0,
    }


def test_the_last_live_test_shows_on_the_status_page(stack: Stack) -> None:
    ran_at = datetime(2026, 12, 25, 10, 0, tzinfo=IST).isoformat()
    counters.put_live_test(
        {
            "ranAt": ran_at,
            "passed": True,
            "summary": "100 bills",
            "billsSent": 100,
            "billsFinished": 100,
            "durationSeconds": 200,
        }
    )
    live = stack.call("GET", "/status").json["lastLiveTest"]
    assert (live["ranAt"], live["billsFinished"], live["accuracy"]) == (ran_at, 100, None)
