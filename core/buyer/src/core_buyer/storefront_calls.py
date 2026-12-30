"""The storefront calls the shared buyer loop makes, which each market's buyer supplies from
its own storefront's client."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

import httpx
from market_identity import TrustedIdentitySet
from market_signed_http import RefusalError
from pydantic import ValidationError


class StorefrontCalls(Protocol):
    """One buyer's calls to one storefront, each signed as that buyer.

    A call returns its answer as JSON, verified as the storefront's. It raises an error where
    the storefront refuses, where its answer cannot be verified, and where none arrives. A
    call given the ``request_id`` of an earlier one repeats that request exactly, its origin
    included, and the storefront resolves it as an exact retry.
    """

    def negotiate_new(self, body: dict[str, Any], *, request_id: str) -> dict[str, Any]: ...

    def negotiate_continue(
        self, negotiation_id: str, body: dict[str, Any], *, request_id: str
    ) -> dict[str, Any]: ...

    def settle_escrow(self, escrow_uid: str, body: dict[str, Any], *, request_id: str) -> dict[str, Any]: ...

    def settle_status(self, escrow_uid: str) -> dict[str, Any]: ...


#: Gives a buyer's calls to the storefront at a URL. The function it is given returns the
#: principals that storefront answers with, and is called once for each request.
StorefrontCallsFactory = Callable[[str, Callable[[], TrustedIdentitySet]], StorefrontCalls]

#: What a negotiation or a settle fails with: what the loop finds wrong in an answer, a
#: refusal or an answer that cannot be verified, a verified one that is not of its
#: operation's class, and no answer.
STOREFRONT_FAILURES = (RuntimeError, RefusalError, ValidationError, httpx.TransportError)


def failure_text(error: BaseException) -> str:
    """What ``error`` says, with a refusal's own words, which its message leaves out, and
    without the values a message was refused for, which may be a deal's credentials."""

    if isinstance(error, ValidationError):
        faults = error.errors(include_url=False, include_input=False, include_context=False)
        return f"invalid {error.title}: " + "; ".join(
            ": ".join(filter(None, (".".join(map(str, fault["loc"])), fault["msg"]))) for fault in faults
        )
    body = error.body if isinstance(error, RefusalError) else None
    detail = body.get("detail") if isinstance(body, dict) else None
    return f"{error}: {detail}" if detail else str(error)
