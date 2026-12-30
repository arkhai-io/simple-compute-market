"""Reusable FastAPI application composition for storefront executables.

A domain storefront owns its routes, its lifespan and its startup tasks. This module owns
the FastAPI shell the storefronts share: title, description, version, root path, Swagger
settings, and the registered domains.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from core_storefront.domain_registry import (
    StorefrontDomainBinding,
    StorefrontDomainRegistration,
    StorefrontDomainRegistry,
)


class StorefrontRuntimeResolver(Protocol):
    """Resolve a persisted binding to the startup-owned runtime registration."""

    def __call__(
        self,
        binding: StorefrontDomainBinding,
    ) -> StorefrontDomainRegistration: ...


@dataclass(frozen=True)
class StorefrontAppConfig:
    """Configuration for a storefront FastAPI app shell."""

    title: str
    description: str
    version: str = "1.0.0"
    root_path: str = ""
    swagger_ui_parameters: dict[str, Any] | None = None


def build_storefront_app(
    *,
    config: StorefrontAppConfig,
    registry: StorefrontDomainRegistry,
    runtime_resolver: StorefrontRuntimeResolver,
    lifespan: Any | None = None,
) -> Any:
    """Build a storefront's FastAPI app, which its routes are then given to."""

    from fastapi import FastAPI

    app = FastAPI(
        title=config.title,
        description=config.description,
        version=config.version,
        lifespan=lifespan,
        root_path=config.root_path,
        swagger_ui_parameters=config.swagger_ui_parameters,
    )

    for registration in registry.registrations:
        resolved = runtime_resolver(registration.binding)
        if resolved is not registration:
            raise RuntimeError(
                "storefront runtime resolver must return the exact startup-owned "
                f"registration for {registration.binding!r}"
            )
    app.state.market_domains = registry.projection()

    return app
