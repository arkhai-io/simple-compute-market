from __future__ import annotations

import asyncio
import threading
from dataclasses import replace
from importlib.metadata import entry_points

import httpx
import pytest
from fastapi import APIRouter, Depends
from market_authenticated_requests import AdmissionCore, RouteAdmission
from storefront_client import StorefrontClient
from market_alkahest import ReleaseModelError
from market_alkahest.dev_chain import anvil_address_book_path
from market_core import DomainCapability
from core_storefront.domain_plugins import STOREFRONT_CONTRIBUTION_GROUP
from core_storefront.domain_registry import StorefrontDomainRegistryError
from core_storefront.identity_authority import (
    SERVICE_PEER_AUTHORITY,
    StorefrontIdentityAuthority,
)

from market_capacity_publication import PoolBoundUnavailable
from market_deal_servicing import PoolBound
from market_identity import Ed25519Signer, Eip191Signer, ExactRetry, TrustedIdentitySet
from market_settlement_runtime import SettlementPublicationClause
from settlement_compositions import alkahest_composition
from custody_keysets import custody_store
from arkhai_bare_metal_storefront.alkahest_lifecycle import BareMetalAlkahestLifecycle
from arkhai_bare_metal_storefront.lifecycle_steps import register_bare_metal_loops
from arkhai_bare_metal_storefront.settlement_stages import DeclinedServicing
from arkhai_bare_metal_storefront.migrations import migrate_storefront_database
from arkhai_bare_metal_storefront.runtime import BareMetalStorefrontRuntime
from arkhai_bare_metal_storefront.sqlite_client import SQLiteClient
from arkhai_bare_metal_storefront.contribution import (
    BARE_METAL_STOREFRONT_CONTRIBUTION,
)
from arkhai_bare_metal_storefront.domain_runtime import get_market_domain_contract
from arkhai_bare_metal_storefront.fulfillment_service import fulfill_bare_metal
from arkhai_bare_metal_storefront.publication_composition import build_publication_cycle
from arkhai_bare_metal_storefront.config import BareMetalConfigurationError
from arkhai_bare_metal_storefront.runtime import build_runtime_from_configuration
from arkhai_bare_metal_storefront.server import (
    build_bare_metal_storefront_app,
    build_bare_metal_storefront_registry,
)
from arkhai_bare_metal_storefront.settlement_composition import (
    BareMetalStorefrontSettlementComposition,
)
from arkhai_bare_metal_storefront.startup_refusal import BareMetalStartupError
from held_loops import held_loop_controller
from signed_sites import SignedSite, SignedSites
from storefront_configuration import (
    ADMIN,
    CONTACT_SECTION,
    REGISTRY_URL,
    SELLER,
    SITE,
    SITE_ID,
    publishable_configuration,
    write_configuration,
)


COMPOSITION_SIGNER = Eip191Signer(bytes.fromhex("66" * 32))
# A second site authority's development key; never used on any public network.
OTHER_SITE = Eip191Signer(bytes.fromhex("77" * 32))


def _registry(domain=None):
    return build_bare_metal_storefront_registry(
        domain=domain or get_market_domain_contract()
    )


def test_app_injects_validated_bare_metal_contract_and_router() -> None:
    def routers(core: AdmissionCore) -> tuple[APIRouter, ...]:
        router = APIRouter()
        admission = RouteAdmission(core, operation="healthz_read", roles={"admin"}, exact_retry=ExactRetry.RERUN)

        @router.get("/healthz", dependencies=[Depends(admission)])
        def health() -> dict[str, str]:
            return {"status": "ok"}

        return (router,)

    app = build_bare_metal_storefront_app(
        registry=_registry(),
        routers=routers,
        root_path="/bare-metal",
    )

    assert app.title == "Arkhai Bare-Metal Storefront"
    assert app.root_path == "/bare-metal"
    assert app.state.storefront_binding.offering_mode == "bare_metal"
    assert "/healthz" in {route.path for route in app.routes}


def test_app_rejects_inconsistent_domain_before_startup() -> None:
    invalid = replace(
        get_market_domain_contract(),
        fulfillment=None,
    )

    with pytest.raises(
        StorefrontDomainRegistryError,
        match="provides no implementation",
    ):
        build_bare_metal_storefront_app(registry=_registry(invalid))


def test_runnable_http_contract_includes_fulfillment_claims() -> None:
    app = build_bare_metal_storefront_app(registry=_registry())
    paths = set(app.openapi()["paths"])

    assert {
        "/api/v1/listings",
        "/api/v1/listings/{listing_id}",
        "/api/v1/negotiate/new",
        "/api/v1/negotiate/{negotiation_id}",
        "/api/v1/settle/{escrow_uid}",
        "/api/v1/settle/{escrow_uid}/status",
        "/api/v1/fulfillments/{negotiation_id}/status",
        "/api/v1/fulfillments/{negotiation_id}/result",
        "/api/v1/negotiations/{negotiation_id}/lifecycle",
        "/api/v1/capacity/reservations/{capacity_reservation_id}/lease-ended",
        "/api/v1/admin/pause",
        "/api/v1/admin/resume",
        "/api/v1/system/status",
        "/health",
    } <= paths
    # Settlement starts fulfillment; no buyer request begins it.
    assert "/api/v1/fulfillments/begin" not in paths
    assert DomainCapability.FULFILLMENT in (
        get_market_domain_contract().declared_capabilities
    )
    settle_schema = app.openapi()["components"]["schemas"]["BareMetalSettleRequest"]
    assert set(settle_schema["properties"]) == {
        "negotiation_id",
        "buyer_principal",
        "buyer_evm_address",
    }


def test_registry_injects_exact_contract_binding_without_publication_source() -> None:
    contract = get_market_domain_contract()
    registry = _registry(contract)
    registration = registry.resolve_mode("bare_metal")

    app = build_bare_metal_storefront_app(registry=registry)

    assert registration.contract is contract
    assert registry.resolve(registration.binding) is contract
    assert app.state.storefront_binding == registration.binding
    assert app.state.market_domains == registry.projection()
    assert not hasattr(app.state, "publication_source")


@pytest.mark.asyncio
async def test_lifespan_exposes_exact_bare_metal_runtime_without_global_lookup(
    tmp_path,
) -> None:
    """The lifespan installs the exact runtime it was given, starts its loops on
    that runtime's own controller, and on shutdown stops them and uninstalls it."""
    runtime = _direct_runtime(tmp_path, loop_controller_factory=held_loop_controller)
    app = build_bare_metal_storefront_app(
        registry=_registry(runtime.domain),
        runtime=runtime,
    )

    async with app.router.lifespan_context(app):
        assert app.state.storefront_container is runtime
        assert app.state.storefront_container.domain is runtime.domain
        started = runtime.loops.registered_loop_names()
    assert app.state.storefront_container is None
    assert started == [
        "deal_servicing", "delivery_recovery", "negotiation_watchdog", "payment_reconciliation",
        "publication", "settlement_servicing",
    ]
    assert runtime.loops.registered_loop_names() == []


