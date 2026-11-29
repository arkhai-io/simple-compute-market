"""HTTP mapping of the marketplace version 3 request and response profile.

A request is signed through ``kit/identity``'s RFC 9421 profile: its role,
operation, resource where its operation has a target, request ID, origin, and the
storefront principals the caller would accept the answer from as its audience. The
body bytes signed are the bytes sent, and the query suffix signed is the one
appended to the path, built through ``kit/identity``'s one query encoding.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import injected_time
from market_identity import (
    EMPTY_BODY,
    EnvelopeCapture,
    Identity,
    MarketRequest,
    RequestBinding,
    RequestRecord,
    ResponseRecord,
    Signer,
    TrustedIdentitySet,
    VerificationCode,
    canonical_json,
    capture_envelope,
    encode_query,
    sign_market_request,
    verify_market_response,
)
from market_identity.wire import SIGNATURE

DEFAULT_MAX_RESPONSE_SKEW = 300

Query = Mapping[str, Any] | Iterable[tuple[str, Any]] | None
"""A request's query parameters, in the order they are sent; ``None`` values are
left out."""


class StorefrontAuthenticationError(ValueError):
    """The peer did not satisfy the marketplace identity version 3 contract."""


@dataclass(frozen=True)
class SignedRequest:
    """One signed request as it is sent: the query suffix appended to its path,
    its exact body bytes, the headers signing adds, and its evidence record."""

    request: MarketRequest
    query: str
    content: bytes | None
    headers: dict[str, str]
    record: RequestRecord
    created: int

    @property
    def method(self) -> str:
        return self.request.method

    @property
    def role(self) -> str:
        return self.request.role

    @property
    def operation(self) -> str:
        return self.request.operation

    @property
    def resource(self) -> str | None:
        return self.request.resource

    @property
    def request_id(self) -> str:
        return self.request.request_id

    @property
    def origin(self) -> int:
        return self.request.origin

    @property
    def binding(self) -> RequestBinding:
        """What the authority's signed answer binds of this request."""

        return self.request.binding


def query_suffix(query: Query) -> str:
    """The query suffix a request both signs and sends: ``?`` and the encoded
    parameters, or empty for none. A boolean is sent as ``true`` or ``false``."""

    if query is None:
        return ""
    items = query.items() if isinstance(query, Mapping) else query
    return encode_query(
        (str(key), _query_value(value)) for key, value in items if value is not None
    )


def _query_value(value: Any) -> str:
    if value is True:
        return "true"
    if value is False:
        return "false"
    return str(value)


def build_authenticated_request(
    *,
    signer: Signer,
    role: str,
    method: str,
    operation: str,
    audience: TrustedIdentitySet,
    resource: str | None = None,
    body: Any = EMPTY_BODY,
    query: Query = None,
    request_id: str | None = None,
    origin: int | None = None,
    created: int | None = None,
) -> SignedRequest:
    """Sign one version 3 request from one injected signer.

    ``resource`` names the one object the operation acts on, and is ``None`` for an
    operation with no target. ``audience`` is the set of storefront principals the
    caller would accept the answer from. A JSON body is serialized once to RFC 8785
    bytes, and those exact bytes are both signed and sent. ``origin`` is the
    request's first signing instant, which an exact retry repeats; ``created`` is
    this signing's instant, the process's time by default, and the origin of a
    first attempt.
    """

    if not isinstance(signer, Signer):
        raise TypeError("signer must implement market_identity.Signer")
    if not isinstance(signer.identity, Identity):
        raise TypeError("signer.identity must be a market_identity.Identity")
    if not isinstance(audience, TrustedIdentitySet):
        raise TypeError("audience must be a market_identity.TrustedIdentitySet")
    signed_at = injected_time.now() if created is None else created
    content = None if body is EMPTY_BODY else canonical_json(body)
    suffix = query_suffix(query)
    request = MarketRequest(
        method=method.upper(),
        role=role,
        operation=operation,
        resource=resource,
        request_id=uuid.uuid4().hex if request_id is None else request_id,
        origin=signed_at if origin is None else origin,
    )
    signed = sign_market_request(
        signer=signer,
        request=request,
        body=content or b"",
        created=signed_at,
        query=suffix,
        audience=audience,
    )
    assert signed.record is not None
    headers = {"Accept": "application/json", **signed.headers}
    if content is not None:
        headers["Content-Type"] = "application/json"
    return SignedRequest(
        request=request,
        query=suffix,
        content=content,
        headers=headers,
        record=signed.record,
        created=signed_at,
    )


def verify_authenticated_response(
    *,
    headers: Mapping[str, str],
    expected_publishers: TrustedIdentitySet,
    request: SignedRequest,
    status: int,
    body: bytes,
    now: int | None = None,
    max_skew: int = DEFAULT_MAX_RESPONSE_SKEW,
    capture: EnvelopeCapture | None = None,
) -> ResponseRecord:
    """Verify one response against the request it answers and the exact trusted
    publisher set, and return its record.

    ``body`` is the response's exact bytes. A ``capture`` sink receives the
    response's record and then the request's, each with its exact body, once the
    response verified.
    """

    if not isinstance(expected_publishers, TrustedIdentitySet):
        raise TypeError(
            "expected_publishers must be a market_identity.TrustedIdentitySet"
        )
    # The status is carried into the error, since an error answer and an
    # unsigned acknowledgement are the same shape from here.
    if not any(str(name).lower() == SIGNATURE.lower() for name in headers):
        raise StorefrontAuthenticationError(
            f"HTTP {status}: the storefront answered without response authentication"
        )
    reference = injected_time.now() if now is None else now
    result = verify_market_response(
        status=status,
        headers=headers,
        body=body,
        request=request.binding,
        expected_principals=expected_publishers,
        now=reference,
        max_skew=max_skew,
    )
    if result.code != VerificationCode.VERIFIED or result.record is None:
        raise StorefrontAuthenticationError(
            f"HTTP {status}: marketplace response authentication failed: {result.code.value}"
        )
    capture_envelope(
        capture,
        envelope=result.record,
        raw_body=body,
        verified_at=reference,
        expected_principals=expected_publishers,
    )
    capture_envelope(
        capture,
        envelope=request.record,
        raw_body=request.content or b"",
        verified_at=reference,
        expected_principals=TrustedIdentitySet(identities=(request.record.identity,)),
    )
    return result.record
