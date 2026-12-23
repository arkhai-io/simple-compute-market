"""The VM storefront's admission core, through which every signed route admits.

Every route but health, the OpenAPI pages and the public listing reads takes a
:func:`admission` naming its operation, the roles it admits, how an exact retry
is resolved, and, where its operation acts on one object, how that object's
identifier is derived; the pool-override routes, which serve several operations on
one path, take :func:`contract_admission`. The core is built as the controllers are
imported, before the lifespan resolves the signer, the database and the service
peers, so each is read from the container per request.

The storefront trusts per role: its configured administrators' active principals,
its own seller principal, every configured site's service-peer principals, and any
buyer. Each buyer and service route checks the admitted principal against what it
acts on -- the negotiation's or the Agreement's buyer, the callback's site -- and
refuses another with 403.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

import injected_time
from core_storefront.admission import (
    ADMIN_ROLE,
    BUYER_ROLE,
    SELLER_ROLE,
    SERVICE_ROLE,
    STOREFRONT_UNAUTHENTICATED_PATHS,
    AnyVerifiedPrincipal,
    SignedOutcomeCaptures,
    storefront_admission_core,
)
from core_storefront.auth import AuthError
from core_storefront.identity_authority import (
    ADMINISTRATOR_AUTHORITY,
    InactiveConfiguredPrincipal,
    StorefrontIdentityAuthority,
)
from core_storefront.identity_config import administrator_trust
from core_storefront.service_peers import SERVICE_PEER_ROLE
from fastapi import Depends
from market_authenticated_requests import (
    AuthenticatedApplication,
    BoundRequest,
    ContractAdmission,
    RouteAdmission,
    RouteBinding,
    SignedOutcome,
    Trust,
    Unauthenticated,
    body_resource,
    install,
    path_resource,
)
from market_authenticated_requests.routes import ResourceOf
from market_deal_servicing import LIFECYCLE_OPERATIONS, lifecycle_outcome_capture
from market_identity import ExactRetry, Identity, Signer, TrustedIdentitySet

import market_storefront.container as _container

from market_storefront.utils.config import authenticated_requests, get_administrator_configs

__all__ = [
    "PUBLIC_PATHS",
    "ADMIN_ROLE",
    "BUYER_ROLE",
    "SELLER_ROLE",
    "SERVICE_ROLE",
    "administrator_configs",
    "admission",
    "body_resource",
    "contract_admission",
    "core",
    "inactive_configured_principals",
    "initialize_administrator_identities",
    "install_admission",
    "path_resource",
    "site_peer_principals",
]


#: The routes besides health anyone may call unauthenticated: health's versioned
#: alias, and the storefront's own listings.
PUBLIC_PATHS: tuple[str, ...] = (
    "/api/v1/system/health",
    "/api/v1/listings",
    "/api/v1/listings/{listing_id}",
)


def _signer() -> Signer:
    signer = _container.resolved_marketplace_signer
    if signer is None:
        raise RuntimeError("the storefront's marketplace signer is not resolved")
    return signer


def _database_path() -> str:
    db = _container.resolved_sqlite_client
    if db is None:
        raise RuntimeError("the storefront's database is not open")
    return str(db.db_path)


def administrator_configs() -> dict[str, TrustedIdentitySet]:
    """The configured administrators, by subject: the factory this module reads
    them through."""

    return get_administrator_configs()


def initialize_administrator_identities(
    db_path: str, *, now: int | None = None
) -> tuple[InactiveConfiguredPrincipal, ...]:
    """Idempotently materialize the configured administrator trust pins, and
    return every configured administrator principal durable state does not hold
    as active.

    The whole configured map is checked first, before any subject is seeded: the
    durable authority refuses a principal active for two subjects only when it
    binds one, so a principal that two initialized subjects each name without
    binding would otherwise start, reported under both.
    """

    timestamp = injected_time.now() if now is None else now
    configs = administrator_configs()
    administrator_trust({subject: pins.identities for subject, pins in configs.items()})
    authority = StorefrontIdentityAuthority(db_path)
    inactive: list[InactiveConfiguredPrincipal] = []
    for subject, principals in configs.items():
        try:
            status = authority.status(authority=ADMINISTRATOR_AUTHORITY, subject=subject)
        except KeyError:
            if len(principals.identities) != 1:
                raise AuthError("A new administrator requires exactly one primary principal") from None
            status = authority.register_subject(
                authority=ADMINISTRATOR_AUTHORITY,
                subject=subject,
                role="admin",
                principal=principals.identities[0],
                now=timestamp,
            )
        configured = frozenset(principals.identities)
        active = status.active_principals(timestamp)
        if status.primary not in configured or not active.issubset(configured):
            raise AuthError("Administrator config does not cover durable active identities")
        inactive.extend(status.inactive_configured(principals.identities, now=timestamp))
    return tuple(inactive)


def inactive_configured_principals(*, now: int) -> tuple[InactiveConfiguredPrincipal, ...]:
    """Every configured administrator and service-peer principal durable state does
    not hold as active at ``now``, as the signed status read reports them.

    Administrators are read from durable state, as their admission reads them;
    service peers from the trust's records in memory.
    """

    authority = StorefrontIdentityAuthority(_database_path())
    inactive: list[InactiveConfiguredPrincipal] = []
    for subject, principals in sorted(administrator_configs().items()):
        inactive.extend(
            authority.status(authority=ADMINISTRATOR_AUTHORITY, subject=subject).inactive_configured(
                principals.identities, now=now
            )
        )
    trust = _container.resolved_service_peer_trust
    if trust is not None:
        inactive.extend(trust.inactive_configured(now=now))
    return tuple(inactive)


def active_administrators(db_path: str, *, now: int) -> frozenset[Identity]:
    """Every configured administrator's principals active at ``now``."""

    authority = StorefrontIdentityAuthority(db_path)
    principals: set[Identity] = set()
    for subject in administrator_configs():
        principals.update(
            authority.status(authority=ADMINISTRATOR_AUTHORITY, subject=subject).active_principals(now)
        )
    return frozenset(principals)


