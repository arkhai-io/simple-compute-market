"""Buyer peer messages and delivery reads over the marketplace version 3 profile.

The buyer signs each request itself, addressed to the seller's storefront
principals, and accepts only an answer those principals signed and bound to it.
An exact retry under a remembered request ID repeats its first signing instant as
its origin, re-signed now.
"""

from __future__ import annotations

import base64
import hashlib
import re
import uuid
from collections import OrderedDict
from urllib.parse import quote

import httpx
import injected_time
from market_deal_lifecycle_contracts.models import (
    CommitMessage, EndDeliveryAcknowledgement, EndDeliveryMessage, HintMessage, LifecycleDeliveryRead,
    LifecycleRead,
    SignedEndDeliveryReceipt, SubmitResponse,
)
from market_deal_lifecycle_contracts.routes import lifecycle_route
from market_identity import (
    EMPTY_BODY, EnvelopeCapture, MarketRequest, Signer, TrustedIdentitySet, canonical_json,
    capture_envelope, sign_market_request, verify_market_response,
)
from market_identity.wire import SIGNATURE

#: How many recent request IDs the client remembers, so an exact retry repeats its
#: origin and a changed reuse is refused before it is sent.
_REMEMBERED_REQUESTS = 1024


class LifecycleClientError(ValueError):
    """An HTTP or authentication failure, not an authority's lifecycle outcome."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class LifecycleClient:
    def __init__(
        self, base_url: str, signer: Signer, expected_publishers: TrustedIdentitySet,
        *, timeout: float = 60, transport: httpx.AsyncBaseTransport | None = None,
        capture: EnvelopeCapture | None = None, max_timestamp_skew: int = 300,
    ) -> None:
        if not isinstance(signer, Signer):
            raise TypeError("signer must implement market_identity.Signer")
        if not isinstance(expected_publishers, TrustedIdentitySet):
            raise TypeError("expected_publishers must be a TrustedIdentitySet")
        if max_timestamp_skew < 0:
            raise ValueError("max_timestamp_skew must be nonnegative")
        self._signer = signer
        self._publishers = expected_publishers
        self._capture = capture
        self._skew = max_timestamp_skew
        self._requests: OrderedDict[str, tuple[tuple[str, str, bytes], int]] = OrderedDict()
        self._responses: dict[str, SignedEndDeliveryReceipt] = {}
        self._end_receipts: dict[tuple[str, str], SignedEndDeliveryReceipt] = {}
        self._client = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout, transport=transport)

    async def __aenter__(self) -> LifecycleClient:
        return self

    async def __aexit__(self, *_) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def commit(self, message: CommitMessage, *, request_id: str | None = None) -> SubmitResponse:
        return SubmitResponse.model_validate(await self._request(
            "lifecycle_peer", message.negotiation_id, message.model_dump(mode="json"), request_id,
        ))

    async def hint(self, message: HintMessage, *, request_id: str | None = None) -> SubmitResponse:
        return SubmitResponse.model_validate(await self._request(
            "lifecycle_peer", message.negotiation_id, message.model_dump(mode="json"), request_id,
        ))

    async def end_delivery(
        self, negotiation_id: str, *, operation_key: str | None = None, request_id: str | None = None,
    ) -> EndDeliveryAcknowledgement:
        """Surrender delivery at the seller receipt, never at a supplied instant."""
        key = operation_key or hashlib.sha256(canonical_json(["end_delivery", negotiation_id])).hexdigest()
        message = EndDeliveryMessage(negotiation_id=negotiation_id, operation_key=key)
        request_id = uuid.uuid4().hex if request_id is None else request_id
        acknowledgement = EndDeliveryAcknowledgement.model_validate(await self._request(
            "lifecycle_peer", negotiation_id, message.model_dump(mode="json"), request_id,
        ))
        if acknowledgement.negotiation_id != negotiation_id or acknowledgement.operation_key != key:
            raise LifecycleClientError("end acknowledgement names another request")
        receipt = self._responses.pop(request_id)
        prior = self._end_receipts.get((negotiation_id, key))
        if prior is not None:
            previous = EndDeliveryAcknowledgement.model_validate_json(prior.response_body)
            claim_withdrawn = (
                acknowledgement.signed_delivery_end_claim is None
                and acknowledgement.selected_end != previous.selected_end
                and acknowledgement.selected_end.ended_at <= previous.selected_end.ended_at
            )
            if (previous.receipt_at != acknowledgement.receipt_at
                    or (previous.signed_delivery_end_claim != acknowledgement.signed_delivery_end_claim
                        and not claim_withdrawn)):
                raise LifecycleClientError("end retry changes the durable receipt or claim")
        self._end_receipts[negotiation_id, key] = receipt
        return acknowledgement

    def end_receipt(self, negotiation_id: str, operation_key: str) -> SignedEndDeliveryReceipt:
        """The exact signed records and bodies, for offline Agreement-bound verification and evidence."""
        return self._end_receipts[negotiation_id, operation_key]

    async def read(self, negotiation_id: str, *, request_id: str | None = None) -> LifecycleRead:
        result = LifecycleRead.model_validate(await self._request(
            "lifecycle_buyer_read", negotiation_id, EMPTY_BODY, request_id,
        ))
        if result.negotiation_id != negotiation_id:
            raise LifecycleClientError("lifecycle read names another negotiation")
        return result

    async def delivery_record(
        self, negotiation_id: str, *, request_id: str | None = None,
    ) -> LifecycleDeliveryRead:
        """The seller's delivery record for the deal: first availability, term and evidence."""
        result = LifecycleDeliveryRead.model_validate(await self._request(
            "lifecycle_buyer_delivery_read", negotiation_id, EMPTY_BODY, request_id,
        ))
        if result.negotiation_id != negotiation_id:
            raise LifecycleClientError("delivery record read names another negotiation")
        return result

    async def _request(self, operation: str, negotiation_id: str, body: object, request_id: str | None) -> dict:
        if not negotiation_id or any(c in negotiation_id for c in "/?#%") or negotiation_id in {".", ".."}:
            raise ValueError("negotiation_id must be one unescaped path segment")
        route = lifecycle_route(operation)
        path = route["path"].replace(r"(?P<negotiation_id>[^/]+)", quote(negotiation_id, safe=""))
        if re.fullmatch(route["path"], path) is None:
            raise ValueError("negotiation_id does not match the lifecycle route")
        method = route["method"]
        request_id = uuid.uuid4().hex if request_id is None else request_id
        content = None if body is EMPTY_BODY else canonical_json(body)
        context = (method, negotiation_id, content or b"")
        now = injected_time.now()
        remembered = self._requests.get(request_id)
        if remembered is not None and remembered[0] != context:
            raise ValueError("request_id was reused with changed request content")
        origin = now if remembered is None else remembered[1]
        self._requests[request_id] = (context, origin)
        self._requests.move_to_end(request_id)
        while len(self._requests) > _REMEMBERED_REQUESTS:
            self._requests.popitem(last=False)
        request = MarketRequest(
            method=method, role="buyer", operation=operation, resource=negotiation_id,
            request_id=request_id, origin=origin,
        )
        signed = sign_market_request(
            signer=self._signer, request=request, body=content or b"", created=now,
            audience=self._publishers,
        )
        assert signed.record is not None
        headers = {"Accept": "application/json", **signed.headers}
        if content is not None:
            headers["Content-Type"] = "application/json"
        try:
            response = await self._client.request(method, path, content=content, headers=headers)
        except httpx.TransportError as exc:
            raise LifecycleClientError("lifecycle transport failed; outcome is unknown") from exc
        if not any(name.lower() == SIGNATURE.lower() for name in response.headers):
            raise LifecycleClientError(
                "lifecycle answer carries no response authentication", status_code=response.status_code,
            )
        reference = injected_time.now()
        verified = verify_market_response(
            status=response.status_code, headers=response.headers, body=response.content,
            request=request.binding, expected_principals=self._publishers, now=reference,
            max_skew=self._skew,
        )
        if not verified.verified or verified.record is None:
            raise LifecycleClientError(f"lifecycle response authentication failed: {verified.code.value}", status_code=response.status_code)
        capture_envelope(self._capture, envelope=verified.record, raw_body=response.content,
                         verified_at=reference, expected_principals=self._publishers)
        capture_envelope(self._capture, envelope=signed.record, raw_body=content or b"",
                         verified_at=reference, expected_principals=TrustedIdentitySet(identities=(self._signer.identity,)))
        try:
            payload = response.json()
        except ValueError as exc:
            raise LifecycleClientError("lifecycle response must be JSON", status_code=response.status_code) from exc
        if operation == "lifecycle_peer" and isinstance(body, dict) and body.get("kind") == "end_delivery" and not response.is_error:
            # The receipt is the records of what was sent and what verified, each
            # with its exact bytes, so it verifies offline against the Agreement.
            self._responses[request_id] = SignedEndDeliveryReceipt(
                request=signed.record, request_body=base64.b64encode(content or b""),
                response=verified.record, response_body=base64.b64encode(response.content),
            )
        if response.is_error:
            raise LifecycleClientError(f"lifecycle HTTP {response.status_code}: {payload}", status_code=response.status_code)
        if not isinstance(payload, dict):
            raise LifecycleClientError("lifecycle response must be a JSON object", status_code=response.status_code)
        return payload
