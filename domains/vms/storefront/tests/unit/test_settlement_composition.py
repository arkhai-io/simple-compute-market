from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from arkhai_vms import make_vm_provision_terms
from core_storefront.domain_lifecycle import StorefrontSettlementFulfillmentInput
from core_storefront.domain_registry import (
    StorefrontDomainBindingError,
    StorefrontListingBinding,
    StorefrontThreadBinding,
    build_storefront_derivation_key,
)
from market_core import SettlementStageTable
from market_core.schemas import Agreement, SettlementOption, derive_settlement_option_id
from market_identity import Ed25519Signer
from market_settlement_runtime import PreparedSettlement, derive_obligation_ref

from market_storefront.domain_runtime import (
    build_vm_storefront_domain,
    build_vm_storefront_registry,
)
from market_storefront.settlement_composition import (
    VmProjectionContext,
    build_storefront_settlement_registry,
    build_vm_settlement_composition,
    fulfill_vm_settlement,
    persist_vm_settlement_outcome,
    prepare_vm_settlement,
    reserve_vm_settlement_start,
    serialize_settlement_job,
)
from market_storefront.settlement_stages import vm_seller_stages
from market_storefront.utils.migrations import migrate_storefront_database
from market_storefront.utils.sqlite_client import SQLiteClient
from tests._settings_overrides import replaced_setting
from tests.fulfillment_fixtures import vm_delivery_evidence, seed_delivery_admission

_BUYER_SIGNER = Ed25519Signer(b"\x31" * 32)
_SELLER_SIGNER = Ed25519Signer(b"\x32" * 32)
_BUYER = _BUYER_SIGNER.identity
_SELLER = _SELLER_SIGNER.identity
_ACCEPTED_PROVISION = make_vm_provision_terms(
    duration_seconds=3600,
    ssh_public_key="ssh-ed25519 accepted",
).model_dump(mode="json")


def _obligation(index: int = 0) -> dict:
    return {
        "mechanism": "alkahest.v1",
        "payer": "buyer",
        "claimant": "seller",
        "payer_principal": _BUYER.model_dump(mode="json"),
        "claimant_principal": _SELLER.model_dump(mode="json"),
        "expiration_unix": 1_900_000_000 + index,
        "params": {
            "chain_name": "anvil",
            "escrow_contract": "0x" + f"{index + 1:02x}" * 20,
            "obligation_data": {"amount": index + 1},
        },
    }