def test_installed_contribution_exposes_complete_bare_metal_contract() -> None:
    contribution = BARE_METAL_STOREFRONT_CONTRIBUTION
    matching = [
        entry_point
        for entry_point in entry_points(group=STOREFRONT_CONTRIBUTION_GROUP)
        if entry_point.name == "bare_metal"
    ]
    contract = contribution.build_contract()

    assert len(matching) == 1
    assert matching[0].load() is contribution
    assert contribution.contribution_id == "bare_metal"
    assert contract is get_market_domain_contract()
    assert contract.publication is not None
    assert contract.storefront is not None
    assert contract.settlement is not None
    assert contract.fulfillment is not None
    assert contract.fulfillment.fulfill is fulfill_bare_metal


def _direct_runtime(tmp_path, **overrides):
    domain = get_market_domain_contract()
    migrate_storefront_database(tmp_path / "storefront.db")
    values = dict(
        db=SQLiteClient(str(tmp_path / "storefront.db"), domain=domain),
        introduction_custody=custody_store(tmp_path / "storefront.db"),
        domain=domain,
        seller_principal=COMPOSITION_SIGNER.identity,
        admin_principals=TrustedIdentitySet(identities=(COMPOSITION_SIGNER.identity,)),
        storefront_url="http://seller:8000",
        marketplace_signer=COMPOSITION_SIGNER,
    )
    values.update(overrides)
    return BareMetalStorefrontRuntime(**values)


async def test_a_runtime_without_a_settlement_composition_has_no_settlement(
    tmp_path,
) -> None:
    runtime = _direct_runtime(
        tmp_path, seller_evm_address="0x" + "33" * 20
    )

    assert runtime.settlement_worker is None
    # The four servicing loops are registered whatever is composed; with no
    # worker and no payments, their steps have nothing to do.
    assert await runtime.loops.run_cycle("settlement-servicing") == {
        "loop": "settlement_servicing", "processed": 0,
    }
    assert await runtime.loops.run_cycle("payment-reconciliation") == {
        "loop": "payment_reconciliation", "attempted": 0, "failed": 0,
    }
    with pytest.raises(RuntimeError, match="no bare-metal settlement mechanism is configured"):
        runtime.settlement_service()
    health = await runtime.health()
    assert health["checks"]["commercial_settlement"] == "unavailable"


async def test_an_alkahest_only_runtime_composes_the_worker_and_its_step(
    tmp_path,
) -> None:
    chain_clients = {"anvil": object()}
    runtime = _direct_runtime(
        tmp_path,
        seller_evm_address="0x" + "33" * 20,
        settlement_composition=alkahest_composition(
            COMPOSITION_SIGNER,
            wallet="0x" + "33" * 20,
            chain_clients=chain_clients,
        ),
    )

    assert runtime.settlement_worker is not None
    assert "settlement-servicing" in runtime.loops.step_routes()
    service = runtime.settlement_service()
    assert service.chain_clients == chain_clients
    health = await runtime.health()
    assert health["checks"]["commercial_settlement"] == "ok"




async def test_each_entry_composes_its_own_obligation_servicing(tmp_path) -> None:
    runtime = _direct_runtime(
        tmp_path,
        seller_evm_address="0x" + "33" * 20,
        settlement_composition=alkahest_composition(
            COMPOSITION_SIGNER,
            wallet="0x" + "33" * 20,
            chain_clients={"anvil": object()},
        ),
    )

    # Alkahest delivers through its lifecycle; contact exchange's reveal binds
    # its own obligation, so its entry declines; payments has no obligations.
    assert isinstance(
        runtime.obligation_servicing["alkahest.v1"], BareMetalAlkahestLifecycle
    )
    assert isinstance(
        runtime.obligation_servicing["contact-exchange.v1"], DeclinedServicing
    )
    assert "arkhai.payments.v1" not in runtime.obligation_servicing


async def test_a_root_that_enables_no_payment_reports_settlement_unconfigured(
    tmp_path,
) -> None:
    # The Alkahest section stays configured, for the deals accepted under it,
    # while nothing is enabled for new ones.
    runtime = _direct_runtime(
        tmp_path,
        seller_evm_address="0x" + "33" * 20,
        settlement_composition=alkahest_composition(
            COMPOSITION_SIGNER,
            wallet="0x" + "33" * 20,
            chain_clients={"anvil": object()},
            enabled=False,
        ),
        fulfillment_client=object(),
    )

    health = await runtime.health()

    assert health["checks"]["commercial_settlement"] == "unconfigured"
    # A deliberate choice is reported, not counted as a degradation.
    assert health["status"] == "ok"
    assert runtime.settlement_worker is not None


async def test_a_contradictory_release_model_refuses_startup(tmp_path) -> None:
    def contradictory_runtime() -> BareMetalStorefrontRuntime:
        return _direct_runtime(
            tmp_path,
            seller_evm_address="0x" + "33" * 20,
            settlement_composition=alkahest_composition(
                COMPOSITION_SIGNER,
                wallet="0x" + "33" * 20,
                chain_clients={"anvil": object()},
                section={
                    "release_models": ["oracle_gated", "interruptible"],
                    "trusted_oracle_addresses": ["0x" + "cd" * 20],
                    "interruptible_oracle_addresses": ["0x" + "cd" * 20],
                },
            ),
        )

    app = build_bare_metal_storefront_app(
        registry=_registry(), runtime_factory=contradictory_runtime
    )

    with pytest.raises(ReleaseModelError, match="cannot deliver"):
        async with app.router.lifespan_context(app):
            pass
    # Refused while composing its services: no storefront was ever installed.
    assert getattr(app.state, "storefront_container", None) is None


async def test_an_oracle_gated_section_composes(tmp_path) -> None:
    runtime = _direct_runtime(
        tmp_path,
        seller_evm_address="0x" + "33" * 20,
        settlement_composition=alkahest_composition(
            COMPOSITION_SIGNER,
            wallet="0x" + "33" * 20,
            chain_clients={"anvil": object()},
            section={
                "release_models": ["oracle_gated"],
                "trusted_oracle_addresses": ["0x" + "cd" * 20],
            },
        ),
    )

    assert runtime.settlement_worker is not None


# -- composed from the configuration files -------------------------------------
#
# The server composes its runtime only from its configuration files, so the
# tests above, which construct a runtime directly, cannot see a defect there.
# Each case below writes the files under a temporary XDG_CONFIG_HOME, as a
# deployment mounts them; every value is a development fixture.


ALKAHEST_SECTION = {
    "enabled": True,
    "release_models": ["recipient"],
    "trusted_oracle_addresses": [],
    "interruptible_oracle_addresses": [],
}
# Anvil's first published development account: a key and the address it signs
# as, so the seller wallet names one account. Never use it on a public network.
WALLET_ADDRESS = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266"
WALLET_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
CHAINS = {"anvil": {"rpc_url": "http://anvil.test:8545"}}


class ChainClients:
    """Stands in for the Alkahest client constructor, the boundary to the
    chain: it records the policy it is given and builds each chain's client
    from ``built``."""

    def __init__(self) -> None:
        self.policies: list = []
        self.built = {"anvil": object()}

    def __call__(self, policy):
        self.policies.append(policy)
        return lambda chain_name: self.built[chain_name]


def _refused_rpc(rpc_url, method, params, timeout):
    raise ConnectionRefusedError("connection refused")


