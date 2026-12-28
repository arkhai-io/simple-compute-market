"""Signing and verification beneath a client generated from an API specification.

``SigningTransport`` is the ``httpx`` transport a generated client sends through, and
``RefusalError`` the one error it raises for an answer that is not a verified success.
``fixtures.answer_check``, for tests, holds a whole answer to its specification.
"""

from market_signed_http.operations import UnknownOperation
from market_signed_http.refusal import RefusalError, Unverified
from market_signed_http.transport import SigningTransport

__all__ = ["RefusalError", "SigningTransport", "UnknownOperation", "Unverified"]
