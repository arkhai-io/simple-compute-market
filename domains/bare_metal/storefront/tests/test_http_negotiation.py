from __future__ import annotations

import copy
import sqlite3
import time
import uuid
from dataclasses import replace
from datetime import datetime, timedelta

from custody_keysets import custody_store
from arkhai_bare_metal_storefront.domain_runtime import get_market_domain_contract
from arkhai_bare_metal_storefront.migrations import migrate_storefront_database
from arkhai_bare_metal_storefront.runtime import BareMetalStorefrontRuntime
from arkhai_bare_metal_storefront.settlement_composition import (
    BareMetalStorefrontSettlementComposition,
    build_bare_metal_settlement_registry,
)
from arkhai_bare_metal_storefront.server import (
    build_bare_metal_storefront_app,
    build_bare_metal_storefront_registry,
)
from arkhai_bare_metal_storefront.settlement import (
    BareMetalSettlementPlanError,
    build_bare_metal_settlement_plan,
)
from arkhai_bare_metal_storefront.site_clients import BareMetalSiteBinding
import httpx
import pytest
from fastapi.testclient import TestClient
from storefront_client import StorefrontClient, StorefrontClientError
from arkhai_bare_metal_storefront.sqlite_client import SQLiteClient
from market_alkahest.alkahest import encode_recipient_demand, get_recipient_arbiter
from market_alkahest.dev_chain import anvil_address_book_path
from market_contact_exchange import MECHANISM as CONTACT_MECHANISM
from market_core.schemas import (
    RateValue,
    SettlementOption,
    SettlementPrice,
    derive_settlement_option_id,
)
from market_deal_lifecycle.terms import (
    Adjudication, DisputeAuthority, EarlyTermination, Entitlement, LifecycleTerms, encode_terms,
)
from market_identity import (
    AuthenticatedResponse,
    Ed25519Signer,
    Eip191Signer,
    RequestEnvelope,
    TrustedIdentitySet,
    canonical_body_hash,
    sign_request,
    verify_response,
)
from market_resource_pools_contracts.backing import UNBACKED
from market_settlement_runtime.rate_servicing import RateServicing, RateServicingDeclaration

from arkhai_bare_metal.fixtures.listing import LISTING_HARDWARE
from settlement_compositions import ALKAHEST_SECTION, alkahest_composition
from held_loops import held_loop_controller
from recurring_world import (
    APPROVAL_WINDOW_SECONDS,
    DELIVERY_DEADLINE_SECONDS,
    MECHANISM as RECURRING_MECHANISM,
    PAYEE as RECURRING_PAYEE,
    PERIOD_SECONDS,
    recurring_world,
)
from source_sites import (
    SourceSite,
    SourceSites,
    listing_source_projection,
    source_projections,
)

def _app(runtime: BareMetalStorefrontRuntime):
    return build_bare_metal_storefront_app(
        registry=build_bare_metal_storefront_registry(domain=runtime.domain),
        runtime=runtime,
    )


PRIVATE_KEY = bytes.fromhex(
    "5de4111afa1a4b94908f83103eb1f1706367c2e68ca870fc3fb9a804cdab365a"
)
BUYER_SIGNER = Eip191Signer(PRIVATE_KEY)
BUYER = BUYER_SIGNER.identity.identifier
SELLER_SIGNER = Eip191Signer(bytes.fromhex("11" * 32))
ADMIN_SIGNER = Eip191Signer(bytes.fromhex("33" * 32))
ESCROW = "0x1111111111111111111111111111111111111111"
TOKEN = "0x2222222222222222222222222222222222222222"


def _headers(
    operation: str,
    resource_id: str,
    body: dict,
    *,
    method: str = "POST",
) -> dict[str, str]:
    timestamp = int(time.time())
    request_id = f"test-{uuid.uuid4().hex}"
    signed = sign_request(
        signer=BUYER_SIGNER,
        envelope=RequestEnvelope(
            role="buyer",
            principal=BUYER_SIGNER.identity,
            method=method,
            operation=operation,
            resource=resource_id,
            request_id=request_id,
            timestamp=timestamp,
            body_hash=canonical_body_hash(body),
        ),
    )
    return {
        "X-Market-Signature-Version": signed.protocol,
        "X-Market-Identity-Scheme": signed.principal.scheme.value,
        "X-Market-Identity-Identifier": signed.principal.identifier,
        "X-Market-Role": signed.role,
        "X-Market-Request-ID": signed.request_id,
        "X-Market-Timestamp": str(signed.timestamp),
        "X-Market-Signature": signed.proof.value,
    }


def _sourced(site: SourceSite) -> dict:
    """The runtime fields that put the seeded listing's site behind ``site``.

    Openings recheck each listing against the projection the storefront holds
    for the site that published it, which startup loads with its first poll; a
    change the site makes reaches it at the next ``site-projections`` step. The
    loops start held, so no timer polls behind a test's back.
    """
    return {
        "capacity_client": SourceSites(site),
        "site_projections": source_projections(site),
        "loop_controller_factory": held_loop_controller,
    }


async def _poll_sites(app) -> None:
    """Step the held site-projection poller, as a scenario does after a site changes."""
    async with _typed(app, ADMIN_SIGNER, "admin") as admin:
        await admin.admin_run_lifecycle_cycle("site-projections")


def _runtime(path: str) -> BareMetalStorefrontRuntime:
    domain = get_market_domain_contract()
    migrate_storefront_database(path)
    return BareMetalStorefrontRuntime(
        db=SQLiteClient(path, domain=domain),
        introduction_custody=custody_store(path),
        domain=domain,
        seller_principal=SELLER_SIGNER.identity,
        admin_principals=TrustedIdentitySet(
            identities=(ADMIN_SIGNER.identity,),
        ),
        storefront_url="http://seller:8000",
        **_sourced(SourceSite()),
        marketplace_signer=SELLER_SIGNER,
        seller_evm_address=SELLER_WALLET,
        settlement_composition=alkahest_composition(
            SELLER_SIGNER,
            wallet="0x" + "33" * 20,
            chain_clients={"anvil": object()},
        ),
        plan_builder=lambda **kwargs: {
            "settlement_plan": {
                "buyer_principal": kwargs["buyer_principal"].model_dump(mode="json"),
                "seller_principal": kwargs["seller_principal"].model_dump(mode="json"),
                "obligations": [],
            },
        },
    )


#: The seller wallet the listing's release condition pays.
SELLER_WALLET = "0x3333333333333333333333333333333333333333"
#: A recipient other than the seller wallet.
BUYER_RECIPIENT = "0x" + "77" * 20


def _recipient_condition(recipient: str) -> dict:
    return {
        "chain_name": "anvil",
        "arbiter": get_recipient_arbiter(
            "anvil", config_path=str(anvil_address_book_path())
        ),
        "demand_data": {"recipient": recipient},
    }


#: The release condition a seeded listing authorizes, which a buyer naming a
#: pinned escrow selects, as the buyer builds its proposal from the listing.
AUTHORIZED = [_recipient_condition(SELLER_WALLET)]


async def _insert_listing(
    runtime: BareMetalStorefrontRuntime,
    *,
    demands: list[dict] | None = AUTHORIZED,
    settlement_options: list[dict] | None = None,
) -> None:
    await runtime.db.upsert_bare_metal_listing(
        listing_id="listing-1",
        status="open",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
        seller_principal=runtime.seller_principal,
        storefront_url=runtime.storefront_url,
        site_id="site-a",
        pool_id="pool-a",
        physical_resource_id="resource-1",
        listing={
            "capacity_backing": "backed",
            **LISTING_HARDWARE,
            "kind": "bare_metal.v2",
            "host_id": "machine-1",
            "physical_host_id": "physical-host-1",
            "access_methods": ["ssh"],
            "min_duration_seconds": 60,
            "max_duration_seconds": 7200,
        },
        accepted_escrows=[
            {
                "chain_name": "anvil",
                "escrow_address": ESCROW,
                "literal_fields": {"token": TOKEN},
                "rates": [{"field": "amount", "per": "hour", "value": "100"}],
            },
        ],
        demands=demands,
        settlement_options=settlement_options,
    )


