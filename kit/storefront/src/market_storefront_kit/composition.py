"""Domain-neutral storefront application and lifecycle composition.

A domain composition root supplies one validated market contract, an immutable
set of service lifecycle callbacks, and its routes, built from its specification or
contributed as ordered routers, with the admission core they admit through.  This module owns the shared FastAPI
shell, wraps the whole application in that core, and carries the exact contract
into the lifespan-built container; it never resolves a domain from module state.
"""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Generic, Protocol, TypeVar, cast

from core_storefront.app_composition import StorefrontAppConfig, build_storefront_app
from core_storefront.admission import STOREFRONT_UNAUTHENTICATED_PATHS
from core_storefront.domain_registry import (
    StorefrontDomainBinding,
    StorefrontDomainRegistry,
)
from market_authenticated_requests import AdmissionCore, ServiceRoutes, Unauthenticated, install, install_service
from market_core import MarketDomainContract

from .lifecycle import LoopStep, StorefrontLoopController


class StorefrontContainer(Protocol):
    """Minimum container contract required by the shared lifespan."""

    domain: MarketDomainContract


ContainerT = TypeVar("ContainerT", bound=StorefrontContainer)
LifecycleResult = Awaitable[None] | None
ContainerResult = ContainerT | Awaitable[ContainerT]


@dataclass(frozen=True, slots=True)
class StorefrontServiceHooks(Generic[ContainerT]):
    """Domain-owned service/container construction injected into the kit shell."""

    build: Callable[[MarketDomainContract], ContainerResult]
    start: Callable[[ContainerT], LifecycleResult] | None = None
    stop: Callable[[ContainerT], LifecycleResult] | None = None


@dataclass(frozen=True, slots=True)
class StorefrontRouteHooks:
    """Ordered routers contributed by a storefront domain, and the admission core
    every one of their routes admits through.

    ``unauthenticated`` names any path the storefront serves without
    authentication beyond health and the OpenAPI pages.
    """

    routers: tuple[Any, ...]
    admission: AdmissionCore
    unauthenticated: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class StorefrontOperations:
    """The routes of a storefront that serves its specification, and the admission core
    they admit through."""

    routes: ServiceRoutes
    admission: AdmissionCore


@dataclass(frozen=True, slots=True)
class StorefrontComposition(Generic[ContainerT]):
    """Complete immutable input to one explicitly registered storefront app."""

    registry: StorefrontDomainRegistry
    binding: StorefrontDomainBinding
    domain: MarketDomainContract
    app: StorefrontAppConfig
    services: StorefrontServiceHooks[ContainerT]
    routes: StorefrontRouteHooks | StorefrontOperations

    def __post_init__(self) -> None:
        if not isinstance(self.registry, StorefrontDomainRegistry):
            raise TypeError("registry must be a StorefrontDomainRegistry")
        if not isinstance(self.binding, StorefrontDomainBinding):
            raise TypeError("binding must be a StorefrontDomainBinding")
        registration = self.registry.resolve_registration(self.binding)
        if registration.contract is not self.domain:
            raise RuntimeError(
                "storefront composition domain must be the exact contract "
                "resolved by its frozen registry and binding"
            )


async def _resolve(value: ContainerResult) -> ContainerT:
    if inspect.isawaitable(value):
        return cast(ContainerT, await value)
    return value


async def _call_lifecycle(
    callback: Callable[[ContainerT], LifecycleResult] | None,
    container: ContainerT,
) -> None:
    if callback is None:
        return
    result = callback(container)
    if inspect.isawaitable(result):
        await result


def build_storefront_lifespan(
    *,
    registry: StorefrontDomainRegistry,
    binding: StorefrontDomainBinding,
    domain: MarketDomainContract,
    services: StorefrontServiceHooks[ContainerT],
    admission: AdmissionCore | None = None,
) -> Callable[[Any], Any]:
    """Build a lifespan bound to one exact frozen registry registration.

    ``admission``, the core the storefront's routes admit through, sweeps its
    expired replay rows at startup and then every interval while the services
    run.
    """

    registration = registry.resolve_registration(binding)
    if registration.contract is not domain:
        raise RuntimeError(
            "storefront lifespan domain must be the exact registered contract"
        )

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(application: Any):
        expected = registration.binding
        configured = tuple(application.state.market_domains)
        if not any(
            item.offering_mode == expected.offering_mode
            and item.domain_identity == str(expected.domain_identity)
            and item.contract_version == str(expected.contract_version)
            for item in configured
        ):
            raise RuntimeError(
                "FastAPI app registration projection does not contain its "
                "lifespan market-domain binding"
            )
        container = await _resolve(services.build(domain))
        if getattr(container, "domain", None) is not domain:
            raise RuntimeError(
                "storefront service container is not bound to the app-selected "
                "market-domain contract object"
            )
        application.state.storefront_container = container
        started = False
        try:
            await _call_lifecycle(services.start, container)
            started = True
            if admission is None:
                yield
            else:
                async with admission.sweeping():
                    yield
        finally:
            # A rejected start never acquired lifecycle ownership. Calling its
            # stop hook could clear a different app's registry-owned container.
            if started:
                await _call_lifecycle(services.stop, container)
            application.state.storefront_container = None

    return lifespan


def build_composed_storefront_app(
    composition: StorefrontComposition[ContainerT],
) -> Any:
    """Build one storefront app from explicit registry and domain hooks.

    The application is wrapped whole in the composition's admission core, which
    signs every answer naming a request -- a path no route serves included.
    Building refuses a route its specification does not declare, or, for a
    storefront whose routes are routers, one that neither admits through the core
    nor is served unauthenticated. The wrapper reads every other attribute through
    to the application it wraps.
    """

    contributed = composition.routes
    admission = contributed.admission
    application = build_storefront_app(
        config=composition.app,
        registry=composition.registry,
        runtime_resolver=composition.registry.resolve_registration,
        lifespan=build_storefront_lifespan(
            registry=composition.registry,
            binding=composition.binding,
            domain=composition.domain,
            services=composition.services,
            admission=admission,
        ),
        routers=contributed.routers if isinstance(contributed, StorefrontRouteHooks) else (),
    )
    application.state.storefront_binding = composition.binding
    if isinstance(contributed, StorefrontOperations):
        return install_service(application, contributed.routes, admission=admission)
    return install(
        application,
        admission,
        unauthenticated=Unauthenticated.of(
            *STOREFRONT_UNAUTHENTICATED_PATHS, *contributed.unauthenticated
        ),
    )


def register_deal_watch(
    controller: StorefrontLoopController, *, step: LoopStep, interval_seconds: float,
) -> None:
    """Run an injected seller observation cycle under pause/step ownership.

    Compositions supply the bounded cycle and credentials. The controller owns
    cadence and serialization, so a servicing kit starts no competing timer.
    """
    controller.register_loop(
        "deal_lifecycle_watch", route="deal_lifecycle_watch", step=step,
        interval_seconds=interval_seconds,
    )


def get_storefront_container(request: Any) -> StorefrontContainer:
    """Return the lifespan-owned container for a request without global lookup."""

    container = getattr(request.app.state, "storefront_container", None)
    if container is None:
        raise RuntimeError("storefront service container is unavailable")
    return cast(StorefrontContainer, container)
