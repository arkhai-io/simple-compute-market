"""The deal-control routes, through the canonical storefront client.

Each route is the kit's contract bound to bare metal's hooks; these tests drive
them as an administrator, or as the site, would, over the production app.
"""

from __future__ import annotations

import itertools
import json
import sqlite3
from dataclasses import replace

import pytest
from arkhai_bare_metal_storefront.deal_controls import settlement_admin_routes
from market_arkhai_payments.fixtures import build_signed_receipt
from market_identity import Eip191Signer, TrustedIdentitySet
from test_http_settlement import (
    ADMIN_SIGNER,
    BUYER,
    ESCROW_ADDRESS,
    ESCROW_UID,
    SELLER_SIGNER,
    SITE_SIGNER,
    _accepted_runtime,
    _app,
    _buyer,
    _CapacityClient,
    _payment_deal,
    _ProvisioningClient,
)

from arkhai_bare_metal.fixtures.listing import LISTING_HARDWARE
from held_loops import held_loop_controller
from site_trust import seeded_sites
from source_sites import SourceSite, source_projections
from bare_metal_storefront_client import BareMetalStorefrontClient, RefusalError, request_identity, signed_client
from served_storefront import run_cycle, served


def _client(app, signer, role: str, *, seller=SELLER_SIGNER.identity) -> BareMetalStorefrontClient:
    return signed_client(
        "http://seller",
        signer=signer,
        role=role,
        trusted=TrustedIdentitySet(identities=(seller,)),
        transport=served(app),
    )


# A second site authority's development key; never used on any public network.
SITE_B_SIGNER = Eip191Signer(bytes.fromhex("56" * 32))


async def _runtime(tmp_path, *, verifier=None, provisioning=None, authorities=None):
    async def accept(**_kwargs):
        return 1

    runtime, negotiation_id = await _accepted_runtime(
        str(tmp_path / "storefront.db"), verifier or accept
    )
    capacity = _CapacityClient()
    # The site's callbacks verify against its service peer, seeded as startup
    # seeds it.
    bindings, trust = seeded_sites(
        runtime.db.db_path, authorities or {"site-a": SITE_SIGNER.identity}
    )
    runtime = replace(
        runtime,
        capacity_client=capacity,
        fulfillment_client=provisioning or _ProvisioningClient(),
        site_bindings=bindings,
        service_peer_trust=trust,
    )
    return runtime, negotiation_id, capacity


async def test_verify_reads_the_escrow_against_the_accepted_plan_and_writes_nothing(
    tmp_path,
) -> None:
    """The dry run checks the escrow as settlement does: against the plan the
    accepted negotiation committed, on its proposal's chain and contract."""
    calls = []

    async def verifier(**kwargs):
        calls.append(kwargs)
        return 1

    runtime, negotiation_id, _capacity = await _runtime(tmp_path, verifier=verifier)
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with _client(app, ADMIN_SIGNER, "admin") as admin:
            valid = await admin.verify_escrow(ESCROW_UID, {"negotiation_id": negotiation_id})
            with pytest.raises(RefusalError) as missing:
                await admin.verify_escrow(ESCROW_UID, {"negotiation_id": "no-such-negotiation"})

    thread = await runtime.db.load_negotiation_thread_row(negotiation_id=negotiation_id)
    assert (valid.escrow_uid, valid.valid, valid.reason) == (ESCROW_UID, True, None)
    assert missing.value.status == 404
    (call,) = calls
    assert call["settlement_plan"] == thread["settlement_plan"]
    assert (call["chain_name"], call["escrow_address"]) == ("anvil", ESCROW_ADDRESS)
    assert await runtime.db.load_escrow(escrow_uid=ESCROW_UID) is None
    assert (await runtime.settlement_runtime.get_status(negotiation_id)).obligations == []


