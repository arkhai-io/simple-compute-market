"""Typed buyer methods for contact exchange over a storefront client's transport.

The buyer starts an introduction, carrying its own contact, re-reads it, and may
end it for both parties, signed with the marketplace identity the Agreement
names. As with the seller and operator clients, these methods wrap the core
client's market-neutral ``authenticated_request``. Each builds the request model
its route binds before signing (:mod:`market_contact_exchange.routes`), so a
request the storefront would refuse for its own content raises pydantic's
``ValidationError`` and nothing is signed or sent.

A storefront answers 410 with the deleted outcome once an introduction's
contacts are deleted; a start or read raises :class:`IntroductionPayloadsDeleted`
for it, read from the refusal's verified body. Every other refusal stays the
storefront client's ``StorefrontClientError``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from market_introduction_custody_contracts import INTRODUCTION_PAYLOADS_DELETED
from pydantic import ValidationError
from storefront_client import StorefrontClientError

from .routes import (
    INTRODUCTION_END_OPERATION,
    INTRODUCTION_END_ROUTE,
    INTRODUCTION_READ_OPERATION,
    INTRODUCTION_ROUTE,
    INTRODUCTION_START_OPERATION,
    INTRODUCTION_START_ROUTE,
    IntroductionDeletedOutcome,
    IntroductionEnd,
    IntroductionReveal,
    IntroductionStart,
    validate_obligation_ref,
)


class IntroductionPayloadsDeleted(RuntimeError):
    """The storefront deleted this introduction's contact payloads.

    An outcome rather than a fault: the deal happened and its obligation stands,
    but the storefront holds neither party's contact for it, so there is
    nothing to reveal or re-read.
    """

    def __init__(self, obligation_ref: str, payloads_deleted_at: str) -> None:
        super().__init__("the introduction's contact payloads have been deleted")
        self.obligation_ref = obligation_ref
        self.payloads_deleted_at = payloads_deleted_at

    def outcome(self) -> dict[str, Any]:
        """The deleted outcome as the buyer reports it."""

        return {
            "obligation_ref": self.obligation_ref,
            "revealed": False,
            "code": INTRODUCTION_PAYLOADS_DELETED,
            "payloads_deleted_at": self.payloads_deleted_at,
        }


def deleted_outcome(
    error: StorefrontClientError, obligation_ref: str
) -> IntroductionPayloadsDeleted | None:
    """The deleted outcome ``error`` carries, or None for any other refusal.

    Read only from a 410 whose verified body's FastAPI ``detail`` is the route's
    :class:`IntroductionDeletedOutcome`: ``body`` is None for an unsigned or
    unverifiable response, so nothing a party other than the storefront wrote
    can claim deletion, and a detail of any other shape is not the outcome.
    """

    if error.status_code != 410 or not isinstance(error.body, Mapping):
        return None
    try:
        outcome = IntroductionDeletedOutcome.model_validate(error.body.get("detail"))
    except ValidationError:
        return None
    return IntroductionPayloadsDeleted(obligation_ref, outcome.payloads_deleted_at)


class _Transport(Protocol):
    def authenticated_request(self, method: str, path: str, **kwargs: Any) -> Any: ...


_Request = tuple[tuple[str, str], dict[str, Any]]


def _start(
    obligation_ref: str, negotiation_id: str, contact_payload: Mapping[str, str]
) -> _Request:
    start = IntroductionStart(
        negotiation_id=negotiation_id,
        obligation_ref=obligation_ref,
        contact_payload=dict(contact_payload),
    )
    return ("POST", INTRODUCTION_START_ROUTE), {
        "role": "buyer",
        "operation": INTRODUCTION_START_OPERATION,
        "resource": start.obligation_ref,
        "body": start.model_dump(mode="json"),
    }


def _read(obligation_ref: str) -> _Request:
    obligation_ref = validate_obligation_ref(obligation_ref)
    return ("GET", INTRODUCTION_ROUTE.format(obligation_ref=obligation_ref)), {
        "role": "buyer",
        "operation": INTRODUCTION_READ_OPERATION,
        "resource": obligation_ref,
    }


def _end(obligation_ref: str, negotiation_id: str) -> _Request:
    obligation_ref = validate_obligation_ref(obligation_ref)
    end = IntroductionEnd(negotiation_id=negotiation_id)
    return ("POST", INTRODUCTION_END_ROUTE.format(obligation_ref=obligation_ref)), {
        "role": "buyer",
        "operation": INTRODUCTION_END_OPERATION,
        "resource": obligation_ref,
        "body": end.model_dump(mode="json"),
    }


class IntroductionBuyerClient:
    """Buyer contact-exchange methods over an async storefront client."""

    def __init__(self, client: _Transport) -> None:
        self._client = client

    async def start_introduction(
        self,
        obligation_ref: str,
        *,
        negotiation_id: str,
        contact_payload: Mapping[str, str],
        request_id: str | None = None,
    ) -> IntroductionReveal:
        """Reveal: supply the buyer's contact and receive the seller's.

        Raises ``ValidationError`` before signing for a request the start route
        refuses — a contact over the payload bounds, a malformed obligation
        reference — and :class:`IntroductionPayloadsDeleted` once the
        storefront deleted the introduction's contacts.
        """
        args, kwargs = _start(obligation_ref, negotiation_id, contact_payload)
        try:
            answer = await self._client.authenticated_request(
                *args, **kwargs, request_id=request_id
            )
        except StorefrontClientError as error:
            if (deleted := deleted_outcome(error, obligation_ref)) is not None:
                raise deleted from error
            raise
        return IntroductionReveal.model_validate(answer)

    async def read_introduction(
        self, obligation_ref: str, *, request_id: str | None = None
    ) -> IntroductionReveal:
        """Re-read one revealed introduction as its buyer.

        Refused with 409 before the reveal; raises
        :class:`IntroductionPayloadsDeleted` once its contacts are deleted.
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
        """End one introduction for both parties, as its buyer.

        Answers the deleted outcome, by this end or an earlier deletion, so
        ending again converges. Refused with 409 for an introduction never
        revealed, which the end leaves to be revealed.
        """
        args, kwargs = _end(obligation_ref, negotiation_id)
        return IntroductionDeletedOutcome.model_validate(
            await self._client.authenticated_request(*args, **kwargs, request_id=request_id)
        )


