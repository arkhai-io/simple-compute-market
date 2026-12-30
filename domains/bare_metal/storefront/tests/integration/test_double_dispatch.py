"""Each re-run mutation's exact retry changes nothing a later write did.

A route re-runs an exact retry only where its domain recognises the repeat as
applied, so each of the storefront's non-GET re-run operations is proven by a
double-dispatch case: the request, a later write to the same resource, then the
request's exact retry, which must leave the database (the replay table excluded)
as the later write left it and answer what the route answers now. The settle
gains a variant whose later write removes the deal's listing, the precondition
its domain answers a recorded settlement before. A completeness test fails on
any non-GET re-run operation of the route table no case proves.

Application integration over the composed storefront, through the canonical
client: a retry is the client's own call stating the request ID and origin of its
first, and the route's current answer is the same call under a new ID. The dry runs write nothing and owe no case;
the lifecycle routes are proven by the deal-servicing kit's own suite, which
owns them.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import injected_time
import pytest
from compute_provisioning_contracts.lease_ends import LEASE_ENDED_CALLBACK, LeaseEndedEvent, sign_lease_end
from core_storefront.identity_authority import SERVICE_PEER_AUTHORITY
from market_authenticated_requests import REPLAY_TABLE, Access
from market_deal_servicing import LIFECYCLE_OPERATIONS
from market_contact_exchange import INTRODUCTION_PAYLOADS_DELETED
from market_identity import Eip191Signer, ExactRetry, TrustedIdentitySet
from request_replay.harness import DoubleDispatchCase, assert_complete, run_double_dispatch, sqlite_snapshot

from arkhai_bare_metal_storefront.domain_runtime import get_market_domain_contract
from arkhai_bare_metal_storefront.migrations import migrate_storefront_database
from arkhai_bare_metal_storefront.routes import SPECIFICATION
from arkhai_bare_metal_storefront.runtime import build_runtime_from_configuration
from arkhai_bare_metal_storefront.settlement_stages import SettlementRequestError
from arkhai_bare_metal_storefront.server import (
    build_bare_metal_storefront_app,
    build_bare_metal_storefront_registry,
)
from held_loops import held_loop_controller
from integration.test_payment_settlement_client import ADMIN, SELLER, enabled, harness  # noqa: F401 - fixtures
from integration.test_spot_notice import approve_rate
from loopback import serving
from signed_sites import SignedSite, SignedSites
from site_trust import seeded_sites
from storefront_configuration import publishable_configuration, write_configuration
from test_deal_controls import _client, _runtime as _alkahest_runtime
from test_http_introductions import _admin as _introductions_admin
from test_http_introductions import _buyer_storefront as _introductions_buyer
from test_http_introductions import (
    _BUYER_CONTACT,
    _accept_typed,
    _insert_contact_listing,
    _runtime as _contact_runtime,
    _app as _contact_app,
)
from test_http_settlement import ADMIN_SIGNER as ALKAHEST_ADMIN
from test_http_settlement import BUYER, ESCROW_UID, SITE_SIGNER, _buyer
from test_http_settlement import _app as _alkahest_app
from storefront_configuration import ADMIN as ROTATION_ADMIN
from storefront_configuration import SITE as ROTATION_SITE
from test_site_trust import (
    NONCE,
    OVERLAP_SECONDS,
    PEER,
    SITE_NEXT,
    _a_deal_holding_the_reservation,
    _client as _rotation_client,
    _rotation,
)
from bare_metal_storefront_client import BareMetalStorefrontClient, RefusalError, request_identity, signed_client
from served_storefront import retire, rotate, served

#: The dry runs: each previews what its operation would do and writes nothing,
#: so its exact retry has nothing to undo.
DRY_RUNS = frozenset(
    {
        "admin_evaluate_negotiation",
        "admin_verify_settlement",
        "admin_evaluate_settlement",
        "admin_dry_run_lifecycle_cycle",
    }
)

#: The site peer's principal after the first rotation's replacement; a
#: development key, never used on a public network.
SITE_THIRD = Eip191Signer(bytes.fromhex("47" * 32))

PROVEN: set[str] = set()

_IDENTITIES: dict[str, dict[str, str]] = {}


def proves(operation: str) -> Callable[[Any], Any]:
    """Record that the decorated test proves ``operation``'s case."""

    def mark(test: Any) -> Any:
        PROVEN.add(operation)
        return test

    return mark


