"""The storefront's application as its specification says it is served: who an operator's
write is admitted for, one pool override's read, a gateway's prefix, and what a member a
caller leaves out reads as.

Application integration: the publication harness's app, or, behind a gateway's prefix, the
composed storefront started, called through its client with the answer check beneath.
"""

from __future__ import annotations

from typing import Any

import httpx
import injected_time
import pytest
from arkhai_vms import make_vm_provision_terms
from core_storefront.services.negotiation_service import NegotiationService
from core_storefront.stage_log import stage_event
from injected_time import WallTime
from vm_storefront_client import RefusalError

import market_storefront.container as container
from tests._settings_overrides import settings_overrides
from tests.admission import DOCUMENT, application, client_of, open_negotiation, send_signed, served
from tests.fulfillment_fixtures import BUYER_PRINCIPAL, make_vm_lifecycle_fixture
from tests.integration.test_degraded_startup import lifecycle_registry  # noqa: F401 - a fixture
from tests.integration.test_time_controls import _started, installed_source  # noqa: F401 - a fixture
from tests.publication_app import (
    ADMIN_SIGNER,
    BUYER_SIGNER,
    SITE,
    TEST_MARKETPLACE_SIGNER,
    pool,
    publication_app,
    settlement_clause,
)

pytestmark = pytest.mark.asyncio

BUYER = BUYER_SIGNER.identity.model_dump(mode="json")
SHAPE = {"gpu": {"count": 1, "model": "H100"}}
TERMS = make_vm_provision_terms(duration_seconds=3600, ssh_public_key="ssh-ed25519 test").model_dump(mode="json")


@pytest.fixture
async def world(tmp_path):
    """The harness with two unbacked pools, its negotiation runtime composed."""
    async with publication_app(
        tmp_path, mechanism_fulfillment={"alkahest.v1": False, "arkhai.payments.v1": True}, negotiation=True
    ) as app:
        app.pools.append(pool("gpu", backing="unbacked", listing_shapes={"vm": [SHAPE]}))
        app.pools.append(pool("spare", backing="unbacked", listing_shapes={"vm": [SHAPE]}))
        await app.client.refresh_site_projections()
        yield app


def _override(pool_id: str = "gpu", **members: Any) -> dict[str, Any]:
    return {"site_id": SITE, "pool_id": pool_id, "offering_mode": "vm", **members}


def _publication(**members: Any) -> dict[str, Any]:
    return {
        "listing_resource": {"pool_id": "gpu", "offering_mode": "vm", "gpu_model": "H100", "gpu_count": 1,
                             "region": "us-east", "sla": 99.0},
        "capacity_source": {"site_id": SITE, "pool_id": "gpu", "listing_shape": SHAPE},
        "settlements": [settlement_clause()],
        **members,
    }


async def _refusal(call) -> tuple[int, str | None]:
    """The status ``call`` is refused with, and why its answer was not verified, if it was not."""
    with pytest.raises(RefusalError) as refused:
        await call
    return refused.value.status, refused.value.unverified


# -- an operator's writes ------------------------------------------------------


async def test_an_operators_writes_are_admitted_for_its_role_and_refused_to_another(world):
    created = await world.seller.create_listing(_publication())
    listing_id = created.listing_id
    refused = [
        await _refusal(world.buyer.create_listing(_publication())),
        await _refusal(world.buyer.pause_listing(listing_id)),
        await _refusal(world.buyer.put_pool_override(_override(terms={"sla": 1}))),
    ]
    assert (await world.client.get_listing(listing_id)).paused is False
    assert (await world.client.list_pool_overrides()).overrides == []

    await world.client.pause_listing(listing_id)
    await world.client.put_pool_override(_override(terms={"sla": 1}))

    assert refused == [(403, None)] * 3
    assert (await world.client.get_listing(listing_id)).paused is True
    assert [entry.terms for entry in (await world.client.list_pool_overrides()).overrides] == [{"sla": 1}]


