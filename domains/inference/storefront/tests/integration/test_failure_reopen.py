"""A refused issuance releases its hold and reopens listings through the derivation.

Integration: the storefront's own issuance binding and failure policy over its
real store, with the capacity runtime and the authority doubled at the seams
the policy and the issuance read; the derivation's reopen entry is recorded in
place, so what the policy hands it is what is asserted.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

from arkhai_api_client import AuthorityError
from arkhai_api_selling.migrations import migrate_storefront_database
from arkhai_api_selling.quota_listing import QuotaPool, prepare_route_listing_binding
from market_identity import Ed25519Signer
from market_resource_pools_contracts import ResolvedPool
from market_resource_pools_contracts.backing import BACKED

import inference_storefront.container as container
from inference_storefront.domain_runtime import get_market_domain_contract
from inference_storefront.migrate import CHAIN
from inference_storefront.services import fulfillment_service
from tests.cards import bound_card
from tests.integration.issuance_authority import evidence

# A deterministic development principal; never used on any network.
SELLER = Ed25519Signer(bytes.fromhex("22" * 32)).identity
HOLD = "alloc-refused"


async def _bound_listing(db, card: dict) -> None:
    now = datetime.now(UTC).isoformat()
    binding = prepare_route_listing_binding(
        container.SELLING_CONTRIBUTIONS,
        listing_id="L-1",
        site_id=card["capacity_site_id"],
        pool=QuotaPool("default", ResolvedPool(BACKED, frozenset({"inference"}), True)),
        resource_id=card["resource_id"],
        service_identity=card["served_model_name"],
        domain=get_market_domain_contract(),
    )
    await db.upsert_listing_with_binding(
        binding=binding, status="closed", closed_by="reconciliation", created_at=now, updated_at=now,
        listing_resource=card, fulfillment_resource=None, max_duration_seconds=None,
        storefront_url="http://seller.test", seller_principal=SELLER,
    )


async def test_a_refused_issuance_reopens_listings_through_the_derivation_on_the_released_availability(
    tmp_path, monkeypatch
):
    migrate_storefront_database(CHAIN, str(tmp_path / "storefront.db"))
    db = container.storefront_sqlite_client(str(tmp_path / "storefront.db"))
    card = bound_card()
    await _bound_listing(db, card)
    await db.save_capacity_hold(
        negotiation_id="neg-1", listing_id="L-1", capacity_reservation_id=HOLD,
        payload={"capacity_reservation_id": HOLD, "resource_id": card["resource_id"]},
    )
    released = {(card["capacity_site_id"], card["resource_id"]): 40}
    capacity = SimpleNamespace(
        release=AsyncMock(return_value={"capacity_reservation_id": HOLD, "resource_id": card["resource_id"]}),
        availability=AsyncMock(return_value=released),
    )
    reopen = AsyncMock(return_value=["L-1"])
    monkeypatch.setattr(container.QUOTA_CAPACITY, "runtime", lambda _factory: capacity)
    # Recorded before the policy is built, which binds the entry it calls.
    monkeypatch.setattr(container.LISTING_DERIVATION, "reopen", reopen)
    monkeypatch.setattr(fulfillment_service, "get_sqlite_client", lambda: db)
    monkeypatch.setattr(
        fulfillment_service, "_configured_failure_actions", lambda: ("release_capacity", "emit_event")
    )
    monkeypatch.setattr(container, "resolved_failure_policy", fulfillment_service.build_inference_failure_policy())
    authority = SimpleNamespace(
        submit_issuance=AsyncMock(side_effect=AuthorityError("quota_exhausted", "no units", status_code=409))
    )

    result = await fulfillment_service.fulfill_inference_obligation(
        evidence=evidence(card), db=db, credits_client=authority,
    )

    assert result["status"] == "error"
    assert capacity.release.await_args.kwargs["capacity_reservation_id"] == HOLD
    reopen.assert_awaited_once_with(db, released)
    assert await db.load_capacity_hold(negotiation_id="neg-1") is None
