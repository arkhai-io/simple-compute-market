from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass
from typing import Any

import pytest
from core_storefront.app_composition import StorefrontAppConfig
from core_storefront.domain_registry import (
    StorefrontDomainRegistry,
    StorefrontDomainRegistration,
)
from fastapi import APIRouter, Depends
from market_authenticated_requests import (
    AdmissionCore,
    AuthenticatedApplication,
    RouteAdmission,
    RouteInventoryError,
)
from market_core import (
    DomainCapability,
    DomainIdentity,
    ImmutableFulfillmentCapability,
    ImmutablePublicationCapability,
    ImmutableSettlementCapability,
    ImmutableStorefrontCapability,
    SettlementStageTable,
    ImmutableBuyerCapability,
    MARKET_DOMAIN_CONTRACT_VERSION,
    MarketDomainContract,
)

from market_identity import Ed25519Signer, ExactRetry, TrustedIdentitySet

from market_storefront_kit import (
    StorefrontComposition,
    StorefrontRouteHooks,
    StorefrontServiceHooks,
    build_composed_storefront_app,
)


# A development key, never used on a public network.
SIGNER = Ed25519Signer(b"\x51" * 32)


class SweptStore:
    """A replay store only the sweep reaches; it marks each sweep."""

    def __init__(self) -> None:
        self.swept = threading.Event()

    def sweep_batch(self, *, now: int, limit: int) -> int:
        self.swept.set()
        return 0

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the store was used: {name}")


def _core(store: object | None = None) -> AdmissionCore:
    return AdmissionCore(
        signer=lambda: SIGNER,
        trust=lambda role: TrustedIdentitySet(identities=(SIGNER.identity,)),
        store=store if store is not None else SweptStore(),  # type: ignore[arg-type]
    )


class Codecs:
    def listing(self, value):
        return value

    def message(self, value):
        return value

    def terms(self, value):
        return value

    def materialization(self, value):
        return value

    def receipt(self, value):
        return value

    def result(self, value):
        return value


def _domain(identity: str = "external.example") -> MarketDomainContract:
    return MarketDomainContract(
        identity=DomainIdentity(identity),
        contract_version=MARKET_DOMAIN_CONTRACT_VERSION,
        codecs=Codecs(),
        declared_capabilities=frozenset(
            {
                DomainCapability.BUYER,
                DomainCapability.PUBLICATION,
                DomainCapability.STOREFRONT,
                DomainCapability.SETTLEMENT,
                DomainCapability.FULFILLMENT,
            }
        ),
        buyer=ImmutableBuyerCapability(
            identity_injection_contract="core.resolved-buyer-identity.v1",
            register_commands=lambda app: None,
            build_provision_terms=lambda **payload: payload,
            select_policy=lambda: "policy",
            decode_result=lambda payload: payload,
        ),
        publication=ImmutablePublicationCapability(
            source_factory=lambda: (),
        ),
        storefront=ImmutableStorefrontCapability(
            run_negotiation_policy=lambda *args, **kwargs: None,
        ),
        settlement=ImmutableSettlementCapability(
            buyer_stages=SettlementStageTable({"example.settlement.v1": object()}),
            seller_stages=SettlementStageTable({"example.settlement.v1": object()}),
        ),
        fulfillment=ImmutableFulfillmentCapability(
            fulfill=lambda *args, **kwargs: None,
        ),
    )


def _registry(domain: MarketDomainContract) -> StorefrontDomainRegistry:
    return StorefrontDomainRegistry(
        (
            StorefrontDomainRegistration(
                offering_mode="external",
                contract=domain,
                contribution_id="external",
            ),
        )
    )

@dataclass(frozen=True)
class Container:
    domain: MarketDomainContract
    service: object


@pytest.mark.asyncio
async def test_composition_carries_exact_contract_through_lifecycle_and_routes():
    domain = _domain()
    registry = _registry(domain)
    service = object()
    events: list[tuple[str, object]] = []
    router = APIRouter()
    store = SweptStore()
    core = _core(store)

    @router.get("/probe")
    async def probe(
        admitted=Depends(
            RouteAdmission(core, operation="probe", roles={"admin"}, exact_retry=ExactRetry.RERUN)
        ),
    ):
        return {"ok": True}

    async def start(container: Container) -> None:
        events.append(("start", container.service))

    async def stop(container: Container) -> None:
        events.append(("stop", container.service))

    app = build_composed_storefront_app(
        StorefrontComposition(
            registry=registry,
            binding=registry.resolve_mode("external").binding,
            domain=domain,
            app=StorefrontAppConfig(title="External", description="external"),
            services=StorefrontServiceHooks(
                build=lambda selected: Container(selected, service),
                start=start,
                stop=stop,
            ),
            routes=StorefrontRouteHooks(routers=(router,), admission=core),
        )
    )

    assert isinstance(app, AuthenticatedApplication)
    assert app.state.storefront_binding == registry.resolve_mode("external").binding
    assert app.state.market_domains[0].domain_identity == "external.example"
    assert any(route.path == "/probe" for route in app.routes)
    async with app.router.lifespan_context(app):
        assert app.state.storefront_container.domain is domain
        assert app.state.storefront_container.service is service
        assert events == [("start", service)]
        # The core sweeps its expired replay rows once the services started.
        assert await asyncio.to_thread(store.swept.wait, 5)
    assert app.state.storefront_container is None
    assert events == [("start", service), ("stop", service)]


@pytest.mark.asyncio
async def test_lifespan_rejects_reconstructed_equal_contract_container():
    domain = _domain()
    registry = _registry(domain)
    replacement = _domain()
    app = build_composed_storefront_app(
        StorefrontComposition(
            registry=registry,
            binding=registry.resolve_mode("external").binding,
            domain=domain,
            app=StorefrontAppConfig(title="External", description="external"),
            services=StorefrontServiceHooks(
                build=lambda _selected: Container(replacement, object()),
            ),
            routes=StorefrontRouteHooks(routers=(), admission=_core()),
        )
    )

    with pytest.raises(RuntimeError, match="contract object"):
        async with app.router.lifespan_context(app):
            pass


def test_a_route_admitting_through_no_core_refuses_the_build_naming_it():
    domain = _domain()
    registry = _registry(domain)
    router = APIRouter()

    @router.post("/forgotten")
    async def forgotten():
        return {}

    with pytest.raises(RouteInventoryError, match="POST /forgotten"):
        build_composed_storefront_app(
            StorefrontComposition(
                registry=registry,
                binding=registry.resolve_mode("external").binding,
                domain=domain,
                app=StorefrontAppConfig(title="External", description="external"),
                services=StorefrontServiceHooks(build=lambda selected: Container(selected, object())),
                routes=StorefrontRouteHooks(routers=(router,), admission=_core()),
            )
        )


def test_a_path_the_storefront_names_is_served_unauthenticated():
    domain = _domain()
    registry = _registry(domain)
    router = APIRouter()

    @router.get("/api/v1/probe")
    async def probe():
        return {}

    app = build_composed_storefront_app(
        StorefrontComposition(
            registry=registry,
            binding=registry.resolve_mode("external").binding,
            domain=domain,
            app=StorefrontAppConfig(title="External", description="external"),
            services=StorefrontServiceHooks(build=lambda selected: Container(selected, object())),
            routes=StorefrontRouteHooks(
                routers=(router,), admission=_core(), unauthenticated=("/api/v1/probe",)
            ),
        )
    )

    assert isinstance(app, AuthenticatedApplication)