def _alkahest(document: dict, *, enabled: bool = True) -> dict:
    settlement = document["Settlement"]
    settlement["alkahest"] = {**ALKAHEST_SECTION, "enabled": enabled}
    if enabled:
        settlement["priority"] = ["alkahest.v1", "contact-exchange.v1"]
    return document


def _migrated_configuration(monkeypatch, tmp_path, document=None, *, secrets=None) -> None:
    """Write the configuration files, and migrate the database they name, as
    the storefront's migration command does before ``serve``."""
    if document is None:
        document = publishable_configuration(tmp_path / "storefront.db")
    write_configuration(monkeypatch, tmp_path, document, secrets=secrets)
    migrate_storefront_database(document["db_path"])


def _configured_runtime(monkeypatch, tmp_path, document=None, *, secrets=None, **kwargs):
    _migrated_configuration(monkeypatch, tmp_path, document, secrets=secrets)
    return build_runtime_from_configuration(**kwargs)


def test_the_runtime_takes_its_principal_and_administrators_from_configuration(
    monkeypatch, tmp_path
):
    runtime = _configured_runtime(monkeypatch, tmp_path)

    assert runtime.seller_principal == SELLER.identity
    assert runtime.marketplace_signer.identity == SELLER.identity
    assert runtime.admin_principals.identities == (ADMIN.identity,)
    assert runtime.storefront_url == "http://seller:8000"
    assert [binding.site_id for binding in runtime.site_bindings] == [SITE_ID]
    assert runtime.pool_override_service() is not None


def test_the_runtime_s_composition_reads_pool_deadlines_from_its_projection_state(monkeypatch, tmp_path):
    """The composition's pool port is the runtime's one projection state, so
    publication caps a compute option at the deadline that state holds."""
    runtime = _configured_runtime(monkeypatch, tmp_path)
    asked: list[tuple[str, str | None]] = []
    monkeypatch.setattr(
        runtime.site_projections, "pool_delivery_deadline",
        lambda site_id, pool_id: asked.append((site_id, pool_id)) or 900,
    )

    assert runtime.settlement_composition.delivery_deadline_for_pool(SITE_ID, "pool-1") == 900
    assert asked == [(SITE_ID, "pool-1")]


@pytest.mark.parametrize(("answer", "read"), [(900, 900), (None, None), ("unavailable", PoolBound.UNAVAILABLE)])
def test_the_runtime_reads_pool_bounds_from_its_projection_state(monkeypatch, tmp_path, answer, read):
    """A deal's registration and each servicing cycle read its pool's bound
    through the runtime's one projection state; a pool it cannot read answers
    unavailable."""
    runtime = _configured_runtime(monkeypatch, tmp_path)
    asked: list[tuple[str, str]] = []

    def projected(site_id, pool_id):
        asked.append((site_id, pool_id))
        if answer == "unavailable":
            raise PoolBoundUnavailable("no generation held")
        return answer

    monkeypatch.setattr(runtime.site_projections, "pool_unconfirmed_funding", projected)

    assert runtime.db.pool_bound(SITE_ID, "pool-1") == read
    assert runtime.lifecycle.servicing().pool_bound(SITE_ID, "pool-1") == read
    assert asked == [(SITE_ID, "pool-1")] * 2


def _started_app(monkeypatch, tmp_path, document=None, *, migrated=True):
    """The app over a runtime composed from the configuration files, only the
    site's transport replaced and its loops held, so starting it seeds the peers
    and loads the site without any timer publishing. Unless ``migrated`` is
    false, the database the files name is migrated first."""
    if migrated:
        _migrated_configuration(monkeypatch, tmp_path, document)
    else:
        write_configuration(
            monkeypatch,
            tmp_path,
            publishable_configuration(tmp_path / "storefront.db") if document is None else document,
        )
    sites = SignedSites({"site-a.test": SignedSite(SITE)})
    domain = get_market_domain_contract()
    composed = []

    def runtime_factory():
        composed.append(
            replace(
                build_runtime_from_configuration(domain=domain, site_clients=sites.factories()),
                loop_controller_factory=held_loop_controller,
            )
        )
        return composed[-1]

    return build_bare_metal_storefront_app(
        registry=_registry(domain), runtime_factory=runtime_factory
    ), composed


def _durable_peer(db_path, peer_id: str = "site_a_authority"):
    return StorefrontIdentityAuthority(str(db_path)).status(
        authority=SERVICE_PEER_AUTHORITY, subject=peer_id
    )


async def test_startup_seeds_each_sites_service_peer_into_durable_identity_state(
    monkeypatch, tmp_path
):
    """Application startup: composing the runtime writes no identity state, and
    the lifespan's start seeds each site's peer before anything calls a site, so
    the trust its responses and callbacks verify against holds the peer's
    principal. The site is bound to its peer, not a principal."""
    runtime = _configured_runtime(monkeypatch, tmp_path)
    with pytest.raises(KeyError):
        _durable_peer(runtime.db.db_path)

    app, composed = _started_app(monkeypatch, tmp_path)
    async with app.router.lifespan_context(app):
        (started,) = composed
        trusted = started.service_peer_trust.site_trusted_set(SITE_ID).identities
        loaded = started.site_projections.status()[SITE_ID]["resource_pool"].state

    assert started.site_bindings[0].service_peer == "site_a_authority"
    assert trusted == (SITE.identity,)
    assert loaded == "loaded"
    durable = _durable_peer(started.db.db_path)
    assert durable.primary == SITE.identity
    assert durable.role == "service"


async def test_configuration_that_no_longer_covers_a_seeded_peer_is_refused(
    monkeypatch, tmp_path
):
    """Application startup: a peer already seeded owns its principals, so
    configuration naming another primary for it refuses the start rather than
    overwrite them (spec "Startup configuration is stale during rotation")."""
    app, _composed = _started_app(monkeypatch, tmp_path)
    async with app.router.lifespan_context(app):
        pass
    document = publishable_configuration(tmp_path / "storefront.db")
    document["Identity"]["service_peers"]["site_a_authority"]["principals"] = [
        OTHER_SITE.identity.model_dump(mode="json")
    ]
    restarted, _composed = _started_app(monkeypatch, tmp_path, document)

    with pytest.raises(RuntimeError, match="service peer 'site_a_authority' cannot be seeded"):
        async with restarted.router.lifespan_context(restarted):
            pass

    assert _durable_peer(tmp_path / "storefront.db").primary == SITE.identity


def test_every_interval_and_term_is_read_from_configuration(monkeypatch, tmp_path):
    document = publishable_configuration(tmp_path / "storefront.db")
    document.update(
        negotiation_timeout_seconds=900,
        negotiation_watchdog_interval=45,
        settlement_servicing_interval_seconds=12,
        payment_reconciliation_interval=8,
        pricing={
            "default_max_duration_seconds": 7200,
            "settlements": [
                {
                    "mechanism": "alkahest.v1",
                    "asset": "0x" + "9f" * 20,
                    "rate": "10",
                    "per": "hour",
                    "mechanism_input": {
                        "chain": "anvil",
                        "escrow_kind": "erc20_escrow_obligation_default",
                    },
                }
            ],
        },
        negotiation={"policies": ["escrow_shape_guard", "bisection"]},
    )

    runtime = _configured_runtime(monkeypatch, tmp_path, document)

    assert runtime.negotiation_watchdog.timeout_seconds == 900
    assert runtime.negotiation_watchdog.interval_seconds == 45
    assert runtime.negotiation_watchdog.terminal_state == "abandoned"
    assert runtime.settlement_servicing_interval_seconds == 12
    assert runtime.payment_reconciliation_interval_seconds == 8
    assert runtime.default_max_duration_seconds == 7200
    assert [clause.mechanism for clause in runtime.publication_clauses] == ["alkahest.v1"]
    assert runtime.negotiation_policies == ["escrow_shape_guard", "bisection"]