def _opening(*, payload: dict | None = None) -> dict:
    return {
        "listing_id": "listing-1",
        "buyer_principal": BUYER_SIGNER.identity.model_dump(mode="json"),
        "buyer_agent_url": "https://buyer.example",
        "provision_terms": {
            "kind": "bare_metal.v2",
            "version": 1,
            "payload": payload
            or {
                "duration_seconds": 3600,
                "access_method": "ssh",
                "ssh_public_key": "ssh-ed25519 buyer-key",
            },
        },
        "proposal": {
            "chain_name": "anvil",
            "escrow_address": ESCROW,
            "fields": {"amount": "100", "token": TOKEN},
            "literal_fields": {"token": TOKEN},
            "expiration_unix": int(time.time()) + 3600,
        },
    }


def _typed(app, signer, role: str) -> StorefrontClient:
    """The canonical storefront client over the in-process app.

    Responses are verified against the storefront's own marketplace signer.
    """
    return StorefrontClient(
        "http://seller",
        signer=signer,
        caller_role=role,
        expected_publishers=TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
        transport=httpx.ASGITransport(app=app),
    )


async def _negotiate(client: StorefrontClient, *, payload: dict | None = None) -> dict:
    """Open on the seeded Alkahest listing through the typed client."""
    opening = _opening(payload=payload)
    return await client.negotiate_new(
        listing_id=opening["listing_id"],
        initial_amount=100,
        provision_terms=opening["provision_terms"],
        token=TOKEN,
        chain_name="anvil",
        escrow_address=ESCROW,
        proposal_fields={"token": TOKEN},
        demands=AUTHORIZED,
    )




async def test_signed_opening_accepts_and_persists_domain_artifacts(tmp_path) -> None:
    runtime = _runtime(str(tmp_path / "storefront.db"))
    await _insert_listing(runtime)
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            payload = await _negotiate(buyer)
        negotiation_id = payload["negotiation_id"]
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            listing_threads = await admin.list_negotiations("listing-1")
            detail = await admin.get_negotiation("listing-1", negotiation_id)

    assert payload["action"] == "accept"
    assert payload["accepted_provision_terms"] == _opening()["provision_terms"]
    assert payload["settlement_plan"] == {
        "buyer_principal": BUYER_SIGNER.identity.model_dump(mode="json"),
        "seller_principal": SELLER_SIGNER.identity.model_dump(mode="json"),
        "obligations": [],
        "service_terms": {},
    }
    assert listing_threads.count == 1
    assert detail.terminal_state == "success"
    assert detail.round_count == 2
    assert (
        await runtime.db.load_bare_metal_message(
            negotiation_id=negotiation_id,
        )
    ).ssh_public_key == "ssh-ed25519 buyer-key"
    assert (
        await runtime.db.load_bare_metal_terms(
            negotiation_id=negotiation_id,
        )
    ).host_id == "machine-1"
    binding = await runtime.db.load_thread_binding(
        negotiation_id=negotiation_id,
    )
    assert binding.site_id == "site-a"
    assert binding.listing_id == "listing-1"
    assert binding.binding.offering_mode == "bare_metal"
    assert str(binding.binding.domain_identity) == "bare_metal.v1"


async def test_auth_and_domain_failures_write_no_thread(tmp_path) -> None:
    runtime = _runtime(str(tmp_path / "storefront.db"))
    await _insert_listing(runtime)
    app = _app(runtime)

    # Rejection path: an unsigned request is one the typed client never sends.
    with TestClient(app) as client:
        unsigned = client.post("/api/v1/negotiate/new", json=_opening())
    assert unsigned.status_code == 401

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            with pytest.raises(StorefrontClientError) as rejected:
                await _negotiate(
                    buyer,
                    payload={
                        "duration_seconds": 3600,
                        "access_method": "ssh",
                        "ssh_public_key": "ssh-ed25519 buyer-key",
                        "access_ref": {"url": "https://buyer.invalid"},
                    },
                )
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            threads = await admin.list_negotiations("listing-1")

    assert rejected.value.status_code == 400
    assert threads.count == 0


async def test_a_trading_pause_blocks_new_negotiation(tmp_path) -> None:
    runtime = _runtime(str(tmp_path / "storefront.db"))
    await _insert_listing(runtime)
    runtime.trading_pause.pause()
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            with pytest.raises(StorefrontClientError) as refused:
                await _negotiate(buyer)

    assert refused.value.status_code == 503


async def test_a_refused_caller_can_verify_the_refusal(tmp_path) -> None:
    """An unsigned refusal is discarded by a caller that pins the storefront.

    The caller then knows only that the answer was unreadable, which is the one
    thing that does not help it. Binding the route's own operation and resource
    plus the caller's request identity costs nothing that depends on trust.
    """

    runtime = _runtime(str(tmp_path / "storefront.db"))
    await _insert_listing(runtime)
    opening = _opening()
    # A resource the route did not derive: authentication refuses this before
    # any handler runs, which is exactly where the signing state was missing.
    headers = _headers("negotiate_new", "listing-not-this-one", opening)

    with TestClient(_app(runtime)) as client:
        refused = client.post("/api/v1/negotiate/new", json=opening, headers=headers)

    assert refused.status_code == 403
    payload = refused.json()
    signed = AuthenticatedResponse.model_validate(
        {
            "protocol": refused.headers["X-Market-Signature-Version"],
            "role": refused.headers["X-Market-Role"],
            "principal": {
                "scheme": refused.headers["X-Market-Identity-Scheme"],
                "identifier": refused.headers["X-Market-Identity-Identifier"],
            },
            "method": "POST",
            "operation": "negotiate_new",
            "resource": "listing-1",
            "request_id": refused.headers["X-Market-Request-ID"],
            "timestamp": int(refused.headers["X-Market-Timestamp"]),
            "status": refused.status_code,
            "body_hash": canonical_body_hash(payload),
            "proof": {
                "scheme": refused.headers["X-Market-Identity-Scheme"],
                "value": refused.headers["X-Market-Signature"],
            },
        }
    )
    verification = verify_response(
        signed,
        body=payload,
        now=int(time.time()),
        max_skew=300,
        expected_role="seller",
        expected_principals=TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
        expected_method="POST",
        expected_operation="negotiate_new",
        expected_resource="listing-1",
        expected_request_id=headers["X-Market-Request-ID"],
    )
    assert verification.verified, verification.code
    assert refused.headers["X-Market-Request-ID"] == headers["X-Market-Request-ID"]


async def test_a_caller_with_no_request_identity_is_refused_unsigned(tmp_path) -> None:
    """Nothing to bind: a proof over an invented identity verifies against nothing."""

    runtime = _runtime(str(tmp_path / "storefront.db"))
    await _insert_listing(runtime)

    with TestClient(_app(runtime)) as client:
        refused = client.post("/api/v1/negotiate/new", json=_opening())

    assert refused.status_code == 401
    assert "X-Market-Signature" not in refused.headers


async def _open_against(tmp_path, site: SourceSite):
    """Open a negotiation on the seeded listing, its site answering ``site``.

    Returns the refusal the typed client raised, the thread count the
    administrator then reads, and how many calls the opening made to the site.
    """
    runtime = replace(_runtime(str(tmp_path / "storefront.db")), **_sourced(site))
    await _insert_listing(runtime)
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        loaded = site.calls
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            with pytest.raises(StorefrontClientError) as refused:
                await _negotiate(buyer)
        opening_calls = site.calls - loaded
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            threads = await admin.list_negotiations("listing-1")
    return refused.value, threads.count, opening_calls


