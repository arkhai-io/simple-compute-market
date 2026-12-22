"""Agreement settlement and seller refunds through the canonical typed client.

The storefront app, its authentication middleware, SQLite persistence, and the
domain registry are real. The payments service is replaced at ``PaymentsClient``,
the code that wraps it, by the kit's fake; receipts come from the kit's
vector-pinned fixture. VM delivery is a controlled domain hook so each test can
observe exactly whether delivery started.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
from unittest.mock import patch

import pytest
import pytest_asyncio
from arkhai_vms import make_vm_provision_terms
from core_storefront.domain_registry import StorefrontThreadBinding
from fastapi import FastAPI
from market_arkhai_payments import (
    ArkhaiPaymentsConfig,
    PaymentSellerStage,
    PaymentSettlementData,
    servicing_stage,
)
from market_arkhai_payments.fixtures import FakePaymentsClient, build_signed_receipt, dispute_lifecycle
from market_arkhai_mediation.fixtures.authority import MediationContractFake
from market_core import ImmutableFulfillmentCapability
from market_core.schemas import Agreement, SettlementOption, derive_settlement_option_id
from market_identity import Ed25519Signer, TrustedIdentitySet
from storefront_client import StorefrontClient, StorefrontClientError

import market_storefront.container as _container
import market_storefront.admission as admission
from market_authenticated_requests import REPLAY_TABLE
from request_replay.harness import DoubleDispatchCase, run_double_dispatch, sqlite_snapshot
from market_storefront.controllers.settle_controller import router, settlements_router
from market_storefront.domain_runtime import (
    build_vm_storefront_domain,
    build_vm_storefront_registry,
)
from market_storefront.lifecycle_steps import payment_reconciliation_step
from market_storefront.failure_actions import (
    FulfillmentFailureContext,
    apply_fulfillment_failure_policy,
)
from market_storefront.payment_settlement import VmPaymentsCoordinator
from market_storefront.deal_lifecycle import VmDealLifecycle
from market_deal_servicing import create_lifecycle_router, EndSession, PhysicalResult
from market_deal_servicing.evidence import transaction
from market_storefront_kit.dispute_configuration import RegistryDisputePolicy
from market_storefront.publication_binding import prepare_vm_listing_binding
from market_storefront.utils.migrations import migrate_storefront_database
from market_storefront.utils.sqlite_client import SQLiteClient
from tests._settings_overrides import settings_overrides

PAYER = "11111111-1111-4111-8111-111111111111"
PAYEE = "22222222-2222-4222-8222-222222222222"
DISPUTE = "33333333-3333-4333-8333-333333333333"
SERVICE = Ed25519Signer(b"\x07" * 32)
IMPOSTOR = Ed25519Signer(b"\x08" * 32)
BUYER = Ed25519Signer(b"\x21" * 32)
SELLER = Ed25519Signer(b"\x22" * 32)
NEGOTIATION = "payment-neg-1"
LISTING = "vm-payment-listing"


class Delivery:
    """Controlled VM delivery that records every start and can fail before delivering."""

    def __init__(self) -> None:
        self.starts: list[str] = []
        self.fail = False
        # When set, the deal is available with its continuation pending.
        self.available = False
        # When set, delivery pauses after starting until ``release`` is set.
        self.started: asyncio.Event | None = None
        self.release: asyncio.Event | None = None

    async def apply_end(self, *_args, **_kwargs):
        return PhysicalResult(progress="released" if not self.starts else "tearing_down", done=not self.starts)

    async def __call__(self, *, context):
        self.starts.append(context.negotiation_id)
        if self.started is not None and self.release is not None:
            self.started.set()
            await self.release.wait()
        result = {
            "negotiation_id": context.negotiation_id,
            "settlement_ref": context.settlement_ref,
            "site_id": context.site_id,
        }
        if self.fail:
            # The production VM hook applies the failure policy itself when
            # provisioning fails; this hook does the same.
            await apply_fulfillment_failure_policy(
                context.ports.repository,
                FulfillmentFailureContext(
                    negotiation_id=context.negotiation_id,
                    reason="provisioning_failed",
                    message="controlled failure",
                    source="settlement_provisioning",
                ),
            )
            return result | {"state": "failed", "failure_reason": "provisioning_failed"}
        return result | {
            "state": "fulfilled",
            "fulfillment_id": "vm-fulfillment-1",
            "domain_result": {
                "connection_details": "controlled VM",
                "outcome": "available" if self.available else "converged",
            },
        }


def _config(**overrides) -> ArkhaiPaymentsConfig:
    values = {
        "enabled": True,
        "service_url": "http://127.0.0.1:9",
        "service_identity": SERVICE.identity,
        "fee_bps": 250,
        "development_auth": True,
    }
    values.update(overrides)
    return ArkhaiPaymentsConfig(**values)


def _option(
    *, deposit: bool, authority: dict | None = None, delivery_deadline_seconds: int | None = None,
) -> SettlementOption:
    params = {"payee_account": PAYEE, "window": "P7D", "deposit_agreement": deposit}
    body = {
        "price": {"asset": "USD/2", "rates": []},
        "settlement": {"schema": "arkhai.payments.v1", **(params or {})},
        "lifecycle": dispute_lifecycle(DISPUTE),
    }
    body["lifecycle"]["adjudication"]["dispute"] = (
        MediationContractFake().authority if authority is None else authority
    )
    if delivery_deadline_seconds is not None:
        body["lifecycle"]["delivery_deadline_seconds"] = delivery_deadline_seconds
    return SettlementOption(option_id=derive_settlement_option_id(**body), **body)


async def _seed(
    db: SQLiteClient, stage: PaymentSellerStage, *, deposit: bool, authority: dict | None = None,
    start: datetime | None = None, delivery_deadline_seconds: int | None = None,
    listing_pool: str | None = "pool-test", unbound: bool = False,
):
    """``start`` is the Agreement start, by default the acceptance instant; an
    earlier start is also when the deal was accepted, which settles late.
    ``listing_pool`` is the pool the listing's binding names, ``None`` for a
    binding naming its resource and no pool; ``unbound`` removes the binding
    once the negotiation is accepted, as a listing written before bindings
    existed has none."""
    accepted = datetime.now(timezone.utc)
    if start is not None and start < accepted:
        accepted = start
    now = accepted.isoformat().replace("+00:00", "Z")
    start_utc = start.isoformat().replace("+00:00", "Z") if start is not None else now
    provision = make_vm_provision_terms(
        duration_seconds=3600, ssh_public_key="ssh-ed25519 test"
    ).model_dump(mode="json")
    agreement = Agreement(
        negotiation_id=NEGOTIATION,
        listing_id=LISTING,
        listing_hash="0" * 64,
        buyer=BUYER.identity.model_dump(mode="json"),
        seller=SELLER.identity.model_dump(mode="json"),
        settlement=_option(
            deposit=deposit, authority=authority, delivery_deadline_seconds=delivery_deadline_seconds,
        ),
        settlement_params={"payer_account": PAYER},
        amount=100,
        asset="USD/2",
        duration_seconds=3600,
        start_utc=start_utc,
        accepted_at=now,
        provision_terms=provision,
    )
    raw = agreement.model_dump_json(exclude_none=True).encode()
    data = stage.settlement_data(json.loads(raw))
    binding = prepare_vm_listing_binding(
        listing_id=LISTING,
        candidate={
            "capacity_backing": "backed",
            "site_id": "site-test",
            **({"pool_id": listing_pool} if listing_pool is not None else {}),
            "resource_id": "resource-test",
            "listing_shape": {"gpu": {"count": 1, "model": "H200"}},
        },
    )
    await db.upsert_listing_with_binding(
        binding=binding,
        status="open",
        created_at=now,
        updated_at=now,
        listing_resource={
            "gpu_model": "H200",
            "gpu_count": 1,
            "sla": 99.0,
            "region": "test-region",
            "offering_mode": "vm",
            "pool_id": "pool-test",
            "resource_id": "resource-test",
        },
        fulfillment_resource=None,
        max_duration_seconds=3600,
        storefront_url="http://test",
        seller_principal=SELLER.identity,
    )
    await db.create_negotiation_thread(
        negotiation_id=NEGOTIATION,
        our_listing_id=LISTING,
        their_listing_id="",
        our_agent_id="seller",
        their_agent_id="buyer",
        buyer_principal=BUYER.identity,
        seller_principal=SELLER.identity,
        owner_id="seller",
        requested_duration_seconds=3600,
        provision_terms=provision,
        binding=StorefrontThreadBinding(
            negotiation_id=NEGOTIATION,
            listing_id=LISTING,
            site_id="site-test",
            binding=binding.binding,
        ),
    )
    await db.commit_agreed_terms(
        negotiation_id=NEGOTIATION,
        negotiated_scalar=100,
        agreed_duration_seconds=3600,
        agreement_bytes=raw,
        accepted_at=now,
        agreed_start_utc=start_utc,
        settlement_data=data.to_wire(),
    )
    await db.update_negotiation_thread_terminal(
        negotiation_id=NEGOTIATION, terminal_state="success"
    )
    if unbound:
        with sqlite3.connect(db.db_path) as conn:
            conn.execute("DELETE FROM storefront_listing_bindings WHERE listing_id=?", (LISTING,))
    return data


def _client(signer, role, transport):
    return StorefrontClient(
        "http://test",
        signer=signer,
        caller_role=role,
        expected_publishers=TrustedIdentitySet(identities=(SELLER.identity,)),
        transport=transport,
    )


class Harness(SimpleNamespace):
    async def settle(self):
        return await self.buyer.settle_agreement(NEGOTIATION)

    async def refund(self):
        return await self.seller.refund_settlement(NEGOTIATION)

    async def delivered(self):
        task = self.coordinator.tasks.get(NEGOTIATION)
        if task is not None:
            await task

    def serve(self, signer=SERVICE, data: PaymentSettlementData | None = None):
        mandate = (data or self.data).mandate
        self.payments.serve(build_signed_receipt(signer=signer, mandate=mandate))


async def _harness(
    tmp_path, *, deposit=False, actions=("emit_event",), authority=None, disputes=None,
    mediation_transport=None, payments=None, physical=None, start=None,
    delivery_deadline_seconds=None, listing_pool="pool-test", unbound=False, pool_bound=None,
):
    """``authority`` replaces the Agreement's dispute authority, ``disputes`` is
    the storefront's dispute configuration document, ``mediation_transport``
    the network under every mediation client, ``physical`` builds the end
    service's physical end from the database and the harness's delivery, the
    delivery itself by default, ``start`` is the Agreement's start, as
    ``_seed`` takes it, and ``delivery_deadline_seconds`` is the delivery
    deadline the accepted option carries, none by default. ``listing_pool``
    and ``unbound`` shape the listing's binding as ``_seed`` takes them, and
    ``pool_bound`` is the lifecycle's pool-bound reader, none by default."""
    delivery = Delivery()
    domain = replace(
        build_vm_storefront_domain(),
        fulfillment=ImmutableFulfillmentCapability(fulfill=delivery),
    )
    registry = build_vm_storefront_registry(domain)
    migrate_storefront_database(tmp_path / "storefront.db")
    db = SQLiteClient(str(tmp_path / "storefront.db"), registry=registry)
    payments = payments or FakePaymentsClient()
    stage = PaymentSellerStage(_config(), client_for_owner=payments)
    data = await _seed(
        db, stage, deposit=deposit, authority=authority, start=start,
        delivery_deadline_seconds=delivery_deadline_seconds, listing_pool=listing_pool, unbound=unbound,
    )
    coordinator = VmPaymentsCoordinator(domain=domain, db=db, stage=stage)
    lifecycle = VmDealLifecycle(
        db, SELLER, coordinator, RegistryDisputePolicy.from_document(disputes or {}),
        mediation_transport=mediation_transport,
        physical=physical(db, delivery) if physical is not None else delivery,
        pool_bound=pool_bound,
    )
    coordinator.lifecycle = lifecycle
    _container.resolved_sqlite_client = db
    _container.resolved_domain_registry = registry
    _container.resolved_marketplace_signer = SELLER
    _container.resolved_settlement_composition = SimpleNamespace(
        payments_coordinator=coordinator,
        seller_stages=domain.settlement.seller_stages,
        local_principal=SELLER.identity,
        arkhai_payments_stage=stage,
        lifecycle=lifecycle,
    )
    app = FastAPI()
    app.include_router(router)
    app.include_router(settlements_router)
    app.include_router(create_lifecycle_router(lifecycle.routes, core=admission.core))
    app = admission.install_admission(app)
    transport = httpx.ASGITransport(app=app)
    return Harness(
        db=db,
        payments=payments,
        data=data,
        delivery=delivery,
        coordinator=coordinator,
        lifecycle=lifecycle,
        actions=list(actions),
        transport=transport,
        buyer=_client(BUYER, "buyer", transport),
        seller=_client(SELLER, "seller", transport),
        administrator=_client(SELLER, "admin", transport),
    )