def test_the_servicing_loops_run_at_their_own_intervals_or_payment_reconciliations(
    monkeypatch, tmp_path
):
    """``deal-servicing`` and ``delivery-recovery`` run at the payment
    reconciliation interval until each states its own key."""
    document = publishable_configuration(tmp_path / "storefront.db")
    document.update(payment_reconciliation_interval=8, settlement_servicing_interval_seconds=12)
    unstated = register_bare_metal_loops(_configured_runtime(monkeypatch, tmp_path, document))
    document.update(deal_servicing_interval_seconds=5, delivery_recovery_interval_seconds=6)
    stated = register_bare_metal_loops(_configured_runtime(monkeypatch, tmp_path, document))

    assert (unstated["deal_servicing"], unstated["delivery_recovery"]) == (8, 8)
    assert (stated["deal_servicing"], stated["delivery_recovery"]) == (5, 6)


def test_the_fee_quote_sweep_runs_at_its_interval_while_a_payments_section_is_configured(
    monkeypatch, tmp_path
):
    """A payments section, even a disabled one, composes the sweep's timer at
    its ``fee_quote_retention_sweep_interval_seconds``; a configuration with no
    payments section composes neither the timer nor its step."""
    document = publishable_configuration(tmp_path / "storefront.db")
    unconfigured = _configured_runtime(monkeypatch, tmp_path, document)
    without = register_bare_metal_loops(unconfigured)
    document["Settlement"]["arkhai_payments"] = {
        "enabled": False,
        "fee_quote_retention_sweep_interval_seconds": 1234,
    }
    configured = _configured_runtime(monkeypatch, tmp_path, document)
    with_section = register_bare_metal_loops(configured)

    assert "fee_quote_retention" not in without
    assert "fee-quote-retention" not in unconfigured.loops.step_routes()
    assert with_section["fee_quote_retention"] == 1234
    assert configured.loops.step_routes()["fee-quote-retention"] == "fee_quote_retention"


def test_a_servicing_interval_that_is_not_positive_seconds_is_refused_by_key(monkeypatch, tmp_path):
    document = publishable_configuration(tmp_path / "storefront.db")
    document.update(delivery_recovery_interval_seconds=0)
    with pytest.raises(BareMetalConfigurationError, match="delivery_recovery_interval_seconds"):
        _configured_runtime(monkeypatch, tmp_path, document)


def test_the_seller_chain_defaults_when_none_is_configured(monkeypatch, tmp_path):
    assert _configured_runtime(monkeypatch, tmp_path).negotiation_policies is None


def test_an_unknown_seller_policy_is_refused_at_composition(monkeypatch, tmp_path):
    document = publishable_configuration(tmp_path / "storefront.db")
    document["negotiation"] = {"policies": ["no_such_policy"]}

    with pytest.raises(KeyError, match="no_such_policy"):
        _configured_runtime(monkeypatch, tmp_path, document)


def test_publication_reaches_every_configured_registry(monkeypatch, tmp_path):
    document = publishable_configuration(tmp_path / "storefront.db")
    second = "http://registry-b.test:8080"
    document["registry"]["urls"].append(second)
    document["registry"]["authorities"][second] = {
        "authority": "registry-b",
        "principals": [SITE.identity.model_dump(mode="json")],
    }

    configured = _configured_runtime(monkeypatch, tmp_path, document).registry_configuration

    assert configured.urls == (REGISTRY_URL, second)
    assert configured.authorities[second].authority == "registry-b"
    client = configured.client_factory(SELLER)()
    assert client.urls == [REGISTRY_URL, second]


#: Development-only registry token; it authorizes nothing anywhere.
REGISTRY_TOKEN = "dev-only-registry-token-not-a-secret"


def test_a_registry_token_in_the_secret_overlay_reaches_publication(monkeypatch, tmp_path):
    """The overlay's ``[registry.auth]`` is composed into the registry
    configuration publication and status open their clients from, keyed by the
    normalized URL whatever spelling the overlay used."""
    configured = _configured_runtime(
        monkeypatch,
        tmp_path,
        secrets=f'[registry.auth]\n"HTTP://Registry.Test:8080/" = "{REGISTRY_TOKEN}"\n',
    ).registry_configuration

    assert dict(configured.auth) == {REGISTRY_URL: REGISTRY_TOKEN}
    assert REGISTRY_TOKEN not in repr(configured)


def test_a_storefront_with_no_registry_token_sends_none(monkeypatch, tmp_path):
    assert dict(_configured_runtime(monkeypatch, tmp_path).registry_configuration.auth) == {}


def test_a_registry_token_naming_no_configured_registry_is_refused_at_startup(
    monkeypatch, tmp_path
):
    """Spec scenario: "A bare-metal registry pin or token names no configured
    registry"."""
    with pytest.raises(BareMetalStartupError) as refused:
        _configured_runtime(
            monkeypatch,
            tmp_path,
            secrets=(
                '[registry.auth]\n'
                f'"http://registry-typo.test:8080" = "{REGISTRY_TOKEN}"\n'
            ),
        )

    message = str(refused.value)
    assert "[registry.auth]" in message and "http://registry-typo.test:8080" in message
    assert REGISTRY_TOKEN not in message


def test_publication_clauses_that_do_not_compile_are_refused_at_startup(
    monkeypatch, tmp_path
):
    document = publishable_configuration(tmp_path / "storefront.db")
    document["pricing"] = {"settlements": [{"mechanism": "alkahest.v1"}]}

    with pytest.raises(RuntimeError, match=r"\[pricing\].settlements"):
        _configured_runtime(monkeypatch, tmp_path, document)


#: A configured clause; its asset is a deterministic development address, never
#: to be used on a public network.
_ALKAHEST_CLAUSE = {
    "mechanism": "alkahest.v1",
    "asset": "0x" + "9f" * 20,
    "rate": "10",
    "per": "hour",
    "mechanism_input": {"chain": "anvil", "escrow_kind": "erc20_escrow_obligation_default"},
}


def test_per_model_clauses_reach_the_publication_cycle(monkeypatch, tmp_path):
    """``[pricing.defaults.gpu.<model>]`` clauses are compiled at startup and
    composed into the cycle as the tier between the pool's hints and
    ``[pricing].settlements``; a model stating none adds no tier."""
    document = publishable_configuration(tmp_path / "storefront.db")
    document["pricing"] = {"defaults": {"gpu": {"H100": {"settlements": [_ALKAHEST_CLAUSE]}, "A100": {}}}}

    runtime = _configured_runtime(monkeypatch, tmp_path, document)
    composed = build_publication_cycle(
        runtime,
        registry_configuration=runtime.registry_configuration,
        cycle_factory=lambda **kwargs: kwargs,
    )

    assert {model: [clause.mechanism for clause in clauses]
            for model, clauses in runtime.publication_clauses_by_model.items()} == {
        "H100": ["alkahest.v1"]
    }
    assert composed["publication_clauses_by_model"] is runtime.publication_clauses_by_model