async def _persist_accepted_negotiation(
    db: SQLiteClient,
    *,
    negotiation_id: str,
    listing_id: str,
    proposal: dict | None,
    obligations: list[dict] | None = None,
) -> StorefrontThreadBinding:
    """An accepted VM negotiation, committing a plan of ``obligations`` if given."""
    registration = db.domain_registry.resolve_mode("vm")
    timestamp = datetime.now().isoformat()
    pool_id = f"pool-{listing_id}"
    listing_binding = StorefrontListingBinding.from_source_envelope(
        listing_id=listing_id,
        site_id="site-1",
        pool_id=pool_id,
        binding=registration.binding,
        derivation_key=build_storefront_derivation_key(
            site_id="site-1",
            offering_mode=registration.offering_mode,
            binding=registration.binding,
            source_identity={"pool_id": pool_id},
        ),
        source_envelope={
            "kind": "vm.test-listing-source.v1",
            "schema_version": 1,
            "payload": {"pool_id": pool_id},
        },
        last_reconciled_at=timestamp,
        capacity_backing="backed",
    )
    await db.upsert_listing_with_binding(
        binding=listing_binding,
        status="open",
        created_at=timestamp,
        updated_at=timestamp,
        listing_resource={
            "resource_id": f"resource-{listing_id}",
            "gpu_model": "H200",
            "gpu_count": 1,
            "sla": 99.9,
            "region": "California, US",
            "offering_mode": "vm",
        },
        fulfillment_resource=None,
        max_duration_seconds=3600,
        storefront_url="http://storefront.test",
        seller_principal=_SELLER,
    )
    thread_binding = StorefrontThreadBinding(
        negotiation_id=negotiation_id,
        listing_id=listing_id,
        site_id=listing_binding.site_id,
        binding=listing_binding.binding,
    )
    await db.create_negotiation_thread(
        negotiation_id=negotiation_id,
        our_listing_id=listing_id,
        their_listing_id=f"buyer-{listing_id}",
        our_agent_id="seller-agent",
        their_agent_id="buyer-agent",
        buyer_principal=_BUYER,
        seller_principal=_SELLER,
        owner_id="seller-agent",
        our_initial_price=42,
        requested_duration_seconds=3600,
        buyer_escrow_proposal=proposal,
        provision_terms=_ACCEPTED_PROVISION,
        binding=thread_binding,
    )
    params = {
        "accepted_escrow": {
            "chain_name": "anvil",
            "escrow_address": "0x" + "11" * 20,
            "literal_fields": {"token": "0x" + "22" * 20},
            "rates": [],
        }
    }
    option_body = {
        "price": {"asset": "0x" + "22" * 20, "rates": []},
        "settlement": {"schema": "alkahest.v1", **(params or {})},
    }
    option = SettlementOption(
        option_id=derive_settlement_option_id(**option_body), **option_body
    )
    agreement = Agreement(
        negotiation_id=negotiation_id,
        listing_id=listing_id,
        listing_hash="0" * 64,
        buyer=_BUYER.model_dump(mode="json"),
        seller=_SELLER.model_dump(mode="json"),
        settlement=option,
        amount=42,
        asset=option.price_asset,
        duration_seconds=3600,
        start_utc="2026-01-01T00:00:00Z",
        accepted_at="2026-01-01T00:00:00Z",
        provision_terms=_ACCEPTED_PROVISION,
    )
    await db.commit_agreed_terms(
        negotiation_id=negotiation_id,
        negotiated_scalar=42,
        agreed_duration_seconds=3600,
        agreement_bytes=agreement.model_dump_json(exclude_none=True).encode(),
        settlement_data={"accepted_escrow_proposal": proposal},
    )
    if obligations is not None:
        await db.commit_settlement_plan(
            negotiation_id=negotiation_id,
            settlement_plan={
                "obligations": obligations,
                "buyer_principal": _BUYER.model_dump(mode="json"),
                "seller_principal": _SELLER.model_dump(mode="json"),
                "service_terms": {},
            },
            buyer_principal=_BUYER,
            seller_principal=_SELLER,
        )
    await db.update_negotiation_thread_terminal(
        negotiation_id=negotiation_id,
        terminal_state="success",
    )
    return thread_binding


def _prepared(db: SQLiteClient, *, escrow_uid: str = "0xescrow") -> PreparedSettlement:
    seed_delivery_admission(db, commitment_ref=escrow_uid)
    obligation = _obligation()
    obligation_ref = derive_obligation_ref("neg-1", 0, obligation)
    return PreparedSettlement(
        agreement_ref="neg-1",
        obligations=(obligation,),
        selected_obligation_index=0,
        local_principal=_SELLER,
        mechanism_ref=escrow_uid,
        mechanism_receipt={"verified": True},
        fulfillment_input=StorefrontSettlementFulfillmentInput(
            buyer_principal=_BUYER,
            settlement_evidence=vm_delivery_evidence(
                negotiation_id="neg-1", settlement_ref=escrow_uid,
            ),
            thread_binding=StorefrontThreadBinding(
                negotiation_id="neg-1",
                listing_id="listing-1",
                site_id="site-1",
                binding=db.domain_registry.resolve_mode("vm").binding,
            ),
            domain_input={
                "provision": make_vm_provision_terms(
                    duration_seconds=3600,
                    ssh_public_key="ssh-ed25519 AAAA",
                ),
                "listing_id": "listing-1",
                "order": {"listing_id": "listing-1"},
            },
        ),
        projection_context=VmProjectionContext(
            sqlite_client=db,
            escrow_uid=escrow_uid,
            negotiation_id="neg-1",
            chain_name="anvil",
            escrow_address="0x" + "11" * 20,
            obligation_ref=obligation_ref,
            obligation_index=0,
        ),
    )