def _snapshot(db_path: str, *, progress: frozenset[str] | set[str] = frozenset()) -> Callable[[], object]:
    """The storefront's database, the replay table and any ``progress`` tables
    excluded."""

    def snapshot() -> object:
        with sqlite3.connect(db_path) as conn:
            return sqlite_snapshot(conn, exclude={REPLAY_TABLE, *progress})

    return snapshot


@pytest.fixture(autouse=True)
def _identities() -> None:
    """Each test's own request identities."""
    _IDENTITIES.clear()


def _identity_of(request_id: str) -> dict[str, str]:
    """The headers naming the request ``request_id``, the same for each exact retry."""

    return _IDENTITIES.setdefault(request_id, request_identity(request_id=request_id, origin=injected_time.now()))


async def _status(call: Callable[[], Any]) -> int:
    try:
        await call()
    except RefusalError as exc:
        return exc.status
    return 200


# -- the payments deal ----------------------------------------------------------


def _settled_answer(answer: Any) -> tuple[Any, ...]:
    return (answer.status, answer.settlement_ref, answer.escrow_uid)


@proves("settle_escrow")
@pytest.mark.asyncio
async def test_a_settle_retried_after_a_later_refund_reads_is_answered_as_now(harness) -> None:
    h = harness
    h.serve()

    async def settle(request_id: str) -> tuple[Any, ...]:
        return _settled_answer(await h.buyer.settle_agreement(h.negotiation_id, _headers=_identity_of(request_id)))

    await run_double_dispatch(
        DoubleDispatchCase(
            operation="settle_escrow",
            request=lambda: settle("settle-1"),
            later_write=lambda: h.seller.refund_settlement(h.negotiation_id, _headers=_identity_of("refund-1")),
            exact_retry=lambda: settle("settle-1"),
            current_answer=lambda: settle("settle-2"),
        ),
        snapshot=_snapshot(h.runtime.db.db_path),
    )


@pytest.mark.asyncio
async def test_a_settle_retried_after_its_listing_changed_is_answered_with_its_settlement(tmp_path) -> None:
    """The adopted escrow is answered before the listing's physical terms, which
    govern only verifying a new escrow: a listing changed since does not refuse
    the settle's retry."""

    runtime, negotiation_id, _capacity = await _alkahest_runtime(tmp_path)
    app = _alkahest_app(runtime)

    async def change_listing() -> None:
        # Service-internal setup: the listing the deal was negotiated on now
        # names another machine, a change only a site's projection reaches; a
        # new escrow against it fails its physical terms.
        with sqlite3.connect(runtime.db.db_path) as conn:
            (raw,) = conn.execute(
                "SELECT listing_resource FROM listings WHERE listing_id = ?", ("listing-1",)
            ).fetchone()
            conn.execute(
                "UPDATE listings SET listing_resource = ? WHERE listing_id = ?",
                (json.dumps({**json.loads(raw), "host_id": "another-machine"}), "listing-1"),
            )
        thread = await runtime.db.load_negotiation_thread_row(negotiation_id=negotiation_id)
        with pytest.raises(SettlementRequestError):
            await runtime.settlement_service().physical_terms(thread, negotiation_id)

    async with app.router.lifespan_context(app):
        async with _buyer(app) as buyer:

            async def settle(request_id: str) -> tuple[Any, ...]:
                answer = await buyer.settle_evm(
                    ESCROW_UID,
                    negotiation_id=negotiation_id,
                    buyer_evm_address=BUYER,
                    _headers=_identity_of(request_id),
                )
                return (answer.status, answer.escrow_uid)

            first = await settle("settle-first")
            await run_double_dispatch(
                DoubleDispatchCase(
                    operation="settle_escrow",
                    request=lambda: settle("settle-1"),
                    later_write=change_listing,
                    exact_retry=lambda: settle("settle-1"),
                    current_answer=lambda: settle("settle-2"),
                ),
                # Every settle steps its obligation's servicing, recording the
                # attempt and its stage events: the work a settle drives, which
                # undoes nothing the later write did.
                snapshot=_snapshot(
                    runtime.db.db_path,
                    progress={"settlement_operations", "settlement_obligations", "stage_events"},
                ),
            )
            retried = await settle("settle-first")

    assert retried == first == ("settlement_verified", ESCROW_UID)
    with sqlite3.connect(runtime.db.db_path) as conn:
        (raw,) = conn.execute("SELECT listing_resource FROM listings WHERE listing_id = ?", ("listing-1",)).fetchone()
    assert json.loads(raw)["host_id"] == "another-machine"