def test_per_model_clauses_that_do_not_compile_are_refused_at_startup(monkeypatch, tmp_path):
    document = publishable_configuration(tmp_path / "storefront.db")
    document["pricing"] = {"defaults": {"gpu": {"H100": {"settlements": [{"mechanism": "alkahest.v1"}]}}}}

    with pytest.raises(RuntimeError, match=r"\[pricing\.defaults\.gpu\.H100\]\.settlements"):
        _configured_runtime(monkeypatch, tmp_path, document)


@pytest.mark.parametrize("enabled", [True, False])
async def test_a_configured_alkahest_section_composes_its_client_and_worker(
    monkeypatch, tmp_path, enabled
):
    document = _alkahest(publishable_configuration(tmp_path / "storefront.db"), enabled=enabled)
    document["Settlement"]["alkahest"]["address_books"] = {"anvil": "addresses.json"}
    document["Wallet"] = {"address": WALLET_ADDRESS}
    document["Chains"] = CHAINS
    chain_clients = ChainClients()

    runtime = _configured_runtime(
        monkeypatch,
        tmp_path,
        document,
        secrets=f'[Wallet]\nprivate_key = "{WALLET_KEY}"\n',
        build_chain_client=chain_clients,
        chain_json_rpc=_refused_rpc,
    )

    assert "alkahest.v1" in runtime.settlement_clients
    # Composition builds no client; the probe's first step does.
    assert runtime.settlement_composition.resources["clients"] == {}
    await runtime.loops.run_cycle("alkahest-chain-probe")
    assert runtime.settlement_composition.resources["clients"] == chain_clients.built
    assert runtime.chain_config_paths == {"anvil": "addresses.json"}
    (policy,) = chain_clients.policies
    assert policy.chains[0].rpc_url == "http://anvil.test:8545"
    # The wallet key reaches the chain clients from the overlay, nowhere else.
    assert policy.private_key == WALLET_KEY
    assert WALLET_KEY not in repr(runtime)
    assert runtime.settlement_worker is not None
    assert "settlement-servicing" in runtime.loops.step_routes()
    # The chain's book, from the Alkahest section, reaches client construction.
    assert policy.chains[0].address_book == "addresses.json"
    # The chain probe owns the one live client map every consumer holds, and
    # readiness reads it through the composition's resources.
    probe = runtime.alkahest_chain_probe
    assert probe is not None
    assert probe.clients is runtime.chain_clients
    assert runtime.settlement_composition.resources["clients"] is probe.clients
    assert runtime.settlement_composition.resources["chain_probe"] is probe
    assert probe.chain_names == ("anvil",)
    assert probe.interval_seconds == 30.0
    assert runtime.loops.step_routes()["alkahest-chain-probe"] == "alkahest_chain_probe"


def test_every_consumer_holds_the_probes_map_while_it_is_empty(monkeypatch, tmp_path):
    """The map starts empty until the probe's first step builds the clients;
    servicing holds that same map, so each client the probe builds reaches it."""
    document = _alkahest(publishable_configuration(tmp_path / "storefront.db"))
    document["Wallet"] = {"address": WALLET_ADDRESS}
    document["Chains"] = CHAINS

    runtime = _configured_runtime(
        monkeypatch,
        tmp_path,
        document,
        secrets=f'[Wallet]\nprivate_key = "{WALLET_KEY}"\n',
        build_chain_client=ChainClients(),
    )

    probe = runtime.alkahest_chain_probe
    assert probe is not None and probe.clients == {}
    assert runtime.settlement_composition.chain_clients is probe.clients
    assert runtime.obligation_servicing["alkahest.v1"].chain_clients is probe.clients
    rebuilt = object()
    probe.clients["anvil"] = rebuilt
    assert runtime.obligation_servicing["alkahest.v1"].chain_clients["anvil"] is rebuilt


class _Chains:
    """Each chain's JSON-RPC endpoint and the SDK's construction over it: a
    chain answers once it is in ``answering``, and until then refuses both."""

    def __init__(self, urls: dict[str, str]) -> None:
        self.names_by_url = {url: name for name, url in urls.items()}
        self.answering: set[str] = set()

    def rpc(self, rpc_url, method, params, timeout):
        if self.names_by_url[rpc_url] not in self.answering:
            raise ConnectionRefusedError("connection refused")
        return hex(31337) if method == "eth_chainId" else "0x6080"

    def constructor(self, _policy):
        def construct(chain_name: str) -> object:
            if chain_name not in self.answering:
                raise ConnectionRefusedError("websocket upgrade refused")
            return f"client:{chain_name}"

        return construct


def _alkahest_status(report: dict) -> dict:
    (alkahest,) = [item for item in report["settlement"] if item["mechanism"] == "alkahest.v1"]
    return alkahest


async def test_the_registered_probe_loop_steps_the_probe_readiness_reads(
    monkeypatch, tmp_path
):
    """The composed runtime hands readiness the probe its ``alkahest-chain-probe``
    loop steps, over the map servicing holds: a chain whose client cannot be
    built reads unreachable in status, and once a stepped probe builds it,
    servicing holds the client and Alkahest is ready, with no restart."""
    chains = _Chains({"anvil": CHAINS["anvil"]["rpc_url"]})
    document = _alkahest(publishable_configuration(tmp_path / "storefront.db"))
    document["Wallet"] = {"address": WALLET_ADDRESS}
    document["Chains"] = {"anvil": {**CHAINS["anvil"], "chain_id": 31337}}
    document["Settlement"]["alkahest"]["address_books"] = {
        "anvil": str(anvil_address_book_path())
    }

    runtime = _configured_runtime(
        monkeypatch,
        tmp_path,
        document,
        secrets=f'[Wallet]\nprivate_key = "{WALLET_KEY}"\n',
        build_chain_client=chains.constructor,
        chain_json_rpc=chains.rpc,
    )
    await runtime.loops.run_cycle("alkahest-chain-probe")
    refused = _alkahest_status(await runtime.status())
    chains.answering.add("anvil")
    await runtime.loops.run_cycle("alkahest-chain-probe")
    reached = _alkahest_status(await runtime.status())

    assert [blocker["code"] for blocker in refused["blockers"]] == ["alkahest.chain_unreachable"]
    assert reached["ready"] is True
    assert runtime.obligation_servicing["alkahest.v1"].chain_clients == {
        "anvil": "client:anvil"
    }
    assert runtime.obligation_servicing["alkahest.v1"].chain_clients is (
        runtime.alkahest_chain_probe.clients
    )