def _client(db_path, registry) -> SQLiteClient:
    migrate_storefront_database(db_path)
    return SQLiteClient(db_path=str(db_path), registry=registry)


@pytest.fixture
def db(tmp_path):
    return _client(
        tmp_path / "vm-settlement.db",
        build_vm_storefront_registry(build_vm_storefront_domain()),
    )


@pytest.mark.asyncio
async def test_prepare_pins_the_exact_verified_obligation(tmp_path, monkeypatch):
    proposal = {
        "chain_name": "anvil",
        "escrow_address": "0x" + "11" * 20,
        "fields": {"token": "0x" + "22" * 20},
        "expiration_unix": 1_900_000_000,
    }
    obligations = [_obligation(0), _obligation(1)]
    builds = []

    def build_plan(*, context, listing):
        builds.append((context, listing))
        raise AssertionError("settlement rebuilt the plan from the listing")

    domain = build_vm_storefront_domain()
    assert domain.settlement is not None
    domain = replace(
        domain,
        settlement=replace(
            domain.settlement, seller_stages=vm_seller_stages(build_plan)
        ),
    )
    db = _client(tmp_path / "injected-plan.db", build_vm_storefront_registry(domain))
    thread_binding = await _persist_accepted_negotiation(
        db,
        negotiation_id="neg-1",
        listing_id="listing-1",
        proposal=proposal,
        obligations=obligations,
    )
    committed = (await db.load_negotiation_thread_row(negotiation_id="neg-1"))[
        "settlement_plan"
    ]
    verify = AsyncMock(return_value=1)
    monkeypatch.setattr(
        "market_storefront.utils.escrow_verification.verify_escrow_against_plan",
        verify,
    )
    monkeypatch.setattr(
        "market_storefront.utils.config.CHAINS",
        {"anvil": SimpleNamespace(name="anvil")},
    )

    # A bare `object()` here would pass whatever it was given straight to a
    # mocked verifier, which is how a mechanism adapter reached a function
    # that needs the chain client. The stub resolves a chain client the way
    # the real adapter does, and the assertion below binds it.
    chain_client = object()
    mechanism_client = SimpleNamespace(chain_client=lambda chain: chain_client)

    prepared = await prepare_vm_settlement(
        domain=domain,
        escrow_uid="0xverified",
        negotiation_id="neg-1",
        local_principal=_SELLER,
        mechanism_client=mechanism_client,
        chain_name="anvil",
        request={"ssh_public_key": "ssh-ed25519 substituted"},
        sqlite_client=db,
    )

    assert prepared.selected_obligation_index == 1
    assert prepared.obligations == tuple(obligations)
    assert prepared.local_principal == _SELLER
    assert prepared.mechanism_ref == "0xverified"
    projection_context = prepared.projection_context
    assert projection_context.obligation_ref == derive_obligation_ref(
        "neg-1", 1, obligations[1]
    )
    assert projection_context.obligation_index == 1
    assert prepared.fulfillment_input.thread_binding == thread_binding
    # The plan committed at acceptance is verified and settled; nothing is
    # rebuilt from the listing as it now stands.
    assert builds == []
    verify.assert_awaited_once()
    assert verify.await_args.kwargs["settlement_plan"] == committed
    assert verify.await_args.kwargs["escrow_address"] == proposal["escrow_address"]
    assert verify.await_args.kwargs["alkahest_client"] is chain_client, (
        "escrow verification reads the chain through the alkahest client's "
        "escrow codecs; the mechanism adapter does not carry them"
    )
    assert (
        prepared.fulfillment_input.domain_input["provision"].ssh_public_key
        == "ssh-ed25519 accepted"
    )


@pytest.mark.asyncio
async def test_prepare_rejects_missing_accepted_proposal_without_fallback(db):
    await _persist_accepted_negotiation(
        db,
        negotiation_id="neg-1",
        listing_id="listing-1",
        proposal=None,
    )

    with pytest.raises(ValueError, match="no persisted accepted escrow proposal"):
        await prepare_vm_settlement(
            domain=db.domain_registry.resolve_mode("vm").contract,
            escrow_uid="0xverified",
            negotiation_id="neg-1",
            local_principal=_SELLER,
            mechanism_client=object(),
            chain_name="anvil",
            request={"ssh_public_key": "ssh-ed25519 AAAA"},
            sqlite_client=db,
        )


