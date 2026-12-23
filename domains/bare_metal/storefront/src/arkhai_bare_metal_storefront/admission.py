"""The bare-metal storefront's admission core: whom it trusts in each role, and the
evidence it keeps of its signed exchanges.

One core serves one application. The routes are declared when the application is
built, before its lifespan has built the runtime they serve, so the core reads its
signer, trust and database through a :class:`RuntimeSlot` its composition fills
once the runtime exists.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable

import injected_time
from core_storefront.admission import (
    ADMIN_ROLE,
    SELLER_ROLE,
    SERVICE_ROLE,
    AnyVerifiedPrincipal,
    SignedOutcomeCaptures,
    storefront_admission_core,
)
from core_storefront.auth import AuthError
from market_authenticated_requests import AdmissionCore, AuthenticatedRequestsSettings, SignedOutcome, Trust
from market_deal_servicing import LIFECYCLE_OPERATIONS, LifecycleRouteServices, lifecycle_outcome_capture
from market_deal_servicing.evidence import EvidenceSession, transaction
from market_identity import Identity, TrustedIdentitySet

from .runtime import BareMetalStorefrontRuntime

#: The prefix of the evidence item keeping the storefront's signed answer to a
#: request that left an accepted Agreement, by that request's ID.
SELLER_RESPONSE_EVIDENCE = "seller-response:"


class RuntimeSlot:
    """The runtime one application serves, once its lifespan has built it."""

    def __init__(self, runtime: BareMetalStorefrontRuntime | None = None) -> None:
        self._runtime = runtime

    def fill(self, runtime: BareMetalStorefrontRuntime) -> None:
        self._runtime = runtime

    @property
    def runtime(self) -> BareMetalStorefrontRuntime:
        if self._runtime is None:
            raise RuntimeError("storefront runtime unavailable")
        return self._runtime


def service_peer_principals(
    runtime: BareMetalStorefrontRuntime, site_ids: Iterable[str], *, now: int
) -> frozenset[Identity]:
    """The service-peer principals that may speak for ``site_ids`` at ``now``.

    They are each site's principals the service-peer trust holds, the set that
    site's responses are verified against too, so a rotation reaches callbacks
    and responses at once. A site the trust cannot answer for contributes none.
    """

    trust = runtime.service_peer_trust
    if trust is None:
        return frozenset()
    principals: set[Identity] = set()
    for site_id in site_ids:
        try:
            principals |= trust.site_active_principals(site_id, now=now)
        except AuthError:
            continue
    return frozenset(principals)


def administrator_subject(
    runtime: BareMetalStorefrontRuntime, principal: Identity
) -> str:
    """The configured administrator subject naming ``principal``; an admitted
    administrator request has exactly one."""
    return next(
        subject
        for subject, principals in runtime.admin_principals.subjects.items()
        if principal in principals
    )


class _ServicePeers:
    """Trusts any configured site's service peer; a callback naming one site
    checks the principal against that site's own peers after admission."""

    def __init__(self, runtime: BareMetalStorefrontRuntime) -> None:
        self._runtime = runtime

    def allows(self, identity: Identity) -> bool:
        sites = tuple(binding.site_id for binding in self._runtime.site_bindings)
        return identity in service_peer_principals(self._runtime, sites, now=injected_time.now())


def storefront_trust(slot: RuntimeSlot) -> Callable[[str], Trust]:
    """Whom the storefront trusts in each role a route admits.

    Administrators are its configured administrator principals; the seller is
    its own principal; a service is a configured site's peer; a buyer is any
    principal whose signature verified, each buyer route checking the principal
    against the deal or body it acts on.
    """

    def trust(role: str) -> Trust:
        runtime = slot.runtime
        if role == ADMIN_ROLE:
            return runtime.admin_principals
        if role == SELLER_ROLE:
            return TrustedIdentitySet(identities=(runtime.seller_principal,))
        if role == SERVICE_ROLE:
            return _ServicePeers(runtime)
        # The core asks only for a role a route binds, and the buyer is the one
        # left.
        return AnyVerifiedPrincipal()

    return trust


def seller_response_capture(slot: RuntimeSlot) -> Callable[[SignedOutcome], None]:
    """Keep the storefront's signed answer that carries an accepted Agreement.

    The item holds the answer's exact body and its signed record, no headers;
    the record verifies offline against the seller's principal. An exact retry
    answered again keeps the first answer.
    """

    def capture(outcome: SignedOutcome) -> None:
        try:
            body = json.loads(outcome.response_body) if outcome.response_body else None
        except ValueError:
            return
        if not (isinstance(body, dict) and body.get("negotiation_id") and body.get("agreement_bytes")):
            return
        negotiation_id = str(body["negotiation_id"])
        evidence_id = SELLER_RESPONSE_EVIDENCE + outcome.request.request_id
        with transaction(slot.runtime.db.db_path) as conn:
            if conn.execute(
                "SELECT 1 FROM servicing_evidence_items WHERE negotiation_id=? AND evidence_id=?",
                (negotiation_id, evidence_id),
            ).fetchone():
                return
            EvidenceSession(conn).capture(
                negotiation_id,
                evidence_id=evidence_id,
                body=outcome.response_body,
                headers={},
                context={
                    "operation": outcome.request.operation,
                    "resource": outcome.request.resource,
                    "response": outcome.response.model_dump(mode="json"),
                },
                recorded_at=outcome.response.timestamp,
            )

    return capture


def bare_metal_admission_core(
    slot: RuntimeSlot,
    *,
    operations: Iterable[str],
    lifecycle: Callable[[], LifecycleRouteServices],
    settings: AuthenticatedRequestsSettings,
) -> AdmissionCore:
    """The core admitting every route of one bare-metal application.

    ``operations`` are the storefront's own operations, whose signed answers may
    carry an accepted Agreement; the lifecycle routes keep their own evidence.
    """

    captures = SignedOutcomeCaptures()
    captures.register(operations, seller_response_capture(slot))
    captures.register(LIFECYCLE_OPERATIONS, lifecycle_outcome_capture(lifecycle))
    return storefront_admission_core(
        signer=lambda: slot.runtime.marketplace_signer,
        trust=storefront_trust(slot),
        database_path=lambda: slot.runtime.db.db_path,
        settings=settings,
        captures=captures,
    )
