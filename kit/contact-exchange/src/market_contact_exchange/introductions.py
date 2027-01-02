"""Each party's introductions, over the calls its storefront's client supplies.

A request is held to its operation's model before the call is made, so one the storefront
would refuse for its own content raises pydantic's ``ValidationError`` and nothing is signed
or sent. A storefront answers a start or a read of an introduction whose contacts are deleted
with 410 and the deleted outcome, which :class:`IntroductionPayloadsDeleted` carries; every
other refusal is raised as the call raised it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from market_introduction_custody_contracts import INTRODUCTION_PAYLOADS_DELETED
from market_signed_http import RefusalError
from pydantic import ValidationError

from .calls import BuyerIntroductionCalls, OperatorIntroductionCalls, SellerIntroductionCalls
from .routes import (
    IntroductionDeletedOutcome,
    IntroductionEnd,
    IntroductionPayloadsDeletion,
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


def deleted_introduction(
    status: int | None, body: object, obligation_ref: str
) -> IntroductionPayloadsDeleted | None:
    """The deleted outcome a refusal's ``status`` and verified ``body`` carry, or ``None``
    for any other refusal.

    An answer that could not be verified has no body, so nothing a party other than the
    storefront wrote can claim deletion, and a ``detail`` of any other shape is not the
    outcome.
    """

    if status != 410 or not isinstance(body, dict):
        return None
    try:
        outcome = IntroductionDeletedOutcome.model_validate(body.get("detail"))
    except ValidationError:
        return None
    return IntroductionPayloadsDeleted(obligation_ref, outcome.payloads_deleted_at)


def _revealed(obligation_ref: str, call: Callable[[], dict[str, Any]]) -> IntroductionReveal:
    try:
        answer = call()
    except RefusalError as refusal:
        if (deleted := deleted_introduction(refusal.status, refusal.body, obligation_ref)) is not None:
            raise deleted from refusal
        raise
    return IntroductionReveal.model_validate(answer)


class _PartyIntroductions:
    """What either party to an introduction does with it once it is revealed."""

    def __init__(self, calls: SellerIntroductionCalls) -> None:
        self._party = calls

    def read(self, obligation_ref: str) -> IntroductionReveal:
        """Read a revealed introduction again; refused with 409 before its reveal."""

        ref = validate_obligation_ref(obligation_ref)
        return _revealed(ref, lambda: self._party.read_introduction(ref))

    def end(self, obligation_ref: str, *, negotiation_id: str) -> IntroductionDeletedOutcome:
        """End an introduction for both parties.

        Its answer is the deleted outcome, by this end or an earlier deletion, so ending it
        again converges. Refused with 409 for an introduction never revealed.
        """

        ref = validate_obligation_ref(obligation_ref)
        body = IntroductionEnd(negotiation_id=negotiation_id).model_dump(mode="json")
        return IntroductionDeletedOutcome.model_validate(self._party.end_introduction(ref, body))


class SellerIntroductions(_PartyIntroductions):
    """The introductions one seller accepted. Starting one is the buyer's alone."""


class BuyerIntroductions(_PartyIntroductions):
    """The introductions one buyer accepted."""

    def __init__(self, calls: BuyerIntroductionCalls) -> None:
        super().__init__(calls)
        self._calls = calls

    def start(self, request: IntroductionStart) -> IntroductionReveal:
        """Reveal: give the seller the buyer's contact, and receive the seller's."""

        return _revealed(
            request.obligation_ref,
            lambda: self._calls.start_introduction(request.model_dump(mode="json")),
        )


class OperatorIntroductions:
    """The introductions a storefront's operator administers."""

    def __init__(self, calls: OperatorIntroductionCalls) -> None:
        self._calls = calls

    def delete_payloads(self, obligation_ref: str) -> IntroductionPayloadsDeletion:
        """Delete one introduction's contact payloads now, whatever time they had left.

        The deal and its obligation remain, and a repeat converges.
        """

        ref = validate_obligation_ref(obligation_ref)
        return IntroductionPayloadsDeletion.model_validate(self._calls.delete_introduction_payloads(ref))


__all__ = [
    "BuyerIntroductions",
    "IntroductionPayloadsDeleted",
    "OperatorIntroductions",
    "SellerIntroductions",
    "deleted_introduction",
]
