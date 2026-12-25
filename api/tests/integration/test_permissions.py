"""Who may do what: no sign-in, the wrong kind of token, another person's bill, and requests
that did not come through CloudFront. Every route is listed, so a new one cannot be forgotten."""

from typing import Any

import pytest

from api.tests.integration.support import Stack, photo_bytes
from receipt_lens.handlers.api import app

FAKE_ID = "01JFAKEFAKEFAKEFAKEFAKEFAK"
SIGNED_IN_ROUTES: list[tuple[str, str, dict[str, Any] | None]] = [
    ("GET", "/me", None),
    ("GET", "/bills", None),
    ("POST", "/bills", {"sha256": "a" * 64, "bytes": 10, "width": 1, "height": 1}),
    ("POST", "/bills/{id}/upload-form", None),
    ("POST", "/bills/{id}/uploaded", None),
    ("GET", "/bills/{id}", None),
    (
        "PATCH",
        "/bills/{id}",
        {
            "shopName": None,
            "billDate": None,
            "category": None,
            "items": [],
            "adjustments": [],
            "totalMinor": 0,
        },
    ),
    ("POST", "/bills/{id}/accept", None),
    ("POST", "/bills/{id}/retry", None),
    ("DELETE", "/bills/{id}", None),
    ("GET", "/spending", None),
    ("GET", "/spending/export?month=2026-12", None),
    ("DELETE", "/account", None),
]
PUBLIC_ROUTES = [("GET", "/health"), ("GET", "/status"), ("POST", "/guest")]
BILL_ROUTES = [r for r in SIGNED_IN_ROUTES if "{id}" in r[1]]


def split(path: str) -> tuple[str, dict[str, str] | None]:
    if "?" not in path:
        return path, None
    base, query = path.split("?", 1)
    return base, dict(p.split("=") for p in query.split("&"))


def test_every_route_in_the_app_is_listed_here() -> None:
    routes = {(r.method, r.rule.pattern) for r in app._static_routes + app._dynamic_routes}
    assert len(routes) == len(SIGNED_IN_ROUTES) + len(PUBLIC_ROUTES)


@pytest.mark.parametrize(("method", "path", "body"), SIGNED_IN_ROUTES)
def test_no_sign_in_is_refused(stack: Stack, method: str, path: str, body: Any) -> None:
    base, query = split(path.replace("{id}", FAKE_ID))
    result = stack.call(method, base, body=body, query=query)
    assert result.status == 401
    assert result.json == {"code": "signed_out", "message": "Sign in to see this.", "details": {}}


@pytest.mark.parametrize(("method", "path", "body"), SIGNED_IN_ROUTES)
def test_an_id_token_or_a_token_without_a_user_is_refused(
    stack: Stack, method: str, path: str, body: Any
) -> None:
    base, query = split(path.replace("{id}", FAKE_ID))
    for claims in ({"sub": "someone", "token_use": "id"}, {"token_use": "access"}, {"sub": ""}):
        assert stack.call(method, base, body=body, query=query, claims=claims).status == 401


@pytest.mark.parametrize(("method", "path", "body"), BILL_ROUTES)
def test_another_persons_bill_is_not_found(stack: Stack, method: str, path: str, body: Any) -> None:
    owner = stack.member()
    bill_id = stack.add_photo(owner, photo_bytes("try-01"))
    stack.run_worker()
    intruder = stack.member()
    result = stack.call(
        method, path.replace("{id}", bill_id), user=intruder, body=body, headers={"If-Match": "2"}
    )
    assert result.status == 404
    assert stack.bill(owner, bill_id)["state"] == "done"  # and nothing changed


def test_another_persons_bills_never_appear_in_lists_spending_or_csv(stack: Stack) -> None:
    owner, _ = stack.guest()
    intruder = stack.member()
    assert stack.call("GET", "/bills", user=intruder).json["bills"] == []
    assert (
        stack.call("GET", "/spending", user=intruder, query={"month": "2026-12"}).json["currencies"]
        == []
    )
    exported = stack.call("GET", "/spending/export", user=intruder, query={"month": "2026-12"})
    assert exported.text.strip() == "Date,Shop,Category,Currency,Total"
    del owner


@pytest.mark.parametrize(
    ("method", "path"),
    [*PUBLIC_ROUTES, *((m, p.replace("{id}", FAKE_ID)) for m, p, _ in SIGNED_IN_ROUTES)],
)
def test_requests_that_did_not_come_through_cloudfront_are_refused(
    stack: Stack, method: str, path: str
) -> None:
    person = stack.member()
    base, query = split(path)
    missing = stack.call(method, base, user=person, query=query, from_cloudfront=False)
    assert missing.status == 403
    wrong = stack.call(
        method,
        base,
        user=person,
        query=query,
        from_cloudfront=False,
        headers={"X-Origin-Verify": "guess"},
    )
    assert wrong.status == 403


def test_an_unset_origin_secret_refuses_everything(stack: Stack) -> None:
    from receipt_lens import aws, config  # noqa: PLC0415

    aws.clients().ssm.delete_parameter(Name="/receipt-lens/origin-secret")
    config.parameters.clear()
    assert stack.call("GET", "/health").status == 403
