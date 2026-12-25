"""The bill pipeline: storage event → queue → worker → read bill, including when things go wrong."""

import hashlib
import zlib
from datetime import timedelta
from typing import Any

import pytest

from api.tests.integration.support import Context, Stack, failures, photo_bytes
from receipt_lens import aws
from receipt_lens.config import AppConfig
from receipt_lens.dates import now_utc
from receipt_lens.handlers import janitor, worker
from receipt_lens.photo_check import ModelPhoto
from receipt_lens.reader.base import ReaderBroken, ReaderBusy, ReadResult
from receipt_lens.reader.fake import FakeReader
from receipt_lens.repo import bills as repo


def use_reader(monkeypatch: pytest.MonkeyPatch, reader: Any) -> None:
    monkeypatch.setattr(worker, "make_reader", lambda config: reader)


class BusyThenFine:
    """The model is busy for the first `busy` calls, then reads normally."""

    def __init__(self, busy: int) -> None:
        self.busy = busy
        self.calls = 0

    def read(self, original: bytes, photo: ModelPhoto) -> ReadResult:
        self.calls += 1
        if self.calls <= self.busy:
            raise ReaderBusy("ThrottlingException")
        return FakeReader("").read(original, photo)


class DuringRead:
    """Does something (a delete, say) while the model is reading, then reads normally."""

    def __init__(self, action: Any) -> None:
        self.action = action

    def read(self, original: bytes, photo: ModelPhoto) -> ReadResult:
        self.action()
        return FakeReader("").read(original, photo)


def objects(stack: Stack) -> list[str]:
    found = aws.clients().s3.list_objects_v2(Bucket=stack.env["PHOTO_BUCKET"]).get("Contents", [])
    return [o["Key"] for o in found]


def status(stack: Stack) -> dict[str, Any]:
    result: dict[str, Any] = stack.call("GET", "/status").json
    return result


def test_a_photo_is_read_and_its_bill_finished(stack: Stack) -> None:
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("try-02", reencode=True))
    assert stack.bill(person, bill_id)["state"] == "waiting"
    assert status(stack)["waiting"] == 1

    assert failures(stack.run_worker()) == 0

    bill = stack.bill(person, bill_id)
    assert bill["state"] == "done"
    assert bill["shopName"] == "Gulmohar Sweets"
    assert bill["totalMinor"] == 105800
    assert bill["check"]["matched"] is True
    assert bill["check"]["taxMode"] == "added"
    assert bill["reading"]["modelId"] == "fake-reader"
    assert bill["reading"]["promptVersion"] == AppConfig().prompt_version
    assert bill["photoUrl"].startswith("https://")
    after = status(stack)
    assert (after["waiting"], after["reading"], after["doneToday"]) == (0, 0, 1)
    assert after["averageReadMs"] is not None


def test_the_storage_event_may_arrive_before_the_browser_says_uploaded(stack: Stack) -> None:
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("try-01"), say_uploaded=False)
    assert stack.bill(person, bill_id)["state"] == "uploading"
    stack.run_worker()
    assert stack.bill(person, bill_id)["state"] == "done"
    # The browser's late message changes nothing.
    late = stack.call("POST", f"/bills/{bill_id}/uploaded", user=person)
    assert late.status == 200
    assert late.json["state"] == "done"


def test_a_repeated_message_is_read_once_and_counted_once(stack: Stack) -> None:
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("try-03"))
    messages = [m for m in stack.receive() if "ObjectCreated" in m["body"]]
    assert len(messages) == 1
    for _ in range(2):  # SQS may deliver the same message twice
        assert worker.handler({"Records": messages}, Context())["batchItemFailures"] == []
    bill = stack.bill(person, bill_id)
    assert (bill["state"], bill["version"]) == ("done", 2)
    assert status(stack)["doneToday"] == 1


def test_a_second_attempt_waits_while_the_first_holds_the_claim(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(worker, "LEASE_SECONDS", 0)
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("try-04"))
    assert repo.claim(person.user_id, bill_id, "other-attempt", now_utc(), 300) is not None

    assert failures(stack.run_worker(rounds=1)) >= 1
    assert stack.bill(person, bill_id)["state"] == "reading"

    repo.release(person.user_id, bill_id, "other-attempt")
    assert failures(stack.run_worker()) == 0
    assert stack.bill(person, bill_id)["state"] == "done"