# -- one pool override ---------------------------------------------------------


async def test_one_override_is_read_by_its_three_identifiers(world):
    await world.client.put_pool_override(_override(terms={"sla": 1}))
    await world.client.put_pool_override(_override("spare", terms={"sla": 2}))

    entry = await world.client.get_pool_override(SITE, "gpu", "vm")
    absent = await _refusal(world.client.get_pool_override(SITE, "gpu", "bare_metal"))
    # The list declares no offering mode, so its client sends none; another caller can.
    listed = await send_signed(
        served(world.app), "GET", "/api/v1/admin/pool-overrides", signer=ADMIN_SIGNER, role="admin",
        operation="admin_list_pool_overrides", resource=None, audience=TEST_MARKETPLACE_SIGNER.identity,
        query=f"?site_id={SITE}&pool_id=gpu&offering_mode=vm",
    )

    assert entry.override.terms == {"sla": 1}
    assert absent == (404, None)
    assert [override["terms"] for override in listed.json()["overrides"]] == [{"sla": 1}]


@pytest.mark.parametrize("pool_id", ("rack-1/gpu", "gpu pool"))
async def test_a_pool_named_with_a_slash_or_a_space_is_reached(world, pool_id):
    world.pools.append(pool(pool_id, backing="unbacked", listing_shapes={"vm": [SHAPE]}))

    await world.client.put_pool_override(_override(pool_id, terms={"sla": 1}))
    entry = await world.client.get_pool_override(SITE, pool_id, "vm")
    listed = await world.client.list_pool_overrides(site_id=SITE, pool_id=pool_id)
    deleted = await world.client.delete_pool_override(SITE, pool_id, "vm")

    assert entry.override.pool_id == pool_id
    assert [override.pool_id for override in listed.overrides] == [pool_id]
    assert deleted.deleted is True


# -- a gateway's prefix --------------------------------------------------------


async def test_a_storefront_behind_a_gateways_prefix_admits_requests_beneath_it(
    tmp_path, monkeypatch, lifecycle_registry, installed_source  # noqa: F811 - the fixture imported above
):
    base_url = "http://gateway/storefront"
    with settings_overrides(**{"gateway.root_path": "/storefront"}):
        async with _started(
            tmp_path, monkeypatch, source=WallTime(), base_url=base_url
        ) as (admin, transport):
            assert (await admin.admin_pause()).paused is True
            assert (await admin.admin_resume()).paused is False
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=transport.app)) as raw:
                document = (await raw.get(f"{base_url}/openapi.json")).json()

    assert document == {**DOCUMENT, "servers": [{"url": "/storefront"}]}


# -- members a caller leaves out -----------------------------------------------


async def test_a_publication_reads_each_member_left_out_as_its_default(world):
    created = await world.seller.create_listing(_publication())
    listing = (await world.client.get_listing(created.listing_id)).to_dict()

    assert (listing["status"], listing["paused"]) == ("open", False)
    assert listing["max_duration_seconds"] is None
    assert listing["available_until_utc"] is None


async def test_an_override_reads_what_it_leaves_out_as_not_stated(world):
    nothing_stated = await _refusal(world.client.put_pool_override(_override()))
    written = (await world.client.put_pool_override(_override(terms={"sla": 1}))).override

    assert nothing_stated == (422, None)
    assert (written.listing_shapes, written.settlements, written.asking_rates) == (None, None, None)


async def test_a_hold_naming_neither_a_listing_nor_a_requirement_is_refused_holding_nothing(world):
    refused = await _refusal(world.client.reserve_capacity({}))

    assert refused == (400, None)
    assert world.site.reservations == {}


async def test_an_opening_and_its_trial_read_what_is_left_out_as_nothing_proposed(world):
    listing_id = (await world.seller.create_listing(_publication())).listing_id
    opening = {"buyer_principal": BUYER, "provision_terms": TERMS}

    trial = await world.client.evaluate_negotiation(listing_id, opening)
    refused = await _refusal(world.buyer.negotiate_new({"listing_id": listing_id, **opening}))

    assert trial.would_negotiate is False
    assert refused == (409, None)