@proves("refund_settlement")
@pytest.mark.asyncio
async def test_a_refund_retried_after_a_later_settle_is_answered_as_refunded(harness) -> None:
    h = harness
    h.serve()

    async def refund(request_id: str) -> tuple[Any, ...]:
        answer = await h.seller.refund_settlement(h.negotiation_id, _headers=_identity_of(request_id))
        return (answer.status, answer.negotiation_id)

    await run_double_dispatch(
        DoubleDispatchCase(
            operation="refund_settlement",
            request=lambda: refund("refund-1"),
            later_write=lambda: h.buyer.settle_agreement(h.negotiation_id, _headers=_identity_of("settle-1")),
            exact_retry=lambda: refund("refund-1"),
            current_answer=lambda: refund("refund-2"),
        ),
        snapshot=_snapshot(h.runtime.db.db_path),
    )


@proves("admin_interrupt_deal")
@pytest.mark.asyncio
async def test_an_interrupt_retried_after_a_later_interrupt_is_answered_from_its_key(harness) -> None:
    h = harness
    approve_rate(h)
    body = {"reason": "host reclaimed", "operation_key": "reclaim", "interruption_kind": "preemption"}
    async with signed_client(
        "http://test",
        signer=ADMIN,
        role="admin",
        trusted=TrustedIdentitySet(identities=(SELLER.identity,)),
        transport=served(h.app),
    ) as admin:

        async def interrupt(request_id: str) -> tuple[Any, ...]:
            answer = await admin.interrupt_deal(h.negotiation_id, body, _headers=_identity_of(request_id))
            return (answer.status, answer.settlement_action, answer.lifecycle_outcome)

        await run_double_dispatch(
            DoubleDispatchCase(
                operation="admin_interrupt_deal",
                request=lambda: interrupt("interrupt-1"),
                later_write=lambda: admin.interrupt_deal(
                    h.negotiation_id,
                    {"reason": "hardware failure", "operation_key": "failed", "interruption_kind": "failure"},
                    _headers=_identity_of("interrupt-later"),
                ),
                exact_retry=lambda: interrupt("interrupt-1"),
                current_answer=lambda: interrupt("interrupt-2"),
            ),
            snapshot=_snapshot(h.runtime.db.db_path),
        )


@proves(LEASE_ENDED_CALLBACK["operation"])
@pytest.mark.asyncio
async def test_a_lease_end_retried_after_a_later_report_records_nothing_again(harness) -> None:
    h = harness
    h.serve()
    await h.buyer.settle_agreement(h.negotiation_id)
    with sqlite3.connect(h.runtime.db.db_path) as conn:
        reservation, site_id = conn.execute(
            "SELECT capacity_reservation_id, site_id FROM bare_metal_fulfillment_lifecycle "
            "WHERE negotiation_id = ?",
            (h.negotiation_id,),
        ).fetchone()
    bindings, peers = seeded_sites(h.runtime.db.db_path, {site_id: ROTATION_SITE.identity})
    object.__setattr__(h.runtime, "site_bindings", bindings)
    object.__setattr__(h.runtime, "service_peer_trust", peers)

    def report(event_id: str) -> dict[str, Any]:
        return sign_lease_end(LeaseEndedEvent(
            event_id=event_id, capacity_reservation_id=reservation, site_id=site_id,
            effective_at=h.runtime.lifecycle.clock(), cause="force_release", source_state="leased",
            reason="site withdrawal", caller=ROTATION_SITE.identity,
        ), ROTATION_SITE).model_dump(mode="json")

    first_report, later_report = report("withdrawal-1"), report("withdrawal-2")
    async with signed_client(
        "http://test",
        signer=ROTATION_SITE,
        role="service",
        trusted=TrustedIdentitySet(identities=(SELLER.identity,)),
        transport=served(h.app),
    ) as site:

        async def push(body: dict[str, Any], request_id: str) -> Any:
            return await site.report_lease_ended(reservation, body, _headers=_identity_of(request_id))

        await run_double_dispatch(
            DoubleDispatchCase(
                operation=LEASE_ENDED_CALLBACK["operation"],
                request=lambda: push(first_report, "lease-ended-1"),
                later_write=lambda: push(later_report, "lease-ended-later"),
                exact_retry=lambda: push(first_report, "lease-ended-1"),
                current_answer=lambda: push(first_report, "lease-ended-2"),
            ),
            snapshot=_snapshot(h.runtime.db.db_path),
        )