@pytest_asyncio.fixture
async def make(tmp_path):
    made = []

    async def build(**kwargs):
        harness = await _harness(tmp_path, **kwargs)
        made.append(harness)
        overrides = settings_overrides(**{"fulfillment.failure_policy.actions": harness.actions})
        overrides.__enter__()
        harness.overrides = overrides
        # The storefront's own seller principal is the harness's administrator.
        administrators = patch.object(
            admission,
            "administrator_configs",
            lambda: {"payment-admin": TrustedIdentitySet(identities=(SELLER.identity,))},
        )
        administrators.start()
        harness.administrators = administrators
        admission.initialize_administrator_identities(harness.db.db_path)
        return harness

    yield build
    for harness in made:
        await harness.coordinator.stop()
        await harness.buyer.close()
        await harness.seller.close()
        await harness.administrator.close()
        await harness.lifecycle.close()
        harness.overrides.__exit__(None, None, None)
        harness.administrators.stop()
    _container.resolved_sqlite_client = None
    _container.resolved_domain_registry = None
    _container.resolved_marketplace_signer = None
    _container.resolved_settlement_composition = None


async def _status_code(call) -> int:
    with pytest.raises(StorefrontClientError) as exc:
        await call()
    return exc.value.status_code


@pytest.mark.asyncio
async def test_settlement_is_pending_until_a_verified_receipt_then_delivers_once(make):
    h = await make()
    with sqlite3.connect(h.db.db_path) as conn:
        conn.execute(
            "UPDATE negotiation_threads SET negotiated_scalar = ? WHERE negotiation_id = ?",
            ("10000", NEGOTIATION),
        )
    pending = await h.settle()
    assert pending.pending and pending.retryable
    assert pending.settlement_ref == h.data.transaction_id
    assert pending.escrow_uid == NEGOTIATION
    assert h.delivery.starts == []

    # Delivery is held once it starts until the in-flight answer has been
    # read: the coordinator reads the delivery's state after starting it, so a
    # delivery free to finish first would answer ``ready``.
    h.delivery.started, h.delivery.release = asyncio.Event(), asyncio.Event()
    h.serve()
    try:
        started = await h.settle()
        await asyncio.wait_for(h.delivery.started.wait(), timeout=5)
        assert started.status == "provisioning"
    finally:
        h.delivery.release.set()
    await h.delivered()
    repeated = await h.settle()
    assert repeated.status == "ready"
    assert h.delivery.starts == [NEGOTIATION]
    page = await h.administrator.authenticated_request(
        "GET", "/api/v1/admin/lifecycle", role="admin", operation="lifecycle_list"
    )
    assert [deal["negotiation_id"] for deal in page["deals"]] == [NEGOTIATION]
    assert page["deals"][0]["commitment_ref"] == h.data.transaction_id


