import pytest

from receipt_lens.auth import (
    Caller,
    NotSignedIn,
    address_group,
    address_hash,
    caller_from_claims,
    from_cloudfront,
    parse_groups,
    viewer_ip,
)
from receipt_lens.limits import Kind


@pytest.mark.parametrize(
    ("raw", "groups"),
    [
        (None, []),
        (["guest"], ["guest"]),
        ("[guest]", ["guest"]),
        ("[guest loadtest]", ["guest", "loadtest"]),
        ("[a, b]", ["a", "b"]),
        ("[]", []),
        ("loadtest", ["loadtest"]),
    ],
)
def test_groups_arrive_as_a_list_or_as_api_gateway_text(raw: object, groups: list[str]) -> None:
    assert parse_groups(raw) == groups


def test_a_caller_comes_from_an_access_tokens_claims() -> None:
    assert caller_from_claims({"sub": "u1", "token_use": "access"}) == Caller("u1", Kind.MEMBER)
    guest = caller_from_claims({"sub": "u2", "cognito:groups": "[guest]"})
    assert guest.is_guest
    assert caller_from_claims({"sub": "u3", "cognito:groups": ["loadtest"]}).kind is Kind.LOADTEST
    assert not caller_from_claims({"sub": "u3", "cognito:groups": ["loadtest"]}).is_guest


@pytest.mark.parametrize(
    "claims",
    [None, {}, {"sub": ""}, {"sub": 42}, {"token_use": "access"}, {"sub": "u1", "token_use": "id"}],
)
def test_claims_without_a_user_or_from_an_id_token_are_refused(
    claims: dict[str, object] | None,
) -> None:
    with pytest.raises(NotSignedIn):
        caller_from_claims(claims)


def test_only_requests_carrying_cloudfronts_secret_pass() -> None:
    assert from_cloudfront({"x-origin-verify": "s3cret"}, "s3cret")
    assert from_cloudfront({"X-Origin-Verify": "s3cret"}, "s3cret")
    assert not from_cloudfront({"x-origin-verify": "guess"}, "s3cret")
    assert not from_cloudfront({}, "s3cret")
    assert not from_cloudfront(None, "s3cret")
    assert not from_cloudfront({"x-origin-verify": ""}, "")  # an unset secret opens nothing


@pytest.mark.parametrize(
    ("headers", "ip"),
    [
        ({"cloudfront-viewer-address": "198.51.100.7:51234"}, "198.51.100.7"),
        ({"CloudFront-Viewer-Address": "2001:db8::42:443"}, "2001:db8::42"),
        ({"cloudfront-viewer-address": "[2001:db8::1]:443"}, "2001:db8::1"),
        ({"cloudfront-viewer-address": "odd"}, "odd"),
        ({}, "203.0.113.9"),
        (None, "203.0.113.9"),
    ],
)
def test_the_visitors_address_comes_from_cloudfront(
    headers: dict[str, str] | None, ip: str
) -> None:
    assert viewer_ip(headers, "203.0.113.9") == ip


def test_addresses_are_hashed_with_a_key() -> None:
    first = address_hash("198.51.100.7", "key-one")
    assert first == address_hash("198.51.100.7", "key-one")
    assert first != address_hash("198.51.100.7", "key-two")
    assert "198" not in first
    assert len(first) == 32


@pytest.mark.parametrize(
    ("ip", "group"),
    [
        ("198.51.100.7", "198.51.100.7"),
        ("2001:db8:1:2:aaaa::1", "2001:db8:1:2::/64"),
        ("2001:db8:1:2:ffff:ffff:ffff:ffff", "2001:db8:1:2::/64"),
        ("2001:db8:1:3::1", "2001:db8:1:3::/64"),
        ("::ffff:198.51.100.7", "198.51.100.7"),
        ("not an address", "not an address"),
    ],
)
def test_guest_limits_count_an_ipv4_address_or_an_ipv6_network(ip: str, group: str) -> None:
    assert address_group(ip) == group