# -- the Alkahest deal ----------------------------------------------------------


@proves("fulfillment_capacity_released")
@pytest.mark.asyncio
async def test_a_release_retried_after_a_later_release_is_answered_as_released(tmp_path) -> None:
    runtime, negotiation_id, _capacity = await _alkahest_runtime(tmp_path)
    app = _alkahest_app(runtime)
    async with app.router.lifespan_context(app):
        async with _buyer(app) as buyer:
            await buyer.settle_evm(ESCROW_UID, negotiation_id=negotiation_id, buyer_evm_address=BUYER)
        async with _client(app, SITE_SIGNER, "service") as site:

            async def release(request_id: str) -> Any:
                return await site.report_capacity_released(
                    {"capacity_reservation_id": "reservation-a", "site_id": "site-a"}, _headers=_identity_of(request_id)
                )

            await run_double_dispatch(
                DoubleDispatchCase(
                    operation="fulfillment_capacity_released",
                    request=lambda: release("release-1"),
                    later_write=lambda: release("release-later"),
                    exact_retry=lambda: release("release-1"),
                    current_answer=lambda: release("release-2"),
                ),
                snapshot=_snapshot(runtime.db.db_path),
            )


# -- marketplace identity -------------------------------------------------------


def _rotating_app(monkeypatch, tmp_path) -> tuple[Any, str]:
    database = tmp_path / "storefront.db"
    write_configuration(monkeypatch, tmp_path, publishable_configuration(database))
    migrate_storefront_database(database)
    sites = SignedSites({"site-a.test": SignedSite(ROTATION_SITE)})
    domain = get_market_domain_contract()
    app = build_bare_metal_storefront_app(
        registry=build_bare_metal_storefront_registry(domain=domain),
        runtime_factory=lambda: replace(
            build_runtime_from_configuration(
                domain=domain, site_clients=sites.factories()
            ),
            loop_controller_factory=held_loop_controller,
        ),
    )
    return app, str(database)


def _identity(answer: Any) -> tuple[Any, ...]:
    return (
        answer.primary,
        tuple(sorted((binding.principal.identifier, binding.active) for binding in answer.bindings)),
    )


@proves("admin_rotate_identity")
@pytest.mark.asyncio
async def test_a_rotation_retried_after_its_retirement_and_expiry_is_answered_as_applied(
    monkeypatch, tmp_path, injected_source
) -> None:
    """The rotation's case, with the variant whose retry follows the precondition
    its domain answers an applied rotation before: retried after its retirement
    and once its proofs expired, it is answered as applied and writes nothing."""

    app, database = _rotating_app(monkeypatch, tmp_path)
    async with app.router.lifespan_context(app):
        _a_deal_holding_the_reservation(database)
        expires_at = injected_source.now() + 300
        async with _rotation_client(app, ROTATION_ADMIN, "admin") as admin:

            async def rotated(request_id: str) -> tuple[Any, ...]:
                return _identity(
                    await rotate(
                        admin,
                        authority=SERVICE_PEER_AUTHORITY,
                        subject=PEER,
                        nonce=NONCE,
                        overlap_seconds=OVERLAP_SECONDS,
                        expires_at=expires_at,
                        current=ROTATION_SITE,
                        replacement=SITE_NEXT,
                        headers=_identity_of(request_id),
                    )
                )

            async def retire_then_expire() -> None:
                await retire(admin, _rotation(expires_at), headers=_identity_of("retire-1"))
                injected_source.set(expires_at + 1)

            await run_double_dispatch(
                DoubleDispatchCase(
                    operation="admin_rotate_identity",
                    request=lambda: rotated("rotate-1"),
                    later_write=retire_then_expire,
                    exact_retry=lambda: rotated("rotate-1"),
                    current_answer=lambda: rotated("rotate-2"),
                ),
                snapshot=_snapshot(database),
            )