@pytest.mark.asyncio
async def test_an_impostor_receipt_is_refused_without_delivery_or_state(make):
    h = await make()
    h.serve(signer=IMPOSTOR)
    assert await _status_code(h.settle) == 409
    assert h.delivery.starts == []
    assert await h.db.load_vm_settlement_evidence(negotiation_id=NEGOTIATION) is None


@pytest.mark.asyncio
async def test_a_receipt_for_another_mandate_is_refused(make):
    h = await make()
    other_terms = json.loads(
        (await h.db.load_negotiation_thread_row(negotiation_id=NEGOTIATION))["agreement_bytes"]
    )
    other_terms["amount"] = "999"
    h.serve(data=PaymentSettlementData.for_agreement(other_terms, _config()))
    assert await _status_code(h.settle) == 409
    assert h.delivery.starts == []


@pytest.mark.asyncio
async def test_an_unreachable_payments_service_is_retryable(make):
    h = await make()
    h.payments.unavailable = True
    assert await _status_code(h.settle) == 503
    assert h.delivery.starts == []


@pytest.mark.asyncio
async def test_an_advertised_deposit_happens_before_delivery(make):
    h = await make(deposit=True)
    h.serve()
    h.payments.attach_unavailable = True
    assert await _status_code(h.settle) == 503
    assert h.delivery.starts == []

    h.payments.attach_unavailable = False
    await h.settle()
    await h.delivered()
    assert len(h.payments.attachments) == 1
    assert h.delivery.starts == [NEGOTIATION]