@pytest.mark.asyncio
async def test_prepare_requires_agreement_mechanism_before_verification(db, monkeypatch):
    await _persist_accepted_negotiation(
        db, negotiation_id="neg-1", listing_id="listing-1",
        proposal={"chain_name": "anvil", "escrow_address": "0x" + "11" * 20,
                  "expiration_unix": 1_900_000_000},
    )
    thread = await db.load_negotiation_thread_row(negotiation_id="neg-1")
    agreement = json.loads(thread["agreement_bytes"])
    agreement["settlement"] = None
    with sqlite3.connect(db.db_path) as conn:
        conn.execute("UPDATE negotiation_threads SET agreement_bytes=? WHERE negotiation_id='neg-1'",
                     (json.dumps(agreement).encode(),))
    verify = AsyncMock()
    monkeypatch.setattr("market_storefront.utils.escrow_verification.verify_escrow_against_plan", verify)
    with pytest.raises(ValueError, match="settlement_mechanism_required"):
        await prepare_vm_settlement(
            domain=db.domain_registry.resolve_mode("vm").contract,
            escrow_uid="0xverified", negotiation_id="neg-1", local_principal=_SELLER,
            mechanism_client=object(), chain_name="anvil", sqlite_client=db,
        )
    verify.assert_not_awaited()
    assert await db.load_vm_settlement_evidence(negotiation_id="neg-1") is None


@pytest.mark.asyncio
async def test_prepare_rejects_contract_outside_the_accepted_thread_binding(
    db,
):
    proposal = {
        "chain_name": "anvil",
        "escrow_address": "0x" + "11" * 20,
        "fields": {"token": "0x" + "22" * 20},
        "expiration_unix": 1_900_000_000,
    }
    await _persist_accepted_negotiation(
        db,
        negotiation_id="neg-1",
        listing_id="listing-1",
        proposal=proposal,
    )
    unregistered_domain = build_vm_storefront_domain()

    with pytest.raises(
        RuntimeError,
        match="contract disagrees with accepted binding",
    ):
        await prepare_vm_settlement(
            domain=unregistered_domain,
            escrow_uid="0xverified",
            negotiation_id="neg-1",
            local_principal=_SELLER,
            mechanism_client=object(),
            chain_name="anvil",
            sqlite_client=db,
        )


@pytest.mark.asyncio
async def test_reserve_persists_immutable_obligation_mapping_before_fulfillment(db):
    prepared = _prepared(db)
    assert await reserve_vm_settlement_start(prepared, "0xescrow", "neg-1") is None

    row = await db.load_escrow(escrow_uid="0xescrow")
    assert row["status"] == "provisioning"
    assert row["obligation_ref"] == prepared.projection_context.obligation_ref
    assert row["obligation_index"] == 0

    existing = await reserve_vm_settlement_start(prepared, "0xescrow", "neg-1")
    assert existing["obligation_ref"] == prepared.projection_context.obligation_ref

    conflicting = _prepared(db, escrow_uid="0xescrow")
    conflicting_context = VmProjectionContext(
        **{
            **conflicting.projection_context.__dict__,
            "obligation_ref": "different-obligation",
        }
    )
    conflicting = PreparedSettlement(
        **{
            **conflicting.__dict__,
            "projection_context": conflicting_context,
        }
    )
    with pytest.raises(ValueError, match="different obligation"):
        await reserve_vm_settlement_start(conflicting, "0xescrow", "neg-1")