async def test_status_reports_a_configured_chain_no_listing_publishes_on(
    monkeypatch, tmp_path
):
    """Status names nothing being published, so it judges every configured
    chain, as servicing a deal accepted on any of them needs."""
    book = str(anvil_address_book_path())
    chains = _Chains({"anvil": "http://anvil.test:8545", "base_sepolia": "http://base.test"})
    chains.answering.add("anvil")
    document = _alkahest(publishable_configuration(tmp_path / "storefront.db"))
    document["Wallet"] = {"address": WALLET_ADDRESS}
    document["Chains"] = {
        "anvil": {"rpc_url": "http://anvil.test:8545", "chain_id": 31337},
        "base_sepolia": {"rpc_url": "http://base.test", "chain_id": 31337},
    }
    document["Settlement"]["alkahest"]["address_books"] = {
        "anvil": book,
        "base_sepolia": book,
    }

    runtime = _configured_runtime(
        monkeypatch,
        tmp_path,
        document,
        secrets=f'[Wallet]\nprivate_key = "{WALLET_KEY}"\n',
        build_chain_client=chains.constructor,
        chain_json_rpc=chains.rpc,
    )
    await runtime.loops.run_cycle("alkahest-chain-probe")
    status = _alkahest_status(await runtime.status())

    assert [blocker["code"] for blocker in status["blockers"]] == ["alkahest.chain_unreachable"]
    assert status["public_details"]["chain_probe"]["anvil"]["result"] == "reachable"
    assert status["public_details"]["chain_probe"]["base_sepolia"]["result"] == (
        "alkahest.chain_unreachable"
    )


async def _readiness_by_mechanism(runtime) -> dict:
    return {
        status.mechanism: status
        for status in await runtime.settlement_composition.readiness(clauses=())
    }


@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize(
    ("missing", "blocker"),
    [
        ("[Chains]", "alkahest.chains_missing"),
        ("[Wallet].private_key", "alkahest.wallet_key_missing"),
    ],
)
async def test_a_configured_section_missing_an_input_starts_unready_naming_it(
    monkeypatch, tmp_path, enabled, missing, blocker
):
    """Spec scenario "A configured Alkahest section cannot settle": the
    storefront starts, Alkahest is unready with a configuration blocker naming
    what is missing, and contact exchange stays ready."""
    document = _alkahest(publishable_configuration(tmp_path / "storefront.db"), enabled=enabled)
    document["Wallet"] = {"address": WALLET_ADDRESS}
    if missing != "[Chains]":
        document["Chains"] = CHAINS
    secrets = None if missing == "[Wallet].private_key" else f'[Wallet]\nprivate_key = "{WALLET_KEY}"\n'

    runtime = _configured_runtime(
        monkeypatch, tmp_path, document, secrets=secrets, build_chain_client=ChainClients()
    )
    readiness = await _readiness_by_mechanism(runtime)

    alkahest = readiness["alkahest.v1"]
    assert alkahest.ready is False
    assert (blocker, "configuration") in {(b.code, b.kind) for b in alkahest.blockers}
    assert readiness["contact-exchange.v1"].ready is True
    # No client is built without the key and chains to build it from.
    assert runtime.chain_clients == {}


async def test_an_address_naming_another_account_leaves_only_alkahest_unready(
    monkeypatch, tmp_path
):
    """Spec scenario "The address names another account": the storefront
    starts, Alkahest is unready with ``alkahest.wallet_address_mismatch``, and
    contact exchange stays ready."""
    document = _alkahest(publishable_configuration(tmp_path / "storefront.db"))
    # A development address that is not the key's account.
    document["Wallet"] = {"address": "0x" + "44" * 20}
    document["Chains"] = CHAINS

    runtime = _configured_runtime(
        monkeypatch,
        tmp_path,
        document,
        secrets=f'[Wallet]\nprivate_key = "{WALLET_KEY}"\n',
        build_chain_client=ChainClients(),
    )
    readiness = await _readiness_by_mechanism(runtime)

    alkahest = readiness["alkahest.v1"]
    assert alkahest.ready is False
    assert ("alkahest.wallet_address_mismatch", "configuration") in {
        (b.code, b.kind) for b in alkahest.blockers
    }
    assert readiness["contact-exchange.v1"].ready is True


async def test_an_omitted_address_is_the_account_its_key_signs_as(monkeypatch, tmp_path):
    """A seller stating a key and no address is that key's account: readiness
    reports no missing address, and the wallet its release conditions name is
    the key's."""
    document = _alkahest(publishable_configuration(tmp_path / "storefront.db"))
    document["Chains"] = CHAINS

    runtime = _configured_runtime(
        monkeypatch,
        tmp_path,
        document,
        secrets=f'[Wallet]\nprivate_key = "{WALLET_KEY}"\n',
        build_chain_client=ChainClients(),
    )
    readiness = await _readiness_by_mechanism(runtime)

    codes = {blocker.code for blocker in readiness["alkahest.v1"].blockers}
    assert not codes & {"alkahest.wallet_address_missing", "alkahest.wallet_address_mismatch"}
    wallet = runtime.settlement_composition.resources["wallet"]
    assert wallet["address"].lower() == WALLET_ADDRESS


def test_contradictory_release_models_are_refused_at_startup(monkeypatch, tmp_path):
    document = _alkahest(publishable_configuration(tmp_path / "storefront.db"))
    document["Settlement"]["alkahest"].update(
        release_models=["oracle_gated", "interruptible"],
        # A development address; never used on a public network.
        trusted_oracle_addresses=["0x" + "cd" * 20],
        interruptible_oracle_addresses=["0x" + "cd" * 20],
    )
    document["Wallet"] = {"address": WALLET_ADDRESS}
    document["Chains"] = CHAINS

    with pytest.raises(RuntimeError, match="cannot deliver"):
        _configured_runtime(
            monkeypatch,
            tmp_path,
            document,
            secrets=f'[Wallet]\nprivate_key = "{WALLET_KEY}"\n',
            build_chain_client=ChainClients(),
        )


@pytest.mark.parametrize("stale", ["[Wallet].address", "[Chains]", "[Wallet].private_key"])
def test_alkahest_inputs_without_a_section_are_refused(monkeypatch, tmp_path, stale):
    document = publishable_configuration(tmp_path / "storefront.db")
    secrets = None
    if stale == "[Wallet].address":
        document["Wallet"] = {"address": WALLET_ADDRESS}
    elif stale == "[Chains]":
        document["Chains"] = CHAINS
    else:
        secrets = f'[Wallet]\nprivate_key = "{WALLET_KEY}"\n'

    with pytest.raises(RuntimeError, match="no Alkahest section"):
        _configured_runtime(monkeypatch, tmp_path, document, secrets=secrets)


@pytest.mark.parametrize("enabled", [True, False])
async def test_a_release_model_bare_metal_cannot_deliver_refuses_startup(
    monkeypatch, tmp_path, enabled
):
    document = _alkahest(publishable_configuration(tmp_path / "storefront.db"), enabled=enabled)
    document["Settlement"]["alkahest"].update(
        release_models=["interruptible"],
        # A development address; never used on a public network.
        interruptible_oracle_addresses=["0x" + "cd" * 20],
    )
    document["Wallet"] = {"address": WALLET_ADDRESS}
    document["Chains"] = CHAINS

    with pytest.raises((RuntimeError, ReleaseModelError), match="cannot deliver"):
        _configured_runtime(
            monkeypatch,
            tmp_path,
            document,
            secrets=f'[Wallet]\nprivate_key = "{WALLET_KEY}"\n',
            build_chain_client=ChainClients(),
        )