@pytest.mark.asyncio
async def test_a_refund_before_delivery_blocks_later_settlement(make):
    h = await make()
    h.serve()
    refunded = await h.refund()
    assert refunded.status == "refunded"
    assert refunded.settlement_ref == h.data.transaction_id
    assert (await h.settle()).status == "refunded"
    assert h.delivery.starts == []


@pytest.mark.asyncio
async def test_a_repeated_refund_reverses_once(make):
    h = await make()
    h.serve()
    await h.refund()
    await h.refund()
    assert h.payments.count("reverse") == 1


@pytest.mark.asyncio
async def test_refund_outcomes_without_held_funds_are_conflicts(make):
    h = await make()
    assert await _status_code(h.refund) == 409
    h.serve()
    h.payments.reverse_error = "hold_matured"
    assert await _status_code(h.refund) == 409


@pytest.mark.asyncio
async def test_a_mechanism_whose_entry_has_no_refund_is_a_conflict(make):
    """The route refunds through the accepted Agreement's seller entry; an
    Alkahest deal refunds through its own listing refund instead."""
    import sqlite3

    h = await make()
    h.serve()
    thread = await h.db.load_negotiation_thread_row(negotiation_id=NEGOTIATION)
    agreement = json.loads(thread["agreement_bytes"])
    agreement["settlement"]["settlement"]["schema"] = "alkahest.v1"
    with sqlite3.connect(h.db.db_path) as conn:
        conn.execute(
            "UPDATE negotiation_threads SET agreement_bytes=? WHERE negotiation_id=?",
            (json.dumps(agreement).encode(), NEGOTIATION),
        )
    assert await _status_code(h.refund) == 409
    assert h.payments.count("reverse") == 0


