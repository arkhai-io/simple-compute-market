"""The bare-metal buyer's calls to a storefront, through that storefront's client: those shared
buyer code makes, in the form it states, and this buyer's own reads of a delivery."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

import httpx
import injected_time
from bare_metal_storefront_client import (
    BareMetalStorefrontClient,
    RefusalError,
    request_identity,
    signed_client,
)
from core_buyer.storefront_calls import StorefrontCallsFactory, failure_text
from market_deal_lifecycle_buyer import LifecycleCallError
from market_identity import EnvelopeCapture, Signer, TrustedIdentitySet
from market_signed_http import DEFAULT_TIMEOUT_SECONDS


def storefront_client(
    seller_url: str,
    *,
    signer: Signer,
    trusted: TrustedIdentitySet | Callable[[], TrustedIdentitySet],
    capture: EnvelopeCapture | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    transport: httpx.AsyncBaseTransport | None = None,
) -> BareMetalStorefrontClient:
    """The client of the storefront at ``seller_url`` that ``signer`` buys from.

    Every request this buyer sends a storefront is sent by a client built here. ``transport``
    sends in place of the network.
    """

    return signed_client(
        seller_url, signer=signer, role="buyer", trusted=trusted, capture=capture, timeout=timeout,
        transport=transport,
    )


class _Answer(Protocol):
    """An answer of the generated client's, with the body it was read from."""

    @property
    def raw_data(self) -> bytes: ...


def _json(answer: _Answer) -> dict[str, Any]:
    """The members the storefront sent, of which the answer's class states null for each
    nullable one that was left out."""

    body: dict[str, Any] = json.loads(answer.raw_data)
    return body


class _PerCall:
    """A client opened for each call and closed after it, since a buyer's calls can be minutes
    apart."""

    def __init__(
        self,
        seller_url: str,
        *,
        signer: Signer,
        trusted: Callable[[], TrustedIdentitySet],
        capture: EnvelopeCapture | None = None,
    ) -> None:
        self._seller_url = seller_url
        self._signing: dict[str, Any] = {"signer": signer, "trusted": trusted, "capture": capture}

    def _client(self) -> BareMetalStorefrontClient:
        return storefront_client(self._seller_url, **self._signing)


class BareMetalStorefrontCalls(_PerCall):
    """``core_buyer``'s ``StorefrontCalls`` to the bare-metal storefront at ``seller_url``."""

    def __init__(self, seller_url: str, **signing: Any) -> None:
        super().__init__(seller_url, **signing)
        self._origins: dict[str, int] = {}

    def negotiate_new(self, body: dict[str, Any], *, request_id: str) -> dict[str, Any]:
        with self._client() as client:
            return _json(client.negotiate_new_sync_with_http_info(body, _headers=self._identity(request_id)))

    def negotiate_continue(
        self, negotiation_id: str, body: dict[str, Any], *, request_id: str
    ) -> dict[str, Any]:
        with self._client() as client:
            return _json(
                client.negotiate_continue_sync_with_http_info(
                    negotiation_id, body, _headers=self._identity(request_id)
                )
            )

    def settle_escrow(self, escrow_uid: str, body: dict[str, Any], *, request_id: str) -> dict[str, Any]:
        with self._client() as client:
            return _json(
                client.settle_escrow_sync_with_http_info(escrow_uid, body, _headers=self._identity(request_id))
            )

    def settle_status(self, escrow_uid: str) -> dict[str, Any]:
        with self._client() as client:
            return _json(client.get_settle_status_sync_with_http_info(escrow_uid))

    def _identity(self, request_id: str) -> dict[str, str]:
        """``request_id`` with the time it was first sent, which a repeat states again."""

        origin = self._origins.setdefault(request_id, injected_time.now())
        return request_identity(request_id=request_id, origin=origin)


def bare_metal_storefront_calls(
    signer: Signer, *, capture: EnvelopeCapture | None = None
) -> StorefrontCallsFactory:
    """The calls ``signer`` makes of whichever bare-metal storefront a listing names, each signed
    exchange given to ``capture``."""

    return lambda seller_url, trusted: BareMetalStorefrontCalls(
        seller_url, signer=signer, trusted=trusted, capture=capture
    )


class BareMetalIntroductionCalls(_PerCall):
    """``market_contact_exchange``'s ``BuyerIntroductionCalls`` to the bare-metal storefront at
    ``seller_url``."""

    def start_introduction(self, body: dict[str, Any]) -> dict[str, Any]:
        with self._client() as client:
            return _json(client.start_introduction_sync_with_http_info(body))

    def read_introduction(self, obligation_ref: str) -> dict[str, Any]:
        with self._client() as client:
            return _json(client.read_introduction_sync_with_http_info(obligation_ref))

    def end_introduction(self, obligation_ref: str, body: dict[str, Any]) -> dict[str, Any]:
        with self._client() as client:
            return _json(client.end_introduction_sync_with_http_info(obligation_ref, body))


class BareMetalDeliveryCalls(_PerCall):
    """A buyer's reads of what the bare-metal storefront at ``seller_url`` delivered it."""

    def result(self, negotiation_id: str) -> dict[str, Any]:
        with self._client() as client:
            return _json(client.get_fulfillment_result_sync_with_http_info(negotiation_id))

    def access(self, negotiation_id: str) -> dict[str, Any]:
        with self._client() as client:
            return _json(client.get_fulfillment_access_sync_with_http_info(negotiation_id))


class BareMetalLifecycleCalls:
    """``market_deal_lifecycle_buyer``'s ``LifecycleCalls`` through ``client``."""

    def __init__(self, client: BareMetalStorefrontClient) -> None:
        self._client = client

    async def lifecycle_peer(self, negotiation_id: str, message: dict[str, Any], *, request_id: str) -> bytes:
        return await _lifecycle_body(
            self._client.lifecycle_peer_with_http_info(
                negotiation_id, message, _headers=request_identity(request_id=request_id)
            )
        )

    async def lifecycle_read(self, negotiation_id: str) -> bytes:
        return await _lifecycle_body(self._client.lifecycle_buyer_read_with_http_info(negotiation_id))

    async def lifecycle_delivery_read(self, negotiation_id: str) -> bytes:
        return await _lifecycle_body(
            self._client.lifecycle_buyer_delivery_read_with_http_info(negotiation_id)
        )


async def _lifecycle_body(call: Awaitable[_Answer]) -> bytes:
    try:
        return (await call).raw_data
    except RefusalError as refusal:
        raise LifecycleCallError(failure_text(refusal)) from refusal
    except httpx.TransportError as error:
        raise LifecycleCallError("lifecycle transport failed; outcome is unknown") from error
