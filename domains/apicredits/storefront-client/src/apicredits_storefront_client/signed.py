"""Adds signing and verified answers to the client in ``generated/``, with the two forms of
a settle."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

import httpx
from market_identity import EnvelopeCapture, Identity, Signer, TrustedIdentitySet
from market_signed_http import (
    DEFAULT_TIMEOUT_SECONDS,
    CheckedRequests,
    ClosingClient,
    NetworkTransport,
    SigningTransport,
    packaged_specification,
)

from apicredits_storefront_client.generated import ApiClient, Configuration, DefaultApi, Settlement, SettleRequest
from apicredits_storefront_client.generated.sync_helper import run_sync


def specification() -> Mapping[str, Any]:
    """The API specification ``generated/`` was built from, read only."""

    return packaged_specification("apicredits_storefront_client.generated")


class _Requests(CheckedRequests, ApiClient):
    pass


class CreditsStorefrontClient(ClosingClient, DefaultApi):
    """The API-credit storefront's client: a method for each of its operations, and a
    ``_sync`` form of each for a caller that is not asynchronous.

    ``principal`` signs its requests, and is the buyer of every settle it sends. A client
    with none makes the unsigned requests alone.
    """

    _run_sync = staticmethod(run_sync)

    def __init__(self, api_client: ApiClient, *, principal: Identity | None) -> None:
        super().__init__(api_client)
        self._principal = principal

    async def settle_agreement(self, negotiation_id: str, **options: Any) -> Settlement:
        """Settle a deal whose mechanism settles from the accepted Agreement alone.

        The request names the negotiation and the signer, and nothing of a chain. An answer
        ``pending`` and ``retryable`` means that no payment is seen yet.
        """

        return await self.settle_escrow(negotiation_id, self._settle(negotiation_id), **options)

    async def settle_evm(
        self, escrow_uid: str, *, negotiation_id: str, chain_name: str, buyer_evm_address: str, **options: Any
    ) -> Settlement:
        """Settle a deal by the escrow ``escrow_uid`` on ``chain_name``.

        ``buyer_evm_address`` is the wallet that funded the escrow, which is not the
        principal that signs the request.
        """

        return await self.settle_escrow(
            escrow_uid,
            self._settle(negotiation_id, chain_name=chain_name, buyer_evm_address=buyer_evm_address),
            **options,
        )

    def settle_agreement_sync(self, negotiation_id: str, **options: Any) -> Settlement:
        """:meth:`settle_agreement` for a caller that is not asynchronous."""

        return run_sync(self.settle_agreement(negotiation_id, **options))

    def settle_evm_sync(
        self, escrow_uid: str, *, negotiation_id: str, chain_name: str, buyer_evm_address: str, **options: Any
    ) -> Settlement:
        """:meth:`settle_evm` for a caller that is not asynchronous."""

        return run_sync(
            self.settle_evm(
                escrow_uid,
                negotiation_id=negotiation_id,
                chain_name=chain_name,
                buyer_evm_address=buyer_evm_address,
                **options,
            )
        )

    def _settle(self, negotiation_id: str, **evm: str) -> SettleRequest:
        if self._principal is None:
            raise TypeError("a settle is signed, and this client has no signer")
        return SettleRequest.model_validate(
            {"negotiation_id": negotiation_id, "buyer_principal": self._principal.model_dump(mode="json"), **evm}
        )


def signed_client(
    base_url: str,
    *,
    signer: Signer,
    role: str,
    trusted: TrustedIdentitySet | Callable[[], TrustedIdentitySet],
    transport: httpx.AsyncBaseTransport | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    capture: EnvelopeCapture | None = None,
) -> CreditsStorefrontClient:
    """A client of the API-credit storefront at ``base_url``, signing with ``signer`` in
    ``role``.

    ``trusted`` is the principals the storefront answers with, or a function giving them.
    ``transport`` sends in place of the network. ``timeout`` is in seconds, beyond any wait
    a request asks the storefront for. ``capture`` is given each verified answer and its
    request.
    """

    return _client(
        base_url, transport, timeout, signer=signer, role=role, trusted=trusted, capture=capture
    )


def unsigned_client(
    base_url: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> CreditsStorefrontClient:
    """A client of the API-credit storefront at ``base_url`` for the operations that need
    no credential, whose answers are unsigned. A signed operation raises ``TypeError``,
    and sends nothing."""

    return _client(base_url, transport, timeout, trusted=_nobody)


def _nobody() -> TrustedIdentitySet:
    raise TypeError("this client trusts no principal's answer")


def _client(
    base_url: str,
    transport: httpx.AsyncBaseTransport | None,
    timeout: float,
    *,
    signer: Signer | None = None,
    **signing: Any,
) -> CreditsStorefrontClient:
    address = base_url.rstrip("/")
    requests = _Requests(Configuration(host=address))
    requests.timeout = timeout
    requests.held_by("wait_seconds", "timeout", document=specification(), base_url=address)
    requests.rest_client.pool_manager = httpx.AsyncClient(
        transport=SigningTransport(
            transport or NetworkTransport(),
            document=specification(),
            base_url=address,
            signer=signer,
            **signing,
        )
    )
    return CreditsStorefrontClient(requests, principal=signer.identity if signer is not None else None)