async def test_verify_of_a_deal_on_a_chain_with_no_client_is_not_valid(tmp_path) -> None:
    calls = []

    async def verifier(**kwargs):
        calls.append(kwargs)
        return 1

    runtime, negotiation_id, _capacity = await _runtime(tmp_path, verifier=verifier)
    # State no route can produce: a deal accepted on a chain this storefront
    # holds no Alkahest client for.
    with sqlite3.connect(runtime.db.db_path) as conn:
        (raw,) = conn.execute(
            "SELECT buyer_escrow_proposal FROM negotiation_threads WHERE negotiation_id = ?",
            (negotiation_id,),
        ).fetchone()
        proposal = {**json.loads(raw), "chain_name": "mainnet"}
        conn.execute(
            "UPDATE negotiation_threads SET buyer_escrow_proposal = ? WHERE negotiation_id = ?",
            (json.dumps(proposal), negotiation_id),
        )
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with _client(app, ADMIN_SIGNER, "admin") as admin:
            result = await admin.verify_escrow(ESCROW_UID, {"negotiation_id": negotiation_id})

    assert result.valid is False
    assert "'mainnet'" in result.reason
    assert calls == []


async def test_evaluate_previews_the_reservation_settlement_would_make(tmp_path) -> None:
    runtime, _negotiation_id, capacity = await _runtime(tmp_path)
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with _client(app, ADMIN_SIGNER, "admin") as admin:
            preview = await admin.evaluate_settlement(ESCROW_UID, {"listing_id": "listing-1"})

    assert preview.would_submit is True
    assert preview.host_id == "machine-1"
    assert preview.site_id == "site-a"
    assert preview.required_attributes["resource_id"] == "resource-1"
    assert preview.required_attributes["dimensions"] == {"units": 1}
    assert capacity.reserve_calls == []


def _durable_rows(db_path: str) -> dict[str, list[str]]:
    """Every table's rows but the request-replay reservations, which record the
    administrator's own signed request rather than anything the route did."""
    with sqlite3.connect(db_path) as conn:
        tables = [
            name
            for (name,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name != 'authenticated_request_replay'"
            )
        ]
        return {
            table: sorted(repr(row) for row in conn.execute(f'SELECT * FROM "{table}"'))
            for table in tables
        }


async def test_evaluate_refuses_a_listing_no_authority_stands_behind_and_writes_nothing(
    tmp_path,
) -> None:
    """An unbacked listing is one no fulfillment can start for, so the preview
    answers that settlement would submit nothing, naming why, where it would
    otherwise preview a reservation naming no host; the backed listing beside it
    still previews its reservation. A preview reserves and writes nothing for
    either backing, so the last assertions hold the route to that rather than
    showing the refusal. The loops are held, so no cycle writes during it."""
    runtime, _negotiation_id, capacity = await _runtime(tmp_path)
    runtime = replace(runtime, loop_controller_factory=held_loop_controller)
    await runtime.db.upsert_bare_metal_listing(
        listing_id="listing-unbacked",
        status="open",
        created_at="now",
        updated_at="now",
        seller_principal=runtime.seller_principal,
        storefront_url=runtime.storefront_url,
        site_id="site-a",
        pool_id="pool-u",
        physical_resource_id="resource-u",
        listing={"capacity_backing": "unbacked", **LISTING_HARDWARE, "kind": "bare_metal.v2"},
        accepted_escrows=[],
    )
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with _client(app, ADMIN_SIGNER, "admin") as admin:
            before = _durable_rows(runtime.db.db_path)
            refused = await admin.evaluate_settlement(ESCROW_UID, {"listing_id": "listing-unbacked"})
            after = _durable_rows(runtime.db.db_path)
            backed = await admin.evaluate_settlement(ESCROW_UID, {"listing_id": "listing-1"})

    assert refused.would_submit is False
    assert "requires capacity-backed supply" in refused.reason
    assert refused.host_id is None
    assert after == before
    assert capacity.reserve_calls == []
    assert backed.would_submit is True
    assert backed.required_attributes["resource_id"] == "resource-1"