def test_a_slow_model_still_finishes(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    waited: list[float] = []
    monkeypatch.setattr("receipt_lens.reader.fake.time.sleep", waited.append)
    use_reader(monkeypatch, FakeReader("slow"))
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("try-01"))
    stack.run_worker()
    assert waited == [3]
    assert stack.bill(person, bill_id)["state"] == "done"


def test_a_busy_model_is_waited_for_in_the_queue(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    reader = BusyThenFine(busy=2)
    use_reader(monkeypatch, reader)
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("try-01"))

    assert failures(stack.run_worker(rounds=1)) == 1
    assert stack.bill(person, bill_id)["state"] == "waiting"  # given back, not stuck in "reading"

    stack.run_worker(rounds=5)
    assert reader.calls == 3
    assert stack.bill(person, bill_id)["state"] == "done"


def test_a_model_busy_on_every_try_fails_the_bill_on_the_last_one(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_reader(monkeypatch, BusyThenFine(busy=99))
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("try-01"))
    stack.run_worker(rounds=10)
    bill = stack.bill(person, bill_id)
    assert bill["state"] == "failed"
    assert bill["failure"]["code"] == "reader_busy"
    assert bill["retriesLeft"] == 2
    assert stack.queue_depth() == 0
    assert stack.queue_depth("DLQ_URL") == 0  # handled, not lost
    assert status(stack)["failedToday"] == 1


def test_an_invalid_answer_twice_fails_the_bill(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_reader(monkeypatch, FakeReader("invalid"))
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("try-01"))
    stack.run_worker()
    bill = stack.bill(person, bill_id)
    assert (bill["state"], bill["failure"]["code"]) == ("failed", "unreadable")
    assert bill["retriesLeft"] == 2


def test_a_wrong_answer_is_caught_by_the_total_check(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_reader(monkeypatch, FakeReader("wrong"))
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("try-01"))
    stack.run_worker()
    bill = stack.bill(person, bill_id)
    assert bill["state"] == "needs_check"
    assert bill["reasons"] == ["total_mismatch"]
    assert bill["check"]["differenceMinor"] != 0


def test_a_photo_that_is_not_a_bill(stack: Stack) -> None:
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("edge-01"))
    stack.run_worker()
    bill = stack.bill(person, bill_id)
    assert bill["state"] == "not_bill"
    assert bill["category"] is None
    assert bill["items"] == []


def test_a_photo_of_two_bills_needs_a_check(stack: Stack) -> None:
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("edge-02"))
    stack.run_worker()
    bill = stack.bill(person, bill_id)
    assert bill["state"] == "needs_check"
    assert "two_bills" in bill["reasons"]


