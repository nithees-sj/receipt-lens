"""Signed links and upload forms name the bucket's regional host, which the site's CSP allows."""

from collections.abc import Iterator

import pytest

from receipt_lens import aws


@pytest.fixture(autouse=True)
def fresh_clients() -> Iterator[None]:
    aws.reset()
    yield
    aws.reset()


def test_in_aws_storage_links_use_the_regional_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)
    monkeypatch.delenv("AWS_ENDPOINT_URL_S3", raising=False)
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    assert aws.s3_endpoint() == "https://s3.ap-south-1.amazonaws.com"
    s3 = aws.clients().s3
    form = s3.generate_presigned_post(Bucket="receipt-lens-photos-0a1b2c3d", Key="photos/u/b.jpg")
    assert form["url"] == "https://receipt-lens-photos-0a1b2c3d.s3.ap-south-1.amazonaws.com/"
    link = s3.generate_presigned_url(
        "get_object", Params={"Bucket": "receipt-lens-photos-0a1b2c3d", "Key": "photos/u/b.jpg"}
    )
    assert link.startswith("https://receipt-lens-photos-0a1b2c3d.s3.ap-south-1.amazonaws.com/")


@pytest.mark.parametrize("name", ["AWS_ENDPOINT_URL", "AWS_ENDPOINT_URL_S3"])
def test_locally_the_endpoint_comes_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)
    monkeypatch.delenv("AWS_ENDPOINT_URL_S3", raising=False)
    monkeypatch.setenv(name, "http://127.0.0.1:5300")
    assert aws.s3_endpoint() is None
