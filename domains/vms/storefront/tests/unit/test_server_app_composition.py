from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

from market_settlement_runtime.rate_servicing import RateServicing

import pytest

import market_storefront.container as container
import market_storefront.server as server
import market_storefront.services.capacity_client as capacity_client_module
import market_storefront.startup as startup
from market_storefront.services.publication_loop import wake_publication_loop
from market_storefront.domain_runtime import (
    build_vm_storefront_domain,
    build_vm_storefront_registry,
)


def _registry(domain):
    registry = build_vm_storefront_registry(domain)
    assert registry.resolve_mode("vm").contract is domain
    return registry


def test_startup_registry_accepts_runtime_bound_negotiation_callback(
    monkeypatch,
) -> None:
    class Runtime:
        async def continue_negotiation(self, **_kwargs):
            return {}

    domain = object()
    registry = SimpleNamespace(
        registration_for_contract=lambda selected: SimpleNamespace(
            contract=selected
        )
    )
    sqlite_client = SimpleNamespace(domain_registry=registry)
    runtime = Runtime()
    monkeypatch.setattr(container, "resolved_domain_registry", registry)
    monkeypatch.setattr(container, "resolved_sqlite_client", sqlite_client)
    monkeypatch.setattr(
        container,
        "resolved_listing_service",
        SimpleNamespace(domain_registry=registry),
    )
    monkeypatch.setattr(container, "resolved_negotiation_runtime", runtime)
    monkeypatch.setattr(
        container,
        "resolved_negotiation_service",
        SimpleNamespace(_continue_negotiation=runtime.continue_negotiation),
    )
    monkeypatch.setattr(
        container,
        "resolved_settlement_composition",
        SimpleNamespace(domain=domain),
    )

    assert startup._assert_startup_registry(registry, domain) is sqlite_client

    other_runtime = Runtime()
    container.resolved_negotiation_service = SimpleNamespace(
        _continue_negotiation=other_runtime.continue_negotiation
    )
    with pytest.raises(RuntimeError, match="app-selected negotiation runtime"):
        startup._assert_startup_registry(registry, domain)


def test_server_uses_shared_storefront_app_shell() -> None:
    app = server.app

    assert app.title == "Arkhai Storefront"
    assert app.version == "1.0.0"
    assert app.swagger_ui_parameters == {"persistAuthorization": True}
    assert app.openapi.__name__ == "_custom_openapi"
    assert app.state.market_domains[0].domain_identity == "compute.v1"
    assert app.state.storefront_binding == server.storefront_domain_registry().resolve_mode(
        "vm"
    ).binding

    paths = {route.path for route in app.routes}
    assert "/health" in paths
    assert "/api/v1/system/status" in paths
    assert "/api/v1/listings/create" in paths
    assert "/api/v1/settle/{escrow_uid}" in paths


def test_the_storefront_mounts_no_physical_resource_route() -> None:
    """Physical resources are declared at provisioning; the storefront offers
    no route that creates, imports, or edits one."""
    paths = [getattr(route, "path", "") for route in server.app.routes]

    assert [
        path for path in paths if path.startswith("/api/v1/admin/portfolio/resources")
    ] == []


def test_app_factory_retains_each_distinct_compatible_contract() -> None:
    first = build_vm_storefront_domain()
    second = build_vm_storefront_domain()

    first_registry = _registry(first)
    second_registry = _registry(second)
    first_app = server.build_vm_storefront_app(registry=first_registry)
    second_app = server.build_vm_storefront_app(registry=second_registry)

    assert first is not second
    assert first_registry.resolve(first_app.state.storefront_binding) is first
    assert second_registry.resolve(second_app.state.storefront_binding) is second
    assert first_app.state.market_domains[0].domain_identity == "compute.v1"
    assert second_app.state.market_domains[0].domain_identity == "compute.v1"