def _png_bomb(side: int) -> bytes:
    """A 1-bit PNG, side x side, all zero: a few kilobytes on disk, gigapixels when decoded."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data).to_bytes(4, "big")
        return len(data).to_bytes(4, "big") + kind + data + crc

    row = b"\x00" * (1 + (side + 7) // 8)
    packer = zlib.compressobj(9)
    body = b"".join(packer.compress(row) for _ in range(side)) + packer.flush()
    header = side.to_bytes(4, "big") * 2 + bytes([1, 0, 0, 0, 0])
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", body) + chunk(b"IEND", b"")
    )


NOT_PHOTOS = {
    "html": b"<html><script>alert(1)</script></html>" * 100,
    "svg with a script": b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>',
    "pdf": b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF",
    "jpeg start, html after": b"\xff\xd8\xff\xe0" + b"<html><script>alert(1)</script>" * 20,
    "cut-off jpeg": photo_bytes("try-01")[:2000],
    "decompression bomb": _png_bomb(30000),
    "gif": b"GIF89a" + b"\x00" * 64,
    "empty file": b"",
    "over 8 MB": b"\xff\xd8\xff\xe0" + b"\x00" * (8 * 1024 * 1024),
}


@pytest.mark.parametrize("name", NOT_PHOTOS)
def test_a_file_that_is_not_a_photo_fails_without_reading(
    stack: Stack, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    reader = BusyThenFine(busy=0)
    use_reader(monkeypatch, reader)
    person = stack.member()
    data = NOT_PHOTOS[name]
    body = {
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": min(max(len(data), 1), 8 * 1024 * 1024),
        "width": 10,
        "height": 10,
    }
    created = stack.call("POST", "/bills", user=person, body=body)
    bill_id = created.json["bill"]["billId"]
    stack.upload(person, bill_id, data)
    stack.run_worker()
    bill = stack.bill(person, bill_id)
    assert (bill["state"], bill["failure"]["code"], bill["retriesLeft"]) == (
        "failed",
        "bad_file",
        0,
    )
    assert reader.calls == 0  # the model never saw it


def test_a_crashing_worker_ends_in_the_dead_letter_queue_and_the_bill_is_failed_later(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Crash:
        def read(self, original: bytes, photo: ModelPhoto) -> ReadResult:
            raise RuntimeError("unexpected")

    monkeypatch.setattr(worker, "LEASE_SECONDS", 0)
    use_reader(monkeypatch, Crash())
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("try-01"))
    stack.run_worker(rounds=8)
    assert stack.queue_depth() == 0
    assert stack.queue_depth("DLQ_URL") == 1
    assert stack.bill(person, bill_id)["state"] == "reading"

    later = now_utc() + timedelta(minutes=16)
    stuck, _ = janitor.sweep(later, AppConfig())
    assert stuck == 1
    bill = stack.bill(person, bill_id)
    assert (bill["state"], bill["failure"]["code"], bill["retriesLeft"]) == ("failed", "stuck", 2)


def test_deleting_a_bill_while_it_is_read_leaves_nothing(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = stack.member()
    data = photo_bytes("try-01")
    bill_id = stack.add_photo(person, data)
    use_reader(
        monkeypatch, DuringRead(lambda: stack.call("DELETE", f"/bills/{bill_id}", user=person))
    )
    assert failures(stack.run_worker()) == 0
    assert stack.call("GET", f"/bills/{bill_id}", user=person).status == 404
    assert objects(stack) == []
    assert status(stack)["doneToday"] == 0
    # Its fingerprint went with it, so the same photo can be added again.
    assert stack.start_bill(person, data).status == 201


def test_deleting_the_account_while_a_bill_is_read_leaves_nothing(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = stack.member()
    stack.add_photo(person, photo_bytes("try-01"))
    use_reader(monkeypatch, DuringRead(lambda: stack.call("DELETE", "/account", user=person)))
    stack.run_worker()
    assert list(repo.all_keys(person.user_id)) == []
    assert objects(stack) == []


def test_a_photo_arriving_after_its_bill_was_deleted_is_removed(stack: Stack) -> None:
    person = stack.member()
    data = photo_bytes("try-01")
    created = stack.start_bill(person, data)
    bill_id = created.json["bill"]["billId"]
    assert stack.call("DELETE", f"/bills/{bill_id}", user=person).status == 204
    stack.upload(person, bill_id, data)  # the browser's upload was still on its way
    stack.run_worker()
    assert objects(stack) == []


def test_fault_injection_fails_the_first_attempt_of_every_fifth_bill(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    stack.set_fault_injection(True)
    person = stack.member()
    ids = []
    for number in range(10):  # ten different files of the same picture
        data = photo_bytes("try-01") + bytes([number])  # bytes after the image's end are ignored
        created = stack.start_bill(person, data)
        assert created.status == 201, created.text
        bill_id = created.json["bill"]["billId"]
        stack.upload(person, bill_id, data)
        ids.append(bill_id)
    faulted = sum(1 for b in ids if zlib.crc32(b.encode()) % 5 == 0)
    first = stack.run_worker(rounds=1)
    assert failures(first) == faulted
    stack.run_worker(rounds=3)
    assert {stack.bill(person, b)["state"] for b in ids} == {"done", "needs_check"}


def test_a_second_photo_of_the_same_bill_is_flagged_as_a_likely_repeat(stack: Stack) -> None:
    guest, _ = stack.guest()
    seeded = next(
        b
        for b in stack.call("GET", "/bills", user=guest).json["bills"]
        if b["shopName"] == "Shree Ganesh Kirana Stores"
    )
    bill_id = stack.add_photo(guest, photo_bytes("guest-01", reencode=True))
    stack.run_worker()
    bill = stack.bill(guest, bill_id)
    assert bill["state"] == "needs_check"
    assert bill["reasons"] == ["possible_repeat"]
    assert bill["repeatOf"]["billId"] == seeded["billId"]


def test_the_same_shop_date_and_total_in_another_currency_is_not_a_repeat(stack: Stack) -> None:
    guest, _ = stack.guest()
    seeded = next(
        b
        for b in stack.call("GET", "/bills", user=guest).json["bills"]
        if b["shopName"] == "Shree Ganesh Kirana Stores"
    )
    full = stack.bill(guest, seeded["billId"])
    correction = {
        k: full[k]
        for k in ("shopName", "billDate", "category", "items", "adjustments", "totalMinor")
    }
    saved = stack.call(
        "PATCH",
        f"/bills/{seeded['billId']}",
        user=guest,
        body={**correction, "currency": "USD"},
        headers={"If-Match": str(full["version"])},
    )
    assert saved.status == 200, saved.text
    bill_id = stack.add_photo(guest, photo_bytes("guest-01", reencode=True))
    stack.run_worker()
    bill = stack.bill(guest, bill_id)
    assert (bill["state"], bill["reasons"], bill["repeatOf"]) == ("done", [], None)


def test_a_category_the_person_chose_is_used_for_that_shops_next_bills(stack: Stack) -> None:
    person = stack.member()
    first = stack.add_photo(person, photo_bytes("try-01"))
    stack.run_worker()
    bill = stack.bill(person, first)
    assert bill["category"] == "Groceries"
    correction = {
        k: bill[k]
        for k in ("shopName", "billDate", "currency", "items", "adjustments", "totalMinor")
    }
    saved = stack.call(
        "PATCH",
        f"/bills/{first}",
        user=person,
        body={**correction, "category": "Food"},
        headers={"If-Match": str(bill["version"])},
    )
    assert saved.status == 200, saved.text
    assert saved.json["categorySource"] == "person"

    second = stack.add_photo(person, photo_bytes("try-01", reencode=True))
    stack.run_worker()
    later = stack.bill(person, second)
    assert (later["category"], later["categorySource"]) == ("Food", "shop_rule")


def test_a_model_that_cannot_be_called_fails_the_bill_and_allows_trying_again(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    class NoAccess:
        def read(self, original: bytes, photo: ModelPhoto) -> ReadResult:
            raise ReaderBroken("AccessDeniedException")

    use_reader(monkeypatch, NoAccess())
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("try-01"))
    stack.run_worker()
    bill = stack.bill(person, bill_id)
    assert (bill["state"], bill["failure"]["code"], bill["retriesLeft"]) == (
        "failed",
        "reader_unavailable",
        2,
    )


def test_a_photo_gone_from_storage_fails_the_bill(stack: Stack) -> None:
    person = stack.member()
    bill_id = stack.add_photo(person, photo_bytes("try-01"))
    aws.clients().s3.delete_object(
        Bucket=stack.env["PHOTO_BUCKET"], Key=f"photos/{person.user_id}/{bill_id}.jpg"
    )
    stack.run_worker()
    bill = stack.bill(person, bill_id)
    assert (bill["state"], bill["failure"]["code"], bill["retriesLeft"]) == (
        "failed",
        "photo_missing",
        0,
    )


@pytest.mark.parametrize(
    "body",
    [
        "not json",
        "[1, 2]",
        '{"Records": [{"s3": {"object": {"key": "website/index.html"}}}]}',
        '{"Records": [{"s3": {"object": {"key": "photos/only-two-parts.jpg"}}}]}',
    ],
)
def test_messages_that_name_no_bill_are_dropped(stack: Stack, body: str) -> None:
    message = {"messageId": "m1", "receiptHandle": "r1", "body": body, "attributes": {}}
    assert worker.handler({"Records": [message]}, Context()) == {"batchItemFailures": []}