def administrator_subject(db_path: str, principal: Identity, *, now: int) -> str:
    """The configured administrator subject holding ``principal`` active at
    ``now``; an admitted administrator request has exactly one."""

    authority = StorefrontIdentityAuthority(db_path)
    for subject in administrator_configs():
        status = authority.status(authority=ADMINISTRATOR_AUTHORITY, subject=subject)
        if principal in status.active_principals(now):
            return subject
    raise AuthError("no configured administrator subject holds the request's principal")


def site_peer_principals(site_ids: Iterable[str]) -> frozenset[Identity]:
    """The service-peer principals that may act for any of ``site_ids`` now.

    A site the trust cannot answer for contributes none; a callback naming one
    site is then refused, and the status read, which any site's peer may make, is
    admitted for the sites that can be answered for.
    """

    trust = _container.resolved_service_peer_trust
    if trust is None:
        return frozenset()
    now = injected_time.now()
    principals: set[Identity] = set()
    for site_id in site_ids:
        try:
            principals |= trust.site_active_principals(site_id, now=now)
        except AuthError:
            continue
    return frozenset(principals)


def _configured_sites() -> tuple[str, ...]:
    trust = _container.resolved_service_peer_trust
    if trust is None:
        return ()
    return tuple(
        sorted({site_id for role, site_id, _principals in trust.peers.values() if role == SERVICE_PEER_ROLE})
    )


class _Administrators:
    def allows(self, identity: Identity) -> bool:
        return identity in active_administrators(_database_path(), now=injected_time.now())


class _OwnSeller:
    def allows(self, identity: Identity) -> bool:
        return identity == _signer().identity


class _ServicePeers:
    def allows(self, identity: Identity) -> bool:
        return identity in site_peer_principals(_configured_sites())


_TRUST: dict[str, Trust] = {
    ADMIN_ROLE: _Administrators(),
    SELLER_ROLE: _OwnSeller(),
    SERVICE_ROLE: _ServicePeers(),
    BUYER_ROLE: AnyVerifiedPrincipal(),
}


def _trust(role: str) -> Trust:
    # The core asks only for the roles a route admits, each one of these.
    return _TRUST[role]


def _capture_negotiation(outcome: SignedOutcome) -> None:
    lifecycle = getattr(_container.resolved_settlement_composition, "lifecycle", None)
    if lifecycle is not None:
        lifecycle.capture_negotiation(outcome)


def _capture_lifecycle(outcome: SignedOutcome) -> None:
    # Only a composition with deal servicing serves the lifecycle routes.
    lifecycle = getattr(_container.resolved_settlement_composition, "lifecycle", None)
    if lifecycle is not None:
        lifecycle_outcome_capture(lifecycle.routes)(outcome)


captures = SignedOutcomeCaptures()
captures.register(("negotiate_new", "negotiate_continue"), _capture_negotiation)
captures.register(LIFECYCLE_OPERATIONS, _capture_lifecycle)

core = storefront_admission_core(
    signer=_signer,
    trust=_trust,
    database_path=_database_path,
    settings=authenticated_requests(),
    captures=captures,
)


def admission(
    operation: str,
    *,
    roles: Iterable[str],
    exact_retry: ExactRetry,
    resource: ResourceOf | None = None,
):  # type: ignore[no-untyped-def]
    """The dependency admitting one route's requests through the core."""

    return Depends(
        RouteAdmission(core, operation=operation, roles=roles, exact_retry=exact_retry, resource=resource)
    )


def contract_admission(label: str, bind: Callable[[BoundRequest], RouteBinding]):  # type: ignore[no-untyped-def]
    """The dependency admitting a route whose contract binds each request."""

    return Depends(ContractAdmission(core, bind=bind, label=label))


def install_admission(app: object) -> AuthenticatedApplication:
    """``app`` wrapped in the storefront's core, for an application composed of
    some of the storefront's routers rather than through the storefront kit."""

    return install(
        app, core, unauthenticated=Unauthenticated.of(*STOREFRONT_UNAUTHENTICATED_PATHS, *PUBLIC_PATHS)
    )