@pytest.mark.parametrize(
    "projection",
    [
        pytest.param(
            listing_source_projection(capacity={"units": 1, "gpu_count": 4, "ram_gb": 2048}),
            id="fewer GPUs declared",
        ),
        pytest.param(listing_source_projection(gpu_model="B200"), id="model changed"),
        pytest.param(listing_source_projection(region="eu-central"), id="region moved"),
        pytest.param(listing_source_projection(resource_id="resource-2"), id="resource gone"),
    ],
)
async def test_an_opening_on_a_listing_its_source_no_longer_supports_is_refused(
    tmp_path, projection
) -> None:
    refused, threads, opening_calls = await _open_against(tmp_path, SourceSite(projection))

    assert refused.status_code == 409
    assert "no_matching_declaration" in str(refused)
    assert threads == 0
    # The recheck reads the held projection and calls no site.
    assert opening_calls == 0


async def test_an_opening_whose_site_cannot_answer_is_refused_as_retryable(tmp_path) -> None:
    """The site never answered a poll, so the storefront holds no projection of
    it. Spec scenario "The site's projection is not held"."""
    refused, threads, opening_calls = await _open_against(
        tmp_path, SourceSite(error=ConnectionError("site unreachable"))
    )

    assert refused.status_code == 503
    # The refusal names no source detail; the seller's log carries it.
    assert "listing_source_unverifiable" in str(refused)
    assert threads == 0
    assert opening_calls == 0


async def test_an_opening_with_no_site_authority_is_refused_as_retryable(tmp_path) -> None:
    runtime = replace(
        _runtime(str(tmp_path / "storefront.db")), capacity_client=None, site_projections=None
    )
    await _insert_listing(runtime)
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            with pytest.raises(StorefrontClientError) as refused:
                await _negotiate(buyer)

    assert refused.value.status_code == 503




def _refused_generation() -> dict:
    """The seeded listing's projection with its bare-metal view naming a pool
    other than the one containing it, a generation bare metal refuses whole."""
    projection = copy.deepcopy(listing_source_projection())
    resource = projection["resource_pools"][0]["resources"][0]
    resource["publication_views"]["bare_metal.v2"]["pool_id"] = "pool-elsewhere"
    return projection


def _view_without_availability() -> dict:
    """The seeded listing's projection with its backed view missing ``available``,
    a delivery term its pool's backing requires, so bare metal refuses it whole."""
    projection = copy.deepcopy(listing_source_projection())
    resource = projection["resource_pools"][0]["resources"][0]
    del resource["publication_views"]["bare_metal.v2"]["available"]
    return projection


@pytest.mark.parametrize(
    "projection",
    [
        pytest.param(_refused_generation(), id="view names another pool"),
        pytest.param(_view_without_availability(), id="backed view lacks a delivery term"),
    ],
)
async def test_an_opening_on_a_refused_generation_is_refused_as_retryable(
    tmp_path, projection
) -> None:
    """Spec scenario "The held generation is refused"."""
    refused, threads, opening_calls = await _open_against(
        tmp_path, SourceSite(projection)
    )

    assert refused.status_code == 503
    assert "listing_source_unverifiable" in str(refused)
    assert threads == 0
    assert opening_calls == 0


async def test_an_expired_confirmation_refuses_until_a_poll_confirms_the_site(
    tmp_path, injected_source
) -> None:
    """With the loops held and trading live, an opening more than the window
    after the site's last confirmed poll is refused as retryable, with no site
    call; once the operator steps the site-projection loop, an opening within
    the window of that poll proceeds. Spec scenarios "The held generation's
    confirmation has expired" and "The loops are held past the confirmation
    window"."""
    site = SourceSite()
    now: list[datetime] = []
    runtime = replace(
        _countering_runtime(str(tmp_path / "storefront.db"), site),
        source_confirmation_seconds=60,
        source_confirmation_clock=lambda: now[0],
    )
    await _insert_listing(runtime)
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            loaded = _confirmed_at(await admin.get_system_status())
            now.append(loaded + timedelta(seconds=61))
            calls = site.calls
            async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
                with pytest.raises(StorefrontClientError) as expired:
                    await _open_countered(buyer)
            refused_calls = site.calls - calls

            # The step's poll is stamped a second after the startup one.
            injected_source.set(int(loaded.timestamp()) + 1)
            await admin.admin_run_lifecycle_cycle("site-projections")
            polled = _confirmed_at(await admin.get_system_status())
            now[0] = polled + timedelta(seconds=1)
            async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
                opened = await _open_countered(buyer)
            held = runtime.loops.is_pause_requested()

    assert expired.value.status_code == 503
    assert "listing_source_unverifiable" in str(expired.value)
    assert refused_calls == 0
    assert polled > loaded
    assert opened["action"] == "counter"
    assert held, "stepping the poller must not resume the loops"


def _confirmed_at(status) -> datetime:
    """When the seeded listing's site was last confirmed, as status reports it."""
    return datetime.fromisoformat(
        status.site_projections["site-a"]["resource_pool"]["fetched_at"]
    )


# ---------------------------------------------------------------------------
# Rounds, acceptance, and the listing's source after the opening
# ---------------------------------------------------------------------------

_COUNTERING_CHAIN = ["escrow_shape_guard", "bisection"]


def _countering_runtime(path: str, site: SourceSite) -> BareMetalStorefrontRuntime:
    """A storefront whose seller counters below the listed rate, as the lane's does."""
    return replace(
        _runtime(path),
        negotiation_policies=_COUNTERING_CHAIN,
        **_sourced(site),
    )


def _escrow_proposal(amount: int) -> dict:
    return {
        "chain_name": "anvil",
        "escrow_address": ESCROW,
        "fields": {"amount": str(amount), "token": TOKEN},
        "literal_fields": {"token": TOKEN},
        "demand": AUTHORIZED[0],
        "expiration_unix": int(time.time()) + 3600,
    }


async def _open_countered(buyer: StorefrontClient) -> dict:
    """Open below the listed rate (100 for the hour), which the seller counters."""
    opened = await buyer.negotiate_new(
        listing_id="listing-1",
        initial_amount=80,
        provision_terms=_opening()["provision_terms"],
        token=TOKEN,
        chain_name="anvil",
        escrow_address=ESCROW,
        proposal_fields={"token": TOKEN},
        demands=AUTHORIZED,
    )
    assert opened["action"] == "counter"
    return opened


async def _accepted_records(runtime: BareMetalStorefrontRuntime, negotiation_id: str):
    thread = await runtime.db.load_negotiation_thread_row(negotiation_id=negotiation_id)
    terms = await runtime.db.load_bare_metal_terms(negotiation_id=negotiation_id)
    return thread, terms


async def test_a_countering_seller_negotiates_over_rounds_to_acceptance(tmp_path) -> None:
    site = SourceSite()
    runtime = _countering_runtime(str(tmp_path / "storefront.db"), site)
    await _insert_listing(runtime)
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        loaded = site.calls
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            opened = await _open_countered(buyer)
            countered = int(opened["proposal"]["fields"]["amount"])
            accepted = await buyer.negotiate_continue(
                opened["negotiation_id"], action="accept"
            )
        negotiation_calls = site.calls - loaded

    assert accepted["action"] == "accept"
    thread, terms = await _accepted_records(runtime, opened["negotiation_id"])
    assert thread["terminal_state"] == "success"
    assert int(thread["negotiated_scalar"]) == countered
    assert terms is not None and terms.host_id == "machine-1"
    assert thread["settlement_plan"] is not None
    # A recheck at the opening and one before the buyer's accept, each reading
    # the held projection: neither calls the site.
    assert negotiation_calls == 0