@pytest.mark.asyncio
async def test_fulfillment_keeps_private_delivery_out_of_public_runtime_result(
    tmp_path,
):
    private_result = {
        "status": "fulfilled",
        "message": "Compute obligation fulfilled",
        "fulfillment_uid": "0xfulfillment",
        "connection_details": "ssh tenant@host",
        "tenant_credentials": {"password": "secret", "key_type": "ed25519"},
    }
    result = {
        "negotiation_id": "neg-1",
        "settlement_ref": "0xescrow",
        "site_id": "site-1",
        "state": "fulfilled",
        "fulfillment_id": "0xfulfillment",
        "domain_result": private_result,
    }
    fulfill = AsyncMock(return_value=result)
    domain = build_vm_storefront_domain()
    domain = replace(
        domain,
        fulfillment=replace(domain.fulfillment, fulfill=fulfill),
    )
    db = _client(
        tmp_path / "injected-fulfillment.db", build_vm_storefront_registry(domain)
    )
    await _persist_accepted_negotiation(
        db, negotiation_id="neg-1", listing_id="listing-1", proposal=None
    )
    prepared = _prepared(db)
    evidence = prepared.fulfillment_input.settlement_evidence
    prepared = replace(
        prepared,
        fulfillment_input=replace(
            prepared.fulfillment_input,
            settlement_evidence=replace(
                evidence,
                evidence={
                    **evidence.evidence,
                    "source": {
                        "obligation_ref": prepared.projection_context.obligation_ref
                    },
                },
            ),
        ),
    )
    await reserve_vm_settlement_start(prepared, "0xescrow", "neg-1")
    await db.update_vm_delivery(negotiation_id="neg-1", fulfillment_uid="0xfulfillment")

    outcome = await fulfill_vm_settlement(domain, prepared, sqlite_client=db)

    assert outcome.status == "fulfilled"
    assert outcome.fulfillment_ref == "0xfulfillment"
    assert "connection_details" not in outcome.public_result
    assert "tenant_credentials" not in outcome.public_result
    assert outcome.private_result == private_result
    assert fulfill.await_args.kwargs["context"].site_id == "site-1"


def test_composition_rejects_repository_domain_mismatch_before_registration(
    db,
    monkeypatch,
) -> None:
    registry_builder = Mock()
    monkeypatch.setattr(
        "market_storefront.settlement_composition.build_storefront_settlement_registry",
        registry_builder,
    )
    other_domain = build_vm_storefront_domain()

    with pytest.raises(
        StorefrontDomainBindingError,
        match="exact startup-owned object",
    ):
        build_vm_settlement_composition(
            domain=other_domain,
            sqlite_client=db,
            alkahest_clients={},
            marketplace_signer=_SELLER_SIGNER,
        )

    registry_builder.assert_not_called()


@pytest.mark.asyncio
async def test_a_release_model_the_domain_cannot_deliver_refuses_composition(tmp_path):
    """A domain cannot start while offering a model its stage cannot deliver."""
    base = build_vm_storefront_domain()
    stages = base.settlement.seller_stages
    restricted = SettlementStageTable(
        {
            **stages,
            "alkahest.v1": replace(stages["alkahest.v1"], release_models=frozenset({"recipient"})),
        }
    )
    domain = replace(base, settlement=replace(base.settlement, seller_stages=restricted))
    db = _client(tmp_path / "vm-settlement.db", build_vm_storefront_registry(domain))
    settlement = {
        "schema_version": 1,
        "priority": ["alkahest.v1"],
        "alkahest": {
            "enabled": True,
            "release_models": ["interruptible"],
            # A development address; never used on a public network.
            "interruptible_oracle_addresses": ["0x" + "cd" * 20],
        },
    }

    with (
        replaced_setting("settlement", settlement),
        pytest.raises(ValueError, match="cannot deliver"),
    ):
        build_vm_settlement_composition(
            domain=db.domain_registry.resolve_mode("vm").contract,
            sqlite_client=db,
            alkahest_clients={},
            marketplace_signer=_SELLER_SIGNER,
        )


