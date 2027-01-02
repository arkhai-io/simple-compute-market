"""The seller as a buyer's lifecycle peer, over the calls its storefront's client supplies."""

from __future__ import annotations

import base64
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Protocol

from market_deal_lifecycle_contracts.models import (
    CommitMessage, EndDeliveryAcknowledgement, EndDeliveryMessage, HintMessage, LifecycleDeliveryRead,
    LifecycleRead,
    SignedEndDeliveryReceipt, SubmitResponse,
)
from market_identity import CapturedEnvelope, EnvelopeCapture


class LifecycleCallError(ValueError):
    """A lifecycle call the storefront refused or did not answer, or an answer that is not
    the call's. It is never an authority's lifecycle outcome."""


class LifecycleCalls(Protocol):
    """One buyer's lifecycle calls to one storefront, each signed as that buyer.

    A call returns its answer's body as the storefront sent it, verified as the storefront's.
    It raises :class:`LifecycleCallError` where the storefront refuses, where its answer cannot
    be verified, and where none arrives. ``message`` is a commit, a hint or an end of delivery,
    signed under ``request_id``.
    """

    async def lifecycle_peer(self, negotiation_id: str, message: dict[str, Any], *, request_id: str) -> bytes: ...

    async def lifecycle_read(self, negotiation_id: str) -> bytes: ...

    async def lifecycle_delivery_read(self, negotiation_id: str) -> bytes: ...


class SignedExchanges:
    """The signed messages a storefront's client captures, each kept by ``keep``.

    It is the capture of the client that makes a peer's :class:`LifecycleCalls`, and holds the
    messages of the request the peer builds a receipt from.
    """

    def __init__(self, keep: EnvelopeCapture) -> None:
        self._keep = keep
        self._held: dict[str, list[CapturedEnvelope]] = {}

    def __call__(self, captured: CapturedEnvelope) -> None:
        self._keep(captured)
        if (held := self._held.get(captured.envelope.request_id)) is not None:
            held.append(captured)

    @contextmanager
    def holding(self, request_id: str) -> Iterator[list[CapturedEnvelope]]:
        """The messages of the request ``request_id`` captured in the block: the answer, then
        the request it answers."""

        held = self._held[request_id] = []
        try:
            yield held
        finally:
            del self._held[request_id]


class StorefrontPeer:
    """``BuyerPeer`` over ``calls``, whose client captures to ``exchanges``."""

    def __init__(self, calls: LifecycleCalls, exchanges: SignedExchanges) -> None:
        self._calls = calls
        self._exchanges = exchanges
        self._end_receipts: dict[tuple[str, str], SignedEndDeliveryReceipt] = {}

    async def commit(self, message: CommitMessage) -> SubmitResponse:
        return SubmitResponse.model_validate_json(await self._send(message, uuid.uuid4().hex))

    async def hint(self, message: HintMessage) -> SubmitResponse:
        return SubmitResponse.model_validate_json(await self._send(message, uuid.uuid4().hex))

    async def read(self, negotiation_id: str) -> LifecycleRead:
        result = LifecycleRead.model_validate_json(await self._calls.lifecycle_read(negotiation_id))
        if result.negotiation_id != negotiation_id:
            raise LifecycleCallError("lifecycle read names another negotiation")
        return result

    async def delivery_record(self, negotiation_id: str) -> LifecycleDeliveryRead:
        """The seller's delivery record for the deal: first availability, term and evidence."""

        result = LifecycleDeliveryRead.model_validate_json(
            await self._calls.lifecycle_delivery_read(negotiation_id)
        )
        if result.negotiation_id != negotiation_id:
            raise LifecycleCallError("delivery record read names another negotiation")
        return result

    async def end_delivery(self, negotiation_id: str, *, operation_key: str) -> EndDeliveryAcknowledgement:
        """Surrender delivery at the seller's receipt, never at a supplied instant."""

        message = EndDeliveryMessage(negotiation_id=negotiation_id, operation_key=operation_key)
        request_id = uuid.uuid4().hex
        with self._exchanges.holding(request_id) as held:
            answer = await self._send(message, request_id)
        acknowledgement = EndDeliveryAcknowledgement.model_validate_json(answer)
        if acknowledgement.negotiation_id != negotiation_id or acknowledgement.operation_key != operation_key:
            raise LifecycleCallError("end acknowledgement names another request")
        prior = self._end_receipts.get((negotiation_id, operation_key))
        if prior is not None and not _repeats(
            EndDeliveryAcknowledgement.model_validate_json(prior.response_body), acknowledgement
        ):
            raise LifecycleCallError("end retry changes the durable receipt or claim")
        response, request = held
        self._end_receipts[negotiation_id, operation_key] = SignedEndDeliveryReceipt.model_validate({
            "request": request.envelope, "request_body": base64.b64encode(request.body),
            "response": response.envelope, "response_body": base64.b64encode(response.body),
        })
        return acknowledgement

    def end_receipt(self, negotiation_id: str, operation_key: str) -> SignedEndDeliveryReceipt:
        """The exact signed records and bodies of the last such end, which verify offline
        against the Agreement."""

        return self._end_receipts[negotiation_id, operation_key]

    async def _send(self, message: CommitMessage | HintMessage | EndDeliveryMessage, request_id: str) -> bytes:
        return await self._calls.lifecycle_peer(
            message.negotiation_id, message.model_dump(mode="json"), request_id=request_id
        )


def _repeats(earlier: EndDeliveryAcknowledgement, later: EndDeliveryAcknowledgement) -> bool:
    """Whether ``later`` acknowledges the end ``earlier`` did: at the same receipt, with the same
    claim or, where an end no later than the surrender was selected since, with none."""

    claim_withdrawn = (
        later.signed_delivery_end_claim is None
        and later.selected_end != earlier.selected_end
        and later.selected_end.ended_at <= earlier.selected_end.ended_at
    )
    return later.receipt_at == earlier.receipt_at and (
        claim_withdrawn or later.signed_delivery_end_claim == earlier.signed_delivery_end_claim
    )