@proves("admin_retire_identity")
@pytest.mark.asyncio
async def test_a_retirement_retried_after_a_later_rotation_and_expiry_is_answered_with_its_status(
    monkeypatch, tmp_path, injected_source
) -> None:
    """The retirement's case, with its moved-precondition variant: retried after a
    later rotation made another principal primary and once its proofs expired,
    it is answered already retired and writes nothing."""

    app, database = _rotating_app(monkeypatch, tmp_path)
    async with app.router.lifespan_context(app):
        _a_deal_holding_the_reservation(database)
        expires_at = injected_source.now() + 300
        async with _rotation_client(app, ROTATION_ADMIN, "admin") as admin:
            await rotate(
                admin,
                authority=SERVICE_PEER_AUTHORITY,
                subject=PEER,
                nonce=NONCE,
                overlap_seconds=OVERLAP_SECONDS,
                expires_at=expires_at,
                current=ROTATION_SITE,
                replacement=SITE_NEXT,
            )

            async def retired(request_id: str) -> tuple[Any, ...]:
                return _identity(await retire(admin, _rotation(expires_at), headers=_identity_of(request_id)))

            async def rotate_again_then_expire() -> None:
                later_expiry = injected_source.now() + 300
                await rotate(
                    admin,
                    authority=SERVICE_PEER_AUTHORITY,
                    subject=PEER,
                    nonce="rotate-site-a-2",
                    overlap_seconds=OVERLAP_SECONDS,
                    expires_at=later_expiry,
                    current=SITE_NEXT,
                    replacement=SITE_THIRD,
                    headers=_identity_of("rotate-later"),
                )
                injected_source.set(later_expiry + 1)

            await run_double_dispatch(
                DoubleDispatchCase(
                    operation="admin_retire_identity",
                    request=lambda: retired("retire-1"),
                    later_write=rotate_again_then_expire,
                    exact_retry=lambda: retired("retire-1"),
                    current_answer=lambda: retired("retire-2"),
                ),
                snapshot=_snapshot(database),
            )


# -- the time-setting operation -------------------------------------------------


@proves("admin_time")
@pytest.mark.asyncio
async def test_a_time_setting_retried_after_a_later_one_moves_nothing_back(tmp_path, injected_source) -> None:
    runtime, _negotiation_id, _capacity = await _alkahest_runtime(tmp_path)
    app = _alkahest_app(runtime)
    start = injected_source.now()
    async with app.router.lifespan_context(app):
        async with _client(app, ALKAHEST_ADMIN, "admin") as admin:

            async def set_time(at: int, request_id: str) -> int:
                return await _status(lambda: admin.set_time({"now": at}, _headers=_identity_of(request_id)))

            await run_double_dispatch(
                DoubleDispatchCase(
                    operation="admin_time",
                    request=lambda: set_time(start + 60, "time-1"),
                    later_write=lambda: set_time(start + 120, "time-later"),
                    exact_retry=lambda: set_time(start + 60, "time-1"),
                    current_answer=lambda: set_time(start + 60, "time-2"),
                ),
                snapshot=_snapshot(runtime.db.db_path),
            )
    assert injected_source.now() == start + 120


# -- the introduction start -----------------------------------------------------