async def test_wait_returns_once_the_settled_lease_is_active(tmp_path) -> None:
    class Provisioning(_ProvisioningClient):
        state = "dispatching"

        async def get_fulfillment_status(self, fulfillment_id, **request):
            status = await super().get_fulfillment_status(fulfillment_id, **request)
            status.state = self.state
            return status

    provisioning = Provisioning()
    runtime, negotiation_id, capacity = await _runtime(
        tmp_path, provisioning=provisioning
    )
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with _client(app, ADMIN_SIGNER, "admin") as admin:
            await admin.admin_pause_lifecycle_loops()
            before = await admin.wait_for_settlement(ESCROW_UID, timeout=0.1)
            async with _buyer(app) as buyer:
                await buyer.settle_evm(
                    ESCROW_UID, negotiation_id=negotiation_id, buyer_evm_address=BUYER
                )
            pending = await admin.wait_for_settlement(ESCROW_UID, timeout=0.1)
            provisioning.state = "active"
            after = await admin.wait_for_settlement(ESCROW_UID, timeout=1.0)
            observed = await runtime.db.load_bare_metal_fulfillment_lifecycle(
                negotiation_id=negotiation_id
            )
            assert observed["state"] == "active"
            assert not observed.get("lease_ready_evidence_digest")
            serviced = await run_cycle(admin, "settlement-servicing")

    assert before.ready is False
    assert pending.ready is False and pending.status == "settlement_verified"
    assert after.ready is True and after.status == "ready"
    assert serviced["processed"] == 1
    assert len(capacity.reserve_calls) == len(provisioning.begin_calls) == 1


async def test_wait_answers_a_deal_ended_before_delivery_at_once(tmp_path) -> None:
    """A settlement placement that finds no capacity ends the deal before
    anything is dispatched. The wait answers that end at once, rather than
    polling to its timeout for a fulfillment that will never exist."""

    class NoCapacity(_CapacityClient):
        async def reserve(self, **request):
            self.reserve_calls.append(request)
            return None

    provisioning = _ProvisioningClient()
    runtime, negotiation_id, _capacity = await _runtime(tmp_path, provisioning=provisioning)
    capacity = NoCapacity()
    runtime = replace(runtime, capacity_client=capacity)
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with _client(app, ADMIN_SIGNER, "admin") as admin:
            await admin.admin_pause_lifecycle_loops()
            async with _buyer(app) as buyer:
                await buyer.settle_evm(
                    ESCROW_UID, negotiation_id=negotiation_id, buyer_evm_address=BUYER
                )
            # A deadline shorter than one poll: the wait reads the status once,
            # so only an answer already terminal is ready.
            ended = await admin.wait_for_settlement(ESCROW_UID, timeout=0.1)

    assert ended.ready is True and ended.status == "ended"
    assert len(capacity.reserve_calls) == 1
    assert provisioning.begin_calls == []