@pytest.mark.parametrize("acceptance", ["buyer", "force_accept"])
async def test_acceptance_builds_its_plan_from_the_record_the_opening_authorized(
    tmp_path, acceptance
) -> None:
    """The listing is refreshed in place between the opening and acceptance,
    its release condition now paying another recipient; acceptance, by the
    buyer or forced by an administrator, builds the plan from the record the
    opening authorized, so the escrow the buyer funds is the one it opened on."""
    built: list[dict] = []

    def recording_builder(**kwargs):
        built.append(dict(kwargs["listing"]))
        return {
            "settlement_plan": {
                "buyer_principal": kwargs["buyer_principal"].model_dump(mode="json"),
                "seller_principal": kwargs["seller_principal"].model_dump(mode="json"),
                "obligations": [],
            },
        }

    site = SourceSite()
    runtime = replace(
        _countering_runtime(str(tmp_path / "storefront.db"), site),
        plan_builder=recording_builder,
    )
    await _insert_listing(runtime)
    opened_against = await runtime.db.load_listing(listing_id="listing-1")
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            opened = await _open_countered(buyer)
            await _insert_listing(
                runtime, demands=[_recipient_condition(BUYER_RECIPIENT)]
            )
            if acceptance == "buyer":
                accepted = await buyer.negotiate_continue(
                    opened["negotiation_id"], action="accept"
                )
                action = accepted["action"]
            else:
                async with _typed(app, ADMIN_SIGNER, "admin") as admin:
                    forced = await admin.force_accept_negotiation(
                        "listing-1", opened["negotiation_id"], amount=95
                    )
                action = forced.action

    refreshed = await runtime.db.load_listing(listing_id="listing-1")
    assert refreshed["demands"] != opened_against["demands"]
    assert action == "accept"
    (listing,) = built
    assert listing["demands"] == opened_against["demands"]
    assert listing["status"] == "open"


async def test_force_accept_records_terms_and_plan_and_reserves_nothing(tmp_path) -> None:
    site = SourceSite()
    runtime = _countering_runtime(str(tmp_path / "storefront.db"), site)
    sites = runtime.capacity_client
    await _insert_listing(runtime)
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            opened = await _open_countered(buyer)
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            forced = await admin.force_accept_negotiation(
                "listing-1", opened["negotiation_id"], amount=95
            )

    assert (forced.action, forced.amount) == ("accept", 95)
    thread, terms = await _accepted_records(runtime, opened["negotiation_id"])
    assert thread["terminal_state"] == "success"
    assert terms is not None
    assert thread["settlement_plan"] is not None
    # Bare metal holds nothing at negotiation: capacity is reserved when
    # settlement starts fulfillment.
    assert sites.reservation_sites == {}
    assert await runtime.db.load_capacity_hold(negotiation_id=opened["negotiation_id"]) is None


async def test_evaluate_negotiate_reports_what_negotiate_new_refuses(tmp_path) -> None:
    site = SourceSite(listing_source_projection(gpu_model="B200"))
    runtime = _countering_runtime(str(tmp_path / "storefront.db"), site)
    await _insert_listing(runtime)
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            preview = await admin.evaluate_negotiate(
                "listing-1",
                proposal=_escrow_proposal(80),
                buyer_principal=BUYER_SIGNER.identity,
                provision_terms=_opening()["provision_terms"],
            )
            threads = await admin.list_negotiations("listing-1")

    assert preview.refused is True
    assert "no_matching_declaration" in (preview.decision_reason or "")
    assert threads.count == 0


#: The zero address, which names no escrow contract.
_UNPINNED = "0x" + "0" * 40


def _unpinned_proposal(amount: int) -> dict:
    return {**_escrow_proposal(amount), "escrow_address": _UNPINNED}


async def _open_unpinned(buyer: StorefrontClient, amount: int) -> dict:
    return await buyer.negotiate_new(
        listing_id="listing-1",
        initial_amount=amount,
        provision_terms=_opening()["provision_terms"],
        token=TOKEN,
        escrow_address=_UNPINNED,
        proposal_fields={"token": TOKEN},
    )


@pytest.mark.parametrize(
    "policies",
    [
        pytest.param(None, id="default chain"),
        pytest.param(["listed_price"], id="a chain without the shape guard"),
    ],
)
async def test_an_opening_naming_no_escrow_contract_is_refused(tmp_path, policies) -> None:
    """Refused by name whatever the seller's chain, even at the listed rate,
    which the seller would otherwise accept, and nothing is recorded."""
    amount = 100
    runtime = _materializing_runtime(str(tmp_path / "storefront.db"), policies=policies)
    await _insert_listing(runtime, demands=[_recipient_condition(SELLER_WALLET)])
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            preview = await admin.evaluate_negotiate(
                "listing-1",
                proposal=_unpinned_proposal(amount),
                buyer_principal=BUYER_SIGNER.identity,
                provision_terms=_opening()["provision_terms"],
            )
            async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
                with pytest.raises(StorefrontClientError) as refused:
                    await _open_unpinned(buyer, amount)
            threads = await admin.list_negotiations("listing-1")

    assert preview.refused is True
    assert "escrow_contract_unpinned" in (preview.decision_reason or "")
    assert refused.value.status_code == 409
    assert "escrow_contract_unpinned" in str(refused.value)
    assert threads.count == 0
    _nothing_accepted(runtime)


async def test_a_pinned_escrow_the_listing_does_not_accept_is_refused(tmp_path) -> None:
    runtime = _countering_runtime(str(tmp_path / "storefront.db"), SourceSite())
    await _insert_listing(runtime)
    app = _app(runtime)
    unlisted = "0x" + "33" * 20

    async with app.router.lifespan_context(app):
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            preview = await admin.evaluate_negotiate(
                "listing-1",
                proposal={**_escrow_proposal(80), "escrow_address": unlisted},
                buyer_principal=BUYER_SIGNER.identity,
                provision_terms=_opening()["provision_terms"],
            )
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            with pytest.raises(StorefrontClientError) as refused:
                await buyer.negotiate_new(
                    listing_id="listing-1",
                    initial_amount=80,
                    provision_terms=_opening()["provision_terms"],
                    token=TOKEN,
                    chain_name="anvil",
                    escrow_address=unlisted,
                    proposal_fields={"token": TOKEN},
                )

    # Nothing prices a contract the listing does not offer; it is refused, in
    # the preview and the opening.
    assert preview.refused is True
    assert "escrow_not_in_accepted_set" in (preview.decision_reason or "")
    assert refused.value.status_code == 409
    assert "escrow_not_in_accepted_set" in str(refused.value)


_SOURCE_CHANGES = [
    pytest.param(
        {"projection": listing_source_projection(gpu_model="B200")},
        409,
        "no_matching_declaration",
        id="declaration changed",
    ),
    pytest.param(
        {"projection": listing_source_projection(available=False)},
        409,
        "no_matching_inventory",
        id="machine taken",
    ),
    pytest.param(
        {"error": ConnectionError("site unreachable")},
        503,
        "listing_source_unverifiable",
        id="site unreachable",
    ),
]


def _change_source(site: SourceSite, change: dict) -> None:
    if "projection" in change:
        site.projection = change["projection"]
    else:
        site.error = change["error"]