@pytest.mark.asyncio
async def test_a_buyer_cannot_refund(make):
    h = await make()
    h.serve()
    buyer_as_seller = StorefrontClient(
        "http://test",
        signer=BUYER,
        caller_role="seller",
        expected_publishers=TrustedIdentitySet(identities=(SELLER.identity, BUYER.identity)),
        transport=h.transport,
    )
    try:
        with pytest.raises(StorefrontClientError):
            await buyer_as_seller.refund_settlement(NEGOTIATION)
    finally:
        await buyer_as_seller.close()
    assert h.payments.count("reverse") == 0


@pytest.mark.asyncio
async def test_the_refund_failure_action_reverses_a_failed_payment_deal(make):
    h = await make(actions=("emit_event", "refund"))
    h.delivery.fail = True
    h.serve()
    await h.settle()
    await h.delivered()
    assert h.payments.count("reverse") == 1
    # The refund lives on the evidence; the provisioning task's own failed
    # write is recorded on the delivery beside it.
    evidence = await h.db.load_vm_settlement_evidence(negotiation_id=NEGOTIATION)
    assert evidence.status == "refunded"
    delivery = await h.db.load_vm_delivery(negotiation_id=NEGOTIATION)
    assert delivery["status"] == "ended"
    assert h.lifecycle.seller.delivery_read(NEGOTIATION).delivery.recorded_end.cause == "settlement_refunded"


@pytest.mark.asyncio
async def test_an_available_deal_whose_continuation_is_pending_stays_open(make):
    """Available with its continuation pending is fulfilled to the hook but not
    finished: the delivery stays open for the resume pass to converge."""
    h = await make()
    h.delivery.available = True
    h.serve()
    await h.settle()
    await h.delivered()
    assert (await h.db.load_vm_delivery(negotiation_id=NEGOTIATION))["status"] == "provisioning"


@pytest.mark.asyncio
async def test_without_the_refund_action_a_failed_deal_keeps_its_payment(make):
    h = await make()
    h.delivery.fail = True
    h.serve()
    await h.settle()
    await h.delivered()
    assert h.payments.count("reverse") == 0
    assert (await h.db.load_vm_delivery(negotiation_id=NEGOTIATION))["status"] == "failed"
    evidence = await h.db.load_vm_settlement_evidence(negotiation_id=NEGOTIATION)
    assert evidence.status == "verified"


# --- Accepted deals outlive configuration changes -----------------------------


def _replace_stage(h, config: ArkhaiPaymentsConfig) -> None:
    stage = servicing_stage(config, client_for_owner=h.payments)
    h.coordinator.stage = stage
    _container.resolved_settlement_composition.arkhai_payments_stage = stage


@pytest.mark.asyncio
async def test_an_accepted_deal_settles_after_fee_and_dispute_policy_change(make):
    h = await make()
    _replace_stage(h, _config(fee_bps=0))
    h.serve()
    started = await h.settle()
    assert started.settlement_ref == h.data.transaction_id
    await h.delivered()
    assert h.delivery.starts == [NEGOTIATION]