async def test_wait_resolves_a_payments_deal_by_its_negotiation_and_its_transaction(
    tmp_path,
) -> None:
    """An ``arkhai.payments.v1`` deal writes no escrow row; its settlement record
    is what the wait resolves, by the negotiation or by the transaction the
    record establishes, and it reports ready once the fulfillment is active.
    The deal adopts no servicing obligation, so delivery wakes none and a
    servicing cycle finds nothing to do.

    The waits that must not end run through the storefront's own route service
    on a clock that passes a second a read, so each reaches its deadline
    without spending it; the waits that end go through the canonical client."""

    class Provisioning(_ProvisioningClient):
        state = "dispatching"

        async def get_fulfillment_status(self, fulfillment_id, **request):
            status = await super().get_fulfillment_status(fulfillment_id, **request)
            status.state = self.state
            return status

    provisioning = Provisioning()
    deal = await _payment_deal(tmp_path, provisioning=provisioning)
    bindings, trust = seeded_sites(deal.db.db_path, {"site-a": SITE_SIGNER.identity})
    runtime = replace(deal.runtime, site_bindings=bindings, service_peer_trust=trust)
    negotiation_id, transaction_id = deal.negotiation_id, deal.data.transaction_id
    ticks = itertools.count()
    unready_wait = settlement_admin_routes(
        runtime, poll_seconds=0.0, clock=lambda: float(next(ticks))
    ).wait
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with (
            _client(app, ADMIN_SIGNER, "admin", seller=deal.seller.identity) as admin,
            _client(app, deal.buyer, "buyer", seller=deal.seller.identity) as buyer,
        ):
            await admin.admin_pause_lifecycle_loops()
            unpaid = await unready_wait(negotiation_id, timeout=1)
            deal.payments.serve(
                build_signed_receipt(signer=deal.receipt_signer, mandate=deal.data.mandate)
            )
            await buyer.settle_agreement(negotiation_id)
            pending = [
                await unready_wait(reference, timeout=1)
                for reference in (negotiation_id, transaction_id)
            ]
            provisioning.state = "active"
            ready = [
                await admin.wait_for_settlement(reference, timeout=1.0)
                for reference in (negotiation_id, transaction_id)
            ]
            serviced = await run_cycle(admin, "settlement-servicing")

    assert (unpaid["ready"], unpaid["status"]) == (False, "accepted")
    for waited in pending:
        assert (waited["ready"], waited["status"]) == (False, "settlement_verified")
    for waited in ready:
        assert (waited.ready, waited.status) == (True, "ready")
    assert (await runtime.settlement_runtime.get_status(negotiation_id)).obligations == []
    assert serviced["processed"] == 0
    assert await runtime.db.load_escrow(escrow_uid=transaction_id) is None
    assert len(deal.capacity.reserve_calls) == len(provisioning.begin_calls) == 1


async def test_wait_answers_a_delivery_conflict_as_the_fulfillment_reads_do(
    tmp_path,
) -> None:
    """The site reports a delivery other than the recorded result: the settle
    wait ends on the 409 ``delivery_conflict`` refusal the buyer's reads give,
    rather than polling past it as a failed read."""
    provisioning = _ProvisioningClient()
    runtime, negotiation_id, _capacity = await _runtime(
        tmp_path, provisioning=provisioning
    )
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with _client(app, ADMIN_SIGNER, "admin") as admin:
            await admin.admin_pause_lifecycle_loops()
            async with _buyer(app) as buyer:
                await buyer.settle_evm(
                    ESCROW_UID, negotiation_id=negotiation_id, buyer_evm_address=BUYER
                )
            delivered = await admin.wait_for_settlement(ESCROW_UID, timeout=1.0)
            provisioning.delivered_user = "tenant-b"
            with pytest.raises(RefusalError) as refused:
                await admin.wait_for_settlement(ESCROW_UID, timeout=1.0)

    assert delivered.ready is True
    assert refused.value.status == 409
    assert "delivery_conflict" in refused.value.reason


async def test_admin_reserve_takes_the_listings_machine(tmp_path) -> None:
    runtime, _negotiation_id, capacity = await _runtime(tmp_path)
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with _client(app, ADMIN_SIGNER, "admin") as admin:
            reserved = await admin.reserve_capacity(
                {"required_attributes": {}, "listing_id": "listing-1"},
                _headers=request_identity(request_id="admin-reserve-1"),
            )
            with pytest.raises(RefusalError) as refused:
                await admin.reserve_capacity(
                    {"required_attributes": {"gpu_model": "a different model"}, "listing_id": "listing-1"}
                )

    assert reserved.capacity_reservation_id == "reservation-a"
    [call] = capacity.reserve_calls
    assert call["site"] == "site-a"
    assert call["claim"]["resource_id"] == "resource-1"
    assert call["deal_ref"] == {"listing_id": "listing-1", "reserved_by": "admin"}
    # The hold is placed under the administrator request's own identity.
    assert call["placement_key"] == "admin:admin-reserve-1"
    assert refused.value.status == 409


