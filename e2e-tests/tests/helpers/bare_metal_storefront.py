"""The bare-metal storefront's client, answering the shared compute stages' calls."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from market_deal_lifecycle_client import SyncSellerLifecycleClient
from market_deal_lifecycle_contracts.models import ListDealsRequest, SubmitResponse
from market_identity import Identity, Signer
from storefront_client import SyncStorefrontClient


class _Answer(SimpleNamespace):
    """An answer the canonical client gives as JSON, its members read as attributes."""

    def to_dict(self) -> dict[str, Any]:
        return vars(self)


class SharedStageStorefrontClient(SyncStorefrontClient):
    """The canonical storefront client, with the calls the shared stages make.

    The shared stages call a storefront by its operations' names, as a client generated from
    a storefront's specification does. This storefront's client is the canonical one, whose
    own names and arguments differ, so each method here sends one operation of theirs
    through it.
    """

    def __init__(self, base_url: str, signer: Signer, **options: Any) -> None:
        super().__init__(base_url, signer, **options)
        self.principal: Identity = signer.identity

    def get_health_sync(self) -> Any:
        return self.get_health()

    def get_system_status_sync(self) -> Any:
        status = self.get_system_status()
        return _Answer(**{**vars(status), **status.extra})

    def get_events_sync(self, **query: Any) -> Any:
        return self.get_events(**query)

    def admin_run_lifecycle_cycle_sync(self, loop: str) -> _Answer:
        return _Answer(**self.admin_run_lifecycle_cycle(loop))

    def admin_dry_run_lifecycle_cycle_sync(self, loop: str) -> _Answer:
        return _Answer(**self.admin_dry_run_lifecycle_cycle(loop))

    def admin_pause_lifecycle_loops_sync(self) -> _Answer:
        return _Answer(**self.admin_pause_lifecycle_loops())

    def admin_resume_lifecycle_loops_sync(self) -> _Answer:
        return _Answer(**self.admin_resume_lifecycle_loops())

    def get_listing_sync(self, listing_id: str) -> Any:
        return self.get_listing(listing_id)

    def evaluate_negotiation_sync(self, listing_id: str, trial: dict[str, Any]) -> Any:
        buyer = Identity.model_validate(trial["buyer_principal"])
        return self.evaluate_negotiate(listing_id, **{**trial, "buyer_principal": buyer})

    def negotiate_new_sync(self, opening: dict[str, Any]) -> _Answer:
        return _Answer(**self.authenticated_request(
            "POST", "/api/v1/negotiate/new", role="buyer", operation="negotiate_new",
            resource=opening["listing_id"], body=opening,
        ))

    def list_negotiations_sync(self, listing_id: str) -> Any:
        return self.list_negotiations(listing_id)

    def get_negotiation_sync(self, listing_id: str, neg_id: str) -> _Answer:
        detail = self.get_negotiation(listing_id, neg_id)
        return _Answer(**{**vars(detail), **detail.extra})

    def force_accept_negotiation_sync(
        self, listing_id: str, neg_id: str, acceptance: dict[str, Any]
    ) -> Any:
        return self.force_accept_negotiation(listing_id, neg_id, amount=int(acceptance["amount"]))

    def settle_evm_sync(
        self, escrow_uid: str, *, negotiation_id: str, buyer_evm_address: str
    ) -> Any:
        return self.settle_evm(
            escrow_uid, negotiation_id=negotiation_id, buyer_evm_address=buyer_evm_address
        )

    def wait_for_settlement_sync(
        self, escrow_uid: str, *, timeout: float, _request_timeout: float
    ) -> Any:
        # The canonical client waits past the storefront's own bound by itself.
        return self.wait_for_settlement(escrow_uid, timeout=timeout)

    def verify_escrow_sync(self, escrow_uid: str, verification: dict[str, Any]) -> _Answer:
        return _Answer(**self.verify_settle(escrow_uid, **verification))

    def evaluate_settlement_sync(self, escrow_uid: str, trial: dict[str, Any]) -> _Answer:
        return _Answer(**self.evaluate_settle(escrow_uid, **trial))

    def interrupt_deal_sync(self, escrow_uid: str, interruption: dict[str, Any]) -> _Answer:
        return _Answer(**self.admin_interrupt_deal(escrow_uid, **interruption))

    def lifecycle_notice_sync(self, negotiation_id: str, *, operation_key: str) -> SubmitResponse:
        return SyncSellerLifecycleClient(self).notice(negotiation_id, operation_key=operation_key)

    def lifecycle_list_sync_with_http_info(
        self, *, limit: int, continuation: str | None = None
    ) -> _Answer:
        page = SyncSellerLifecycleClient(self).list(
            ListDealsRequest(limit=limit, continuation=continuation)
        )
        return _Answer(raw_data=page.model_dump_json().encode())
