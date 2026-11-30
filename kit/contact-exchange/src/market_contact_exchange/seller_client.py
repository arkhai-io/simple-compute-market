"""Typed seller methods for contact exchange over a storefront client's transport.

The seller is a party to every introduction it accepted, so it re-reads a reveal
and may end one the same way the buyer does, signed with the marketplace
identity the Agreement names. Starting a reveal carries the buyer's contact and
is the buyer's alone, so re-reading and ending are the seller's methods. As
with the operator client, these methods wrap the core client's market-neutral
``authenticated_request``; the path, operation and wire models come from
:mod:`market_contact_exchange.routes`, which the storefront routes bind as well.
The obligation reference and an end's body are validated by the route's own
models before anything is signed, and a read of an introduction whose contacts
the storefront deleted raises :class:`IntroductionPayloadsDeleted`.
"""

from __future__ import annotations

from typing import Any, Protocol

from storefront_client import StorefrontClientError

from .buyer_client import deleted_outcome
from .routes import (
    INTRODUCTION_END_OPERATION,
    INTRODUCTION_END_ROUTE,
    INTRODUCTION_READ_OPERATION,
    INTRODUCTION_ROUTE,
    IntroductionDeletedOutcome,
    IntroductionEnd,
    IntroductionReveal,
    validate_obligation_ref,
)


class _Transport(Protocol):
    def authenticated_request(self, method: str, path: str, **kwargs: Any) -> Any: ...


def _read(obligation_ref: str) -> tuple[tuple[str, str], dict[str, Any]]:
    obligation_ref = validate_obligation_ref(obligation_ref)
    return (
        "GET",
        INTRODUCTION_ROUTE.format(obligation_ref=obligation_ref),
    ), {
        "role": "seller",
        "operation": INTRODUCTION_READ_OPERATION,
        "resource": obligation_ref,
    }


def _end(obligation_ref: str, negotiation_id: str) -> tuple[tuple[str, str], dict[str, Any]]:
    obligation_ref = validate_obligation_ref(obligation_ref)
    end = IntroductionEnd(negotiation_id=negotiation_id)
    return (
        "POST",
        INTRODUCTION_END_ROUTE.format(obligation_ref=obligation_ref),
    ), {
        "role": "seller",
        "operation": INTRODUCTION_END_OPERATION,
        "resource": obligation_ref,
        "body": end.model_dump(mode="json"),
    }


class IntroductionSellerClient:
    """Seller contact-exchange methods over an async storefront client."""

    def __init__(self, client: _Transport) -> None:
        self._client = client

    async def read_introduction(
        self, obligation_ref: str, *, request_id: str | None = None
    ) -> IntroductionReveal:
        """Re-read one revealed introduction as its seller.

        Served whether or not the storefront still offers contact exchange for
        new work. Refused with 409 before the buyer starts the reveal; raises
        :class:`IntroductionPayloadsDeleted` once the introduction's contact
        payloads are deleted.
        """
        args, kwargs = _read(obligation_ref)
        try:
            answer = await self._client.authenticated_request(
                *args, **kwargs, request_id=request_id
            )
        except StorefrontClientError as error:
            if (deleted := deleted_outcome(error, obligation_ref)) is not None:
                raise deleted from error
            raise
        return IntroductionReveal.model_validate(answer)

    async def end_introduction(
        self, obligation_ref: str, *, negotiation_id: str, request_id: str | None = None
    ) -> IntroductionDeletedOutcome:
        """End one introduction for both parties, as its seller.

        Answers the deleted outcome, by this end or an earlier deletion, so
        ending again converges. Refused with 409 for an introduction never
        revealed, which the end leaves to be revealed.
        """
        args, kwargs = _end(obligation_ref, negotiation_id)
        return IntroductionDeletedOutcome.model_validate(
            await self._client.authenticated_request(*args, **kwargs, request_id=request_id)
        )


class SyncIntroductionSellerClient:
    """Seller contact-exchange methods over a sync storefront client."""

    def __init__(self, client: _Transport) -> None:
        self._client = client

    def read_introduction(
        self, obligation_ref: str, *, request_id: str | None = None
    ) -> IntroductionReveal:
        """Re-read one revealed introduction as its seller; see
        ``IntroductionSellerClient.read_introduction``."""
        args, kwargs = _read(obligation_ref)
        try:
            answer = self._client.authenticated_request(*args, **kwargs, request_id=request_id)
        except StorefrontClientError as error:
            if (deleted := deleted_outcome(error, obligation_ref)) is not None:
                raise deleted from error
            raise
        return IntroductionReveal.model_validate(answer)

    def end_introduction(
        self, obligation_ref: str, *, negotiation_id: str, request_id: str | None = None
    ) -> IntroductionDeletedOutcome:
        """End one introduction for both parties, as its seller; see
        ``IntroductionSellerClient.end_introduction``."""
        args, kwargs = _end(obligation_ref, negotiation_id)
        return IntroductionDeletedOutcome.model_validate(
            self._client.authenticated_request(*args, **kwargs, request_id=request_id)
        )


__all__ = [
    "IntroductionSellerClient",
    "SyncIntroductionSellerClient",
]