def test_the_configured_rate_servicing_declaration_is_the_compositions(tmp_path):
    """The seller root's ``rate_servicing`` tables are the one declaration
    publication and acceptance read."""
    domain = build_vm_storefront_domain()
    db = _client(tmp_path / "vm-settlement.db", build_vm_storefront_registry(domain))
    settlement = {
        "schema_version": 1,
        "priority": [],
        "alkahest": {"enabled": False},
        # Development fixture: a disabled payments section still services
        # accepted deals, so it yields the seller stage.
        "arkhai_payments": {
            "enabled": False, "service_url": "http://127.0.0.1:9",
            "service_identity": _SELLER_SIGNER.identity.model_dump(mode="json"),
        },
        "rate_servicing": {"arkhai_payments": {"treatments": ["charged", "returned"]}},
    }

    with replaced_setting("settlement", settlement):
        composition = build_vm_settlement_composition(
            domain=db.domain_registry.resolve_mode("vm").contract,
            sqlite_client=db,
            alkahest_clients={},
            marketplace_signer=_SELLER_SIGNER,
        )

    assert composition.rate_servicing is composition.settlement_config.rate_servicing
    declared = composition.rate_servicing.select("arkhai.payments.v1")
    assert (declared.treatments, declared.setup) == (frozenset({"charged", "returned"}), False)
    # Materialization reads the same declaration, and the payments kit's preset
    # helper and timing projection are installed beside it.
    assert composition.arkhai_payments_stage is not None
    assert composition.arkhai_payments_stage.rate_servicing is composition.rate_servicing
    assert set(composition.rate_preset_helpers or {}) == {"arkhai.payments.v1"}
    assert set(composition.rate_term_projections or {}) == {"arkhai.payments.v1"}


def test_the_configured_penalty_multiple_is_the_compositions(tmp_path):
    domain = build_vm_storefront_domain()
    db = _client(tmp_path / "vm-settlement.db", build_vm_storefront_registry(domain))
    settlement = {"schema_version": 1, "priority": [], "alkahest": {"enabled": False}}

    with replaced_setting("settlement", settlement), replaced_setting(
        "pricing.default_premature_stop_penalty_periods", 6,
    ):
        composition = build_vm_settlement_composition(
            domain=db.domain_registry.resolve_mode("vm").contract,
            sqlite_client=db,
            alkahest_clients={},
            marketplace_signer=_SELLER_SIGNER,
        )

    assert composition.default_penalty_periods == 6


def test_the_pool_bound_reader_is_the_lifecycle_s_and_its_servicing_cycle_s(tmp_path):
    """The one reader the storefront composes is read at registration and by
    each servicing cycle."""
    domain = build_vm_storefront_domain()
    db = _client(tmp_path / "vm-settlement.db", build_vm_storefront_registry(domain))

    def reader(site_id: str, pool_id: str) -> int:
        return 900

    with replaced_setting("settlement", {"schema_version": 1, "priority": [], "alkahest": {"enabled": False}}):
        composition = build_vm_settlement_composition(
            domain=db.domain_registry.resolve_mode("vm").contract,
            sqlite_client=db,
            alkahest_clients={},
            marketplace_signer=_SELLER_SIGNER,
            pool_bound=reader,
        )

    assert composition.lifecycle.pool_bound is reader
    assert composition.lifecycle.servicing().pool_bound is reader


@pytest.mark.asyncio
async def test_persist_outcome_records_the_ready_projection_and_no_credential(db):
    prepared = _prepared(db)
    await reserve_vm_settlement_start(prepared, "0xescrow", "neg-1")
    from market_settlement_runtime import FulfillmentOutcome

    await persist_vm_settlement_outcome(
        prepared,
        FulfillmentOutcome(
            status="fulfilled",
            fulfillment_ref="0xfulfillment",
            private_result={
                "connection_details": "ssh tenant@host",
                "tenant_credentials": {"password": "secret"},
            },
        ),
    )

    row = await db.load_escrow(escrow_uid="0xescrow")
    assert row["status"] == "ready"
    assert row["fulfillment_uid"] == "0xfulfillment"
    assert row["connection_details"] == "ssh tenant@host"
    assert row["tenant_credentials"] is None
    assert (await db.load_vm_delivery(negotiation_id="neg-1"))["tenant_credentials"] is None