@pytest.mark.parametrize(("change", "status", "reason"), _SOURCE_CHANGES)
async def test_a_counter_rechecks_the_source(tmp_path, change, status, reason) -> None:
    site = SourceSite()
    runtime = _countering_runtime(str(tmp_path / "storefront.db"), site)
    await _insert_listing(runtime)
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            opened = await _open_countered(buyer)
            _change_source(site, change)
            await _poll_sites(app)
            if status == 503:
                with pytest.raises(StorefrontClientError) as refused:
                    await buyer.negotiate_continue(
                        opened["negotiation_id"],
                        action="counter",
                        proposal=_escrow_proposal(85),
                    )
                assert refused.value.status_code == 503
                assert reason in str(refused.value)
                result = None
            else:
                result = await buyer.negotiate_continue(
                    opened["negotiation_id"],
                    action="counter",
                    proposal=_escrow_proposal(85),
                )

    thread = await runtime.db.load_negotiation_thread_row(
        negotiation_id=opened["negotiation_id"]
    )
    if result is None:
        # Retryable: nothing was recorded, so the buyer may try again.
        assert thread["terminal_state"] is None
    else:
        # The seller rejects the round, as its inventory guard would.
        assert (result["action"], result["reason"]) == ("reject", reason)
        assert thread["terminal_state"] == "failure"


@pytest.mark.parametrize(("change", "status", "reason"), _SOURCE_CHANGES)
async def test_a_buyer_accept_rechecks_the_source(tmp_path, change, status, reason) -> None:
    site = SourceSite()
    runtime = _countering_runtime(str(tmp_path / "storefront.db"), site)
    await _insert_listing(runtime)
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            opened = await _open_countered(buyer)
            _change_source(site, change)
            await _poll_sites(app)
            with pytest.raises(StorefrontClientError) as refused:
                await buyer.negotiate_continue(opened["negotiation_id"], action="accept")

    assert refused.value.status_code == status
    assert reason in str(refused.value)
    thread = await runtime.db.load_negotiation_thread_row(
        negotiation_id=opened["negotiation_id"]
    )
    assert (thread["terminal_state"], thread["agreed_at"]) == (None, None)


@pytest.mark.parametrize(("change", "status", "reason"), _SOURCE_CHANGES)
async def test_a_force_accept_rechecks_the_source(tmp_path, change, status, reason) -> None:
    site = SourceSite()
    runtime = _countering_runtime(str(tmp_path / "storefront.db"), site)
    await _insert_listing(runtime)
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            opened = await _open_countered(buyer)
        _change_source(site, change)
        await _poll_sites(app)
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            with pytest.raises(StorefrontClientError) as refused:
                await admin.force_accept_negotiation(
                    "listing-1", opened["negotiation_id"], amount=95
                )

    assert refused.value.status_code == status
    assert reason in str(refused.value)
    thread = await runtime.db.load_negotiation_thread_row(
        negotiation_id=opened["negotiation_id"]
    )
    assert (thread["terminal_state"], thread["agreed_at"]) == (None, None)


async def test_a_buyer_exits_whatever_the_source(tmp_path) -> None:
    site = SourceSite()
    runtime = _countering_runtime(str(tmp_path / "storefront.db"), site)
    await _insert_listing(runtime)
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            opened = await _open_countered(buyer)
            site.error = ConnectionError("site unreachable")
            calls = site.calls
            exited = await buyer.negotiate_continue(opened["negotiation_id"], action="exit")

    assert exited["action"] == "exit"
    assert site.calls == calls


async def test_force_accept_answers_a_domain_refusal_with_its_status(tmp_path) -> None:
    """A refusal the domain owns answers force-accept as it answers negotiate/{id}."""
    def failing_builder(**_kwargs):
        raise BareMetalSettlementPlanError("accepted escrow could not be materialized")

    site = SourceSite()
    runtime = replace(
        _countering_runtime(str(tmp_path / "storefront.db"), site),
        plan_builder=failing_builder,
    )
    await _insert_listing(runtime)
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            # A counter builds no plan, so the opening succeeds.
            opened = await _open_countered(buyer)
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            with pytest.raises(StorefrontClientError) as refused:
                await admin.force_accept_negotiation(
                    "listing-1", opened["negotiation_id"], amount=95
                )

    assert refused.value.status_code == 409
    assert "could not be materialized" in str(refused.value)
    thread = await runtime.db.load_negotiation_thread_row(
        negotiation_id=opened["negotiation_id"]
    )
    assert thread["terminal_state"] is None


async def test_a_thread_without_its_opening_message_is_not_resumed(tmp_path) -> None:
    site = SourceSite()
    runtime = _countering_runtime(str(tmp_path / "storefront.db"), site)
    await _insert_listing(runtime)
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            opened = await _open_countered(buyer)
            conn = sqlite3.connect(runtime.db.db_path)
            try:
                conn.execute(
                    "DELETE FROM storefront_domain_artifacts "
                    "WHERE negotiation_id = ? AND artifact_slot = 'message'",
                    (opened["negotiation_id"],),
                )
                conn.commit()
            finally:
                conn.close()
            with pytest.raises(StorefrontClientError) as refused:
                await buyer.negotiate_continue(opened["negotiation_id"], action="accept")

    assert refused.value.status_code == 409
    assert "opening message" in str(refused.value)


# ---------------------------------------------------------------------------
# The release condition an accepted plan uses
# ---------------------------------------------------------------------------

def _materializing_runtime(path: str, *, policies=None) -> BareMetalStorefrontRuntime:
    """A storefront that materializes accepted plans with its real plan builder."""
    return replace(
        _runtime(path),
        plan_builder=build_bare_metal_settlement_plan,
        chain_config_paths={"anvil": str(anvil_address_book_path())},
        seller_evm_address=SELLER_WALLET,
        negotiation_policies=policies,
        **_sourced(SourceSite()),
    )


async def _open_at_the_listed_rate(
    app, *, escrow_address: str = ESCROW, demands: list[dict] | None = None
) -> dict:
    async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
        return await buyer.negotiate_new(
            listing_id="listing-1",
            initial_amount=100,
            provision_terms=_opening()["provision_terms"],
            token=TOKEN,
            chain_name="anvil",
            escrow_address=escrow_address,
            proposal_fields={"token": TOKEN},
            demands=demands,
        )


def _nothing_accepted(runtime: BareMetalStorefrontRuntime) -> None:
    with sqlite3.connect(runtime.db.db_path) as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM negotiation_threads "
            "WHERE agreement_bytes IS NOT NULL OR settlement_plan IS NOT NULL"
        ).fetchone()[0] == 0


async def test_a_substituted_recipient_is_refused_whatever_chain_is_configured(
    tmp_path,
) -> None:
    """A chain naming only a decider still runs the escrow-shape guard."""
    runtime = _materializing_runtime(
        str(tmp_path / "storefront.db"), policies=["listed_price"]
    )
    await _insert_listing(runtime, demands=[_recipient_condition(SELLER_WALLET)])
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        with pytest.raises(StorefrontClientError) as refused:
            await _open_at_the_listed_rate(
                app, demands=[_recipient_condition(BUYER_RECIPIENT)]
            )

    assert refused.value.status_code == 409
    assert "selected_demand_not_allowed" in str(refused.value)
    _nothing_accepted(runtime)


async def test_an_escrow_in_another_token_is_refused_whatever_chain_is_configured(
    tmp_path,
) -> None:
    """A deal priced in the listing's token cannot be escrowed in another: the
    guard always runs, and the plan materialization holds the escrow to the
    listing's accepted entry beneath it."""
    runtime = _materializing_runtime(
        str(tmp_path / "storefront.db"), policies=["listed_price"]
    )
    await _insert_listing(runtime, demands=[_recipient_condition(SELLER_WALLET)])
    app = _app(runtime)
    other_token = "0x" + "c3" * 20

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            with pytest.raises(StorefrontClientError) as refused:
                await buyer.negotiate_new(
                    listing_id="listing-1",
                    initial_amount=100,
                    provision_terms=_opening()["provision_terms"],
                    token=other_token,
                    chain_name="anvil",
                    escrow_address=ESCROW,
                    proposal_fields={"token": other_token},
                    demands=[_recipient_condition(SELLER_WALLET)],
                )

    assert refused.value.status_code == 409
    assert "escrow_field_mismatch" in str(refused.value)
    _nothing_accepted(runtime)