async def test_admin_reserve_matches_the_claim_the_site_receives(tmp_path) -> None:
    """A required attribute is matched against the claim as the site receives
    it: the listing's machine pinned by ``resource_id`` and its quantities
    under ``dimensions``, compared exactly, so a boolean never stands for the
    claim's integer unit (requirement "A bare-metal listing sells one whole
    unit")."""
    runtime, _negotiation_id, capacity = await _runtime(tmp_path)
    app = _app(runtime)
    refused = []
    async with app.router.lifespan_context(app):
        async with _client(app, ADMIN_SIGNER, "admin") as admin:
            reserved = await admin.reserve_capacity(
                {
                    "required_attributes": {"resource_id": "resource-1", "dimensions": {"units": 1}},
                    "listing_id": "listing-1",
                }
            )
            for required in (
                {"resource_id": "resource-2"},
                {"dimensions": {"units": 2}},
                {"dimensions": {"units": True}},
            ):
                with pytest.raises(RefusalError) as refusal:
                    await admin.reserve_capacity({"required_attributes": required, "listing_id": "listing-1"})
                refused.append(refusal.value)

    assert reserved.capacity_reservation_id == "reservation-a"
    [call] = capacity.reserve_calls
    assert call["claim"]["resource_id"] == "resource-1"
    assert call["claim"]["dimensions"] == {"units": 1}
    assert [refusal.status for refusal in refused] == [409, 409, 409]


async def test_admin_reserve_refuses_a_listing_no_authority_stands_behind(tmp_path) -> None:
    """An unbacked bare-metal listing constructs no capacity claim (requirement
    "A bare-metal listing sells one whole unit"): the refusal comes before any
    claim is built, so an administrator's required attribute the machine would
    not match is answered with the listing's backing, not with nothing found."""
    runtime, _negotiation_id, capacity = await _runtime(tmp_path)
    await runtime.db.upsert_bare_metal_listing(
        listing_id="listing-unbacked",
        status="open",
        created_at="now",
        updated_at="now",
        seller_principal=runtime.seller_principal,
        storefront_url=runtime.storefront_url,
        site_id="site-a",
        pool_id="pool-u",
        physical_resource_id="resource-u",
        listing={"capacity_backing": "unbacked", **LISTING_HARDWARE, "kind": "bare_metal.v2"},
        accepted_escrows=[],
    )
    app = _app(runtime)
    refused = []
    async with app.router.lifespan_context(app):
        async with _client(app, ADMIN_SIGNER, "admin") as admin:
            for required in ({}, {"gpu_model": "a different model"}):
                with pytest.raises(RefusalError) as refusal:
                    await admin.reserve_capacity({"required_attributes": required, "listing_id": "listing-unbacked"})
                refused.append(refusal.value)

    for refusal in refused:
        assert refusal.status == 409
        assert "requires capacity-backed supply" in refusal.reason, refusal
    assert capacity.reserve_calls == []


async def test_only_the_named_sites_authority_may_report_a_release(tmp_path) -> None:
    runtime, _negotiation_id, _capacity = await _runtime(tmp_path)
    impostor = Eip191Signer(bytes.fromhex("55" * 32))
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with _client(app, impostor, "service") as other:
            with pytest.raises(RefusalError) as forged:
                await other.report_capacity_released({"capacity_reservation_id": "reservation-a", "site_id": "site-a"})
        async with _client(app, SITE_SIGNER, "service") as site:
            with pytest.raises(RefusalError) as unknown:
                await site.report_capacity_released({"capacity_reservation_id": "reservation-x", "site_id": "site-a"})
            with pytest.raises(RefusalError) as other_site:
                await site.report_capacity_released({"capacity_reservation_id": "reservation-a", "site_id": "site-b"})

    # An impostor fails the site's authentication; the site's own report of a
    # reservation the storefront does not hold is not found; and a report naming
    # an unconfigured site is refused with the trust's reason, before any handler.
    assert forged.value.status == 403
    assert unknown.value.status == 404
    assert other_site.value.status == 403
    assert "exactly one configured service peer" in other_site.value.reason