async def _started(
    buyer: BareMetalStorefrontClient, negotiation_id: str, obligation_ref: str, headers: dict[str, str]
) -> tuple[Any, ...]:
    """The buyer's start stating ``headers``: the contact it revealed, or the
    deleted outcome it was answered."""

    start = {
        "negotiation_id": negotiation_id,
        "obligation_ref": obligation_ref,
        "contact_payload": dict(_BUYER_CONTACT),
    }
    try:
        reveal = await buyer.start_introduction(start, _headers=headers)
    except RefusalError as refusal:
        assert refusal.status == 410
        assert refusal.body["detail"]["code"] == INTRODUCTION_PAYLOADS_DELETED
        return ("deleted", refusal.body["detail"])
    return ("revealed", reveal.counterparty_contact)


@proves("introduction_start")
@pytest.mark.asyncio
async def test_an_introduction_start_retried_after_its_payloads_were_deleted_persists_nothing(
    tmp_path, injected_source
) -> None:
    """Retried after an operator deleted the introduction's payloads, the start
    is answered as a new start is now -- the payloads deleted -- and neither
    persists a contact again nor tells the seller twice."""

    deliveries: list[str] = []
    runtime = _contact_runtime(
        str(tmp_path / "storefront.db"),
        deliver=lambda projection, agreement: deliveries.append(projection["obligation_ref"]),
    )
    option = await _insert_contact_listing(runtime)
    with serving(_contact_app(runtime)) as base_url:
        negotiation_id, obligation_ref = await _accept_typed(base_url, option)
        async with _introductions_buyer(base_url) as buyer:

            async def start(request_id: str) -> tuple[Any, ...]:
                return await _started(buyer, negotiation_id, obligation_ref, _identity_of(request_id))

            async def delete_payloads() -> None:
                async with _introductions_admin(base_url) as admin:
                    await admin.delete_introduction_payloads(obligation_ref)

            await run_double_dispatch(
                DoubleDispatchCase(
                    operation="introduction_start",
                    request=lambda: start("start-1"),
                    later_write=delete_payloads,
                    exact_retry=lambda: start("start-1"),
                    current_answer=lambda: start("start-2"),
                ),
                snapshot=_snapshot(runtime.db.db_path),
            )
    assert deliveries == [obligation_ref]


# -- the introduction end -------------------------------------------------------


@proves("introduction_end")
@pytest.mark.asyncio
async def test_an_introduction_end_retried_after_a_later_start_changes_nothing(
    tmp_path, injected_source
) -> None:
    """Retried after the buyer started the ended introduction again, the end is
    answered as an end is now -- the deletion its first attempt wrote -- and the
    later start, refused as deleted, persisted nothing the retry changes."""

    runtime = _contact_runtime(str(tmp_path / "storefront.db"))
    option = await _insert_contact_listing(runtime)
    with serving(_contact_app(runtime)) as base_url:
        negotiation_id, obligation_ref = await _accept_typed(base_url, option)
        async with _introductions_buyer(base_url) as buyer:

            async def end(request_id: str) -> Any:
                return await buyer.end_introduction(
                    obligation_ref, {"negotiation_id": negotiation_id}, _headers=_identity_of(request_id)
                )

            first = await _started(buyer, negotiation_id, obligation_ref, _identity_of("start-1"))
            assert first[0] == "revealed"

            async def start_again() -> None:
                again = await _started(buyer, negotiation_id, obligation_ref, _identity_of("start-2"))
                assert again[0] == "deleted"

            await run_double_dispatch(
                DoubleDispatchCase(
                    operation="introduction_end",
                    request=lambda: end("end-1"),
                    later_write=start_again,
                    exact_retry=lambda: end("end-1"),
                    current_answer=lambda: end("end-2"),
                ),
                snapshot=_snapshot(runtime.db.db_path),
            )


def test_every_rerun_mutation_has_a_case() -> None:
    rerun_mutations = {
        operation.signed_operation
        for operation in SPECIFICATION.operations
        if operation.access is Access.SIGNED
        and operation.exact_retry is ExactRetry.RERUN
        and operation.method != "GET"
    } - DRY_RUNS - LIFECYCLE_OPERATIONS
    assert_complete(
        rerun_mutations,
        [DoubleDispatchCase(operation, *(None,) * 4) for operation in PROVEN],  # type: ignore[arg-type]
    )