def test_a_disabled_section_is_still_configured():
    # Disabled sections still own recovery for their accepted obligations.
    root = {
        "schema_version": 1,
        "priority": ["contact-exchange.v1"],
        "contact": CONTACT_SECTION,
        "alkahest": {**ALKAHEST_SECTION, "enabled": False},
    }

    composition = BareMetalStorefrontSettlementComposition.from_raw_config(root)

    assert composition.enabled_mechanisms == ("contact-exchange.v1",)
    assert composition.configures("alkahest.v1")
    assert composition.configures("contact-exchange.v1")


def test_the_configured_rate_servicing_declaration_is_the_compositions():
    """The seller root's ``rate_servicing`` tables are the one declaration
    publication and acceptance read."""
    root = {
        "schema_version": 1,
        "priority": ["contact-exchange.v1"],
        "contact": CONTACT_SECTION,
        # Development fixture: a disabled payments section still services
        # accepted deals, so it yields the seller stage. The identity is the
        # public all-sevens development key, never used on a public network.
        "arkhai_payments": {
            "enabled": False, "service_url": "http://127.0.0.1:9",
            "service_identity": Ed25519Signer(b"\x07" * 32).identity.model_dump(mode="json"),
        },
        "rate_servicing": {"arkhai_payments": {"treatments": ["charged", "returned"]}},
    }

    composition = BareMetalStorefrontSettlementComposition.from_raw_config(root)

    assert composition.rate_servicing is composition.config.rate_servicing
    declared = composition.rate_servicing.select("arkhai.payments.v1")
    assert (declared.treatments, declared.setup) == (frozenset({"charged", "returned"}), False)
    # Materialization reads the same declaration, and the payments kit's preset
    # helper and timing projection are installed beside it.
    stage = composition.arkhai_payments_stage()
    assert stage is not None and stage.rate_servicing is composition.rate_servicing
    assert set(composition.rate_preset_helpers or {}) == {"arkhai.payments.v1"}
    assert set(composition.rate_term_projections or {}) == {"arkhai.payments.v1"}


def test_the_configured_penalty_multiple_is_the_compositions(monkeypatch, tmp_path):
    document = publishable_configuration(tmp_path / "storefront.db")
    document["pricing"] = {**document.get("pricing", {}), "default_premature_stop_penalty_periods": 6}

    composition = _configured_runtime(monkeypatch, tmp_path, document).settlement_composition

    assert composition.default_penalty_periods == 6


@pytest.mark.parametrize("pool_deadline", [900, None], ids=["pool", "none"])
async def test_the_pool_port_s_deadline_for_the_candidate_reaches_the_option_builder(
    monkeypatch, pool_deadline,
):
    """The composition looks the pool's deadline up for the candidate's site and
    pool and hands it, or ``None``, to the option builder with the compute flag,
    as the cap its clause's deadline is resolved through.
    What a builder does with ``None`` is its mechanism's, tested there."""
    lookups: list[tuple[str, str | None]] = []

    def deadline(site: str, pool: str | None) -> int | None:
        lookups.append((site, pool))
        return pool_deadline

    composition = replace(
        BareMetalStorefrontSettlementComposition.from_raw_config(
            {"schema_version": 1, "priority": ["contact-exchange.v1"], "contact": CONTACT_SECTION},
            resources={"claimant_principal": COMPOSITION_SIGNER.identity},
        ),
        delivery_deadline_for_pool=deadline,
    )
    built: list[dict] = []
    build_option = composition.registry.build_option

    def recording(*args, resources, **kwargs):
        built.append(dict(resources))
        return build_option(*args, resources=resources, **kwargs)

    monkeypatch.setattr(composition.registry, "build_option", recording)

    await composition.publication_payload(
        candidate={"host_id": "machine-1", "site_id": "site-a", "pool_id": "pool-1"},
        clauses=[SettlementPublicationClause(
            mechanism="contact-exchange.v1", asset="introduction",
            mechanism_input={"profile": "default"},
        )],
        max_duration_seconds=3600,
    )

    assert lookups == [("site-a", "pool-1")]
    (resources,) = built
    assert (resources["compute"], resources["pool_delivery_deadline"].seconds) == (True, pool_deadline)


def test_a_contact_only_root_composes_its_obligation_worker(monkeypatch, tmp_path):
    runtime = _configured_runtime(monkeypatch, tmp_path)

    # Contact exchange declines its obligations; nothing services Alkahest.
    assert set(runtime.obligation_servicing) == {"contact-exchange.v1"}
    assert runtime.settlement_worker is not None


def _without_registry(document: dict) -> dict:
    document["registry"] = {"urls": []}
    return document


def _unpinned_registry(document: dict) -> dict:
    document["registry"]["authorities"] = {}
    return document


def _pin_for_no_registry(document: dict) -> dict:
    document["registry"]["authorities"]["http://elsewhere.test:8080"] = dict(
        document["registry"]["authorities"][REGISTRY_URL]
    )
    return document


def _no_mechanism(document: dict) -> dict:
    document["Settlement"] = {"schema_version": 1, "priority": []}
    return document


def _no_site(document: dict) -> dict:
    document["capacity"] = {"sites": {}}
    return document


def _site_without_peer(document: dict) -> dict:
    document["Identity"]["service_peers"] = {}
    return document


def _site_with_two_peers(document: dict) -> dict:
    peers = document["Identity"]["service_peers"]
    peers["site_a_second"] = {
        **peers["site_a_authority"],
        "principals": [OTHER_SITE.identity.model_dump(mode="json")],
    }
    return document


@pytest.mark.parametrize(
    ("broken", "named"),
    [
        pytest.param(_without_registry, "no registry to publish to", id="no registry"),
        pytest.param(_unpinned_registry, r"\[registry.authorities\] must pin exactly",
                     id="a registry without its pin"),
        pytest.param(_pin_for_no_registry,
                     r"unexpected=\['http://elsewhere.test:8080'\]",
                     id="a pin naming no configured registry"),
        pytest.param(_no_mechanism, "no settlement mechanism is enabled", id="no mechanism"),
        pytest.param(_no_site, "no site to publish from", id="no site"),
        pytest.param(_site_without_peer, "site 'site-a' is bound to no service peer",
                     id="a site with no service peer"),
        pytest.param(_site_with_two_peers, "site 'site-a' is bound to 2 service peers",
                     id="a site with two service peers"),
    ],
)
async def test_a_storefront_that_cannot_publish_refuses_to_start(
    monkeypatch, tmp_path, broken, named
):
    """Application startup: the real app and its lifespan, composing from the
    configuration files. Each refusal names its problem, and nothing durable or
    running exists afterwards: no database file, no installed storefront, so no
    loop. Spec scenarios: "A bare-metal storefront has no registry", "A
    bare-metal registry pin or token names no configured registry", "A site has
    no service peer"."""
    database = tmp_path / "storefront.db"
    write_configuration(monkeypatch, tmp_path, broken(publishable_configuration(database)))
    app = build_bare_metal_storefront_app(registry=_registry())

    with pytest.raises(BareMetalStartupError, match=named) as refused:
        async with app.router.lifespan_context(app):
            pass

    assert str(refused.value).startswith("the storefront cannot publish: ")
    assert not database.exists()
    assert getattr(app.state, "storefront_container", None) is None


