"""Who is calling. In AWS the HTTP API's JWT authorizer has already checked the token's
signature, expiry, issuer and app client before Lambda runs; this module reads the claims
it passes on, and refuses a request that arrived without them.

It also checks the secret header CloudFront adds, so the API's default address,
which is public, cannot be used to go around CloudFront.
"""

import hashlib
import hmac
import ipaddress
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from receipt_lens.limits import Kind, kind_from_groups

ORIGIN_HEADER = "x-origin-verify"


class NotSignedIn(Exception):
    """No valid sign-in reached this route."""


@dataclass(frozen=True)
class Caller:
    user_id: str
    kind: Kind

    @property
    def is_guest(self) -> bool:
        return self.kind is Kind.GUEST


def parse_groups(raw: Any) -> list[str]:
    """API Gateway passes a list claim as text such as "[guest loadtest]"; tests and the local
    server pass a real list. Both mean the same."""
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(g) for g in raw]
    text = str(raw).strip().removeprefix("[").removesuffix("]")
    return [g for g in text.replace(",", " ").split() if g]


def caller_from_claims(claims: Mapping[str, Any] | None) -> Caller:
    if not claims:
        raise NotSignedIn
    user_id = claims.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise NotSignedIn
    if claims.get("token_use", "access") != "access":
        raise NotSignedIn
    return Caller(
        user_id=user_id, kind=kind_from_groups(parse_groups(claims.get("cognito:groups")))
    )


def from_cloudfront(headers: Mapping[str, str] | None, secret: str) -> bool:
    """True only if the request carries CloudFront's secret header. An unset secret refuses
    everything: a missing parameter must never open the API."""
    if not secret:
        return False
    sent = next((v for k, v in (headers or {}).items() if k.lower() == ORIGIN_HEADER), "")
    return hmac.compare_digest(sent.encode(), secret.encode())


def viewer_ip(headers: Mapping[str, str] | None, source_ip: str) -> str:
    """The visitor's address from CloudFront-Viewer-Address ("ip:port"), which CloudFront sets
    and a visitor cannot. Falls back to the connection's address."""
    raw = next(
        (v for k, v in (headers or {}).items() if k.lower() == "cloudfront-viewer-address"), ""
    )
    if raw and ":" in raw:
        return raw.rsplit(":", 1)[0].strip("[]")
    return raw or source_ip


def address_group(ip: str) -> str:
    """What the per-address guest limit counts: one IPv4 address, or one IPv6 /64 network. A home
    or a phone is given a whole /64 and can use any address in it, so counting single IPv6
    addresses would let one visitor start as many guest sessions as they like."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.IPv6Network((address, 64), strict=False))
    return str(address)


def address_hash(ip: str, secret: str) -> str:
    """Addresses are only ever stored as a keyed hash, never as they are."""
    return hmac.new(secret.encode(), ip.encode(), hashlib.sha256).hexdigest()[:32]