async def test_a_listing_authorizing_no_condition_accepts_none(tmp_path) -> None:
    runtime = _materializing_runtime(str(tmp_path / "storefront.db"))
    await _insert_listing(runtime, demands=None)
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        with pytest.raises(StorefrontClientError) as refused:
            await _open_at_the_listed_rate(
                app, demands=[_recipient_condition(BUYER_RECIPIENT)]
            )

    assert refused.value.status_code == 409
    assert "release_condition" in str(refused.value)
    _nothing_accepted(runtime)


async def test_an_opening_selecting_the_listings_condition_is_settled_under_it(
    tmp_path,
) -> None:
    """The plan materializes the advertised condition the opening selected."""
    runtime = _materializing_runtime(
        str(tmp_path / "storefront.db"), policies=["listed_price"]
    )
    authorized = _recipient_condition(SELLER_WALLET)
    await _insert_listing(runtime, demands=[authorized])
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        accepted = await _open_at_the_listed_rate(app, demands=[authorized])

    assert accepted["action"] == "accept"
    (obligation,) = accepted["settlement_plan"]["obligations"]
    data = obligation["params"]["obligation_data"]
    assert data["arbiter"].lower() == authorized["arbiter"].lower()
    assert data["demand"] == "0x" + encode_recipient_demand(SELLER_WALLET).hex()
    # The plan is the seller's committed copy; no escrow terms ride beside it.
    assert "accepted_escrow_terms" not in accepted


async def test_a_condition_no_escrow_can_be_settled_under_refuses_the_round(
    tmp_path,
) -> None:
    """A listing derived for an empty seller wallet authorizes a recipient
    condition paying no one; the plan cannot be materialized, so the round is
    refused as the listing's release condition, and nothing is accepted."""
    runtime = _materializing_runtime(str(tmp_path / "storefront.db"))
    await _insert_listing(runtime, demands=[_recipient_condition("")])
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        with pytest.raises(StorefrontClientError) as refused:
            await _open_at_the_listed_rate(app, demands=[_recipient_condition("")])

    assert refused.value.status_code == 409
    assert "release_condition_unreadable" in str(refused.value)
    _nothing_accepted(runtime)


# ---------------------------------------------------------------------------
# An exact selection of a mechanism settled only under a plan
# ---------------------------------------------------------------------------

#: The seeded listing's escrow as its Alkahest option publishes it.
_ACCEPTED_ESCROW = {
    "chain_name": "anvil",
    "escrow_address": ESCROW,
    "literal_fields": {"token": TOKEN},
    "rates": [{"field": "amount", "per": "hour", "value": "100"}],
}


def _alkahest_option() -> dict:
    params = {"accepted_escrow": dict(_ACCEPTED_ESCROW)}
    rates = [RateValue(field="amount", per="hour", value=100)]
    return SettlementOption(
        option_id=derive_settlement_option_id(
            price={"asset": TOKEN, "rates": rates},
            settlement={"schema": "alkahest.v1", **(params or {})},
        ),
        price={"asset": TOKEN, "rates": rates},
        settlement={"schema": "alkahest.v1", **(params or {})},
    ).model_dump(mode="json")


@pytest.mark.parametrize(
    "demands", [AUTHORIZED, None], ids=["authorized condition", "no demands"]
)
async def test_an_exact_alkahest_selection_is_refused_with_nothing_accepted(
    tmp_path, demands
) -> None:
    """An Alkahest escrow is settled only under the plan an escrow proposal
    materializes against the listing's release condition; a selection builds
    none, so it is refused whatever the listing authorizes, and the buyer opens
    with an escrow proposal instead."""
    runtime = _materializing_runtime(str(tmp_path / "storefront.db"))
    option = _alkahest_option()
    await _insert_listing(runtime, demands=demands, settlement_options=[option])
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            with pytest.raises(StorefrontClientError) as refused:
                await buyer.negotiate_new(
                    listing_id="listing-1",
                    initial_amount=None,
                    provision_terms=_opening()["provision_terms"],
                    settlement_selection={
                        "option_id": option["option_id"],
                        "settlement": {"schema": option["settlement"]["schema"]},
                        "expiration_unix": int(time.time()) + 3600,
                    },
                    selection_only=True,
                )
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            threads = await admin.list_negotiations("listing-1")

    assert refused.value.status_code == 409
    assert "settlement_selection_requires_plan" in str(refused.value)
    assert threads.count == 0
    _nothing_accepted(runtime)


# ---------------------------------------------------------------------------
# A cached rate option the servicing declaration in force does not qualify
# ---------------------------------------------------------------------------

# Arkhai payments added to the storefront's settlement composition: the real
# registry resolves the seller's payments configuration. Every account, key and
# address here is a deterministic development value; none may be used on a
# public network.
_PAYMENTS = "arkhai.payments.v1"
_PAYEE = "22222222-2222-4222-8222-222222222222"
_PAYMENTS_SERVICE = Ed25519Signer(bytes(range(1, 33)))
# A fictional authority: the origin is a reserved name that resolves nowhere.
_AUTHORITY = DisputeAuthority(
    interface="fixture.mediation.v1", origin="https://mediation.invalid",
    account="fixture-account", record_key="fixture-record", params={},
)


def _payments_runtime(path: str, rate_servicing: RateServicing) -> BareMetalStorefrontRuntime:
    """The storefront with Arkhai payments composed under ``rate_servicing``.

    The selection door refuses an unqualified rate option before reading the
    composition's recurring encoder or term timing.
    """
    runtime = _runtime(path)
    configured = runtime.settlement_composition
    registry = build_bare_metal_settlement_registry()
    settlement = {
        "schema_version": 1,
        "priority": ["alkahest.v1", _PAYMENTS],
        "alkahest": dict(ALKAHEST_SECTION),
        "arkhai_payments": {
            "enabled": True,
            "service_url": "http://127.0.0.1:9",
            "service_identity": _PAYMENTS_SERVICE.identity.model_dump(mode="json"),
            "fee_bps": 250,
            "development_auth": True,
        },
    }
    return replace(
        runtime,
        settlement_composition=replace(
            configured,
            registry=registry,
            config=registry.resolve(settlement, role="seller"),
            rate_servicing=rate_servicing,
        ),
    )


def _on_demand_option() -> dict:
    """A rate option whose payer's stop charges its started period and whose term
    end returns the last one, as a storefront declaring ``returned`` published it."""
    lifecycle = encode_terms(LifecycleTerms(
        adjudication=Adjudication(version=1, dispute=_AUTHORITY, dispute_window_seconds=604800,
                                  case_hold_max_seconds=None),
        early_termination=EarlyTermination(version=1, settles_through="last_boundary", entitlements={
            "payer": Entitlement(notice_seconds=0, settles_through="started_period"),
        }),
        delivery_deadline_seconds=1200,
    ))
    price = SettlementPrice(asset="USD/6", rates=[RateValue(field="amount", per="hour", value=2_500_000)])
    settlement = {
        "schema": _PAYMENTS, "payee_account": _PAYEE, "window": "PT5M",
        "period": "PT15M", "reserve_ahead_seconds": 1800,
    }
    return SettlementOption(
        option_id=derive_settlement_option_id(price=price, settlement=settlement, lifecycle=lifecycle),
        price=price, settlement=settlement, lifecycle=lifecycle,
    ).model_dump(mode="json")


