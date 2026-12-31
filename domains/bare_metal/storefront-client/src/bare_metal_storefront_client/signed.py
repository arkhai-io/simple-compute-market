"""Adds signing and verified answers to the client in ``generated/``, with the two forms of
a settle and the messages of a lease."""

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

from bare_metal_storefront_client.generated import (
    ApiClient,
    Configuration,
    DefaultApi,
    LifecycleCommand,
    LifecycleMessage,
    LifecycleMessageAnswer,
    LifecycleOutcome,
    Settlement,
    SettleRequest,
)
from bare_metal_storefront_client.generated.sync_helper import run_sync


def specification() -> Mapping[str, Any]:
    """The API specification ``generated/`` was built from, read only."""

    return packaged_specification("bare_metal_storefront_client.generated")


class _Requests(CheckedRequests, ApiClient):
    pass


class BareMetalStorefrontClient(ClosingClient, DefaultApi):
    """The bare-metal storefront's client: a method for each of its operations, and a
    ``_sync`` form of each for a caller that is not asynchronous.

    ``principal`` signs its requests, and is the buyer of every settle it sends. A client
    with none makes the unsigned requests alone.
    """

    _run_sync = staticmethod(run_sync)

    def __init__(self, api_client: ApiClient, *, principal: Identity | None) -> None:
        super().__init__(api_client)
        self._principal = principal

    @property
    def principal(self) -> Identity:
        """Who signs this client's requests, for a body that names its sender."""

        if self._principal is None:
            raise TypeError("this client has no signer, so its requests name no sender")
        return self._principal

    async def settle_agreement(self, negotiation_id: str, **options: Any) -> Settlement:
        """Settle a deal whose mechanism settles from the accepted Agreement alone.

        The request names the negotiation and the signer, and nothing of a chain. An answer
        ``pending`` and ``retryable`` means that no payment is seen yet.
        """

        return await self.settle_escrow(negotiation_id, self._settle(negotiation_id), **options)

    async def settle_evm(
        self, escrow_uid: str, *, negotiation_id: str, buyer_evm_address: str, **options: Any
    ) -> Settlement:
        """Settle a deal by the escrow ``escrow_uid``, on the chain its negotiation accepted.

        ``buyer_evm_address`` is the wallet that funded the escrow, which is not the
        principal that signs the request.
        """

        return await self.settle_escrow(
            escrow_uid, self._settle(negotiation_id, buyer_evm_address=buyer_evm_address), **options
        )

    async def lifecycle_commit(
        self,
        negotiation_id: str,
        *,
        operation_key: str,
        commitment_ref: str,
        payload: Mapping[str, Any] | None = None,
        **options: Any,
    ) -> LifecycleMessageAnswer:
        """Tell the seller the payment ``commitment_ref`` names at its authority, which the
        seller reads there. ``payload`` is what the settlement mechanism takes."""

        message = LifecycleMessage(
            kind="commit",
            negotiation_id=negotiation_id,
            operation_key=operation_key,
            commitment_ref=commitment_ref,
            payload=_object(payload),
        )
        return await self.lifecycle_peer(negotiation_id, message, **options)

    async def lifecycle_hint(
        self, negotiation_id: str, *, operation_key: str, payload: Mapping[str, Any] | None = None, **options: Any
    ) -> LifecycleMessageAnswer:
        """Ask the seller to read its authorities now."""

        message = LifecycleMessage(
            kind="hint", negotiation_id=negotiation_id, operation_key=operation_key, payload=_object(payload)
        )
        return await self.lifecycle_peer(negotiation_id, message, **options)

    async def lifecycle_end_delivery(
        self, negotiation_id: str, *, operation_key: str, **options: Any
    ) -> LifecycleMessageAnswer:
        """Surrender the delivery, which ends when the seller receives this."""

        message = LifecycleMessage(kind="end_delivery", negotiation_id=negotiation_id, operation_key=operation_key)
        return await self.lifecycle_peer(negotiation_id, message, **options)

    async def lifecycle_notice(
        self, negotiation_id: str, *, operation_key: str, at: int | None = None, **options: Any
    ) -> LifecycleOutcome:
        """Give the seller's notice to stop. ``at``, in Unix seconds, is when it should take
        effect; the authority decides when it does."""

        command = LifecycleCommand.model_validate(
            {
                "negotiation_id": negotiation_id,
                "kind": "notice",
                "operation_key": operation_key,
                **({} if at is None else {"at": at}),
            }
        )
        return await self.lifecycle_submit(negotiation_id, command, **options)

    def settle_agreement_sync(self, negotiation_id: str, **options: Any) -> Settlement:
        """:meth:`settle_agreement` for a caller that is not asynchronous."""

        return run_sync(self.settle_agreement(negotiation_id, **options))

    def settle_evm_sync(
        self, escrow_uid: str, *, negotiation_id: str, buyer_evm_address: str, **options: Any
    ) -> Settlement:
        """:meth:`settle_evm` for a caller that is not asynchronous."""

        return run_sync(
            self.settle_evm(escrow_uid, negotiation_id=negotiation_id, buyer_evm_address=buyer_evm_address, **options)
        )

    def lifecycle_commit_sync(
        self,
        negotiation_id: str,
        *,
        operation_key: str,
        commitment_ref: str,
        payload: Mapping[str, Any] | None = None,
        **options: Any,
    ) -> LifecycleMessageAnswer:
        """:meth:`lifecycle_commit` for a caller that is not asynchronous."""

        return run_sync(
            self.lifecycle_commit(
                negotiation_id, operation_key=operation_key, commitment_ref=commitment_ref, payload=payload, **options
            )
        )

    def lifecycle_hint_sync(
        self, negotiation_id: str, *, operation_key: str, payload: Mapping[str, Any] | None = None, **options: Any
    ) -> LifecycleMessageAnswer:
        """:meth:`lifecycle_hint` for a caller that is not asynchronous."""

        return run_sync(self.lifecycle_hint(negotiation_id, operation_key=operation_key, payload=payload, **options))

    def lifecycle_end_delivery_sync(
        self, negotiation_id: str, *, operation_key: str, **options: Any
    ) -> LifecycleMessageAnswer:
        """:meth:`lifecycle_end_delivery` for a caller that is not asynchronous."""

        return run_sync(self.lifecycle_end_delivery(negotiation_id, operation_key=operation_key, **options))

    def lifecycle_notice_sync(
        self, negotiation_id: str, *, operation_key: str, at: int | None = None, **options: Any
    ) -> LifecycleOutcome:
        """:meth:`lifecycle_notice` for a caller that is not asynchronous."""

        return run_sync(self.lifecycle_notice(negotiation_id, operation_key=operation_key, at=at, **options))

    def _settle(self, negotiation_id: str, **evm: str) -> SettleRequest:
        return SettleRequest.model_validate(
            {"negotiation_id": negotiation_id, "buyer_principal": self.principal.model_dump(mode="json"), **evm}
        )


def _object(payload: Mapping[str, Any] | None) -> dict[str, Any] | None:
    return None if payload is None else dict(payload)


def signed_client(
    base_url: str,
    *,
    signer: Signer,
    role: str,
    trusted: TrustedIdentitySet | Callable[[], TrustedIdentitySet],
    transport: httpx.AsyncBaseTransport | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    capture: EnvelopeCapture | None = None,
) -> BareMetalStorefrontClient:
    """A client of the bare-metal storefront at ``base_url``, signing with ``signer`` in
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
) -> BareMetalStorefrontClient:
    """A client of the bare-metal storefront at ``base_url`` for the operations that need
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
) -> BareMetalStorefrontClient:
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
    return BareMetalStorefrontClient(requests, principal=signer.identity if signer is not None else None)
