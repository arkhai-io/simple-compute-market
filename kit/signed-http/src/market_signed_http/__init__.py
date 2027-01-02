"""Signing and verification beneath a client generated from an API specification.

``SigningTransport`` is the ``httpx`` transport a generated client sends through, and
``RefusalError`` the one error it raises for an answer that is not a verified success.
``CheckedRequests`` and ``ClosingClient`` are what each client adds to its generated classes.
``fixtures.answer_check``, for tests, holds a whole answer to its specification.
"""

from market_signed_http.clients import (
    DEFAULT_TIMEOUT_SECONDS,
    CheckedRequests,
    ClosingClient,
    packaged_specification,
)
from market_signed_http.operations import PathValueRefused, UnknownOperation, require_path_segments
from market_signed_http.refusal import RefusalError, Unverified
from market_signed_http.transport import NetworkTransport, SigningTransport, request_identity

__all__ = [
    "DEFAULT_TIMEOUT_SECONDS",
    "CheckedRequests",
    "ClosingClient",
    "NetworkTransport",
    "PathValueRefused",
    "RefusalError",
    "SigningTransport",
    "UnknownOperation",
    "Unverified",
    "packaged_specification",
    "request_identity",
    "require_path_segments",
]
