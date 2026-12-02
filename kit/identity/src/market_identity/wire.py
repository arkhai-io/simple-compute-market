"""The version 3 marketplace wire names: header fields, profile tags, refusal codes,
and the field names of a signed message's evidence record.

Every client and authority speaking the version 3 profile imports these names from
here, so a field's spelling or a refusal's code has one definition the signer, the
verifier and every reader of a refusal body or a retained record share.
"""

from __future__ import annotations

from enum import Enum

#: The signature tag of a version 3 request, and of a signed delivery.
REQUEST_PROFILE = "arkhai.market-request-signature.v3"
#: The signature tag of a version 3 response.
RESPONSE_PROFILE = "arkhai.market-response-signature.v3"

#: The label the profile signs under. Labels are not covered by a signature, so a
#: verifier selects a signature by its tag and accepts it under any label.
SIGNATURE_LABEL = "market"

MARKET_ROLE = "Market-Role"
MARKET_OPERATION = "Market-Operation"
MARKET_RESOURCE = "Market-Resource"
#: A structured list of the principals the caller would accept the answer from.
MARKET_AUDIENCE = "Market-Audience"
MARKET_REQUEST_ID = "Market-Request-ID"
#: The request's first signing instant, unchanged on every retry under its request ID.
MARKET_REQUEST_ORIGIN = "Market-Request-Origin"
#: The compact account certificate binding the signer's key to its Arkhai account,
#: present exactly when the signer authenticates an account.
MARKET_ACCOUNT = "Market-Account"
CONTENT_DIGEST = "Content-Digest"
SIGNATURE_INPUT = "Signature-Input"
SIGNATURE = "Signature"


class RefusalCode(str, Enum):
    """The body codes of the profile's refusals and exact-retry answers."""

    OPERATION_NOT_SERVED = "operation_not_served"
    OPERATION_MISMATCH = "operation_mismatch"
    AUDIENCE_MISMATCH = "audience_mismatch"
    UNSUPPORTED_PROTOCOL = "unsupported_protocol"
    EXACT_RETRY_EXPIRED = "exact_retry_expired"
    EXACT_RETRY_OUTCOME_UNKNOWN = "exact_retry_outcome_unknown"
    #: An exact retry arrived while the first attempt still holds its lease: the
    #: caller retries the same request once that attempt has ended.
    REQUEST_IN_PROGRESS = "request_in_progress"
    #: The authority's replay store failed while it admitted the request, so
    #: nothing about the request was concluded: its caller retries the same one.
    ADMISSION_UNAVAILABLE = "admission_unavailable"
    #: The request's account certificate failed a check, which the refusal names.
    ACCOUNT_CERTIFICATE_REFUSED = "account_certificate_refused"


class RecordField(str, Enum):
    """The keys of a retained signed message's record.

    A request record holds ``protocol``, ``principal``, ``role``, ``method``,
    ``query``, ``operation``, ``resource`` exactly when the request carried one,
    ``request_id``, ``timestamp``, ``origin``, ``audience``, ``account`` exactly
    when the request carried one, and ``proof``; a
    response record holds ``protocol``, ``principal``, ``status``, ``timestamp``,
    ``proof``, and the answered request's ``method``, ``operation``, ``resource``
    where present, and ``request_id``.
    """

    PROTOCOL = "protocol"
    PRINCIPAL = "principal"
    ROLE = "role"
    METHOD = "method"
    #: The request's covered ``@query``: ``?`` and its query as sent, or ``?`` alone.
    QUERY = "query"
    OPERATION = "operation"
    RESOURCE = "resource"
    REQUEST_ID = "request_id"
    TIMESTAMP = "timestamp"
    ORIGIN = "origin"
    AUDIENCE = "audience"
    #: The covered ``Market-Account`` certificate, kept exactly when the request
    #: carried one: a certificate is no secret, being useless without the key.
    ACCOUNT = "account"
    PROOF = "proof"
    STATUS = "status"


__all__ = [
    "CONTENT_DIGEST",
    "MARKET_ACCOUNT",
    "MARKET_AUDIENCE",
    "MARKET_OPERATION",
    "MARKET_REQUEST_ID",
    "MARKET_REQUEST_ORIGIN",
    "MARKET_RESOURCE",
    "MARKET_ROLE",
    "REQUEST_PROFILE",
    "RESPONSE_PROFILE",
    "RecordField",
    "RefusalCode",
    "SIGNATURE",
    "SIGNATURE_INPUT",
    "SIGNATURE_LABEL",
]