@pytest.mark.asyncio
async def test_an_accepted_deal_settles_and_refunds_after_payments_is_disabled(make):
    h = await make()
    _replace_stage(h, _config(enabled=False))
    h.serve()
    await h.settle()
    await h.delivered()
    assert h.delivery.starts == [NEGOTIATION]
    assert (await h.refund()).status == "refunded"


# --- Refund and delivery start are totally ordered ----------------------------


@pytest.mark.asyncio
async def test_a_refund_recorded_before_delivery_start_stops_delivery(make):
    h = await make()
    insert = h.db.insert_vm_delivery

    async def refund_intent_first(**kwargs):
        # Another process records refund intent after the receipt is verified
        # and before this one starts delivery.
        await h.db.record_vm_refund_intent(negotiation_id=NEGOTIATION)
        return await insert(**kwargs)

    h.db.insert_vm_delivery = refund_intent_first
    h.serve()
    assert (await h.settle()).status == "refunded"
    await h.delivered()
    assert h.delivery.starts == []
    assert h.payments.count("reverse") == 1
    evidence = await h.db.load_vm_settlement_evidence(negotiation_id=NEGOTIATION)
    assert evidence.status == "refunded"
    assert await h.db.load_vm_delivery(negotiation_id=NEGOTIATION) is None


@pytest.mark.asyncio
async def test_a_refund_after_delivery_start_records_both(make):
    h = await make()
    h.delivery.started, h.delivery.release = asyncio.Event(), asyncio.Event()
    h.serve()
    await h.settle()
    await h.delivery.started.wait()
    assert (await h.refund()).status == "refunded"
    h.delivery.release.set()
    await h.delivered()
    assert h.delivery.starts == [NEGOTIATION]
    evidence = await h.db.load_vm_settlement_evidence(negotiation_id=NEGOTIATION)
    assert evidence.status == "refunded"
    delivery = await h.db.load_vm_delivery(negotiation_id=NEGOTIATION)
    assert delivery["status"] == "ended"
    assert delivery["connection_details"] is None
    view = h.lifecycle.seller.delivery_read(NEGOTIATION).delivery
    assert view.recorded_end.cause == "settlement_refunded"
    assert view.progress == "tearing_down"


@pytest.mark.asyncio
async def test_an_interrupted_refund_completes_on_the_next_call(make):
    h = await make()
    h.serve()
    # State left by a crash after the service reversed but before the local write.
    thread = await h.db.load_negotiation_thread_row(negotiation_id=NEGOTIATION)
    entry = h.coordinator.domain.settlement.seller_stages["arkhai.payments.v1"]
    await h.db.save_vm_settlement_evidence(
        entry.verified_evidence(
            raw=thread["agreement_bytes"],
            order=await h.db.load_listing(listing_id=LISTING),
            receipt=build_signed_receipt(signer=SERVICE, mandate=h.data.mandate),
            data=h.data,
        )
    )
    await h.db.record_vm_refund_intent(negotiation_id=NEGOTIATION)
    h.payments.reversed = True
    h.payments.reverse_error = "hold_not_reversible"
    assert (await h.refund()).status == "refunded"
    evidence = await h.db.load_vm_settlement_evidence(negotiation_id=NEGOTIATION)
    assert evidence.status == "refunded"


@pytest.mark.asyncio
async def test_an_operator_fault_is_a_server_error_not_a_retryable_outage(make):
    h = await make()
    h.payments.read_error = (401, "authentication_required")
    assert await _status_code(h.settle) == 500
    assert h.delivery.starts == []


async def _restart(h, tmp_path, *, approved: bool):
    """A fresh storefront over the same SQLite file, as after a process restart."""
    await h.coordinator.stop()
    delivery = Delivery()
    domain = replace(
        build_vm_storefront_domain(),
        fulfillment=ImmutableFulfillmentCapability(fulfill=delivery),
    )
    registry = build_vm_storefront_registry(domain)
    db = SQLiteClient(str(tmp_path / "storefront.db"), registry=registry)
    payments = FakePaymentsClient()
    if approved:
        payments.serve(build_signed_receipt(signer=SERVICE, mandate=h.data.mandate))
    stage = PaymentSellerStage(_config(), client_for_owner=payments)
    coordinator = VmPaymentsCoordinator(domain=domain, db=db, stage=stage)
    _container.resolved_sqlite_client = db
    _container.resolved_domain_registry = registry
    _container.resolved_settlement_composition = SimpleNamespace(
        payments_coordinator=coordinator,
        seller_stages=domain.settlement.seller_stages,
        local_principal=SELLER.identity,
        arkhai_payments_stage=stage,
    )
    h.coordinator = coordinator
    return SimpleNamespace(db=db, delivery=delivery, coordinator=coordinator)