async def test_a_round_needs_neither_a_proposal_nor_a_reason(world, monkeypatch):
    runtime = container.resolved_negotiation_runtime
    monkeypatch.setattr(
        container,
        "resolved_negotiation_service",
        NegotiationService(
            sqlite_client=world.db,
            continue_negotiation=runtime.continue_negotiation,
            stage_event=stage_event,
        ),
    )
    listing_id = (await world.seller.create_listing(_publication())).listing_id
    listing = (await world.client.get_listing(listing_id)).to_dict()
    with settings_overrides(**{"negotiation.policies": ["bisection"]}):
        first, second = [await _opened(world, listing) for _ in range(2)]
        nothing_proposed = await _refusal(
            world.buyer.negotiate_continue(first, {"action": "counter", "buyer_principal": BUYER})
        )
        left = await world.buyer.negotiate_continue(first, {"action": "exit", "buyer_principal": BUYER})
        advanced = await world.client.advance_negotiation(listing_id, second, {"action": "exit"})

    assert nothing_proposed == (400, None)
    assert (left.action, advanced.action) == ("exit", "exit")


async def _opened(world, listing: dict[str, Any]) -> str:
    """A negotiation of ``listing`` opened below its rate, which the storefront counters."""
    (escrow,) = listing["accepted_escrows"]
    (option,) = listing["settlement_options"]
    opened = await open_negotiation(
        world.buyer,
        listing_id=listing["listing_id"],
        initial_amount=90,
        provision_terms=TERMS,
        escrow_address=escrow["escrow_address"],
        literal_fields=escrow["literal_fields"],
        rates=escrow["rates"],
        demands=listing["demands"],
        settlement_selection={
            "option_id": option["option_id"],
            "settlement": {"schema": "alkahest.v1"},
            "expiration_unix": injected_time.now() + 3600,
        },
    )
    assert opened["action"] == "counter", opened
    return opened["negotiation_id"]


class _Settling:
    """In place of the listing service, whose refund and arbitration act on the chain: it
    keeps what the handler asked of it."""

    def __init__(self) -> None:
        self.asked: list[Any] = []

    async def refund(self, *, listing_id: str, payload: Any) -> tuple[int, dict[str, Any]]:
        self.asked.append(payload)
        return 409, {"error": "nothing to refund"}

    async def arbitrate(self, *, listing_id: str, payload: Any) -> tuple[int, dict[str, Any]]:
        self.asked.append(payload)
        return 409, {"error": "nothing to arbitrate"}


async def test_a_refund_and_an_arbitration_read_each_member_left_out_as_its_default(tmp_path, monkeypatch):
    deal = await make_vm_lifecycle_fixture(tmp_path / "settled.db", status="ready")
    service = _Settling()
    monkeypatch.setattr(container, "resolved_sqlite_client", deal.db)
    monkeypatch.setattr(container, "resolved_marketplace_signer", TEST_MARKETPLACE_SIGNER)
    monkeypatch.setattr(container, "resolved_listing_service", service)
    publisher = TEST_MARKETPLACE_SIGNER.identity
    async with client_of(application(), TEST_MARKETPLACE_SIGNER, "seller", publisher=publisher) as seller:
        refund = {
            "buyer_principal": BUYER_PRINCIPAL.model_dump(mode="json"),
            "buyer_evm_address": "0x" + "11" * 20,
        }
        refusals = [
            await _refusal(seller.refund_listing("listing-1", refund)),
            await _refusal(seller.arbitrate_listing("listing-1", {})),
        ]

    assert refusals == [(409, None)] * 2
    refunded, arbitrated = service.asked
    assert (refunded.amount, refunded.token) == (None, None)
    assert (arbitrated.escrow_uid, arbitrated.fulfillment_uid, arbitrated.decision) == (None, None, True)
