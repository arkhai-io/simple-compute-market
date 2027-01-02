"""The buyer's calls to an API-credit storefront, through that storefront's client."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import injected_time
from apicredits_storefront_client import CreditsStorefrontClient, request_identity, signed_client
from core_buyer.storefront_calls import StorefrontCallsFactory
from market_identity import EnvelopeCapture, Signer, TrustedIdentitySet


class CreditsStorefrontCalls:
    """``core_buyer``'s ``StorefrontCalls`` to the API-credit storefront at ``seller_url``.

    Each call opens a connection of its own, since a negotiation and its settle can be
    minutes apart. ``transport`` sends in place of the network.
    """

    def __init__(
        self,
        seller_url: str,
        *,
        signer: Signer,
        trusted: Callable[[], TrustedIdentitySet],
        capture: EnvelopeCapture | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._seller_url = seller_url
        self._signing: dict[str, Any] = {
            "signer": signer, "role": "buyer", "trusted": trusted, "capture": capture, "transport": transport,
        }
        self._origins: dict[str, int] = {}

    def negotiate_new(self, body: dict[str, Any], *, request_id: str) -> dict[str, Any]:
        with self._client() as client:
            return client.negotiate_new_sync(body, _headers=self._identity(request_id)).to_dict()

    def negotiate_continue(
        self, negotiation_id: str, body: dict[str, Any], *, request_id: str
    ) -> dict[str, Any]:
        with self._client() as client:
            return client.negotiate_continue_sync(
                negotiation_id, body, _headers=self._identity(request_id)
            ).to_dict()

    def settle_escrow(self, escrow_uid: str, body: dict[str, Any], *, request_id: str) -> dict[str, Any]:
        with self._client() as client:
            return client.settle_escrow_sync(escrow_uid, body, _headers=self._identity(request_id)).to_dict()

    def settle_status(self, escrow_uid: str) -> dict[str, Any]:
        with self._client() as client:
            return client.get_settle_status_sync(escrow_uid).to_dict()

    def _client(self) -> CreditsStorefrontClient:
        return signed_client(self._seller_url, **self._signing)

    def _identity(self, request_id: str) -> dict[str, str]:
        """``request_id`` with the time it was first sent, which a repeat states again."""

        origin = self._origins.setdefault(request_id, injected_time.now())
        return request_identity(request_id=request_id, origin=origin)


def credits_storefront_calls(signer: Signer) -> StorefrontCallsFactory:
    """The calls ``signer`` makes of whichever API-credit storefront a listing names."""

    return lambda seller_url, trusted: CreditsStorefrontCalls(seller_url, signer=signer, trusted=trusted)