@pytest.mark.asyncio
async def test_an_approved_payment_converges_after_restart_without_the_buyer(make, tmp_path):
    """The buyer approved, never settled, and the storefront restarted: the seller delivers."""
    h = await make()
    restarted = await _restart(h, tmp_path, approved=True)

    # What the payment-reconciliation loop runs each cycle; no buyer request is made.
    await payment_reconciliation_step()
    task = restarted.coordinator.tasks.get(NEGOTIATION)
    assert task is not None
    await task

    assert restarted.delivery.starts == [NEGOTIATION]
    evidence = await restarted.db.load_vm_settlement_evidence(negotiation_id=NEGOTIATION)
    assert evidence.status == "verified"
    assert evidence.evidence["source"]["receipt"]
    delivery = await restarted.db.load_vm_delivery(negotiation_id=NEGOTIATION)
    assert delivery["status"] == "ready"

    # A later pass finds nothing left to do.
    await payment_reconciliation_step()
    assert restarted.delivery.starts == [NEGOTIATION]


@pytest.mark.asyncio
async def test_reconciliation_leaves_an_unapproved_payment_pending(make, tmp_path):
    h = await make()
    restarted = await _restart(h, tmp_path, approved=False)

    await payment_reconciliation_step()

    assert restarted.delivery.starts == []
    assert await restarted.db.load_vm_delivery(negotiation_id=NEGOTIATION) is None
    evidence = await restarted.db.load_vm_settlement_evidence(negotiation_id=NEGOTIATION)
    assert evidence.status == "pending"


def _complete(db_path: str, negotiation_id: str) -> None:
    """Record a payment deal as verified and delivered, as settlement leaves it."""
    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO vm_settlement_evidence VALUES (?, 'arkhai.payments.v1', ?, ?, 'verified', '{}')",
            (negotiation_id, "0" * 64, f"ref-{negotiation_id}"),
        )
        conn.execute(
            "INSERT INTO vm_delivery_records (negotiation_id, status, created_at, updated_at) "
            "VALUES (?, 'ready', '2000-01-01T00:00:00', '2000-01-01T00:00:00')",
            (negotiation_id,),
        )
        conn.commit()
    finally:
        conn.close()


def _clone_row(db_path: str, table: str, source: str, new_id: str, **columns) -> None:
    """Copy one negotiation-keyed row under a new negotiation ID, overriding columns."""
    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("DROP TABLE IF EXISTS temp.clone")
        conn.execute(f"CREATE TEMP TABLE clone AS SELECT * FROM {table} WHERE negotiation_id = ?", (source,))
        assignments = ", ".join(f"{name} = ?" for name in ("negotiation_id", *columns))
        conn.execute(f"UPDATE clone SET {assignments}", (new_id, *columns.values()))
        conn.execute(f"INSERT INTO {table} SELECT * FROM clone")
        conn.commit()
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_completed_deals_never_crowd_out_an_unsettled_one(make):
    """More completed payment deals than the pass limit still leave room for the stranded one."""
    h = await make()
    for index in range(3):
        completed = f"completed-{index}"
        _clone_row(
            h.db.db_path, "negotiation_threads", NEGOTIATION, completed,
            created_at=f"2000-01-01T00:00:0{index}",
        )
        _complete(h.db.db_path, completed)
    h.serve()

    done = await h.coordinator.reconcile_once(limit=1)

    assert (done.attempted, done.failed) == (1, 0)
    await h.delivered()
    assert h.delivery.starts == [NEGOTIATION]


@pytest.mark.asyncio
async def test_a_malformed_agreement_never_stops_reconciliation(make):
    """One corrupt accepted thread is skipped; the stranded deal still converges."""
    h = await make()
    _clone_row(
        h.db.db_path, "negotiation_threads", NEGOTIATION, "corrupt",
        created_at="2000-01-01T00:00:00", agreement_bytes=b"{not json",
    )
    h.serve()

    done = await h.coordinator.reconcile_once(limit=1)

    assert (done.attempted, done.failed) == (1, 0)
    await h.delivered()
    assert h.delivery.starts == [NEGOTIATION]


