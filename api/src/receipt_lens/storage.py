"""Photo storage: signed upload forms, signed links to view, and reading the uploaded file."""

from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from receipt_lens.aws import clients
from receipt_lens.config import environment
from receipt_lens.models import MAX_PHOTO_BYTES, UploadForm

FORM_SECONDS = 300
LINK_SECONDS = 300


def photo_key(user_id: str, bill_id: str) -> str:
    return f"photos/{user_id}/{bill_id}.jpg"


def parse_photo_key(key: str) -> tuple[str, str] | None:
    """photos/<userId>/<billId>.jpg back into its parts, or None for anything else."""
    parts = key.split("/")
    if len(parts) != 3 or parts[0] != "photos" or not parts[2].endswith(".jpg"):
        return None
    user_id, bill_id = parts[1], parts[2].removesuffix(".jpg")
    if not user_id or not bill_id:
        return None
    return user_id, bill_id


def _public(url: str) -> str:
    """Locally, the browser reaches storage through the dev server, not the storage host."""
    env = environment()
    if not env.public_storage_url:
        return url
    parts = urlsplit(url)
    return (
        env.public_storage_url.rstrip("/") + parts.path + (f"?{parts.query}" if parts.query else "")
    )


# Guest photos carry this tag; a storage lifecycle rule deletes tagged photos after a day, in
# case the hourly janitor ever misses one.
GUEST_TAGGING = "<Tagging><TagSet><Tag><Key>guest</Key><Value>true</Value></Tag></TagSet></Tagging>"


def upload_form(user_id: str, bill_id: str, now: datetime, *, guest: bool) -> UploadForm:
    """A form that accepts exactly one JPEG of up to 8 MB at exactly this bill's key, for 5 minutes."""
    key = photo_key(user_id, bill_id)
    fields: dict[str, str] = {"Content-Type": "image/jpeg"}
    conditions: list[Any] = [
        {"Content-Type": "image/jpeg"},
        ["content-length-range", 1, MAX_PHOTO_BYTES],
    ]
    if guest:
        fields["tagging"] = GUEST_TAGGING
        conditions.append({"tagging": GUEST_TAGGING})
    post = clients().s3.generate_presigned_post(
        Bucket=environment().photo_bucket,
        Key=key,
        Fields=fields,
        Conditions=conditions,
        ExpiresIn=FORM_SECONDS,
    )
    return UploadForm(
        url=_public(post["url"]),
        fields={k: str(v) for k, v in post["fields"].items()},
        expires_at=(now + timedelta(seconds=FORM_SECONDS)).isoformat(),
    )


def photo_link(key: str) -> str:
    if key.startswith("/"):
        return key  # a sample photo served with the website
    url = clients().s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": environment().photo_bucket, "Key": key},
        ExpiresIn=LINK_SECONDS,
    )
    return _public(url)


class PhotoMissing(Exception):
    pass


def read_photo(key: str) -> bytes:
    s3 = clients().s3
    try:
        found = s3.get_object(Bucket=environment().photo_bucket, Key=key)
    except s3.exceptions.NoSuchKey as error:
        raise PhotoMissing(key) from error
    # One byte over the limit is enough for the photo check to refuse an oversized file as
    # "not a photo we can read". The upload form already stops one in AWS; this is the second line.
    return found["Body"].read(MAX_PHOTO_BYTES + 1)


def delete_photo(key: str) -> None:
    if key.startswith("/"):
        return
    clients().s3.delete_object(Bucket=environment().photo_bucket, Key=key)


def delete_user_photos(user_id: str) -> int:
    s3 = clients().s3
    bucket = environment().photo_bucket
    deleted = 0
    for page in s3.get_paginator("list_objects_v2").paginate(
        Bucket=bucket, Prefix=f"photos/{user_id}/"
    ):
        objects = [{"Key": o["Key"]} for o in page.get("Contents", [])]
        if objects:
            s3.delete_objects(Bucket=bucket, Delete={"Objects": objects, "Quiet": True})  # type: ignore[typeddict-item]
            deleted += len(objects)
    return deleted
