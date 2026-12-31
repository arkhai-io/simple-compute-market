"""The storefront's application as its specification says it is served: who an operator's
write is admitted for, one pool override's read, a gateway's prefix, and what a member a
caller leaves out reads as.

Application integration: the composed storefront over a real database, its loops held and
its sites and payments service in this process, called through its client with the answer
check beneath.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from bare_metal_storefront_client import RefusalError, signed_client
from market_identity import TrustedIdentitySet

from arkhai_bare_metal_storefront.server import (
    build_bare_metal_storefront_app,
    build_bare_metal_storefront_registry,
)
from integration.test_payment_settlement_client import (  # noqa: F401 - fixtures
    ADMIN,
    SELLER,
    enabled,
    harness,
)
from integration.test_spot_notice import approve_rate
from served_storefront import DOCUMENT, answer_round, client_of, served
from signed_requests import send_signed
from source_sites import SourceSite, listing_source_projection
from test_http_negotiation import (
    ADMIN_SIGNER,
    BUYER_SIGNER,
    SELLER_SIGNER,
    _app,
    _countering_runtime,
    _insert_listing,
    _open_countered,
    _opening,
)
from test_http_system import _runtime
from test_pool_overrides_api import POOL, SITE, _record, _with_sites

pytestmark = pytest.mark.asyncio

BUYER = BUYER_SIGNER.identity.model_dump(mode="json")


class _World:
    """The storefront ``app`` over ``runtime``, called as its administrator and as a buyer."""

    def __init__(self, app: Any, runtime: Any) -> None:
        self.app = app
        self.runtime = runtime
        self.admin = client_of(app, ADMIN_SIGNER, "admin", publisher=SELLER_SIGNER.identity)
        self.buyer = client_of(app, BUYER_SIGNER, "buyer", publisher=SELLER_SIGNER.identity)


@pytest.fixture
async def world(tmp_path):
    """A storefront publishing ``listing-1`` from the one site it is configured for, and
    countering an opening below its rate."""
    runtime = _with_sites(_countering_runtime(str(tmp_path / "storefront.db"), SourceSite()), SITE)
    await _insert_listing(runtime)
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        world = _World(app, runtime)
        async with world.admin, world.buyer:
            yield world


async def _refusal(call) -> tuple[int, str | None]:
    """The status ``call`` is refused with, and why its answer was not verified, if it was not."""
    with pytest.raises(RefusalError) as refused:
        await call
    return refused.value.status, refused.value.unverified


# -- an operator's writes ------------------------------------------------------


async def test_an_operators_writes_are_admitted_for_its_role_and_refused_to_another(world):
    terms = {"max_duration_seconds": 60}
    refused = [
        await _refusal(world.buyer.pause_listing("listing-1")),
        await _refusal(world.buyer.close_listing("listing-1")),
        await _refusal(world.buyer.put_pool_override(_record(terms=terms))),
    ]
    untouched = await world.admin.get_listing("listing-1")
    assert (untouched.status, untouched.paused) == ("open", False)
    assert (await world.admin.list_pool_overrides()).overrides == []

    await world.admin.pause_listing("listing-1")
    paused = await world.admin.get_listing("listing-1")
    await world.admin.put_pool_override(_record(terms=terms))

    assert refused == [(403, None)] * 3
    assert paused.paused is True
    assert [entry.terms for entry in (await world.admin.list_pool_overrides()).overrides] == [terms]


# -- one pool override ---------------------------------------------------------


async def test_one_override_is_read_by_its_three_identifiers(world):
    await world.admin.put_pool_override(_record(terms={"max_duration_seconds": 60}))

    entry = await world.admin.get_pool_override(SITE, POOL, "bare_metal")
    absent = await _refusal(world.admin.get_pool_override(SITE, POOL, "vm"))
    # The list declares no offering mode, so its client sends none; another caller can.
    listed = await send_signed(
        served(world.app), "/api/v1/admin/pool-overrides", audience=SELLER_SIGNER, signer=ADMIN_SIGNER,
        role="admin", method="GET", operation="admin_list_pool_overrides",
        query=[("site_id", SITE), ("pool_id", POOL), ("offering_mode", "bare_metal")],
    )

    assert entry.override.terms == {"max_duration_seconds": 60}
    assert absent == (404, None)
    assert [override["pool_id"] for override in listed.json()["overrides"]] == [POOL]


@pytest.mark.parametrize("pool_id", ("rack-1/gpu", "gpu pool"))
async def test_a_pool_named_with_a_slash_or_a_space_is_reached(tmp_path, pool_id):
    site = SourceSite(listing_source_projection(pool_id=pool_id))
    app = _app(_with_sites(_runtime(str(tmp_path / "storefront.db")), SITE, sites={SITE: site}))
    async with app.router.lifespan_context(app):
        async with client_of(app, ADMIN_SIGNER, "admin", publisher=SELLER_SIGNER.identity) as admin:
            await admin.put_pool_override(_record(pool_id=pool_id, terms={"max_duration_seconds": 60}))
            entry = await admin.get_pool_override(SITE, pool_id, "bare_metal")
            listed = await admin.list_pool_overrides(site_id=SITE, pool_id=pool_id)
            deleted = await admin.delete_pool_override(SITE, pool_id, "bare_metal")

    assert entry.override.pool_id == pool_id
    assert [override.pool_id for override in listed.overrides] == [pool_id]
    assert deleted.deleted is True


# -- a gateway's prefix --------------------------------------------------------


async def test_a_storefront_behind_a_gateways_prefix_admits_requests_beneath_it(tmp_path):
    base_url = "http://gateway/storefront"
    runtime = _with_sites(_runtime(str(tmp_path / "storefront.db")), SITE)
    app = build_bare_metal_storefront_app(
        registry=build_bare_metal_storefront_registry(domain=runtime.domain),
        runtime=runtime,
        root_path="/storefront",
    )
    async with app.router.lifespan_context(app):
        async with signed_client(
            base_url,
            signer=ADMIN_SIGNER,
            role="admin",
            trusted=TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
            transport=served(app, base_url=base_url),
        ) as admin:
            assert (await admin.admin_pause()).paused is True
            assert (await admin.admin_resume()).paused is False
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as raw:
            document = (await raw.get(f"{base_url}/openapi.json")).json()

    assert document == {**DOCUMENT, "servers": [{"url": "/storefront"}]}


# -- members a caller leaves out -----------------------------------------------


async def test_an_override_reads_what_it_leaves_out_as_not_stated(world):
    nothing_stated = await _refusal(world.admin.put_pool_override(_record()))
    written = (await world.admin.put_pool_override(_record(terms={"max_duration_seconds": 60}))).override

    assert nothing_stated == (422, None)
    assert (written.listing_shapes, written.settlements, written.asking_rates) == (None, None, None)


async def test_a_hold_naming_no_listing_is_refused(world):
    assert await _refusal(world.admin.reserve_capacity({})) == (400, None)


async def test_an_opening_and_its_trial_read_what_is_left_out_as_nothing_proposed(world):
    opening = {"buyer_principal": BUYER, "provision_terms": _opening()["provision_terms"]}

    trial = await world.admin.evaluate_negotiation("listing-1", opening)
    refused = await _refusal(world.buyer.negotiate_new({"listing_id": "listing-1", **opening}))

    assert trial.would_negotiate is False
    assert refused == (400, None)


async def test_a_round_needs_neither_a_proposal_nor_a_reason(world):
    negotiation_id = (await _open_countered(world.buyer))["negotiation_id"]

    nothing_proposed = await _refusal(
        world.buyer.negotiate_continue(negotiation_id, {"action": "counter", "buyer_principal": BUYER})
    )
    left = await answer_round(world.buyer, negotiation_id, action="exit")

    assert nothing_proposed == (400, None)
    assert left.action == "exit"


async def test_an_interruption_stating_nothing_is_refused_and_one_left_undry_takes_effect(harness):  # noqa: F811
    approve_rate(harness)
    async with client_of(harness.app, ADMIN, "admin", publisher=SELLER.identity) as admin:
        nothing_stated = await _refusal(admin.interrupt_deal(harness.negotiation_id, {}))
        taken = await admin.interrupt_deal(
            harness.negotiation_id,
            {"interruption_kind": "preemption", "operation_key": "reclaim", "reason": "reclaimed"},
        )

    assert nothing_stated == (409, None)
    assert (taken.status, taken.settlement_action) == ("accepted", "notice_stop")
