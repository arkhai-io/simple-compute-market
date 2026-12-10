"""Keys, immutable credit grants, and consumption.

The authority owns quota, key ownership, bearer hashes, balances, and grant
idempotency. Issuance compares the complete canonical command before any new
mutation; an exact retry converges on the committed grant while changed reuse
conflicts. Every label, offering mode, and key-namespace value comes from the
configuration the service root passes.
"""

from __future__ import annotations

import hashlib
import json
import secrets as _secrets
import threading
from datetime import timezone
from typing import Any, Mapping, Optional, Sequence

from arkhai_api.issuance import (
    ADDRESSED_RESULT_VERSION,
    RESULT_VERSION,
    SUPPORTED_RESULT_VERSIONS,
    accepted_terms_digest,
)
from market_identity import Identity, IdentityScheme, canonical_json
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from arkhai_api_contracts.models import KeyDisposition, RouteResource, issuance_request_model
from arkhai_api_contracts.refusals import (
    CHARGE_MISMATCH,
    RESULT_VERSION_UNSUPPORTED,
    ROUTE_NOT_REGISTERED,
    ROUTE_SERVICE_MISMATCH,
    ROUTE_UNAVAILABLE,
)
from market_site.ledger import CapacityConflictError, CapacityLedgerService

from arkhai_api_authority.models import (
    ApiKey,
    ConsumptionEvent,
    CreditGrant,
    GrantAddress,
    GrantTerms,
    RouteEndpointRecord,
)
from arkhai_api_authority.profile import AuthorityConfig

#: The declaration attribute holding a route's resource block.
API_RESOURCE_ATTRIBUTE = "api_resource"

KEY_NOT_FOUND = "key_not_found"
KEY_NOT_OWNED = "key_not_owned"
KEY_REVOKED = "key_revoked"
QUOTA_EXHAUSTED = "quota_exhausted"
FULFILLMENT_CONFLICT = "fulfillment_conflict"
INSUFFICIENT_CREDITS = "insufficient_credits"
KEY_OUT_OF_SCOPE = "key_out_of_scope"
TERMS_DIGEST_MISMATCH = "terms_digest_mismatch"

# Every write of a key or a grant, and every registration of a route, runs
# under this lock, taken before the site ledger's serialization.
MUTATION_LOCK = threading.RLock()


class IssuanceError(Exception):
    """Issuance refused; ``reason`` is the machine-readable code."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message


def select_result_version(named: Sequence[int] | None) -> int:
    """The result version answered to a caller naming ``named``.

    The highest the authority supports among them, chosen from the names alone
    and never from the resource's state; the first to a caller naming none. A
    caller naming none the authority supports is refused, told which side to
    upgrade where every version it names is older, or every one newer, than
    those supported.
    """
    if named is None:
        return RESULT_VERSION
    supported = [version for version in named if version in SUPPORTED_RESULT_VERSIONS]
    if not supported:
        raise IssuanceError(
            RESULT_VERSION_UNSUPPORTED,
            "none of the result versions named is supported; supported: "
            + ", ".join(str(version) for version in SUPPORTED_RESULT_VERSIONS)
            + _upgrade_advice(named),
        )
    return max(supported)


def _upgrade_advice(named: Sequence[int]) -> str:
    if named and all(version < min(SUPPORTED_RESULT_VERSIONS) for version in named):
        return "; upgrade the storefront to a release naming one"
    if named and all(version > max(SUPPORTED_RESULT_VERSIONS) for version in named):
        return "; upgrade the issuing service to a release supporting one"
    return ""


def stored_service_identity(route_resource: type[RouteResource], block: Any) -> str | None:
    """The service identity a stored route block states; a block its domain cannot read states none."""
    if not isinstance(block, Mapping):
        return None
    try:
        return route_resource.model_validate(block).service_identity
    except ValidationError:
        return None


def _hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _new_secret(key_id: str) -> str:
    """Bearer secret, self-describing so middlewares can derive the key id
    from the Authorization header alone: ``<key_id>.<random>``."""
    return f"{key_id}.{_secrets.token_urlsafe(32)}"


def derive_key_id(key_prefix: str, fulfillment_id: str) -> str:
    """Derive one stable new-key identifier, in the deployment's key namespace, from the grant key."""

    digest = hashlib.sha256(f"key:{fulfillment_id}".encode("utf-8")).hexdigest()
    return f"{key_prefix}_{digest[:16]}"