class SyncIntroductionBuyerClient:
    """Buyer contact-exchange methods over a sync storefront client."""

    def __init__(self, client: _Transport) -> None:
        self._client = client

    def start_introduction(
        self,
        obligation_ref: str,
        *,
        negotiation_id: str,
        contact_payload: Mapping[str, str],
        request_id: str | None = None,
    ) -> IntroductionReveal:
        """Reveal as the buyer; see ``IntroductionBuyerClient.start_introduction``."""
        args, kwargs = _start(obligation_ref, negotiation_id, contact_payload)
        try:
            answer = self._client.authenticated_request(*args, **kwargs, request_id=request_id)
        except StorefrontClientError as error:
            if (deleted := deleted_outcome(error, obligation_ref)) is not None:
                raise deleted from error
            raise
        return IntroductionReveal.model_validate(answer)

    def read_introduction(
        self, obligation_ref: str, *, request_id: str | None = None
    ) -> IntroductionReveal:
        """Re-read as the buyer; see ``IntroductionBuyerClient.read_introduction``."""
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
        """End as the buyer; see ``IntroductionBuyerClient.end_introduction``."""
        args, kwargs = _end(obligation_ref, negotiation_id)
        return IntroductionDeletedOutcome.model_validate(
            self._client.authenticated_request(*args, **kwargs, request_id=request_id)
        )


__all__ = [
    "IntroductionBuyerClient",
    "IntroductionPayloadsDeleted",
    "SyncIntroductionBuyerClient",
]