@pytest.mark.asyncio
async def test_a_deferred_fulfillment_leaves_the_escrow_open_for_the_resume_pass(
    tmp_path,
):
    """A VM that exists but whose lease or evidence step is pending is deferred:
    the outcome says so, and the escrow is neither ready nor failed."""
    deferred = {
        "negotiation_id": "neg-1",
        "settlement_ref": "0xescrow",
        "site_id": "site-1",
        "state": "deferred",
        "domain_result": {
            "status": "deferred",
            "message": "lease registration did not complete after provisioning: down",
        },
    }
    domain = build_vm_storefront_domain()
    domain = replace(
        domain,
        fulfillment=replace(domain.fulfillment, fulfill=AsyncMock(return_value=deferred)),
    )
    db = _client(
        tmp_path / "deferred-fulfillment.db", build_vm_storefront_registry(domain)
    )
    await _persist_accepted_negotiation(
        db, negotiation_id="neg-1", listing_id="listing-1", proposal=None
    )
    prepared = _prepared(db)
    await reserve_vm_settlement_start(prepared, "0xescrow", "neg-1")
    status_before = (await db.load_escrow(escrow_uid="0xescrow"))["status"]

    outcome = await fulfill_vm_settlement(domain, prepared, sqlite_client=db)
    await persist_vm_settlement_outcome(prepared, outcome)

    assert outcome.status == "deferred"
    assert "lease registration" in outcome.reason
    row = await db.load_escrow(escrow_uid="0xescrow")
    assert row["status"] == status_before
    assert row["status"] not in {"ready", "failed", "refunded"}


@pytest.mark.asyncio
async def test_an_available_deal_whose_claim_is_pending_is_deferred_not_fulfilled(tmp_path):
    """A VM made available whose Alkahest continuation has not completed has a
    running VM and no claim yet: the settlement is deferred to the resume
    pass, and neither the escrow nor the delivery is terminal."""
    available = {
        "negotiation_id": "neg-1",
        "settlement_ref": "0xescrow",
        "site_id": "site-1",
        "state": "fulfilled",
        "domain_result": {"outcome": "available", "message": "available", "fulfillment_uid": None},
    }
    domain = build_vm_storefront_domain()
    domain = replace(
        domain,
        fulfillment=replace(domain.fulfillment, fulfill=AsyncMock(return_value=available)),
    )
    db = _client(
        tmp_path / "available-fulfillment.db", build_vm_storefront_registry(domain)
    )
    await _persist_accepted_negotiation(
        db, negotiation_id="neg-1", listing_id="listing-1", proposal=None
    )
    prepared = _prepared(db)
    await reserve_vm_settlement_start(prepared, "0xescrow", "neg-1")
    status_before = (await db.load_escrow(escrow_uid="0xescrow"))["status"]

    outcome = await fulfill_vm_settlement(domain, prepared, sqlite_client=db)
    await persist_vm_settlement_outcome(prepared, outcome)

    assert outcome.status == "deferred"
    assert (await db.load_escrow(escrow_uid="0xescrow"))["status"] == status_before
    assert (await db.load_vm_delivery(negotiation_id="neg-1"))["status"] == "provisioning"


def test_serialize_keeps_physical_and_onchain_fulfillment_ids_distinct():
    serialized = serialize_settlement_job(
        {
            "escrow_uid": "0xe",
            "negotiation_id": "neg-1",
            "status": "ready",
            "fulfillment_uid": "0xonchain",
            "fulfillment_id": "physical-123",
            "connection_details": "ssh tenant@host",
            "tenant_credentials": json.dumps({"password": "secret"}),
            "created_at": "2026-04-23T00:00:00Z",
            "updated_at": "2026-04-23T00:00:00Z",
        }
    )

    assert serialized["fulfillment_id"] == "physical-123"
    assert serialized["fulfillment_uid"] == "0xonchain"
    # A stored credential is never projected; the settle routes read it live.
    assert "tenant_credentials" not in serialized
    assert "obligation_ref" not in serialized


def test_storefront_installs_every_mechanism_registration():
    registry = build_storefront_settlement_registry()

    assert [registration.mechanism_id for registration in registry.registrations] == [
        "alkahest.v1",
        "arkhai.payments.v1",
        "contact-exchange.v1",
    ]