def _principal(
    scheme: str | None,
    identifier: str | None,
    *,
    field: str,
) -> Identity | None:
    if scheme is None and identifier is None:
        return None
    if scheme is None or identifier is None:
        raise ValueError(f"{field} requires both scheme and identifier")
    return Identity(scheme=IdentityScheme(scheme), identifier=identifier)


def _owner_admits(
    key: ApiKey,
    buyer: Identity | None,
) -> tuple[bool, str]:
    """Authorize an exact canonical principal against the key owner."""
    owner = _principal(key.owner_scheme, key.owner_id, field="stored owner")
    if owner is None:
        return True, ""
    if buyer == owner:
        return True, ""
    return False, "key is bound to a different marketplace principal"


def _first_grant(db: Session, key_id: str) -> tuple[CreditGrant | None, GrantTerms | None]:
    """The issuance grant that created ``key_id``, which scopes the key, and its terms row."""
    grant = (
        db.query(CreditGrant)
        .filter(CreditGrant.key_id == key_id, CreditGrant.fulfillment_id.isnot(None))
        .order_by(CreditGrant.id.asc())
        .first()
    )
    if grant is None:
        return None, None
    return grant, db.get(GrantTerms, grant.id)


def _in_scope(
    grant: CreditGrant | None, *, service: str | None, resource_id: str | None
) -> bool:
    """Whether a key's first grant names the service and resource a caller expects."""
    if service is None and resource_id is None:
        return True
    if grant is None:
        return False
    return (service is None or grant.service == service) and (
        resource_id is None or grant.resource_id == resource_id
    )


def _pinned_terms(row: GrantTerms | None) -> dict[str, Any]:
    """A terms row as the wire carries it, empty when unpinned.

    A payload that does not match its digest is a corrupt store, so the read fails.
    """
    if row is None:
        return {}
    accepted_terms = json.loads(row.accepted_terms)
    if accepted_terms_digest(accepted_terms) != row.terms_digest:
        raise RuntimeError(f"grant {row.grant_id} terms do not match their digest")
    return {
        "accepted_terms": accepted_terms,
        "terms_digest": row.terms_digest,
        "request_charge": int(row.request_charge),
    }