async def test_a_cached_rate_option_whose_treatment_is_withdrawn_is_refused_through_the_app(
    tmp_path,
) -> None:
    """The listing record is seeded with a rate option a storefront declaring
    ``returned`` publishes, while this storefront declares only ``charged``. A
    buyer selecting it is answered with the signed 409 asking for a refetch, and
    nothing is kept."""
    narrowed = RateServicing({_PAYMENTS: RateServicingDeclaration(
        _PAYMENTS, frozenset({"charged"}), False,
    )})
    runtime = _payments_runtime(str(tmp_path / "storefront.db"), narrowed)
    option = _on_demand_option()
    await _insert_listing(runtime, settlement_options=[option])
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            with pytest.raises(StorefrontClientError) as refused:
                await buyer.negotiate_new(
                    listing_id="listing-1",
                    initial_amount=625_000,
                    provision_terms=_opening()["provision_terms"],
                    settlement_selection={
                        "option_id": option["option_id"],
                        "settlement": {"schema": _PAYMENTS, "payer_account": _PAYEE},
                        "expiration_unix": int(time.time()) + 3600,
                    },
                    selection_only=True,
                )
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            threads = await admin.list_negotiations("listing-1")

    assert refused.value.status_code == 409
    assert "settlement_option_withdrawn_refetch" in str(refused.value)
    assert "does not declare returned" in str(refused.value)
    assert threads.count == 0
    _nothing_accepted(runtime)


# A recurring selection over ``recurring_world``: options the composition's
# installed recurring encoder published, then selected through the app.


def _negotiation_rows(db) -> list[tuple]:
    with sqlite3.connect(db.db_path) as connection:
        return connection.execute(
            "SELECT * FROM negotiation_threads ORDER BY negotiation_id"
        ).fetchall()


async def test_a_cached_recurring_selection_whose_treatment_is_withdrawn_is_refused(
    tmp_path,
) -> None:
    """A buyer holding a recurring option published under the full declaration
    selects it after the storefront stops declaring one of its treatments: the
    seller answers the signed 409 asking for a refetch, and writes no negotiation."""
    async with recurring_world(tmp_path) as world:
        report = await world.publish()
        (listing_id,) = [
            item["listing_id"] for item in report["actions"] if item["action"] == "publish"
        ]
        options = (await world.admin.get_listing(listing_id)).extra["settlement_options"]
        on_demand = next(
            option for option in options
            if "period" in option["settlement"]
            and "payee" not in option["lifecycle"]["early_termination"]["entitlements"]
        )
        world.declare(frozenset({"charged"}))
        before = _negotiation_rows(world.db)

        with pytest.raises(StorefrontClientError) as refused:
            await world.buyer.negotiate_new(
                listing_id=listing_id,
                initial_amount=1,
                provision_terms={"kind": "bare_metal.v2", "version": 1, "payload": {
                    "duration_seconds": 3600,
                    "ssh_public_key": "ssh-ed25519 fixture",
                    "access_method": "ssh",
                }},
                settlement_selection={
                    "option_id": on_demand["option_id"],
                    "settlement": {"schema": RECURRING_MECHANISM, "payer_account": RECURRING_PAYEE},
                },
                selection_only=True,
            )

        assert refused.value.status_code == 409
        assert "settlement_option_withdrawn_refetch" in str(refused.value)
        assert "does not declare returned" in str(refused.value)
        assert _negotiation_rows(world.db) == before


#: The shortest recurring horizon the runway admits for a buyer naming no start:
#: the approval window, then the delivery deadline, then one whole period.
_MINIMUM_HORIZON = APPROVAL_WINDOW_SECONDS + DELIVERY_DEADLINE_SECONDS + PERIOD_SECONDS


async def test_a_horizon_leaving_no_runway_is_refused_naming_the_minimum_that_passes(
    tmp_path,
) -> None:
    """A recurring horizon must leave the delivery deadline and one period after
    the latest approval the option permits: 300 + 1200 + 900 seconds here. One
    second short is refused before any negotiation is written, naming that
    minimum so the buyer can re-propose it."""
    async with recurring_world(tmp_path) as world:
        report = await world.publish()
        (listing_id,) = [
            item["listing_id"] for item in report["actions"] if item["action"] == "publish"
        ]
        options = (await world.admin.get_listing(listing_id)).extra["settlement_options"]
        on_demand = next(
            option for option in options
            if "period" in option["settlement"]
            and "payee" not in option["lifecycle"]["early_termination"]["entitlements"]
        )
        before = _negotiation_rows(world.db)

        with pytest.raises(StorefrontClientError) as refused:
            await world.buyer.negotiate_new(
                listing_id=listing_id,
                # One period at the clause's 2.5 an hour, in base units.
                initial_amount=625_000,
                provision_terms={"kind": "bare_metal.v2", "version": 1, "payload": {
                    "duration_seconds": _MINIMUM_HORIZON - 1,
                    "ssh_public_key": "ssh-ed25519 fixture",
                    "access_method": "ssh",
                }},
                settlement_selection={
                    "option_id": on_demand["option_id"],
                    "expiration_unix": 2_147_483_647,
                    "settlement": {"schema": RECURRING_MECHANISM, "payer_account": RECURRING_PAYEE},
                },
                selection_only=True,
            )

        assert (
            f"The horizon leaves no runway: minimum duration_seconds is {_MINIMUM_HORIZON}"
            in str(refused.value)
        )
        assert _negotiation_rows(world.db) == before


# -- unbacked listings ---------------------------------------------------------

#: An unbacked listing as publication records it: its hardware and region, and
#: no host, physical host, or access methods, since nothing delivers a machine.
_UNBACKED_LISTING = {
    "capacity_backing": "unbacked",
    **LISTING_HARDWARE,
    "kind": "bare_metal.v2",
}


def _unbacked_source(**changes) -> SourceSite:
    """The seeded unbacked listing's site, its pool declaring itself unbacked."""
    return SourceSite(listing_source_projection(backing=UNBACKED, **changes))


def _unbacked_view_naming_a_host() -> dict:
    """The seeded unbacked listing's projection with its view naming a host, a
    delivery term its pool's backing forbids, so bare metal refuses it whole."""
    projection = copy.deepcopy(listing_source_projection(backing=UNBACKED))
    resource = projection["resource_pools"][0]["resources"][0]
    resource["publication_views"]["bare_metal.v2"]["host_id"] = "machine-1"
    return projection


async def _insert_unbacked_listing(
    runtime: BareMetalStorefrontRuntime,
    *,
    accepted_escrows: list[dict] | None = None,
    demands: list[dict] | None = None,
    settlement_options: list[dict] | None = None,
) -> None:
    await runtime.db.upsert_bare_metal_listing(
        listing_id="listing-1",
        status="open",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
        seller_principal=runtime.seller_principal,
        storefront_url=runtime.storefront_url,
        site_id="site-a",
        pool_id="pool-a",
        physical_resource_id="resource-1",
        listing=dict(_UNBACKED_LISTING),
        accepted_escrows=accepted_escrows or [],
        demands=demands,
        settlement_options=settlement_options,
    )


@pytest.mark.parametrize("available", [True, False], ids=["free", "reported-taken"])
async def test_a_bargaining_round_on_an_unbacked_listing_is_refused_for_access(
    tmp_path, available
) -> None:
    """The listing is seeded with an escrow, which publication never gives an
    unbacked listing, so that a bargaining opening passes pricing and reaches
    seller policy. The listing names no access method, so the SSH access the
    buyer asks for is not listed: the opening is refused for that, not for
    availability, which an unbacked listing is never judged against, and the
    recheck reads the held projection without calling the site."""
    site = _unbacked_source(available=available)
    runtime = replace(_runtime(str(tmp_path / "storefront.db")), **_sourced(site))
    await _insert_unbacked_listing(
        runtime,
        accepted_escrows=[
            {
                "chain_name": "anvil",
                "escrow_address": ESCROW,
                "literal_fields": {"token": TOKEN},
                "rates": [{"field": "amount", "per": "hour", "value": "100"}],
            },
        ],
        demands=AUTHORIZED,
    )
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        loaded = site.calls
        async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
            with pytest.raises(StorefrontClientError) as refused:
                await _negotiate(buyer)
        opening_calls = site.calls - loaded
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            threads = await admin.list_negotiations("listing-1")

    assert refused.value.status_code == 409
    assert "bare_metal_access_method_not_listed" in str(refused.value)
    assert "no_matching_inventory" not in str(refused.value)
    assert threads.count == 0
    assert opening_calls == 0


