"""The storefront calls over core's own transport, for a market whose buyer has no generated
storefront client."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import injected_time
from market_identity import EnvelopeCapture, Signer, TrustedIdentitySet

from .negotiation_client import DEFAULT_TIMEOUT_SECONDS, _authenticated_json
from .storefront_calls import StorefrontCallsFactory


class DirectStorefrontCalls:
    """``StorefrontCalls`` to the storefront at ``seller_url``, signed by ``signer``."""

    def __init__(
        self,
        seller_url: str,
        *,
        signer: Signer,
        trusted: Callable[[], TrustedIdentitySet],
        capture: EnvelopeCapture | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._seller_url = seller_url.rstrip("/")
        self._signer = signer
        self._trusted = trusted
        self._capture = capture
        self._timeout = timeout
        self._origins: dict[str, int] = {}

    def negotiate_new(self, body: dict[str, Any], *, request_id: str) -> dict[str, Any]:
        return self._send("negotiate_new", "/api/v1/negotiate/new", body["listing_id"], body, request_id)

    def negotiate_continue(
        self, negotiation_id: str, body: dict[str, Any], *, request_id: str
    ) -> dict[str, Any]:
        return self._send(
            "negotiate_continue", f"/api/v1/negotiate/{negotiation_id}", negotiation_id, body, request_id
        )

    def settle_escrow(self, escrow_uid: str, body: dict[str, Any], *, request_id: str) -> dict[str, Any]:
        return self._send("settle_escrow", f"/api/v1/settle/{escrow_uid}", escrow_uid, body, request_id)

    def settle_status(self, escrow_uid: str) -> dict[str, Any]:
        return self._send("settle_status", f"/api/v1/settle/{escrow_uid}/status", escrow_uid)

    def _send(
        self,
        operation: str,
        path: str,
        resource: str,
        body: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        origin = None
        if request_id is not None:
            origin = self._origins.setdefault(request_id, injected_time.now())
        return _authenticated_json(
            self._seller_url + path,
            body,
            signer=self._signer,
            principal=self._signer.identity,
            method="GET" if body is None else "POST",
            operation=operation,
            resource=resource,
            expected_response_principals=self._trusted(),
            timeout=self._timeout,
            request_id=request_id,
            origin=origin,
            capture=self._capture,
        )


def direct_storefront_calls(
    signer: Signer, *, capture: EnvelopeCapture | None = None, timeout: float = DEFAULT_TIMEOUT_SECONDS
) -> StorefrontCallsFactory:
    """The calls ``signer`` makes of whichever storefront a listing names."""

    return lambda seller_url, trusted: DirectStorefrontCalls(
        seller_url, signer=signer, trusted=trusted, capture=capture, timeout=timeout
    )
