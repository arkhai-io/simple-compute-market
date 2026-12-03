"""A quota-backed storefront's admission core and its route declarations.

Every authenticated route admits through the storefront's admission core in the
core's dependency form, taking the declaration :meth:`StorefrontAdmission.admission`
builds from :data:`ROUTES`: its operation, the roles it admits, how an exact
retry is resolved, and, for an operation acting on one object, how that object's
identifier is derived. The application is wrapped with the core over its whole
route table, so every answer naming a request is signed, a path no route serves
included.

The core is built as the routes are imported, before the storefront's lifespan
resolves its signer and opens its database, so each collaborator the storefront
injects is read per request. The administrators are its configured set, the
seller its own configured principal, and a buyer anyone whose signature
verifies: each buyer route checks the principal against what the buyer owns and
refuses another with 403 after admission.

This module binds to the web framework the storefront kit builds the
application with; the route services stay framework-free.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from core_storefront.admission import (
    ADMIN_ROLE,
    ADMIN_TIME_OPERATION,
    BUYER_ROLE,
    SELLER_ROLE,
    STOREFRONT_UNAUTHENTICATED_PATHS,
    AnyVerifiedPrincipal,
    storefront_admission_core,
)
from fastapi import Depends
from market_authenticated_requests import (
    AdmissionCore,
    AuthenticatedRequestsSettings,
    RouteAdmission,
    Trust,
    body_resource,
    path_resource,
)
from market_authenticated_requests.routes import ResourceOf
from market_identity import ExactRetry, Identity, Signer, TrustedIdentitySet
from storefront_client.settlement_routes import REFUND, SETTLE, SETTLE_STATUS

from arkhai_api_selling.publish_route import PUBLISH_FROM_QUOTA_OPERATION

RECORDED = ExactRetry.RECORDED
RERUN = ExactRetry.RERUN


@dataclass(frozen=True)
class Declaration:
    """One route's admission: the roles it admits, how an exact retry is
    resolved, and its target -- a path parameter, a body field, or none."""

    roles: frozenset[str]
    exact_retry: ExactRetry
    target: str | None = None
    target_in_body: bool = False


_ADMIN = frozenset({ADMIN_ROLE})
_BUYER = frozenset({BUYER_ROLE})
_SELLER = frozenset({SELLER_ROLE})

#: Every authenticated route's declaration, by operation. The administrator's
#: negotiation reads and controls name a negotiation by its listing and its ID
#: together, as the canonical storefront client signs them.
ROUTES: Mapping[str, Declaration] = {
    "admin_system_status": Declaration(_ADMIN, RERUN),
    "admin_system_events": Declaration(_ADMIN, RERUN),
    "admin_pause_listing": Declaration(_ADMIN, RECORDED, "listing_id"),
    "admin_resume_listing": Declaration(_ADMIN, RECORDED, "listing_id"),
    PUBLISH_FROM_QUOTA_OPERATION: Declaration(_SELLER, RECORDED),
    # A seller close is terminal here, so a re-run after any later write
    # changes nothing.
    "close_listing": Declaration(_SELLER, RERUN, "listing_id"),
    "negotiate_new": Declaration(_BUYER, RECORDED, "listing_id", target_in_body=True),
    "negotiate_continue": Declaration(_BUYER, RECORDED, "neg_id"),
    "admin_list_negotiations": Declaration(_ADMIN, RERUN, "listing_id"),
    "admin_get_negotiation": Declaration(_ADMIN, RERUN, "listing_negotiation"),
    "admin_advance_negotiation": Declaration(_ADMIN, RECORDED, "listing_and_negotiation"),
    "admin_force_accept_negotiation": Declaration(_ADMIN, RECORDED, "listing_and_negotiation"),
    # Keyed by escrow and negotiation, an existing settlement answered first;
    # the answer carries the buyer's API key, so nothing of it is recorded.
    SETTLE.operation: Declaration(_BUYER, RERUN, "escrow_uid"),
    SETTLE_STATUS.operation: Declaration(_BUYER, RERUN, "escrow_uid"),
    REFUND.operation: Declaration(_SELLER, RERUN, "negotiation_id"),
    "admin_settle_wait": Declaration(_ADMIN, RERUN, "escrow_uid"),
    "admin_pause": Declaration(_ADMIN, RECORDED),
    "admin_resume": Declaration(_ADMIN, RECORDED),
    "admin_pause_lifecycle_loops": Declaration(_ADMIN, RECORDED),
    "admin_resume_lifecycle_loops": Declaration(_ADMIN, RECORDED),
    "admin_run_lifecycle_cycle": Declaration(_ADMIN, RECORDED, "loop"),
    "admin_dry_run_lifecycle_cycle": Declaration(_ADMIN, RERUN, "loop"),
    # A time-set only moves forward.
    ADMIN_TIME_OPERATION: Declaration(_ADMIN, RERUN),
}

#: The routes served without authentication beside health and the OpenAPI pages:
#: the versioned health alias and the public listing reads.
UNAUTHENTICATED_PATHS: tuple[str, ...] = (
    "/api/v1/system/health",
    "/api/v1/listings",
    "/api/v1/listings/{listing_id}",
)

#: Every path served without authentication, for ``install`` over an application
#: built from a storefront's routers.
ALL_UNAUTHENTICATED_PATHS: tuple[str, ...] = (
    *STOREFRONT_UNAUTHENTICATED_PATHS,
    *UNAUTHENTICATED_PATHS,
)


def _listing_negotiation(path_params: dict[str, str], body: bytes) -> str:
    return f"{path_params['listing_id']}/negotiations/{path_params['neg_id']}"


def _listing_and_negotiation(path_params: dict[str, str], body: bytes) -> str:
    return f"{path_params['listing_id']}/{path_params['neg_id']}"


_COMPOSITE_TARGETS: Mapping[str, ResourceOf] = {
    "listing_negotiation": _listing_negotiation,
    "listing_and_negotiation": _listing_and_negotiation,
}


def _resource(declaration: Declaration) -> ResourceOf | None:
    if declaration.target is None:
        return None
    if declaration.target_in_body:
        return body_resource(declaration.target)
    if declaration.target in _COMPOSITE_TARGETS:
        return _COMPOSITE_TARGETS[declaration.target]
    return path_resource(declaration.target)


def _required(value: Any, what: str) -> Any:
    if value is None:
        raise RuntimeError(f"the storefront's {what} is not resolved")
    return value


class StorefrontAdmission:
    """One storefront's admission core and the declared admission of each route.

    ``signer`` gives the storefront's signing identity, ``database_path`` its
    database, ``administrators`` its configured administrators and
    ``seller_principal`` its own principal; each is read per request.
    """

    def __init__(
        self,
        *,
        signer: Callable[[], Signer | None],
        database_path: Callable[[], str | os.PathLike[str] | None],
        administrators: Callable[[], TrustedIdentitySet],
        seller_principal: Callable[[], Identity],
        settings: AuthenticatedRequestsSettings,
    ) -> None:
        trust: Mapping[str, Callable[[], Trust]] = {
            ADMIN_ROLE: administrators,
            SELLER_ROLE: lambda: TrustedIdentitySet(identities=(seller_principal(),)),
            BUYER_ROLE: AnyVerifiedPrincipal,
        }
        self.core: AdmissionCore = storefront_admission_core(
            signer=lambda: _required(signer(), "signing identity"),
            # The core asks only for a role some route admits, each of them a key here.
            trust=lambda role: trust[role](),
            database_path=lambda: _required(database_path(), "database"),
            settings=settings,
        )

    def route_admission(self, operation: str) -> RouteAdmission:
        """The declared admission of ``operation``'s route."""
        declaration = ROUTES[operation]
        return RouteAdmission(
            self.core,
            operation=operation,
            roles=declaration.roles,
            exact_retry=declaration.exact_retry,
            resource=_resource(declaration),
        )

    def admission(self, operation: str) -> Any:
        """``Depends`` on ``operation``'s declared admission, for a route parameter."""
        return Depends(self.route_admission(operation))


__all__ = [
    "ALL_UNAUTHENTICATED_PATHS",
    "Declaration",
    "RECORDED",
    "RERUN",
    "ROUTES",
    "StorefrontAdmission",
    "UNAUTHENTICATED_PATHS",
]