@pytest.mark.asyncio
async def test_lifespan_publishes_and_clears_exact_contract_without_cross_app_leakage(
    monkeypatch,
) -> None:
    signer = SimpleNamespace(identity=object())
    aggregate = SimpleNamespace(site_names=["default"])
    capacity_runtime = SimpleNamespace(client=lambda: aggregate, site_ids=("default",))
    built = {}

    def fake_site_projection_state(client, *, on_resource_pool_change):
        # A distinct compatible object, so every consumer is shown to receive
        # exactly the one the root built.
        state = SimpleNamespace(refresh_site=lambda _site_id: None)
        built["site_projection_state"] = (client, on_resource_pool_change, state)
        return state

    def fake_sqlite_client(*, registry):
        sqlite_client = SimpleNamespace(
            db_path=f"/{id(registry)}.db",
            domain_registry=registry,
            load_negotiation_thread_row=None,
            load_thread_binding=None,
        )
        built["registry"] = registry
        built["sqlite_client"] = sqlite_client
        return sqlite_client

    def fake_capacity_runtime(
        repository, *, signer: object, site_projections, service_peer_trust
    ):
        assert repository() is built["sqlite_client"]
        assert signer is built["signer"]
        built["reconciled_projections"] = site_projections
        built["runtime_trust"] = service_peer_trust
        return capacity_runtime

    def fake_service_peer_trust(db_path, peers):
        # A distinct compatible object, so the runtime and the container are
        # shown to receive exactly the one the root built and seeded.
        trust = SimpleNamespace(db_path=db_path, peers=peers, seeded=False)

        def seed():
            trust.seeded = True
            return ()

        trust.seed = seed
        built["service_peer_trust"] = trust
        return trust

    def fake_negotiation_runtime(
        domain,
        *,
        registry,
        binding,
        capacity_runtime: object,
        site_projections: object,
        accepted_obligation_dispatch: object = None,
        arkhai_payments_stage: object = None,
        rate_servicing: object = None,
        rate_term_projections: object = None,
        acceptance_guard: object = None,
    ):
        # The mode is `automatic` unless stated, which supplies no guard.
        assert acceptance_guard is None
        registration = registry.resolve_registration(binding)
        assert registry is built["registry"]
        assert registration.contract is domain
        assert capacity_runtime is built["capacity_runtime"]
        built["site_projections"] = site_projections
        runtime = SimpleNamespace(continue_negotiation=lambda: None)
        built["negotiation_runtime"] = runtime
        return runtime

    def fake_listing_service(
        *,
        registry,
        binding,
        domain,
        capacity_runtime: object,
        settlement_composition,
        site_projections: object,
        **_kwargs,
    ):
        built["listing_projections"] = site_projections
        assert registry is built["registry"]
        assert registry.resolve(binding) is domain
        assert capacity_runtime is built["capacity_runtime"]
        assert settlement_composition is built["settlement_composition"]
        listing_service = SimpleNamespace(
            domain_registry=registry,
            domain_binding=binding,
            market_domain=domain,
            capacity_runtime=capacity_runtime,
        )
        built["listing_service"] = listing_service
        return listing_service

    def fake_settlement_composition(*, domain, **_kwargs):
        composition = SimpleNamespace(
            domain=domain,
            accepted_obligation_dispatch=lambda: {},
            arkhai_payments_stage=None,
            rate_servicing=RateServicing(),
            rate_term_projections={},
            payments_coordinator=None,
            settlement_config=SimpleNamespace(priority=()),
            disputes=SimpleNamespace(refresh=AsyncMock()),
            repository=SimpleNamespace(load_settlement_obligation=None),
            runtime=None,
        )
        built["settlement_composition"] = composition
        return composition

    async def fake_startup_tasks(*, registry, domain):
        registration = registry.resolve_mode("vm")
        assert container.resolved_domain_registry is registry
        assert registration.contract is domain
        assert container.resolved_negotiation_runtime is built["negotiation_runtime"]
        assert container.resolved_listing_service is built["listing_service"]

    monkeypatch.setattr(server, "get_sqlite_client", fake_sqlite_client)
    monkeypatch.setattr(
        server,
        "resolve_marketplace_signer",
        lambda: built.setdefault("signer", signer),
    )
    monkeypatch.setattr(server, "set_stage_event_db_path", lambda _path: None)
    # The database check reads a real file; tests/integration/test_migrate_command.py
    # covers it, and this test fakes every store the composition builds.
    monkeypatch.setattr(server, "require_compatible_storefront_database", lambda _path: None)
    monkeypatch.setattr(
        capacity_client_module,
        "build_capacity_runtime_for",
        lambda repository, *, signer, site_projections, service_peer_trust: built.setdefault(
            "capacity_runtime",
            fake_capacity_runtime(
                repository,
                signer=signer,
                site_projections=site_projections,
                service_peer_trust=service_peer_trust,
            ),
        ),
    )
    monkeypatch.setattr(server, "SiteProjectionState", fake_site_projection_state)

    def fake_system_service(*, site_projections, **_kwargs):
        built["system_projections"] = site_projections
        return SimpleNamespace()

    def fake_pool_override_service(*, site_projections, **_kwargs):
        built["override_projections"] = site_projections
        return SimpleNamespace()

    monkeypatch.setattr(server, "build_pool_override_service", fake_pool_override_service)
    monkeypatch.setattr(
        server,
        "build_vm_negotiation_runtime",
        fake_negotiation_runtime,
    )
    monkeypatch.setattr(server, "_build_listing_service", fake_listing_service)
    monkeypatch.setattr(
        server,
        "_build_system_service",
        fake_system_service,
    )
    monkeypatch.setattr(
        server,
        "_build_settlement_composition",
        fake_settlement_composition,
    )
    monkeypatch.setattr(server, "_run_startup_tasks", fake_startup_tasks)
    monkeypatch.setattr(
        server,
        "initialize_administrator_identities",
        lambda _path: (),
    )

    first = build_vm_storefront_domain()
    second = build_vm_storefront_domain()
    first_registry = _registry(first)
    second_registry = _registry(second)
    first_registration = first_registry.resolve_mode("vm")
    second_registration = second_registry.resolve_mode("vm")
    configured_peers = {"provisioning_default": ("service", "default", object())}
    seams = server.VmCompositionSeams(
        service_peer_configs=lambda: configured_peers,
        service_peer_trust=fake_service_peer_trust,
        # The configuration under test publishes nowhere; the refusal it would
        # meet is tested in tests/integration/test_publishable_startup.py.
        startup_refusal=lambda: None,
    )
    first_app = server.build_vm_storefront_app(registry=first_registry, seams=seams)
    second_app = server.build_vm_storefront_app(registry=second_registry, seams=seams)

    assert first_app.state.storefront_binding == first_registration.binding
    assert second_app.state.storefront_binding == second_registration.binding

    async with first_app.router.lifespan_context(first_app):
        first_services = first_app.state.storefront_container
        assert first_services.registry is first_registry
        assert first_services.binding == first_registration.binding
        assert first_services.domain is first
        assert container.resolved_domain_registry is first_registry
        assert container.resolved_sqlite_client is first_services.sqlite_client
        assert container.resolved_listing_service is first_services.listing_service
        assert (
            container.resolved_settlement_composition
            is first_services.settlement_composition
        )
        assert container.resolved_negotiation_runtime is first_services.negotiation_runtime
        assert container.resolved_negotiation_service is first_services.negotiation_service
        assert container.resolved_system_service is first_services.system_service
        # One projection state, built over the runtime's own aggregate with the
        # publication wake, and the one every consumer was given.
        client, wake, state = built["site_projection_state"]
        assert client is aggregate
        assert wake is wake_publication_loop
        assert first_services.site_projections is state
        assert container.resolved_site_projections is state
        assert built["site_projections"] is state  # the negotiation runtime
        assert built["listing_projections"] is state
        assert built["system_projections"] is state
        assert built["override_projections"] is state
        # Capacity reconciliation reads it through the root's late-bound provider.
        assert built["reconciled_projections"]() is state
        # One service-peer trust over the storefront's database, seeded by the
        # lifespan, verifying the runtime's site responses and the callbacks.
        trust = built["service_peer_trust"]
        assert trust.db_path == first_services.sqlite_client.db_path
        assert trust.peers is configured_peers
        assert trust.seeded
        assert built["runtime_trust"] is trust
        assert first_services.service_peer_trust is trust
        assert container.resolved_service_peer_trust is trust

        with pytest.raises(
            RuntimeError,
            match="already owned by a different storefront domain registry",
        ):
            async with second_app.router.lifespan_context(second_app):
                pass

        assert second_app.state.storefront_container is None
        assert container.resolved_domain_registry is first_registry
        assert container.resolved_sqlite_client is first_services.sqlite_client
        assert container.resolved_listing_service is first_services.listing_service
        assert (
            container.resolved_settlement_composition
            is first_services.settlement_composition
        )
        assert container.resolved_negotiation_runtime is first_services.negotiation_runtime
        assert container.resolved_negotiation_service is first_services.negotiation_service
        assert container.resolved_system_service is first_services.system_service

    assert first_app.state.storefront_container is None
    assert container.resolved_site_projections is None
    assert container.resolved_service_peer_trust is None
    assert container.resolved_domain_registry is None
    assert container.resolved_sqlite_client is None
    assert container.resolved_listing_service is None
    assert container.resolved_settlement_composition is None
    assert container.resolved_negotiation_runtime is None
    assert container.resolved_negotiation_service is None
    assert container.resolved_marketplace_signer is None
    assert container.resolved_alkahest_clients == {}
    assert container.resolved_system_service is None
    assert container.resolved_storefront_service is None

    async with second_app.router.lifespan_context(second_app):
        second_services = second_app.state.storefront_container
        assert second_services.registry is second_registry
        assert second_services.binding == second_registration.binding
        assert second_services.domain is second
        assert container.resolved_domain_registry is second_registry
        assert container.resolved_sqlite_client is second_services.sqlite_client
        assert container.resolved_listing_service is second_services.listing_service
        assert (
            container.resolved_settlement_composition
            is second_services.settlement_composition
        )
        assert (
            container.resolved_negotiation_runtime
            is second_services.negotiation_runtime
        )
        assert (
            container.resolved_negotiation_service
            is second_services.negotiation_service
        )
        assert container.resolved_system_service is second_services.system_service

    assert second_app.state.storefront_container is None
    assert container.resolved_domain_registry is None
    assert container.resolved_sqlite_client is None
    assert container.resolved_listing_service is None
    assert container.resolved_settlement_composition is None
    assert container.resolved_negotiation_runtime is None
    assert container.resolved_negotiation_service is None
    assert container.resolved_marketplace_signer is None
    assert container.resolved_alkahest_clients == {}
    assert container.resolved_system_service is None
    assert container.resolved_storefront_service is None

def test_every_settlement_route_contract_is_mounted() -> None:
    """The settle, status, and refund routes are mounted where the contract declares them."""
    from storefront_client.settlement_routes import unmounted_settlement_routes

    mounted = [
        (method, route.path)
        for route in server.app.routes
        if getattr(route, "path", None)
        for method in (getattr(route, "methods", None) or ())
    ]

    assert unmounted_settlement_routes(mounted) == []