def _contact_option() -> dict:
    params = {
        "profile": "default",
        "channel": "email",
        "terms": "Introduction.",
        "claimant_principal": SELLER_SIGNER.identity.model_dump(mode="json"),
    }
    return {
        "option_id": derive_settlement_option_id(
            price={"asset": "introduction", "rates": []},
            settlement={"schema": CONTACT_MECHANISM, **(params or {})},
        ),
        "price": {"asset": "introduction", "rates": []},
        "settlement": {"schema": CONTACT_MECHANISM, **(params or {})},
    }


def _contact_runtime(path: str, site: SourceSite) -> BareMetalStorefrontRuntime:
    """A storefront settling by introduction alone, with a contact for its one
    site; the address is a reserved example domain, never a real mailbox."""
    domain = get_market_domain_contract()
    migrate_storefront_database(path)
    return BareMetalStorefrontRuntime(
        db=SQLiteClient(path, domain=domain),
        introduction_custody=custody_store(path),
        domain=domain,
        seller_principal=SELLER_SIGNER.identity,
        admin_principals=TrustedIdentitySet(identities=(ADMIN_SIGNER.identity,)),
        storefront_url="http://seller:8000",
        site_bindings=(
            BareMetalSiteBinding(
                site_id="site-a", service_peer="site-a-peer", authority_url="http://site-a"
            ),
        ),
        **_sourced(site),
        marketplace_signer=SELLER_SIGNER,
        settlement_composition=BareMetalStorefrontSettlementComposition.from_raw_config(
            {
                "priority": [CONTACT_MECHANISM],
                "contact": {
                    "enabled": True,
                    "contact_payload": {"email": "sales@seller.invalid"},
                    "profiles": {"default": {"channel": "email", "terms": "Introduction."}},
                },
            }
        ),
    )


async def _open_contact(app, option: dict) -> dict | StorefrontClientError:
    """An exact selection of the seeded listing's introduction option, as a
    buyer requesting an introduction opens: the accept reply, or the refusal."""
    async with _typed(app, BUYER_SIGNER, "buyer") as buyer:
        try:
            return await buyer.negotiate_new(
                listing_id="listing-1",
                initial_amount=None,
                provision_terms={
                    "kind": "bare_metal.v2",
                    "version": 1,
                    "payload": {"duration_seconds": 3600, "access_method": "none"},
                },
                proposal_fields={},
                settlement_selection={
                    "option_id": option["option_id"],
                    "settlement": {"schema": CONTACT_MECHANISM},
                    "expiration_unix": int(time.time()) + 3600,
                },
                selection_only=True,
                buyer_agent_url="https://buyer.example",
            )
        except StorefrontClientError as exc:
            return exc


async def _select_contact(site: SourceSite, tmp_path):
    """Open on the seeded unbacked contact listing with an exact selection of
    its introduction option.

    Returns the accept reply or the refusal, the thread count, the calls the
    opening made to the site, and the runtime.
    """
    runtime = _contact_runtime(str(tmp_path / "storefront.db"), site)
    option = _contact_option()
    await _insert_unbacked_listing(runtime, settlement_options=[option])
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        loaded = site.calls
        outcome = await _open_contact(app, option)
        opening_calls = site.calls - loaded
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            threads = await admin.list_negotiations("listing-1")
    return outcome, threads.count, opening_calls, runtime


@pytest.mark.parametrize("available", [True, False], ids=["free", "reported-taken"])
async def test_an_unbacked_listing_is_accepted_by_introduction_free_or_taken(
    tmp_path, available
) -> None:
    """Spec scenario "An unbacked listing's resource reads as unavailable", and
    the acceptance of "An unbacked bare-metal listing is accepted": with the
    site's ledger reporting the machine free or taken, the recheck matches the
    held declaration with no site call and the introduction is accepted. Its
    reveal is the introduction routes' tests' case."""
    site = _unbacked_source(available=available)

    outcome, threads, opening_calls, _ = await _select_contact(site, tmp_path)

    assert isinstance(outcome, dict), outcome
    assert outcome["action"] == "accept"
    assert threads == 1
    assert opening_calls == 0


@pytest.mark.parametrize(
    ("site", "status", "reason"),
    [
        pytest.param(
            _unbacked_source(pool_id="pool-b"), 409, "no_matching_declaration",
            id="resource moved to another pool",
        ),
        pytest.param(
            _unbacked_source(capacity={"units": 1, "gpu_count": 4, "ram_gb": 2048}),
            409, "no_matching_declaration", id="fewer GPUs declared",
        ),
        pytest.param(
            _unbacked_source(region="eu-central"), 409, "no_matching_declaration",
            id="region moved",
        ),
        pytest.param(
            SourceSite(error=ConnectionError("site unreachable")), 503,
            "listing_source_unverifiable", id="site not held",
        ),
        pytest.param(
            SourceSite(_unbacked_view_naming_a_host()), 503,
            "listing_source_unverifiable", id="generation refused",
        ),
    ],
)
async def test_an_unbacked_listing_is_refused_only_by_its_declaration(
    tmp_path, site, status, reason
) -> None:
    """Spec scenario "An unbacked listing's resource moves to another pool",
    and the declared-match and retryable refusals an unbacked listing shares
    with a backed one, "The held generation is refused" among them. The
    refusal names its reason code only, so which declared mismatch refused an
    opening is the inventory guard's unit tests' to show."""
    outcome, threads, opening_calls, _ = await _select_contact(site, tmp_path)

    assert isinstance(outcome, StorefrontClientError), outcome
    assert outcome.status_code == status
    assert reason in str(outcome)
    assert threads == 0
    assert opening_calls == 0


async def test_an_unbacked_listing_whose_site_is_unconfirmed_is_refused_as_retryable(
    tmp_path,
) -> None:
    """Spec scenario "An unbacked listing's site is stale", and an expired
    confirmation: the held generation still declares the listing's source, yet
    an unbacked listing, like a backed one, is confirmed only by a generation
    polled within the window. Each refusal calls no site and records nothing."""
    site = _unbacked_source()
    now: list[datetime] = []
    runtime = replace(
        _contact_runtime(str(tmp_path / "storefront.db"), site),
        source_confirmation_seconds=60,
        source_confirmation_clock=lambda: now[0],
    )
    option = _contact_option()
    await _insert_unbacked_listing(runtime, settlement_options=[option])
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        async with _typed(app, ADMIN_SIGNER, "admin") as admin:
            loaded = _confirmed_at(await admin.get_system_status())
            now.append(loaded + timedelta(seconds=61))
            calls = site.calls
            expired = await _open_contact(app, option)
            expired_calls = site.calls - calls

            # The site's next poll fails: the held generation is now stale.
            site.error = ConnectionError("site unreachable")
            await admin.admin_run_lifecycle_cycle("site-projections")
            now[0] = loaded + timedelta(seconds=1)
            calls = site.calls
            stale = await _open_contact(app, option)
            stale_calls = site.calls - calls
            threads = await admin.list_negotiations("listing-1")

    for refused in (expired, stale):
        assert isinstance(refused, StorefrontClientError), refused
        assert refused.status_code == 503
        assert "listing_source_unverifiable" in str(refused)
    assert expired_calls == stale_calls == 0
    assert threads.count == 0