async def test_one_configured_sites_authority_cannot_report_anothers_release(
    tmp_path,
) -> None:
    """Two configured sites, each with its own peer. Site B's authority signing a
    report that names site A fails site A's authentication (403); signing one
    that names itself authenticates, and the reservation, held at site A, is
    then not found as site B's (404)."""
    runtime, negotiation_id, _capacity = await _runtime(
        tmp_path,
        authorities={"site-a": SITE_SIGNER.identity, "site-b": SITE_B_SIGNER.identity},
    )
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with _buyer(app) as buyer:
            await buyer.settle_evm(
                ESCROW_UID, negotiation_id=negotiation_id, buyer_evm_address=BUYER
            )
        async with _client(app, SITE_B_SIGNER, "service") as site_b:
            with pytest.raises(RefusalError) as as_site_a:
                await site_b.report_capacity_released({"capacity_reservation_id": "reservation-a", "site_id": "site-a"})
            with pytest.raises(RefusalError) as as_itself:
                await site_b.report_capacity_released({"capacity_reservation_id": "reservation-a", "site_id": "site-b"})
        async with _client(app, SITE_SIGNER, "service") as site_a:
            released = await site_a.report_capacity_released(
                {"capacity_reservation_id": "reservation-a", "site_id": "site-a"}
            )

    assert as_site_a.value.status == 403
    assert as_itself.value.status == 404
    assert "belongs to another site" in as_itself.value.reason
    assert (released.capacity_reservation_id, released.state) == ("reservation-a", "released")


async def test_a_recorded_release_is_a_stage_event_and_a_refused_one_is_not(
    tmp_path,
) -> None:
    runtime, negotiation_id, _capacity = await _runtime(tmp_path)
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with _buyer(app) as buyer:
            await buyer.settle_evm(
                ESCROW_UID, negotiation_id=negotiation_id, buyer_evm_address=BUYER
            )
        async with _client(app, SITE_SIGNER, "service") as site:
            with pytest.raises(RefusalError):
                await site.report_capacity_released({"capacity_reservation_id": "reservation-x", "site_id": "site-a"})
            await site.report_capacity_released({"capacity_reservation_id": "reservation-a", "site_id": "site-a"})
        async with _client(app, ADMIN_SIGNER, "admin") as admin:
            events = await admin.get_events(stage="fulfillment")

    released = [event for event in events.events if event.event == "capacity_released"]
    assert len(released) == 1, events.events
    assert released[0].data["capacity_reservation_id"] == "reservation-a"
    assert released[0].data["negotiation_id"] == negotiation_id
    assert released[0].data["site_id"] == "site-a"


async def test_a_reserve_and_a_release_refresh_no_held_projection(tmp_path) -> None:
    """Bare metal reconciles nothing inline, so neither the administrator's
    reserve nor the site's capacity-released callback refreshes the projection
    it holds of the site: the poller's next cycle sees the change."""
    runtime, negotiation_id, _capacity = await _runtime(tmp_path)
    site = SourceSite()
    runtime = replace(
        runtime,
        site_projections=source_projections(site),
        loop_controller_factory=held_loop_controller,
    )
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        loaded = site.calls
        confirmed = runtime.site_projections.view("site-a", "resource_pool").fetched_at
        async with _client(app, ADMIN_SIGNER, "admin") as admin:
            await admin.reserve_capacity({"required_attributes": {}, "listing_id": "listing-1"})
        async with _buyer(app) as buyer:
            await buyer.settle_evm(
                ESCROW_UID, negotiation_id=negotiation_id, buyer_evm_address=BUYER
            )
        async with _client(app, SITE_SIGNER, "service") as reporting_site:
            released = await reporting_site.report_capacity_released(
                {"capacity_reservation_id": "reservation-a", "site_id": "site-a"}
            )
        after = runtime.site_projections.view("site-a", "resource_pool").fetched_at

    assert released.state == "released"
    assert site.calls == loaded
    assert after == confirmed
