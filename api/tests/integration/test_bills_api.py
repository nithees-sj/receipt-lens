"""The bill routes: listing, corrections, two tabs, accepting, trying again, deleting, spending and CSV."""

import base64
import csv
import io
import json
from typing import Any

import pytest

from api.tests.integration.support import Stack, User, photo_bytes
from receipt_lens import aws, storage
from receipt_lens.dates import today_ist
from receipt_lens.handlers import worker
from receipt_lens.models import MAX_PHOTO_BYTES
from receipt_lens.reader.fake import FakeReader

CORRECTION_FIELDS = (
    "shopName",
    "billDate",
    "category",
    "currency",
    "items",
    "adjustments",
    "totalMinor",
)


def correction(bill: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {**{k: bill[k] for k in CORRECTION_FIELDS}, **changes}


def by_shop(stack: Stack, user: User, shop: str) -> dict[str, Any]:
    listed = stack.call("GET", "/bills", user=user, query={"limit": "100"}).json["bills"]
    summary = next(b for b in listed if b["shopName"] == shop)
    return stack.bill(user, summary["billId"])


def test_a_guest_starts_with_eight_sample_bills_newest_first(stack: Stack) -> None:
    guest, _ = stack.guest()
    listed = stack.call("GET", "/bills", user=guest)
    assert listed.status == 200
    bills = listed.json["bills"]
    assert len(bills) == 8
    assert [b["effectiveDate"] for b in bills] == sorted(
        (b["effectiveDate"] for b in bills), reverse=True
    )
    assert {b["source"] for b in bills} == {"sample"}
    states = {b["shopName"]: (b["state"], b["reasons"]) for b in bills}
    assert states["Lakeview Stationers"] == ("needs_check", ["total_mismatch"])
    assert sum(1 for s, _ in states.values() if s == "done") == 7
    sample = stack.bill(guest, bills[0]["billId"])
    assert sample["photoUrl"].startswith("/samples/guest/")


def test_filters_search_and_pages(stack: Stack) -> None:
    guest, _ = stack.guest()

    def shops(**query: str) -> list[str]:
        result = stack.call("GET", "/bills", user=guest, query=query)
        assert result.status == 200, result.text
        return [b["shopName"] for b in result.json["bills"]]

    assert len(shops(month="2026-11")) == 2
    assert shops(category="Health") == ["Kaveri Medicals"]
    assert shops(state="needs_check") == ["Lakeview Stationers"]
    assert shops(q="kaveri") == ["Kaveri Medicals"]
    assert shops(q="HILL ROAD") == ["Hill Road Home Centre"]

    first = stack.call("GET", "/bills", user=guest, query={"limit": "3"}).json
    assert len(first["bills"]) == 3
    seen = [b["billId"] for b in first["bills"]]
    cursor = first["nextCursor"]
    while cursor:
        page = stack.call("GET", "/bills", user=guest, query={"limit": "3", "cursor": cursor}).json
        seen += [b["billId"] for b in page["bills"]]
        cursor = page["nextCursor"]
    assert len(seen) == len(set(seen)) == 8


def test_bad_query_values_are_refused_in_plain_words(stack: Stack) -> None:
    guest, _ = stack.guest()
    for query in (
        {"month": "2026-13"},
        {"state": "lost"},
        {"limit": "0"},
        {"cursor": "not-a-cursor"},
    ):
        result = stack.call("GET", "/bills", user=guest, query=query)
        assert result.status == 400, query
        assert result.json["code"] in {"invalid_request", "bad_cursor"}
        assert result.json["message"]


def test_polling_by_id_returns_only_your_bills(stack: Stack) -> None:
    guest, _ = stack.guest()
    other, _ = stack.guest()
    mine = [b["billId"] for b in stack.call("GET", "/bills", user=guest).json["bills"]][:2]
    theirs = stack.call("GET", "/bills", user=other).json["bills"][0]["billId"]
    polled = stack.call("GET", "/bills", user=guest, query={"ids": ",".join([*mine, theirs])})
    assert [b["billId"] for b in polled.json["bills"]] == mine


def test_the_same_photo_twice_is_refused_before_a_read_is_used(stack: Stack) -> None:
    person = stack.member()
    data = photo_bytes("try-01")
    first = stack.add_photo(person, data)
    again = stack.start_bill(person, data)
    assert again.status == 409
    assert again.json["code"] == "duplicate_photo"
    assert again.json["details"]["billId"] == first
    day = today_ist()
    assert again.json["message"] == f"You already added this bill on {day.day} {day:%B}."
    me = stack.call("GET", "/me", user=person).json
    assert me["reads"]["used"] == 1


def test_a_guest_adding_one_of_their_sample_photos_is_told_it_is_already_there(
    stack: Stack,
) -> None:
    guest, _ = stack.guest()
    seeded = by_shop(stack, guest, "Kaveri Medicals")
    again = stack.start_bill(guest, photo_bytes("guest-03"))
    assert again.status == 409
    assert again.json["details"]["billId"] == seeded["billId"]


def test_correcting_a_bill_runs_the_checks_again(stack: Stack) -> None:
    guest, _ = stack.guest()
    bill = by_shop(stack, guest, "Lakeview Stationers")
    assert bill["state"] == "needs_check"
    difference = bill["check"]["differenceMinor"]
    fixed = correction(bill, totalMinor=bill["totalMinor"] - difference)
    saved = stack.call(
        "PATCH",
        f"/bills/{bill['billId']}",
        user=guest,
        body=fixed,
        headers={"If-Match": str(bill["version"])},
    )
    assert saved.status == 200, saved.text
    assert saved.json["state"] == "done"
    assert saved.json["check"]["matched"] is True
    assert saved.json["version"] == bill["version"] + 1


def test_a_correction_with_a_future_date_or_no_date_still_needs_a_check(stack: Stack) -> None:
    guest, _ = stack.guest()
    bill = by_shop(stack, guest, "Kaveri Medicals")
    future = stack.call(
        "PATCH",
        f"/bills/{bill['billId']}",
        user=guest,
        body=correction(bill, billDate="2099-01-01"),
        headers={"If-Match": str(bill["version"])},
    )
    assert future.json["reasons"] == ["date_future"]
    blank = stack.call(
        "PATCH",
        f"/bills/{bill['billId']}",
        user=guest,
        body=correction(bill, billDate=None),
        headers={"If-Match": str(future.json["version"])},
    )
    assert blank.json["reasons"] == ["date_ambiguous"]  # a date was printed, but none is given


def test_choosing_the_currency_answers_currency_unclear(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = stack.member()

    class Unsure(FakeReader):
        def read(self, original: bytes, photo: Any) -> Any:
            result = super().read(original, photo)
            answer = result.answer.model_copy(update={"currency": "USD", "currency_sure": False})
            return type(result)(**{**result.__dict__, "answer": answer})

    monkeypatch.setattr(worker, "make_reader", lambda config: Unsure(""))
    bill_id = stack.add_photo(person, photo_bytes("guest-07"))
    stack.run_worker()
    bill = stack.bill(person, bill_id)
    assert bill["reasons"] == ["currency_unclear"]
    saved = stack.call(
        "PATCH",
        f"/bills/{bill_id}",
        user=person,
        body=correction(bill),
        headers={"If-Match": str(bill["version"])},
    )
    assert saved.json["state"] == "done"


def test_a_correction_needs_the_version_it_was_made_from(stack: Stack) -> None:
    guest, _ = stack.guest()
    bill = by_shop(stack, guest, "Kaveri Medicals")
    path = f"/bills/{bill['billId']}"
    for headers in ({}, {"If-Match": "latest"}, {"If-Match": ""}):
        refused = stack.call("PATCH", path, user=guest, body=correction(bill), headers=headers)
        assert (refused.status, refused.json["code"]) == (400, "invalid_request")
        assert refused.json["details"]["fields"][0]["field"] == "header.if-match"
    assert stack.bill(guest, bill["billId"])["version"] == bill["version"]


def test_two_tabs_saving_the_same_bill(stack: Stack) -> None:
    guest, _ = stack.guest()
    bill = by_shop(stack, guest, "Kaveri Medicals")
    path = f"/bills/{bill['billId']}"
    version = str(bill["version"])
    first = stack.call(
        "PATCH",
        path,
        user=guest,
        body=correction(bill, shopName="Kaveri"),
        headers={"If-Match": version},
    )
    assert first.status == 200
    second = stack.call(
        "PATCH",
        path,
        user=guest,
        body=correction(bill, shopName="Kaveri Meds"),
        headers={"If-Match": version},
    )
    assert second.status == 409
    assert second.json["code"] == "version_conflict"
    current = second.json["details"]["current"]
    assert (current["shopName"], current["version"]) == ("Kaveri", bill["version"] + 1)
    assert stack.bill(guest, bill["billId"])["shopName"] == "Kaveri"


def test_a_bill_still_being_read_or_not_a_bill_cannot_be_corrected(stack: Stack) -> None:
    person = stack.member()
    waiting = stack.add_photo(person, photo_bytes("try-01"))
    bill = stack.bill(person, waiting)
    body: dict[str, Any] = {
        "shopName": "x",
        "billDate": None,
        "category": None,
        "items": [],
        "adjustments": [],
        "totalMinor": 0,
    }
    early = stack.call(
        "PATCH",
        f"/bills/{waiting}",
        user=person,
        body=body,
        headers={"If-Match": str(bill["version"])},
    )
    assert (early.status, early.json["code"]) == (409, "still_reading")

    not_bill = stack.add_photo(person, photo_bytes("edge-01"))
    stack.run_worker()
    bill = stack.bill(person, not_bill)
    refused = stack.call(
        "PATCH",
        f"/bills/{not_bill}",
        user=person,
        body=body,
        headers={"If-Match": str(bill["version"])},
    )
    assert (refused.status, refused.json["code"]) == (409, "not_a_bill")


def test_an_invalid_correction_is_refused_without_echoing_it(stack: Stack) -> None:
    guest, _ = stack.guest()
    bill = by_shop(stack, guest, "Kaveri Medicals")
    secret_text = "do-not-echo-this"
    body = correction(bill, totalMinor=secret_text, extra=1)
    refused = stack.call(
        "PATCH",
        f"/bills/{bill['billId']}",
        user=guest,
        body=body,
        headers={"If-Match": str(bill["version"])},
    )
    assert refused.status == 400
    assert refused.json["code"] == "invalid_request"
    assert secret_text not in refused.text


def test_accept_as_it_is(stack: Stack) -> None:
    guest, _ = stack.guest()
    bill = by_shop(stack, guest, "Lakeview Stationers")
    path = f"/bills/{bill['billId']}/accept"
    accepted = stack.call("POST", path, user=guest, headers={"If-Match": str(bill["version"])})
    assert accepted.status == 200, accepted.text
    assert accepted.json["state"] == "done"
    assert accepted.json["check"]["acceptedByPerson"] is True
    assert accepted.json["totalMinor"] == bill["totalMinor"]
    again = stack.call(
        "POST", path, user=guest, headers={"If-Match": str(accepted.json["version"])}
    )
    assert (again.status, again.json["code"]) == (409, "cannot_accept")
    stale = stack.call("POST", path, user=guest, headers={"If-Match": str(bill["version"])})
    assert stale.json["code"] == "version_conflict"


def test_keep_both_on_a_likely_repeat(stack: Stack) -> None:
    guest, _ = stack.guest()
    bill_id = stack.add_photo(guest, photo_bytes("guest-01", reencode=True))
    stack.run_worker()
    bill = stack.bill(guest, bill_id)
    kept = stack.call(
        "POST", f"/bills/{bill_id}/accept", user=guest, headers={"If-Match": str(bill["version"])}
    )
    assert kept.json["state"] == "done"
    assert kept.json["repeatOf"] is None


def test_trying_again_reads_the_bill_again_without_counting_a_read(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = stack.member()
    monkeypatch.setattr(worker, "make_reader", lambda config: FakeReader("invalid"))
    bill_id = stack.add_photo(person, photo_bytes("try-01"))
    stack.run_worker()
    assert stack.bill(person, bill_id)["state"] == "failed"

    monkeypatch.setattr(worker, "make_reader", lambda config: FakeReader(""))
    retried = stack.call("POST", f"/bills/{bill_id}/retry", user=person)
    assert retried.status == 200, retried.text
    assert (retried.json["state"], retried.json["retriesLeft"], retried.json["failure"]) == (
        "waiting",
        1,
        None,
    )
    stack.run_worker()
    assert stack.bill(person, bill_id)["state"] == "done"
    assert stack.call("GET", "/me", user=person).json["reads"]["used"] == 1
    refused = stack.call("POST", f"/bills/{bill_id}/retry", user=person)
    assert (refused.status, refused.json["code"]) == (409, "cannot_retry")


def test_only_two_tries_again(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    person = stack.member()
    monkeypatch.setattr(worker, "make_reader", lambda config: FakeReader("invalid"))
    bill_id = stack.add_photo(person, photo_bytes("try-01"))
    stack.run_worker()
    for left in (1, 0):
        assert (
            stack.call("POST", f"/bills/{bill_id}/retry", user=person).json["retriesLeft"] == left
        )
        stack.run_worker()
    assert stack.bill(person, bill_id)["retriesLeft"] == 0
    assert stack.call("POST", f"/bills/{bill_id}/retry", user=person).json["code"] == "cannot_retry"


def test_a_fresh_upload_form_only_while_uploading(stack: Stack) -> None:
    person = stack.member()
    created = stack.start_bill(person, photo_bytes("try-01"))
    bill_id = created.json["bill"]["billId"]
    form = stack.call("POST", f"/bills/{bill_id}/upload-form", user=person)
    assert form.status == 200
    assert form.json["fields"]["key"] == f"photos/{person.user_id}/{bill_id}.jpg"
    stack.upload(person, bill_id, photo_bytes("try-01"))
    stack.call("POST", f"/bills/{bill_id}/uploaded", user=person)
    late = stack.call("POST", f"/bills/{bill_id}/upload-form", user=person)
    assert (late.status, late.json["code"]) == (409, "already_uploaded")


def test_deleting_a_bill_removes_its_photo(stack: Stack) -> None:
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("try-01"))
    stack.run_worker()
    assert stack.call("DELETE", f"/bills/{bill_id}", user=person).status == 204
    assert stack.call("GET", f"/bills/{bill_id}", user=person).status == 404
    assert aws.clients().s3.list_objects_v2(Bucket=stack.env["PHOTO_BUCKET"]).get("KeyCount") == 0
    assert stack.call("DELETE", f"/bills/{bill_id}", user=person).status == 404


def test_spending_counts_done_bills_per_currency(stack: Stack) -> None:
    guest, _ = stack.guest()
    spending = stack.call("GET", "/spending", user=guest).json
    assert spending["month"] == "2026-12"
    assert [c["currency"] for c in spending["currencies"]] == ["INR", "USD"]
    inr = spending["currencies"][0]
    assert spending["notCountedCount"] == 1  # the bill that does not add up
    assert inr["previousTotalMinor"] == 140500 + 94300  # November's two bills
    assert all(
        shop["totalMinor"] > 0 for shop in inr["topShops"]
    )  # a refund is not a "biggest shop"
    assert "Hill Road Home Centre" not in [s["shopName"] for s in inr["topShops"]]
    assert inr["totalMinor"] == sum(d["totalMinor"] for d in inr["byDay"])
    assert inr["totalMinor"] == sum(c["totalMinor"] for c in inr["byCategory"])
    november = stack.call("GET", "/spending", user=guest, query={"month": "2026-11"}).json
    assert november["currencies"][0]["previousTotalMinor"] is None


def test_the_csv_is_safe_to_open_in_a_spreadsheet(stack: Stack) -> None:
    guest, _ = stack.guest()
    bill = by_shop(stack, guest, "Kaveri Medicals")
    stack.call(
        "PATCH",
        f"/bills/{bill['billId']}",
        user=guest,
        body=correction(bill, shopName='=HYPERLINK("http://example.com","x")'),
        headers={"If-Match": str(bill["version"])},
    )
    exported = stack.call("GET", "/spending/export", user=guest, query={"month": "2026-12"})
    assert exported.status == 200
    assert exported.headers["Content-Type"].startswith("text/csv")
    assert "attachment" in exported.headers["Content-Disposition"]
    rows = list(csv.reader(io.StringIO(exported.text)))
    assert rows[0] == ["Date", "Shop", "Category", "Currency", "Total"]
    shops = {r[1]: r for r in rows[1:]}
    assert '\'=HYPERLINK("http://example.com","x")' in shops
    assert shops["Hill Road Home Centre"][4] == "-1698.00"  # a refund stays a number
    assert "Lakeview Stationers" not in shops  # only done bills


def test_status_and_health_need_no_sign_in(stack: Stack) -> None:
    assert stack.call("GET", "/health").json == {"ok": True}
    status = stack.call("GET", "/status")
    assert status.status == 200
    assert status.headers["Cache-Control"] == "public, max-age=10"
    assert status.json["lastLiveTest"] is None
    assert isinstance(
        status.json["queueDepth"], int
    )  # S3 puts a test message on the queue at setup
    assert status.json["deadLetters"] == 0


def test_every_other_response_is_never_cached(stack: Stack) -> None:
    guest, _ = stack.guest()
    assert stack.call("GET", "/bills", user=guest).headers["Cache-Control"] == "no-store"


def test_an_unknown_address(stack: Stack) -> None:
    person = stack.member()
    missing = stack.call("GET", "/nothing-here", user=person)
    assert (missing.status, missing.json["code"]) == (404, "no_such_route")
    # Without a sign-in, even an unknown address is refused first, as API Gateway does.
    assert stack.call("GET", "/nothing-here").status == 401


def test_a_body_that_is_not_text_is_refused_not_crashed_on(stack: Stack) -> None:
    person = stack.member()
    refused = stack.call("POST", "/bills", user=person, raw_body=b"\xff\xfe\x00")
    assert (refused.status, refused.json["code"]) == (400, "invalid_request")


def test_an_unexpected_error_gets_a_plain_answer_and_no_details(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    from receipt_lens.repo import bills as repo  # noqa: PLC0415

    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("Shree Ganesh Kirana Stores")  # pretend the cause quotes bill data

    guest, _ = stack.guest()
    monkeypatch.setattr(repo, "list_bills", broken)
    failed = stack.call("GET", "/bills", user=guest)
    assert (failed.status, failed.json["code"]) == (500, "server_error")
    assert "Kirana" not in failed.text


def test_details_sent_as_anything_but_json_are_refused(stack: Stack) -> None:
    person = stack.member()
    body = '{"sha256": "' + "a" * 64 + '", "bytes": 10, "width": 1, "height": 1}'
    refused = stack.call(
        "POST", "/bills", user=person, body=body, headers={"Content-Type": "text/plain"}
    )
    assert (refused.status, refused.json["code"]) == (415, "unsupported_media_type")


def form_policy(created: Any) -> tuple[dict[str, str], list[Any]]:
    fields = created.json["upload"]["fields"]
    policy = json.loads(base64.b64decode(fields["policy"]))
    return fields, policy["conditions"]


def test_guest_photos_are_tagged_for_the_one_day_expiry_rule(stack: Stack) -> None:
    guest, _ = stack.guest()
    fields, conditions = form_policy(stack.start_bill(guest, photo_bytes("try-01")))
    assert fields["tagging"] == storage.GUEST_TAGGING
    assert {"tagging": storage.GUEST_TAGGING} in conditions
    assert ["content-length-range", 1, MAX_PHOTO_BYTES] in conditions

    person = stack.member()
    fields, conditions = form_policy(stack.start_bill(person, photo_bytes("try-01")))
    assert "tagging" not in fields
    assert not any("tagging" in c for c in conditions if isinstance(c, dict))