def _servicing_snapshot(h) -> dict:
    """The deal's state, but the replay table, whose rows a retry touches, and
    the stage log, which records each request."""
    with sqlite3.connect(h.db.db_path) as conn:
        return sqlite_snapshot(conn, exclude={REPLAY_TABLE, "stage_events"})


@pytest.mark.asyncio
async def test_a_settle_retried_after_its_deal_moved_on_changes_nothing(make):
    """The settle's double-dispatch case: retried after the receipt arrived and
    another settle started delivery, its exact retry starts nothing more and is
    answered as a settle is answered now."""
    h = await make()

    async def later_write():
        h.serve()
        await h.settle()
        await h.delivered()

    async def settle(request_id):
        return (await h.buyer.settle_agreement(NEGOTIATION, request_id=request_id)).status

    await run_double_dispatch(
        DoubleDispatchCase(
            operation="settle_escrow",
            request=lambda: settle("settle-once"),
            later_write=later_write,
            exact_retry=lambda: settle("settle-once"),
            current_answer=lambda: settle(None),
        ),
        snapshot=lambda: _servicing_snapshot(h),
    )
    assert h.delivery.starts == [NEGOTIATION]


@pytest.mark.asyncio
async def test_a_refund_retried_after_a_later_settle_changes_nothing(make):
    """The refund's double-dispatch case: a refunded deal is answered first, so
    its exact retry after a later settle reverses nothing more."""
    h = await make()
    h.serve()

    async def refund(request_id):
        return (await h.seller.refund_settlement(NEGOTIATION, request_id=request_id)).status

    await run_double_dispatch(
        DoubleDispatchCase(
            operation="refund_settlement",
            request=lambda: refund("refund-once"),
            later_write=h.settle,
            exact_retry=lambda: refund("refund-once"),
            current_answer=lambda: refund(None),
        ),
        snapshot=lambda: _servicing_snapshot(h),
    )
    assert h.payments.count("reverse") == 1


# --- A paid-term deal is returned only by the dispute authority ----------------


def _mark_paid_term(path, negotiation_id) -> None:
    """Write a paid term straight onto the registered deal's delivery record."""
    with transaction(path) as conn:
        (raw,) = conn.execute(
            "SELECT record FROM servicing_delivery WHERE negotiation_id=?", (negotiation_id,),
        ).fetchone()
        record = {**json.loads(raw), "paid_term": {
            "mode": "verified_delivery", "readiness_seconds": 300, "duration_seconds": 3600,
        }}
        conn.execute(
            "UPDATE servicing_delivery SET record=? WHERE negotiation_id=?",
            (json.dumps(record), negotiation_id),
        )


@pytest.mark.asyncio
async def test_a_seller_refund_of_a_paid_term_deal_is_refused_without_a_reversal(make):
    h = await make()
    h.serve()
    await h.settle()
    await h.delivered()
    _mark_paid_term(h.db.db_path, NEGOTIATION)

    assert await _status_code(h.refund) == 409
    assert h.payments.count("reverse") == 0
    evidence = await h.db.load_vm_settlement_evidence(negotiation_id=NEGOTIATION)
    assert evidence.status == "verified"


@pytest.mark.asyncio
async def test_the_refund_action_leaves_a_failed_paid_term_deal_to_its_delivery_end_filing(make):
    h = await make(actions=("release_capacity", "emit_event", "refund"))
    h.delivery.fail = True
    h.delivery.started, h.delivery.release = asyncio.Event(), asyncio.Event()
    h.serve()
    try:
        await h.settle()
        await asyncio.wait_for(h.delivery.started.wait(), timeout=5)
        _mark_paid_term(h.db.db_path, NEGOTIATION)
    finally:
        h.delivery.release.set()
    await h.delivered()

    assert await h.coordinator.refund_before_delivery(NEGOTIATION) == {
        "action": "refund", "status": "skipped", "reason": "paid_term",
    }
    assert h.payments.count("reverse") == 0
    evidence = await h.db.load_vm_settlement_evidence(negotiation_id=NEGOTIATION)
    assert evidence.status == "verified"
    with transaction(h.db.db_path) as conn:
        filings = [intent for intent in EndSession(conn).intents(NEGOTIATION) if intent.kind == "filing"]
    assert len(filings) == 1