async def test_every_problem_is_named_in_one_refusal(monkeypatch, tmp_path):
    document = _no_site(_no_mechanism(_without_registry(
        publishable_configuration(tmp_path / "storefront.db")
    )))
    write_configuration(monkeypatch, tmp_path, document)

    with pytest.raises(BareMetalStartupError) as refused:
        build_runtime_from_configuration()

    message = str(refused.value)
    for problem in ("no registry", "no settlement mechanism", "no site"):
        assert problem in message


async def test_a_storefront_configured_through_files_starts_and_serves(
    monkeypatch, tmp_path
):
    """Application startup through the lifespan, from the files alone, with an
    override through the loader's environment layer applied rather than refused.
    Only the site's transport is replaced, and startup loads the site's
    projections before health reads them. The loops start held, so no timer
    publishes to the configured registry, which nothing serves. Spec scenario:
    "An operator overrides a setting on a development cluster"."""
    _migrated_configuration(monkeypatch, tmp_path)
    monkeypatch.setenv("STOREFRONT_NEGOTIATION_WATCHDOG_INTERVAL", "45")
    monkeypatch.setenv("STOREFRONT_CAPACITY__POLL_INTERVAL", "7")
    sites = SignedSites({"site-a.test": SignedSite(SITE)})
    domain = get_market_domain_contract()
    app = build_bare_metal_storefront_app(
        registry=_registry(domain),
        runtime_factory=lambda: replace(
            build_runtime_from_configuration(domain=domain, site_clients=sites.factories()),
            loop_controller_factory=held_loop_controller,
        ),
    )

    async with app.router.lifespan_context(app):
        runtime = app.state.storefront_container
        async with StorefrontClient(
            "http://seller", transport=httpx.ASGITransport(app=app)
        ) as public:
            health = await public.get_health()

    assert runtime.negotiation_watchdog.interval_seconds == 45
    assert runtime.site_projection_poll_interval_seconds == 7
    # The window follows the poll interval when no window is stated.
    assert runtime.source_confirmation_seconds == 21
    assert runtime.seller_principal == SELLER.identity
    assert health.status == "ok"
    assert {
        family: status["state"] for family, status in health.site_projections[SITE_ID].items()
    } == {"resource_pool": "loaded", "capacity_bucket": "loaded"}
    assert (tmp_path / "storefront.db").exists()


async def test_a_storefront_configured_for_an_undeliverable_model_refuses_startup(
    monkeypatch, tmp_path
):
    """An undeliverable release model refuses startup before any loop starts."""
    document = _alkahest(publishable_configuration(tmp_path / "storefront.db"))
    document["Settlement"]["alkahest"].update(
        release_models=["interruptible"],
        # A development address; never used on a public network.
        interruptible_oracle_addresses=["0x" + "cd" * 20],
    )
    document["Wallet"] = {"address": WALLET_ADDRESS}
    document["Chains"] = CHAINS
    write_configuration(
        monkeypatch, tmp_path, document, secrets=f'[Wallet]\nprivate_key = "{WALLET_KEY}"\n'
    )
    sites = SignedSites({"site-a.test": SignedSite(SITE)})
    domain = get_market_domain_contract()
    app = build_bare_metal_storefront_app(
        registry=_registry(domain),
        runtime_factory=lambda: replace(
            build_runtime_from_configuration(
                domain=domain,
                site_clients=sites.factories(),
                build_chain_client=ChainClients(),
            ),
            loop_controller_factory=held_loop_controller,
        ),
    )

    with pytest.raises((RuntimeError, ReleaseModelError), match="cannot deliver"):
        async with app.router.lifespan_context(app):
            pass
    assert getattr(app.state, "storefront_container", None) is None


async def test_startup_does_not_wait_on_a_chain_whose_client_never_finishes_building(
    monkeypatch, tmp_path
):
    """Spec requirement "A deployment does not wait on a service's
    dependencies": a websocket chain that accepts the connection but never
    upgrades it holds its client's construction for good. Startup constructs no
    client, so the storefront starts and answers its health check; the probe
    constructs on a thread of its own, and a step bounded by the RPC timeout
    reports the chain unreachable, its JSON-RPC answering, and Alkahest unready."""
    document = _alkahest(publishable_configuration(tmp_path / "storefront.db"))
    book = str(anvil_address_book_path())
    document["Settlement"]["alkahest"].update(
        address_books={"anvil": book}, rpc_timeout_seconds=0.2
    )
    document["Wallet"] = {"address": WALLET_ADDRESS}
    document["Chains"] = {"anvil": {"rpc_url": "ws://anvil.test:8545", "chain_id": 31337}}
    _migrated_configuration(
        monkeypatch, tmp_path, document, secrets=f'[Wallet]\nprivate_key = "{WALLET_KEY}"\n'
    )
    sites = SignedSites({"site-a.test": SignedSite(SITE)})
    domain = get_market_domain_contract()
    never_upgraded = threading.Event()
    constructed_on: list[str] = []

    def constructor(_policy):
        def construct(chain_name: str) -> object:
            constructed_on.append(threading.current_thread().name)
            # Only the probe's own construction thread is held: one anywhere
            # else, as startup's would be, fails at once, so the assertion below
            # names it rather than the test hanging.
            if threading.current_thread().name.startswith("alkahest-client-"):
                never_upgraded.wait()
            raise ConnectionError("websocket closed")

        return construct

    def answering(rpc_url, method, params, timeout):
        # The chain's JSON-RPC answers, so only the missing client reads unreachable.
        return hex(31337) if method == "eth_chainId" else "0x6080"

    app = build_bare_metal_storefront_app(
        registry=_registry(domain),
        runtime_factory=lambda: replace(
            build_runtime_from_configuration(
                domain=domain,
                site_clients=sites.factories(),
                build_chain_client=constructor,
                chain_json_rpc=answering,
            ),
            loop_controller_factory=held_loop_controller,
        ),
    )

    try:
        async with app.router.lifespan_context(app):
            async with StorefrontClient(
                "http://seller",
                signer=ADMIN,
                caller_role="admin",
                expected_publishers=TrustedIdentitySet(identities=(SELLER.identity,)),
                transport=httpx.ASGITransport(app=app),
            ) as admin:
                health = await admin.get_health()
                await asyncio.wait_for(
                    admin.admin_run_lifecycle_cycle("alkahest-chain-probe"), timeout=5
                )
                status = await admin.get_system_status()
    finally:
        never_upgraded.set()

    assert health.checks["database"] == "ok"
    assert constructed_on and all(
        name.startswith("alkahest-client-") for name in constructed_on
    ), constructed_on
    settlement = {item["mechanism"]: item for item in status.settlement}
    assert settlement["alkahest.v1"]["ready"] is False
    assert ("alkahest.chain_unreachable", "reachability") in {
        (b["code"], b["kind"]) for b in settlement["alkahest.v1"]["blockers"]
    }
