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
from market_authenticated_requests import (
    AdmissionCore,
    AuthenticatedApplication,
    ServiceRoutes,
    read_specification,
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

from market_identity import Ed25519Signer, TrustedIdentitySet

from market_storefront_kit import (
    StorefrontComposition,
    StorefrontOperations,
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


async def _probe() -> dict[str, bool]:
    return {"ok": True}


def _routes() -> ServiceRoutes:
    """The routes of a storefront whose specification states one operation."""

    specification = read_specification(
        {
            "openapi": "3.1.0",
            "info": {"title": "Probe", "version": "0.1.0"},
            "x-scm-service": {
                "version": "1",
                "request_profile": "arkhai.market-request-signature.v3",
                "response_profile": "arkhai.market-response-signature.v3",
            },
            "paths": {
                "/probe": {
                    "get": {
                        "operationId": "probe",
                        "responses": {"200": {"description": "The probe's answer."}},
                        "x-scm-operation": {
                            "access": "signed",
                            "signed_operation": "probe",
                            "roles": ["admin"],
                            "resource": None,
                            "exact_retry": "rerun",
                        },
                    }
                }
            },
        }
    )
    return ServiceRoutes(specification, {"probe": _probe}, conditions={})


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
    store = SweptStore()
    core = _core(store)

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
            routes=StorefrontOperations(routes=_routes(), admission=core),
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
            routes=StorefrontOperations(routes=_routes(), admission=_core()),
        )
    )

    with pytest.raises(RuntimeError, match="contract object"):
        async with app.router.lifespan_context(app):
            pass