class KeysService:
    """Key/grant/consumption operations over the credits tables."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        capacity_ledger: CapacityLedgerService,
        *,
        config: AuthorityConfig,
    ) -> None:
        self._session_factory = session_factory
        self._ledger = capacity_ledger
        self._lock = MUTATION_LOCK
        self._label = config.label
        self._profile = config.profile
        self._key_prefix = config.key_prefix
        self._request_model = issuance_request_model(config.label)

    # ------------------------------------------------------------------
    # Issuance (settlement fulfillment)
    # ------------------------------------------------------------------

    def issue(
        self,
        *,
        fulfillment_id: str,
        negotiation_id: str,
        owner_scheme: str,
        owner_id: str,
        service: str,
        resource_id: str,
        quantity: int,
        key_mode: str,
        request_digest: str,
        key_id: str | None = None,
        capacity_reservation_id: str | None = None,
        accepted_terms: Mapping[str, Any] | None = None,
        terms_digest: str | None = None,
        request_charge: int | None = None,
        result_versions: Sequence[int] | None = None,
    ) -> dict[str, Any]:
        """Atomically commit one immutable grant under ``fulfillment_id``.

        Accepted terms are stored beside the grant and read back only through
        ``verify`` and ``list_grants``; the result is the same with or without them.

        ``result_versions`` are the result versions the caller accepts, which
        no digest or replay comparison covers; `select_result_version` chooses
        the one answered, and refuses before anything is written. Where that is
        the version carrying an address, a repeat is answered from its grant
        before the route is judged, and the route is judged before the key, so
        a storefront's mistake is not named as a fault of the buyer's key: a
        grant is made only over an enabled route, or a disabled one whose hold
        the purchase placed, under the route's service identity, and answers
        the route's address, recorded beside the grant. A repeat returns the
        recorded address, and a repeat of a grant with none recorded records
        and returns the route's then. Otherwise the first version is answered,
        with no address and none recorded, and no route is judged.
        """
        addressed = select_result_version(result_versions) == ADDRESSED_RESULT_VERSION

        owner = _principal(owner_scheme, owner_id, field="owner")
        if owner is None:
            raise ValueError("owner is required")
        terms = None if accepted_terms is None else dict(accepted_terms)
        if terms is not None and terms_digest != accepted_terms_digest(terms):
            raise IssuanceError(
                TERMS_DIGEST_MISMATCH, "terms_digest does not match accepted_terms"
            )
        key_target = KeyDisposition(mode=key_mode, key_id=key_id)
        self._request_model(
            negotiation_id=negotiation_id,
            fulfillment_id=fulfillment_id,
            owner=owner,
            service=service,
            resource_id=resource_id,
            quantity=quantity,
            key=key_target,
            request_digest=request_digest,
            capacity_reservation_id=capacity_reservation_id,
            accepted_terms=terms,
            terms_digest=terms_digest,
            request_charge=request_charge,
            result_versions=None if result_versions is None else list(result_versions),
        )
        pinned = (terms_digest, request_charge)

        with self._lock, self._session_factory() as db:
            prior = (
                db.query(CreditGrant)
                .filter(CreditGrant.fulfillment_id == fulfillment_id)
                .first()
            )
            if prior is not None:
                self._assert_replay(
                    prior,
                    negotiation_id=negotiation_id,
                    owner=owner,
                    service=service,
                    resource_id=resource_id,
                    quantity=quantity,
                    key=key_target,
                    request_digest=request_digest,
                    pinned=pinned,
                    prior_terms=db.get(GrantTerms, prior.id),
                )
                return self._reissue(db, prior, addressed=addressed)

            if addressed:
                self._judge_route(
                    db,
                    service=service,
                    resource_id=resource_id,
                    fulfillment_id=fulfillment_id,
                    capacity_reservation_id=capacity_reservation_id,
                )

            secret: str | None = None
            if key_target.mode == "existing":
                key = db.get(ApiKey, key_target.key_id)
                if key is None:
                    raise IssuanceError(
                        KEY_NOT_FOUND,
                        f"key {key_target.key_id!r} not found",
                    )
                if key.status != "active":
                    raise IssuanceError(
                        KEY_REVOKED,
                        f"key {key_target.key_id!r} is {key.status}",
                    )
                admitted, why = _owner_admits(key, owner)
                if not admitted:
                    raise IssuanceError(KEY_NOT_OWNED, why)
                # One balance is spent on what every grant bought, at one charge,
                # so a top-up must match the first grant's scope and terms.
                first, first_terms = _first_grant(db, key.key_id)
                first_pinned = (
                    None if first_terms is None else first_terms.terms_digest,
                    None if first_terms is None else int(first_terms.request_charge),
                )
                if first is None:
                    raise IssuanceError(
                        KEY_OUT_OF_SCOPE, f"key {key.key_id!r} has no issuance grant to scope it"
                    )
                if (first.service, first.resource_id) != (service, resource_id) or first_pinned != pinned:
                    raise IssuanceError(
                        KEY_OUT_OF_SCOPE,
                        f"key {key.key_id!r} is scoped to service {first.service!r}, "
                        f"resource {first.resource_id!r}, and the terms of its first grant",
                    )
            else:
                new_id = derive_key_id(self._key_prefix, fulfillment_id)
                key = db.get(ApiKey, new_id)
                if key is None:
                    secret = _new_secret(new_id)
                    key = ApiKey(
                        key_id=new_id,
                        secret_hash=_hash_secret(secret),
                        owner_scheme=owner.scheme.value,
                        owner_id=owner.identifier,
                        status="active",
                        balance=0,
                    )
                    db.add(key)
                else:
                    stored_owner = _principal(
                        key.owner_scheme,
                        key.owner_id,
                        field="stored owner",
                    )
                    if stored_owner != owner:
                        raise IssuanceError(
                            FULFILLMENT_CONFLICT,
                            "derived key is bound to another canonical owner",
                        )
                    if key.status != "active":
                        raise IssuanceError(
                            KEY_REVOKED,
                            f"key {new_id!r} is {key.status}",
                        )
                    secret = _new_secret(key.key_id)
                    key.secret_hash = _hash_secret(secret)

            committed_reservation = self._commit_quota(
                fulfillment_id=fulfillment_id,
                negotiation_id=negotiation_id,
                quantity=quantity,
                capacity_reservation_id=capacity_reservation_id,
                resource_id=resource_id,
            )
            new_balance = int(key.balance or 0) + int(quantity)
            grant = CreditGrant(
                key_id=key.key_id,
                fulfillment_id=fulfillment_id,
                negotiation_id=negotiation_id,
                service=service,
                resource_id=resource_id,
                key_mode=key_target.mode,
                key_target_id=key_target.key_id,
                owner_scheme=owner.scheme.value,
                owner_id=owner.identifier,
                request_digest=request_digest,
                capacity_reservation_id=committed_reservation,
                result_balance=new_balance,
                quantity=int(quantity),
                reason="issuance",
            )
            db.add(grant)
            key.balance = new_balance
            base_url = self._route_address(db, resource_id) if addressed else None
            try:
                if terms is not None or base_url is not None:
                    db.flush()
                if base_url is not None:
                    db.add(GrantAddress(grant_id=grant.id, base_url=base_url))
                if terms is not None:
                    db.add(
                        GrantTerms(
                            grant_id=grant.id,
                            accepted_terms=canonical_json(terms).decode("utf-8"),
                            terms_digest=terms_digest,
                            request_charge=int(request_charge),
                        )
                    )
                db.commit()
            except IntegrityError:
                db.rollback()
                prior = (
                    db.query(CreditGrant)
                    .filter(CreditGrant.fulfillment_id == fulfillment_id)
                    .first()
                )
                if prior is None:
                    raise
                self._assert_replay(
                    prior,
                    negotiation_id=negotiation_id,
                    owner=owner,
                    service=service,
                    resource_id=resource_id,
                    quantity=quantity,
                    key=key_target,
                    request_digest=request_digest,
                    pinned=pinned,
                    prior_terms=db.get(GrantTerms, prior.id),
                )
                return self._reissue(db, prior, addressed=addressed)
            db.refresh(grant)
            return self._grant_result(
                grant,
                key,
                secret=secret,
                already_issued=False,
                base_url=base_url,
            )

    @staticmethod
    def _assert_replay(
        prior: CreditGrant,
        *,
        negotiation_id: str,
        owner: Identity,
        service: str,
        resource_id: str,
        quantity: int,
        key: KeyDisposition,
        request_digest: str,
        pinned: tuple[str | None, int | None],
        prior_terms: GrantTerms | None,
    ) -> None:
        stored_pinned = (
            None if prior_terms is None else prior_terms.terms_digest,
            None if prior_terms is None else int(prior_terms.request_charge),
        )
        expected = (
            negotiation_id,
            owner.scheme.value,
            owner.identifier,
            service,
            resource_id,
            int(quantity),
            key.mode,
            key.key_id,
            request_digest,
            pinned,
        )
        stored = (
            prior.negotiation_id,
            prior.owner_scheme,
            prior.owner_id,
            prior.service,
            prior.resource_id,
            int(prior.quantity),
            prior.key_mode,
            prior.key_target_id,
            prior.request_digest,
            stored_pinned,
        )
        if stored != expected:
            raise IssuanceError(
                FULFILLMENT_CONFLICT,
                "fulfillment_id is already bound to a different issuance request",
            )

    def _reissue(self, db: Session, prior: CreditGrant, *, addressed: bool) -> dict[str, Any]:
        """Return the committed grant and rotate only an unused new-key secret."""

        key = db.get(ApiKey, prior.key_id)
        if key is None:
            raise RuntimeError("committed grant references a missing API key")
        owner = _principal(prior.owner_scheme, prior.owner_id, field="grant owner")
        admitted, why = _owner_admits(key, owner)
        if not admitted:
            raise IssuanceError(KEY_NOT_OWNED, why)
        # The address is resolved before a secret is rotated, so a repeat
        # refused for want of its route changes nothing.
        base_url: str | None = None
        record_address = False
        if addressed:
            base_url = self._recorded_address(db, prior)
            if base_url is None:
                base_url = self._route_address(db, str(prior.resource_id))
                if base_url is None:
                    raise IssuanceError(
                        ROUTE_NOT_REGISTERED,
                        f"resource {prior.resource_id!r} has no registered route to address its grant",
                    )
                record_address = True
        secret: str | None = None
        if prior.key_mode == "new" and key.status == "active":
            consumed = (
                db.query(ConsumptionEvent)
                .filter(ConsumptionEvent.key_id == key.key_id)
                .first()
            )
            if consumed is None:
                secret = _new_secret(key.key_id)
                key.secret_hash = _hash_secret(secret)
        if record_address:
            db.add(GrantAddress(grant_id=prior.id, base_url=base_url))
        db.commit()
        return self._grant_result(
            prior,
            key,
            secret=secret,
            already_issued=True,
            base_url=base_url,
        )

    def _judge_route(
        self,
        db: Session,
        *,
        service: str,
        resource_id: str,
        fulfillment_id: str,
        capacity_reservation_id: str | None,
    ) -> None:
        """Refuse an issuance its route does not admit.

        A declared resource with no endpoint record awaits its route and is
        retried. A resource with no declaration, or a route not enabled, is
        unavailable, unless the purchase holds quota placed while it was
        enabled: the buyer has paid. The route's service identity is the
        authority's record; the request's statement of it is the storefront's.
        """
        declaration = next(
            (row for row in self._ledger.list_resources() if row["resource_id"] == resource_id), None
        )
        if declaration is None:
            raise IssuanceError(ROUTE_UNAVAILABLE, f"resource {resource_id!r} is not declared")
        if db.get(RouteEndpointRecord, resource_id) is None:
            raise IssuanceError(
                ROUTE_NOT_REGISTERED, f"resource {resource_id!r} is declared and its route is not registered"
            )
        if not declaration["enabled"] and not self._holds(
            self._live_hold(fulfillment_id, capacity_reservation_id), resource_id
        ):
            raise IssuanceError(
                ROUTE_UNAVAILABLE, f"route {resource_id!r} is not enabled and the purchase holds no quota on it"
            )
        identity = stored_service_identity(
            self._profile.route_resource, declaration["attributes"].get(API_RESOURCE_ATTRIBUTE)
        )
        if identity != service:
            raise IssuanceError(
                ROUTE_SERVICE_MISMATCH,
                f"route {resource_id!r} serves {identity!r}, not {service!r}",
            )

    def _holds(self, reservation: Mapping[str, Any] | None, resource_id: str) -> bool:
        """Whether ``reservation`` is a hold on ``resource_id``."""
        return reservation is not None and self._ledger.get_reservation_backing_resource_id(
            reservation["capacity_reservation_id"]
        ) == resource_id

    def _live_hold(self, fulfillment_id: str, capacity_reservation_id: str | None) -> dict[str, Any] | None:
        """The quota hold the purchase placed, while it is held."""
        self._ledger.expire_due_holds()
        reservation = self._ledger.get_reservation_by_escrow(fulfillment_id)
        if reservation is None and capacity_reservation_id:
            reservation = self._ledger.get_reservation(capacity_reservation_id)
        if reservation is not None and reservation["state"] in {"reserved", "leased"}:
            return reservation
        return None

    @staticmethod
    def _recorded_address(db: Session, grant: CreditGrant) -> str | None:
        recorded = db.get(GrantAddress, grant.id)
        return None if recorded is None else str(recorded.base_url)

    @staticmethod
    def _route_address(db: Session, resource_id: str) -> str | None:
        route = db.get(RouteEndpointRecord, resource_id)
        return None if route is None else str(route.base_url)

    def _grant_result(
        self,
        grant: CreditGrant,
        key: ApiKey,
        *,
        secret: str | None,
        already_issued: bool,
        base_url: str | None,
    ) -> dict[str, Any]:
        owner = _principal(grant.owner_scheme, grant.owner_id, field="grant owner")
        committed_at = grant.granted_at
        if committed_at.tzinfo is None:
            committed_at = committed_at.replace(tzinfo=timezone.utc)
        # The address is absent, never null, from the first result version.
        versioned = (
            {"schema": self._label.issuance_result_schema}
            if base_url is None
            else {"schema": self._label.addressed_issuance_result_schema, "base_url": base_url}
        )
        return {
            **versioned,
            "fulfillment_id": grant.fulfillment_id,
            "grant_id": grant.fulfillment_id,
            "negotiation_id": grant.negotiation_id,
            "owner": owner.model_dump(mode="json") if owner else None,
            "service": grant.service,
            "resource_id": grant.resource_id,
            "quantity": int(grant.quantity),
            "key_mode": grant.key_mode,
            "key_id": key.key_id,
            "balance": int(
                grant.result_balance
                if grant.result_balance is not None
                else key.balance or 0
            ),
            "request_digest": grant.request_digest,
            "committed_at_unix": int(committed_at.timestamp()),
            "capacity_reservation_id": grant.capacity_reservation_id,
            "already_issued": already_issued,
            "secret": secret,
        }

    def _commit_quota(
        self,
        *,
        fulfillment_id: str,
        negotiation_id: str,
        quantity: int,
        capacity_reservation_id: str | None,
        resource_id: str,
    ) -> str:
        reservation = self._live_hold(fulfillment_id, capacity_reservation_id)
        if reservation is not None:
            backing_resource = self._ledger.get_reservation_backing_resource_id(
                reservation["capacity_reservation_id"]
            )
            if (
                reservation["offering_mode"] != self._profile.offering_mode
                or int(reservation["units"]) != quantity
                or backing_resource != resource_id
                or reservation["deal_ref"].get("negotiation_id") != negotiation_id
            ):
                raise IssuanceError(
                    FULFILLMENT_CONFLICT,
                    "quota hold does not match the authorized purchase",
                )
            committed = self._ledger.commit(
                capacity_reservation_id=reservation["capacity_reservation_id"],
                lease_end_utc=None,
                idempotency_ref=fulfillment_id,
            )
            if committed is not None:
                return str(committed["capacity_reservation_id"])

        claim: dict[str, Any] = {
            "offering_mode": self._profile.offering_mode,
            "resource_id": resource_id,
            "units": quantity,
        }
        # The quota ledger's correlation field is named escrow_uid; its value
        # here is the neutral fulfillment ID, not a settlement reference. The
        # issuance is the fulfillment's one placement, so a retry of it is
        # answered with the reservation it made.
        reserved = self._ledger.reserve(
            placement_key=f"{fulfillment_id}:issuance",
            claim=claim,
            deal_ref={
                "escrow_uid": fulfillment_id,
                "negotiation_id": negotiation_id,
            },
        )
        if reserved is None:
            raise IssuanceError(
                QUOTA_EXHAUSTED,
                f"no quota resource can cover {quantity} units",
            )
        try:
            committed = self._ledger.commit(
                capacity_reservation_id=reserved["capacity_reservation_id"],
                lease_end_utc=None,
                idempotency_ref=fulfillment_id,
            )
        except CapacityConflictError as exc:
            raise IssuanceError(QUOTA_EXHAUSTED, str(exc)) from exc
        if committed is None:
            raise IssuanceError(QUOTA_EXHAUSTED, "quota commitment disappeared")
        return str(committed["capacity_reservation_id"])

    def get_credit_issuance(
        self, fulfillment_id: str, *, result_versions: Sequence[int] | None = None
    ) -> dict[str, Any] | None:
        """Return a committed grant projection without bearer material.

        The version answered is chosen as an issuance's is. The one carrying an
        address is answered only where the grant records one; a read records
        nothing.
        """
        addressed = select_result_version(result_versions) == ADDRESSED_RESULT_VERSION

        with self._lock, self._session_factory() as db:
            grant = (
                db.query(CreditGrant)
                .filter(CreditGrant.fulfillment_id == fulfillment_id)
                .first()
            )
            if grant is None:
                return None
            key = db.get(ApiKey, grant.key_id)
            if key is None:
                raise RuntimeError("committed grant references a missing API key")
            return self._grant_result(
                grant,
                key,
                secret=None,
                already_issued=True,
                base_url=self._recorded_address(db, grant) if addressed else None,
            )

    # ------------------------------------------------------------------
    # Middleware-facing: consume / verify
    # ------------------------------------------------------------------

    def consume(
        self,
        *,
        key_id: str,
        amount: int,
        idempotency_key: str,
        service: str | None = None,
        resource_id: str | None = None,
    ) -> dict[str, Any]:
        """Decrement ``amount`` credits. Outcome dict, never raises for
        market-state conditions. Judged in order: an unknown key; a named
        ``service`` or ``resource_id`` the key's first grant does not match,
        ``key_out_of_scope`` with no balance; a repeat of a recorded
        ``idempotency_key``, at the recorded amount or on a key whose first
        grant pins no charge, answered as a duplicate; a revoked key; an
        ``amount`` other than a pinned key's request charge, a repeat at
        another amount included, ``charge_mismatch``; the balance. An unpinned
        key is charged the amount sent:

        - ``{"ok": True, "consumed": N, "balance": B}``
        - ``{"ok": True, "consumed": 0, "balance": B, "duplicate": True}``
          — the idempotency key was already applied
        - ``{"ok": False, "reason": ..., "balance": B}`` — not found /
          revoked / charge mismatch / insufficient credits
        - ``{"ok": False, "reason": "key_out_of_scope", "balance": 0}``
        """
        if amount < 1:
            raise ValueError(f"amount must be >= 1, got {amount}")
        with self._lock, self._session_factory() as db:
            key = db.get(ApiKey, key_id)
            if key is None:
                return {"ok": False, "reason": KEY_NOT_FOUND, "balance": 0}
            first, first_terms = _first_grant(db, key_id)
            if not _in_scope(first, service=service, resource_id=resource_id):
                return {"ok": False, "reason": KEY_OUT_OF_SCOPE, "balance": 0}
            seen = (
                db.query(ConsumptionEvent)
                .filter(
                    ConsumptionEvent.key_id == key_id,
                    ConsumptionEvent.idempotency_key == idempotency_key,
                )
                .first()
            )
            if seen is not None and (first_terms is None or int(seen.amount) == amount):
                return {
                    "ok": True,
                    "consumed": 0,
                    "duplicate": True,
                    "balance": int(key.balance or 0),
                }
            if key.status != "active":
                return {
                    "ok": False,
                    "reason": KEY_REVOKED,
                    "balance": int(key.balance or 0),
                }
            if first_terms is not None and (
                seen is not None or amount != int(first_terms.request_charge)
            ):
                return {
                    "ok": False,
                    "reason": CHARGE_MISMATCH,
                    "balance": int(key.balance or 0),
                }
            balance = int(key.balance or 0)
            if balance < amount:
                return {
                    "ok": False,
                    "reason": INSUFFICIENT_CREDITS,
                    "balance": balance,
                }
            db.add(
                ConsumptionEvent(
                    key_id=key_id,
                    amount=int(amount),
                    idempotency_key=idempotency_key,
                )
            )
            key.balance = balance - int(amount)
            db.commit()
            return {"ok": True, "consumed": int(amount), "balance": int(key.balance)}

    def consume_batch(self, items: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
        """Apply a middleware flush; items are independent, order kept, and
        each is scoped and refused exactly as a single ``consume``."""
        return [
            self.consume(
                key_id=str(item["key_id"]),
                amount=int(item["amount"]),
                idempotency_key=str(item["idempotency_key"]),
                service=item.get("service"),
                resource_id=item.get("resource_id"),
            )
            for item in items
        ]

    def verify(
        self,
        *,
        key_id: str,
        secret: str,
        service: str | None = None,
        resource_id: str | None = None,
    ) -> dict[str, Any]:
        """Check a presented bearer secret. Constant-time hash compare;
        ``valid`` only for an active key with a matching secret.

        A valid key carries its pinned terms, omitted when unpinned. A named
        ``service`` or ``resource_id`` its first grant does not match answers
        ``key_out_of_scope``, with no balance and no terms.
        """
        with self._lock, self._session_factory() as db:
            key = db.get(ApiKey, key_id)
            if key is None:
                return {"valid": False, "status": None, "balance": 0}
            matches = _secrets.compare_digest(
                _hash_secret(secret),
                str(key.secret_hash),
            )
            valid = bool(matches and key.status == "active")
            if not valid:
                return {"valid": False, "status": key.status, "balance": int(key.balance or 0)}
            first, first_terms = _first_grant(db, key_id)
            if not _in_scope(first, service=service, resource_id=resource_id):
                return {"valid": False, "status": KEY_OUT_OF_SCOPE, "balance": 0}
            return {
                "valid": True,
                "status": key.status,
                "balance": int(key.balance or 0),
                **_pinned_terms(first_terms),
            }

    # ------------------------------------------------------------------
    # Admin / guard lookups
    # ------------------------------------------------------------------

    def get_key(self, key_id: str) -> Optional[dict[str, Any]]:
        with self._lock, self._session_factory() as db:
            key = db.get(ApiKey, key_id)
            return self._key_payload(key) if key else None

    def list_keys(
        self,
        *,
        status: str | None = None,
        owner_id: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock, self._session_factory() as db:
            q = db.query(ApiKey)
            if status is not None:
                q = q.filter(ApiKey.status == status)
            if owner_id is not None:
                q = q.filter(ApiKey.owner_id == owner_id)
            # Times are whole seconds, so keys created in one second tie on
            # ``created_at``; the key id keeps their order stable between reads.
            return [
                self._key_payload(k)
                for k in q.order_by(ApiKey.created_at.asc(), ApiKey.key_id.asc())
            ]

    def revoke(self, key_id: str) -> Optional[dict[str, Any]]:
        """Idempotent: revoking a revoked key returns it unchanged."""
        with self._lock, self._session_factory() as db:
            key = db.get(ApiKey, key_id)
            if key is None:
                return None
            key.status = "revoked"
            db.commit()
            return self._key_payload(key)

    def adjust(
        self,
        *,
        key_id: str,
        delta: int,
        reason: str | None = None,
    ) -> Optional[dict[str, Any]]:
        """Operator credit adjustment, recorded as a grant row (no
        escrow). Refuses to take the balance below zero."""
        if delta == 0:
            raise ValueError("delta must be non-zero")
        with self._lock, self._session_factory() as db:
            key = db.get(ApiKey, key_id)
            if key is None:
                return None
            balance = int(key.balance or 0)
            if balance + delta < 0:
                raise ValueError(
                    f"adjustment {delta} would take balance {balance} below zero"
                )
            db.add(
                CreditGrant(
                    key_id=key_id,
                    quantity=int(delta),
                    reason=reason or "admin_adjustment",
                )
            )
            key.balance = balance + int(delta)
            db.commit()
            return self._key_payload(key)

    def last_unaddressed_issuance_at(self) -> str | None:
        """When the latest grant made by issuance and recording no address was
        granted, in ISO 8601 UTC, or None where there is none.

        Every grant answered with an address records one, so this is the last
        issuance answered with none, as a caller naming no result version is,
        or as a release before routes answered every one.
        """
        with self._lock, self._session_factory() as db:
            row = (
                db.query(CreditGrant.granted_at)
                .outerjoin(GrantAddress, GrantAddress.grant_id == CreditGrant.id)
                .filter(CreditGrant.fulfillment_id.isnot(None), GrantAddress.grant_id.is_(None))
                .order_by(CreditGrant.id.desc())
                .first()
            )
        if row is None:
            return None
        granted_at = row[0]
        if granted_at.tzinfo is None:
            granted_at = granted_at.replace(tzinfo=timezone.utc)
        return granted_at.isoformat()

    def list_grants(self, key_id: str) -> list[dict[str, Any]]:
        with self._lock, self._session_factory() as db:
            rows = (
                db.query(CreditGrant)
                .filter(CreditGrant.key_id == key_id)
                .order_by(CreditGrant.id.asc())
                .all()
            )
            terms = {
                row.grant_id: row
                for row in db.query(GrantTerms).filter(
                    GrantTerms.grant_id.in_([grant.id for grant in rows])
                )
            }
            return [
                {
                    "id": row.id,
                    "key_id": row.key_id,
                    "fulfillment_id": row.fulfillment_id,
                    "negotiation_id": row.negotiation_id,
                    "service": row.service,
                    "resource_id": row.resource_id,
                    "key_mode": row.key_mode,
                    "key_target_id": row.key_target_id,
                    "owner_scheme": row.owner_scheme,
                    "owner_id": row.owner_id,
                    "request_digest": row.request_digest,
                    "quantity": int(row.quantity),
                    "reason": row.reason,
                    "granted_at": row.granted_at.isoformat()
                    if row.granted_at
                    else None,
                    **_pinned_terms(terms.get(row.id)),
                }
                for row in rows
            ]

    def list_usage(
        self,
        key_id: str,
        *,
        after_id: int = 0,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        with self._lock, self._session_factory() as db:
            rows = (
                db.query(ConsumptionEvent)
                .filter(
                    ConsumptionEvent.key_id == key_id,
                    ConsumptionEvent.id > int(after_id),
                )
                .order_by(ConsumptionEvent.id.asc())
                .limit(int(limit))
                .all()
            )
            return [
                {
                    "id": row.id,
                    "key_id": row.key_id,
                    "amount": int(row.amount),
                    "idempotency_key": row.idempotency_key,
                    "occurred_at": row.occurred_at.isoformat()
                    if row.occurred_at
                    else None,
                }
                for row in rows
            ]

    @staticmethod
    def _key_payload(key: ApiKey) -> dict[str, Any]:
        """Public key shape — never includes the secret hash."""
        return {
            "key_id": key.key_id,
            "status": key.status,
            "owner_scheme": key.owner_scheme,
            "owner_id": key.owner_id,
            "balance": int(key.balance or 0),
            "created_at": key.created_at.isoformat() if key.created_at else None,
        }
