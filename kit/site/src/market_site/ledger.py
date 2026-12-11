"""Site-authority capacity ledger.

The authoritative resource ledger for this site
(docs/development/ARCHITECTURE.md, "Site authority"):
unit-counted resources, reservation holds with their lease tail, and the
anonymous versioned capacity-event feed. Storefronts reach it through
the ``/api/v1/capacity`` HTTP surface, which mirrors the
``core_storefront.capacity.SiteCapacityAuthority`` contract verb for verb.

Matching semantics: a claim is an exact-match attribute mapping plus a
quantity request, checked first against the resource's attributes JSON
and then against its top-level fields. Domain-specific eligibility should
normally be expressed in those claims — for example bare-metal claims
name ``physical_host_id`` and ``allocation_mode``. The host a resource is
delivered through is its ``host_id`` column, not a matchable attribute. ``required_attributes`` remains available for
single-domain hosts that need a coarse local invariant, but multi-domain
provisioners should pass none.

A claim's ``dimensions`` mapping is authoritative when present and is
checked against every dimension a candidate resource declares in its
``capacity`` map.

Legacy single-quantity claims (``units`` and composition-supplied aliases)
keep working. They translate to ``dimensions={<mirror>: n}``, where the
mirror dimension is supplied by the composition root. ``CapacityBucket
.total_units`` and ``CapacityReservation.units`` remain service-maintained
mirrors of that one dimension for payload and caller compatibility; a
declaration that names no mirror dimension has no ``total_units``.

``capacity``/``dimensions`` are the source of truth.

Mutations serialize on a process-level lock: the site authority is the
serialization point for reserves across storefronts, and that point is
exactly one process per site (SQLite is single-writer anyway). Every
mutation appends a ``CapacityEvent`` row in the same transaction, so the
feed is always consistent with a snapshot.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping, Optional, Protocol, Sequence

import injected_time
from eventing import EventDraft
from sqlalchemy.orm import Session, sessionmaker

from .declarations import CapacityDeclaration
from .deliverable_hosts import DeliverableHosts, declaration_has_usable_host
from .events import (
    CapacityReleasedDetails,
    EventRecorder,
    capacity_released_draft,
    lease_ended_draft,
)
from .lease_observation import LeaseObservation
from .pool_facts import PoolFacts, PoolFactsReader
from .db import (
    HELD_RESERVATION_STATES,
    ReservationState,
    CapacityEvent,
    CapacityBucket,
    CapacityReservation,
    CapacityReservationDebit,
    LeaseEndedEvent,
)

logger = logging.getLogger(__name__)

ALLOCATION_MODE_ATTR = "allocation_mode"
ALLOCATION_MODE_EXCLUSIVE = "exclusive"
ALLOCATION_MODE_SHAREABLE = "shareable"
PHYSICAL_HOST_ID_ATTR = "physical_host_id"
OFFERING_MODE_CLAIM_KEY = "offering_mode"


def _begin_decision_transaction(db: Session) -> None:
    """Reserve SQLite's writer slot before reading what a decision rests on.

    The SQLite driver begins a transaction only at the first write, so the
    reads a decision makes before it would otherwise each stand alone, and a
    write through another session can commit between them and the decision:
    a host disabled after admission judged it usable, say. The ledger's lock
    serializes only the ledger's own callers; ``BEGIN IMMEDIATE`` holds every
    other writer off until this session ends. Where the driver's connection is
    already in a transaction — another session sharing an in-memory
    database's one connection, or a write already made — that transaction has
    written and so holds the writer slot, and a second ``BEGIN`` would be
    refused, so it is kept. Run it after
    :meth:`CapacityLedgerService._expire_stale_holds`, which commits what it
    lapses and so ends any transaction begun before it.
    """
    connection = db.connection()
    if connection.dialect.name != "sqlite":
        return
    if connection.connection.driver_connection.in_transaction:
        return
    connection.exec_driver_sql("BEGIN IMMEDIATE")


def _executor_ref_for_resource(resource: CapacityBucket) -> dict[str, Any] | None:
    """Build the generic ``executor_ref`` a reservation should carry when
    it binds to ``resource``, from that resource's ``host_id``.

    ``kit/site`` carries no VM-specific columns on the shared reservation
    table — physical placement identity lives uniformly in the generic
    ``executor_ref`` JSON field across every domain, the same way
    bare-metal's ``physical_host_id`` already does. This is the one place
    that derivation happens, used by every reservation-binding write site
    (fresh reservation, resize-supersede, settlement-resource rebind) so
    they cannot drift from each other.
    """
    return {"host_id": resource.host_id} if resource.host_id else None


def _log_poolless_declaration(resource: CapacityBucket, effect: str) -> None:
    """Report a stored declaration that records no pool.

    Every write names a pool, so such a row is malformed. It is read as
    belonging to no pool, never to one a name or a default would supply: that
    would admit claims against a pool nobody placed the resource in.
    """
    logger.warning(
        "capacity declaration %r records no pool and is %s",
        resource.backing_resource_id,
        effect,
    )


class CapacityConflictError(Exception):
    """Raised when a mutation references a row in an incompatible state."""


def _pool_delivers_mode(facts: PoolFacts, requested_mode: str) -> bool:
    """Whether a pool admits ``requested_mode``: it is enabled and declares it
    deliverable. A pool whose declaration cannot be read admits nothing."""
    return (
        facts.enabled
        and facts.deliverable_modes is not None
        and requested_mode in facts.deliverable_modes
    )


class UnknownPoolError(ValueError):
    """A declaration names a Resource Pool the site does not have."""


class UndeclaredOfferingModeError(CapacityConflictError):
    """Raised when a matching pool does not declare the requested mode."""


def parse_utc(value: str | None) -> Optional[datetime]:
    """Tolerantly parse the ISO-ish timestamp strings the ledger stores.

    Accepts ``YYYY-MM-DD HH:MM[:SS]`` (the storefront's lease format) and
    full ISO-8601 with or without timezone; naive values are taken as UTC.
    """
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    for candidate in (text, text.replace(" ", "T", 1)):
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    return None


def _lease_window(
    *,
    lease_start_utc: str | None = None,
    lease_duration_seconds: int | None = None,
    lease_end_utc: str | None = None,
) -> tuple[datetime | None, datetime | None]:
    """Return a normalized lease window.

    Start omitted means "now" only when a duration is supplied. Without
    duration or explicit end, callers are using the timeless/open-ended path.
    """
    start = parse_utc(lease_start_utc)
    end = parse_utc(lease_end_utc)
    if lease_duration_seconds is not None:
        seconds = int(lease_duration_seconds)
        if seconds <= 0:
            raise ValueError("lease_duration_seconds must be > 0")
        if start is None:
            start = injected_time.now_datetime()
        end = start + timedelta(seconds=seconds)
    return start, end


def _windows_overlap(
    a_start: datetime | None,
    a_end: datetime | None,
    b_start: datetime | None,
    b_end: datetime | None,
) -> bool:
    """Half-open interval overlap, with None as unbounded."""
    if a_end is not None and b_start is not None and a_end <= b_start:
        return False
    if b_end is not None and a_start is not None and b_end <= a_start:
        return False
    return True


# Claim keys that request a unit count rather than matching an attribute.
# "units" is the generic key. Domain-specific aliases (e.g. the VM
# domain's "gpu_count") are supplied by the composition root via
# CapacityLedgerService(unit_claim_keys=...) rather than hardcoded here,
# so this module carries no VM-specific knowledge.
_DEFAULT_UNIT_CLAIM_KEYS: tuple[str, ...] = ("units",)
_DIMENSIONS_CLAIM_KEY = "dimensions"

# The dimension CapacityBucket.total_units / CapacityReservation.units and
# legacy single-quantity claims mirror when the composition root names none.
# Domain-neutral on purpose: a composition whose unit is something else (a
# VM's GPU count, say) supplies its own, the way it supplies unit_claim_keys.
_DEFAULT_MIRROR_DIMENSION = "units"

def _requested_offering_mode(
    claim: Mapping[str, Any] | None,
    *,
    required: bool,
) -> str | None:
    raw = (claim or {}).get(OFFERING_MODE_CLAIM_KEY)
    if raw is None:
        if required:
            raise ValueError(
                f"capacity claim must include explicit {OFFERING_MODE_CLAIM_KEY}"
            )
        return None
    if not isinstance(raw, str) or not raw.strip() or raw != raw.strip():
        raise ValueError(
            f"{OFFERING_MODE_CLAIM_KEY} must be a non-empty canonical string"
        )
    return raw


def _placement_key(raw: Any) -> str:
    """A reserve's placement key, refused unless a non-empty string.

    The key is opaque to the site: it names one placement, and the site uses
    it only to find the reservation that placement recorded.
    """
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("placement_key must be a non-empty string")
    return raw


def _placement_request(
    *,
    resource_kind: str | None,
    claim_attributes: Mapping[str, Any],
    requested: Mapping[str, Decimal],
    requested_mode: str | None,
    lease_start_utc: str | None,
    lease_duration_seconds: int | None,
) -> dict[str, Any]:
    """The reserve request a placement key records, as stored JSON.

    The window is recorded as asked — its start, normalized, and its
    duration — so a request whose start the site's clock supplied replays
    equal to itself. The hold's TTL is not part of it: a replay returns the
    recorded hold, whose expiry was fixed when it was admitted.
    """
    start = parse_utc(lease_start_utc)
    return json.loads(
        json.dumps(
            {
                "resource_type": resource_kind,
                "attributes": dict(claim_attributes),
                "offering_mode": requested_mode,
                "dimensions": _serialize_dimensions(requested),
                "lease_start_utc": start.isoformat() if start else None,
                "lease_duration_seconds": (
                    int(lease_duration_seconds)
                    if lease_duration_seconds is not None
                    else None
                ),
            }
        )
    )


def _requested_units(
    claim: Mapping[str, Any] | None,
    *,
    unit_claim_keys: Sequence[str] = _DEFAULT_UNIT_CLAIM_KEYS,
) -> int:
    """Legacy single-quantity parse, kept for the primary-dimension mirror."""
    claim = claim or {}
    key = next((k for k in unit_claim_keys if claim.get(k) is not None), None)
    if key is None:
        return 1
    raw = claim[key]
    if isinstance(raw, bool):
        raise ValueError(f"{key} must be an integer, got {raw!r}")
    try:
        requested = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{key} must be an integer, got {raw!r}") from exc
    if requested < 1:
        raise ValueError(f"{key} must be >= 1, got {requested}")
    return requested


def _to_decimal(value: Any, *, label: str) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be numeric, got {value!r}")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be numeric, got {value!r}") from exc
    # NaN/Infinity parse without error but raise InvalidOperation on comparison
    if not amount.is_finite():
        raise ValueError(f"{label} must be a finite number, got {value!r}")
    if amount <= 0:
        raise ValueError(f"{label} must be > 0, got {amount}")
    return amount


def _requested_dimensions(
    claim: Mapping[str, Any] | None,
    *,
    unit_claim_keys: Sequence[str] = _DEFAULT_UNIT_CLAIM_KEYS,
    mirror_dimension: str = _DEFAULT_MIRROR_DIMENSION,
) -> dict[str, Decimal]:
    """Parse a claim's quantity request as a dimensions map.

    ``dimensions`` is authoritative when *present* — not merely truthy.
    ``{"dimensions": {}}`` is a malformed claim (declares nothing to
    request) and must fail loudly rather than silently falling through to
    the legacy single-quantity parse, which would otherwise default to a
    request the caller never actually made.
    Only the *absence* of the key falls back to the legacy
    single-quantity claim (``units``/domain-specific aliases), translated
    to ``{mirror_dimension: n}`` so every existing caller's claim shape keeps
    working unchanged.
    """
    claim = claim or {}
    if _DIMENSIONS_CLAIM_KEY not in claim:
        return {
            mirror_dimension: Decimal(
                _requested_units(claim, unit_claim_keys=unit_claim_keys)
            )
        }
    raw = claim[_DIMENSIONS_CLAIM_KEY]
    if not isinstance(raw, Mapping) or not raw:
        raise ValueError(f"dimensions must be a non-empty mapping, got {raw!r}")
    return {
        str(key): _to_decimal(value, label=f"dimensions[{key}]")
        for key, value in raw.items()
    }


def _serialize_dimensions(dimensions: Mapping[str, Decimal]) -> dict[str, float | int]:
    """Return a JSON-safe numeric dimension map.

    Current governed dimensions are integral. Non-integral values remain
    numeric for compatibility with in-process scheduling arithmetic.
    """
    result: dict[str, float | int] = {}
    for key, amount in dimensions.items():
        as_int = int(amount)
        result[key] = as_int if Decimal(as_int) == amount else float(amount)
    return result


def _to_decimal_nonneg(value: Any, *, label: str) -> Decimal:
    """Like :func:`_to_decimal` but allows zero (a declared-but-empty dimension)."""
    if isinstance(value, bool):
        raise ValueError(f"{label} must be numeric, got {value!r}")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be numeric, got {value!r}") from exc
    if not amount.is_finite():
        raise ValueError(f"{label} must be a finite number, got {value!r}")
    if amount < 0:
        raise ValueError(f"{label} must be >= 0, got {amount}")
    return amount


def _resource_capacity(
    resource: CapacityBucket,
    mirror_dimension: str = _DEFAULT_MIRROR_DIMENSION,
) -> dict[str, Decimal]:
    """A resource's declared total capacity per dimension.

    Falls back to ``{mirror_dimension: total_units}`` for a row whose
    ``capacity`` map was never populated, and to no dimension at all when it
    has no ``total_units`` either.
    """
    if resource.capacity:
        return {
            str(key): _to_decimal_nonneg(value, label=f"capacity[{key}]")
            for key, value in resource.capacity.items()
        }
    if resource.total_units is None:
        return {}
    return {mirror_dimension: Decimal(int(resource.total_units))}


def _reservation_dimensions(
    reservation: CapacityReservation,
    mirror_dimension: str = _DEFAULT_MIRROR_DIMENSION,
) -> dict[str, Decimal]:
    """A reservation's held quantity per dimension.

    Falls back to ``{mirror_dimension: units}`` for rows that have never had
    ``dimensions`` populated.
    """
    if reservation.dimensions:
        return {
            str(key): Decimal(str(value))
            for key, value in reservation.dimensions.items()
        }
    return {mirror_dimension: Decimal(int(reservation.units or 0))}


def _capacity_change_kind(
    delta: Mapping[str, Decimal],
    *,
    old_enabled: bool | None,
    new_enabled: bool,
) -> str:
    """Classify a capacity-registration delta for the event feed's ``kind``.

    A single grew/shrank boolean cannot represent a mixed-direction
    change (e.g. GPU count grows while RAM shrinks). Returns "capacity_changed"
    for that case rather than mislabeling it "released" or "reserved".
    Enablement toggling folds in as its own signed contribution: going disabled is a
    decrease, going enabled is an increase, regardless of the capacity
    numbers, since a disabled resource is unavailable no matter what its
    declared capacity says.
    """
    signs = {1 if amount > 0 else -1 for amount in delta.values() if amount != 0}
    if old_enabled is not None and old_enabled != new_enabled:
        signs.add(1 if new_enabled else -1)
    if not signs or signs == {1}:
        return "released"
    if signs == {-1}:
        return "reserved"
    return "capacity_changed"


@dataclass(frozen=True)
class ResourceFeasibilityView:
    """Canonical resource facts used by admission and scheduling."""

    resource_id: str
    pool_id: str
    resource_kind: str
    available: Mapping[str, Any]
    attributes: Mapping[str, Any]
    host_id: str | None = None


def resource_feasibility_view(
    *,
    resource_id: str,
    pool_id: str | None,
    resource_kind: str,
    available: Mapping[str, Any],
    attributes: Mapping[str, Any] | None = None,
    resource_subtype: str | None = None,
    value: Any = None,
    units: Any = None,
    host_id: str | None = None,
    mirror_dimension: str = _DEFAULT_MIRROR_DIMENSION,
) -> ResourceFeasibilityView:
    """Build the immutable, authoritative view used for feasibility checks.

    ``mirror_dimension`` must be the one the backing ``CapacityLedgerService``
    was composed with: the scalar unit total is a matchable fact under that
    name and under ``units``, and under no other domain's dimension name.
    """
    # Claims match declared attributes and the resource's own facts in one
    # namespace, so the facts are written last: a declaration's fields and the
    # ledger's derived totals are authoritative, and an attribute of the same
    # name (possible only in a row stored before registration refused them)
    # must not restate them. ``host_id`` is a fact so a claim may pin the host
    # a resource is delivered through.
    authoritative_pool_id = pool_id or resource_id
    normalized = {
        **dict(attributes or {}),
        "resource_id": resource_id,
        "host_id": host_id,
        "resource_type": resource_kind,
        "resource_subtype": resource_subtype,
        "value": value,
        "units": units,
        mirror_dimension: units,
        "pool_id": authoritative_pool_id,
    }
    return ResourceFeasibilityView(
        resource_id=resource_id,
        pool_id=authoritative_pool_id,
        resource_kind=resource_kind,
        available=MappingProxyType(dict(available)),
        attributes=MappingProxyType(normalized),
        host_id=host_id,
    )


def resource_satisfies_requirement(
    *,
    resource: ResourceFeasibilityView | None = None,
    resource_kind: str | None = None,
    available: Mapping[str, Any] | None = None,
    attributes: Mapping[str, Any] | None = None,
    required_resource_kind: str | None,
    required_dimensions: Mapping[str, Any],
    required_attributes: Mapping[str, Any] = {},
) -> bool:
    """Return whether a canonical resource view satisfies a requirement.

    The scalar arguments remain as a compatibility surface for direct callers;
    service code supplies the canonical view.
    """
    if resource is None:
        resource = resource_feasibility_view(
            resource_id="",
            pool_id="",
            resource_kind=resource_kind or "",
            available=available or {},
            attributes=attributes,
        )
    if (
        required_resource_kind is not None
        and resource.resource_kind != required_resource_kind
    ):
        return False
    if any(
        resource.available.get(dimension, 0) < amount
        for dimension, amount in required_dimensions.items()
    ):
        return False
    return all(
        resource.attributes.get(key) == value
        for key, value in required_attributes.items()
    )


def dict_resource_satisfies_claim(
    row: Mapping[str, Any],
    claim: Mapping[str, Any] | None,
    *,
    unit_claim_keys: Sequence[str] = _DEFAULT_UNIT_CLAIM_KEYS,
    mirror_dimension: str = _DEFAULT_MIRROR_DIMENSION,
) -> bool:
    """Match a plain-dict ``snapshot()`` row against a claim, using the
    same requirement-parsing and feasibility semantics admission uses.

    An injectable ``ClaimMatcher`` for callers outside ``kit/site`` (see
    ``core/storefront/aggregation.py``) that need exact claim semantics
    against the wire-shaped snapshot payload rather than a live
    ``CapacityBucket``. Does no independent interpretation of the claim or
    the row: reuses ``_split_claim_requirement``/``_requested_dimensions``
    to parse the claim and ``resource_feasibility_view``/
    ``resource_satisfies_requirement`` to match it, so there remains
    exactly one implementation of both. Raises the same way the ledger's
    own admission path does on a malformed claim (e.g. an empty or
    non-mapping ``dimensions``) rather than silently treating it as
    unconstrained — the caller is expected to validate claims before they
    reach ranking or admission.

    A row missing an attribute the claim requires does not match: reading
    a missing key returns ``None``, which is equal to the required value
    only if the claim itself requires ``None`` — never treated as
    "unconstrained".

    ``unit_claim_keys`` and ``mirror_dimension`` must match whatever the
    backing ``CapacityLedgerService`` was composed with (e.g. VM's
    ``("units", "gpu_count")`` in ``container.py``) for the legacy
    non-dimensional claim fallback to agree with admission; the default
    here is the module-wide default, not any particular domain's.

    A row recording no pool matches no claim, since admission admits nothing
    against it.
    """
    if not row.get("pool_id"):
        return False
    if not claim:
        return True
    resource_kind, required_attributes = _split_claim_requirement(
        claim,
        unit_claim_keys=unit_claim_keys,
    )
    required_dimensions = _requested_dimensions(
        claim,
        unit_claim_keys=unit_claim_keys,
        mirror_dimension=mirror_dimension,
    )
    resource = resource_feasibility_view(
        resource_id=str(row.get("resource_id") or ""),
        pool_id=row.get("pool_id"),
        resource_kind=row.get("resource_type") or "",
        available=row.get("available") or {},
        attributes=row.get("attributes") or {},
        resource_subtype=row.get("resource_subtype"),
        value=row.get("value"),
        units=row.get("available_units"),
        host_id=row.get("host_id"),
        mirror_dimension=mirror_dimension,
    )
    return resource_satisfies_requirement(
        resource=resource,
        required_resource_kind=resource_kind,
        required_dimensions=required_dimensions,
        required_attributes=required_attributes,
    )


def _resource_feasibility_view(
    resource: CapacityBucket,
    available: Mapping[str, Any],
    mirror_dimension: str,
) -> ResourceFeasibilityView:
    return resource_feasibility_view(
        resource_id=resource.backing_resource_id,
        pool_id=resource.pool_id,
        resource_kind=resource.resource_type,
        available=available,
        attributes=resource.attributes,
        resource_subtype=resource.resource_subtype,
        value=resource.total_units,
        units=resource.total_units,
        host_id=resource.host_id,
        mirror_dimension=mirror_dimension,
    )


def _split_claim_requirement(
    claim: Mapping[str, Any] | None,
    *,
    unit_claim_keys: Sequence[str] = _DEFAULT_UNIT_CLAIM_KEYS,
) -> tuple[str | None, dict[str, Any]]:
    """Split a claim into an optional resource-kind constraint and the
    remaining exact-match attribute requirements, excluding quantity keys.
    """
    claim = claim or {}
    attributes = {
        key: expected
        for key, expected in claim.items()
        if key not in unit_claim_keys
        and key != _DIMENSIONS_CLAIM_KEY
        and key != OFFERING_MODE_CLAIM_KEY
        and key != "resource_type"
    }
    return claim.get("resource_type"), attributes


class CapacityReleaseGuard(Protocol):
    """Decide, inside the reclaiming transaction, whether capacity may be freed.

    The ledger consults it, with its own session, wherever it reclaims a
    reservation's capacity: a lapsed TTL hold, a release, and a resize's
    supersede step. Whether anything was delivered against a reservation is
    known to the composition, not to the site, so the composition supplies the
    proof: ``True`` permits the reclaim, and the guard may write in the session
    (abandoning a settlement assignment nothing dispatched, say) when it
    permits; ``False`` refuses it and must write nothing, so a refused reclaim
    changes nothing. A guard never commits the session.

    ``market_site`` must not import ``market_fulfillment`` (see
    ``openspec/specs/fulfillment/spec.md#dependency-boundary``), so the
    protocol names no fulfillment type.
    """

    def __call__(self, db: Session, capacity_reservation_id: str) -> bool: ...


# The lease lifecycle's conditional transitions: the states each may leave.
_BEGIN_RELEASING_FROM = frozenset(
    {
        ReservationState.reserved.value,
        ReservationState.leased.value,
        ReservationState.release_failed.value,
    }
)
_RECORD_RELEASE_FAILED_FROM = frozenset(
    {
        ReservationState.reserved.value,
        ReservationState.leased.value,
        ReservationState.releasing.value,
    }
)
# The lifecycle's own states, which a commit may not undo.
_COMMIT_REFUSED_STATES = frozenset(
    {
        ReservationState.releasing.value,
        ReservationState.release_failed.value,
        ReservationState.unmanaged.value,
    }
)


class CapacityLedgerService:
    """Authoritative capacity operations over the site ledger tables."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        pool_facts: PoolFactsReader,
        required_attributes: Sequence[str] = (),
        unit_claim_keys: Sequence[str] = _DEFAULT_UNIT_CLAIM_KEYS,
        mirror_dimension: str = _DEFAULT_MIRROR_DIMENSION,
        release_guard: CapacityReleaseGuard | None = None,
        release_effect: Callable[[Any, str, str], None] | None = None,
        site_id: str = "local-site",
        deliverable_hosts: DeliverableHosts | None = None,
        event_recorder: EventRecorder | None = None,
    ) -> None:
        """``pool_facts`` is the composition's reader of Resource Pool facts,
        the only way the ledger learns of a pool: whether it exists, whether it
        is enabled, the offering modes it delivers, and whether its
        declarations need a host. Each decision reads each pool it touches
        once, in the decision's own session (``market_site.pool_facts``). It
        has no default, so no composition can leave it out and no permissive
        reader exists to fall back on.

        ``required_attributes`` is an optional coarse local eligibility
        invariant: a resource matches only when its attributes give each
        named key a non-empty string. Multi-domain provisioners should pass
        none and put domain-specific eligibility in reservation claims.

        ``unit_claim_keys`` lists the claim keys that request a unit count
        rather than match an attribute (``"units"`` is the generic key).
        Defaults to the domain-neutral ``("units",)``; the VM composition
        root passes ``("units", "gpu_count")`` explicitly to keep its
        existing claim shape working. Kept out of the ledger's own default
        so this module carries no VM-specific knowledge.

        ``mirror_dimension`` is the one dimension the legacy scalar
        ``total_units``/``units`` mirror and a legacy single-quantity claim
        requests. Supplied by the composition root for the same reason as
        ``unit_claim_keys``: the VM composition passes ``"gpu_count"``, and
        the domain-neutral default is ``"units"``.

        ``release_guard``, if supplied, is consulted in the same open
        transaction on every path that reclaims a reservation's capacity: a
        lapsed TTL hold (``_expire_stale_holds``), a release (``release``),
        and a resize's supersede step (``resize_reservation``). A refusal
        leaves the reservation and its capacity as they were. With no guard,
        every reclaim is permitted.

        ``release_effect``, if supplied, runs in that same transaction once a
        reclaim is decided, guarded or forced, with the session, the
        reservation's id, and the state it was released to. It is how what a
        deployment holds for a reservation's lifetime, such as a relay port, is
        returned exactly when the reservation's capacity is: never earlier,
        while an operator might still find something running, and never
        separately, so a crash cannot leave one returned and not the other. It
        writes in the session and never commits; raising aborts the reclaim.

        ``site_id`` is the configured logical site identity in immutable lease-end
        events. Intended-end evidence does not free capacity.

        A declaration with no usable host is not an admission candidate in a
        pool whose facts say it needs a host, and is not offered by
        :meth:`list_offered_resources`; see
        ``market_site.deliverable_hosts.declaration_has_usable_host``. A
        composition that executes nothing against hosts supplies a reader under
        which no pool needs one, and admission is then host-agnostic.

        ``deliverable_hosts`` reports the hosts taking new delivery, the
        registered and enabled ones, and is read in the session each decision
        is made in, so a declaration naming a host absent
        from it has no usable host. The ledger learns only host identifiers
        from it and owns no host record. With a requirement but no report,
        every named host is usable.

        ``event_recorder``, if supplied, records the site's events in the
        transaction of the transition each reports (``market_site.events``):
        ``site.lease_ended`` with every immutable ``lease_ended`` record,
        ``site.capacity_released`` with every release that frees capacity,
        and a caller's prepared event with an accepted release failure. A
        recorder that raises rolls the transition back. A ledger composed
        with none records no events, a caller's prepared event included.
        """
        self._session_factory = session_factory
        self._event_recorder = event_recorder
        self._pool_facts = pool_facts
        self._deliverable_hosts = deliverable_hosts
        self._required_attributes = tuple(required_attributes)
        self._unit_claim_keys = tuple(unit_claim_keys)
        self._mirror_dimension = mirror_dimension
        self._release_guard = release_guard
        self._release_effect = release_effect
        self._site_id = site_id
        # Re-entrant and held across READS too: the service's SQLite
        # engine is a StaticPool — every session shares one connection,
        # so an unserialized read interleaving with a write transaction
        # raises "cannot commit - no transaction is active". One site's
        # ledger has exactly one serialization point; this is it.
        self._lock = threading.RLock()
        # How deeply the current thread holds the lock through
        # ``serialized()``, so an in-session mutator can refuse to run
        # outside it.
        self._holding = threading.local()

    @contextmanager
    def serialized(self) -> Iterator[None]:
        """Hold the ledger's serialization lock for the enclosed work.

        Every ledger operation runs inside it. A caller composing ledger
        writes into its own transaction holds it around that whole
        transaction, through its commit: a check the ledger makes (a pool
        move against live obligations, say) is only true until something
        else commits, so the lock must outlast the write it guards.
        Re-entrant. Take it before opening the session, as every ledger
        operation does, so the lock is always acquired ahead of the database.
        """
        with self._lock:
            depth = getattr(self._holding, "depth", 0)
            self._holding.depth = depth + 1
            try:
                yield
            finally:
                self._holding.depth = depth

    def _require_serialized(self, operation: str) -> None:
        if not getattr(self._holding, "depth", 0):
            raise RuntimeError(
                f"{operation} writes into the caller's transaction and must run "
                "inside CapacityLedgerService.serialized(), held through that "
                "transaction's commit"
            )

    # ------------------------------------------------------------------
    # Resource registry
    # ------------------------------------------------------------------

    def register_resource(
        self,
        *,
        resource_id: str,
        pool_id: str,
        total_units: int | None = None,
        resource_type: str = "compute.gpu",
        resource_subtype: str | None = None,
        attributes: Mapping[str, Any] | None = None,
        capacity: Mapping[str, Any] | None = None,
        enabled: bool = True,
        host_id: str | None = None,
    ) -> dict[str, Any]:
        """Insert or update a ledger resource in its own transaction.

        See :meth:`register_resource_in_session` for the declaration rules.
        """
        with self.serialized(), self._session_factory() as db:
            payload = self.register_resource_in_session(
                db,
                resource_id=resource_id,
                pool_id=pool_id,
                total_units=total_units,
                resource_type=resource_type,
                resource_subtype=resource_subtype,
                attributes=attributes,
                capacity=capacity,
                enabled=enabled,
                host_id=host_id,
            )
            db.commit()
            return payload

    def register_resource_in_session(
        self,
        db: Session,
        *,
        resource_id: str,
        pool_id: str,
        total_units: int | None = None,
        resource_type: str = "compute.gpu",
        resource_subtype: str | None = None,
        attributes: Mapping[str, Any] | None = None,
        capacity: Mapping[str, Any] | None = None,
        enabled: bool = True,
        host_id: str | None = None,
    ) -> dict[str, Any]:
        """Insert or update a ledger resource inside the caller's transaction.

        The caller holds :meth:`serialized` around that transaction. Neither
        opens a session nor commits, so a caller can land a
        declaration together with other writes — a definition document's
        reconciliation and the digest recording it, most immediately.

        A declaration is authoritative for exactly the dimensions it names.
        ``capacity`` is the multidimensional total; when a caller supplies
        it, no dimension is added to it. Only a caller that declares no
        ``capacity`` falls back to the legacy scalar, which becomes
        ``{mirror_dimension: total_units}``. ``total_units`` is the
        service-maintained mirror of the mirror dimension and is absent when
        the declaration does not name that dimension: absent rather than
        zero, so the consistency check below never asserts a false equality.
        A ``total_units`` that disagrees with the declared mirror dimension is
        a caller bug and raises ``ValueError``, as does a declaration naming
        no dimension at all.

        ``pool_id`` is required. Registration replaces the whole
        declaration, so a defaulted pool would move the resource without
        anyone asking. ``host_id`` names the host this capacity is delivered
        through; at most one resource may name a given host.

        An upsert emits a signed per-dimension delta on the event
        (authoritative). ``kind`` is a coarser hint for legacy
        single-dimension consumers: "released" when every changed
        dimension and enablement moved to a non-decreasing net effect,
        "reserved" when every changed dimension and enablement moved to a
        non-increasing net effect, and "capacity_changed" when the
        direction is genuinely mixed (e.g. GPU count grew while RAM
        shrank) -- a case a single grew/shrank boolean cannot represent.
        First-time registration is always "released": brand new capacity
        appearing is unambiguous.
        """
        self._require_serialized("register_resource_in_session")
        if not pool_id:
            raise ValueError("a capacity declaration must name its pool_id")
        mirror = self._mirror_dimension
        if capacity:
            dimensions = dict(capacity)
            if total_units is not None and mirror in dimensions:
                supplied = _to_decimal_nonneg(
                    dimensions[mirror], label=f"capacity[{mirror}]"
                )
                if supplied != Decimal(int(total_units)):
                    raise ValueError(
                        f"capacity[{mirror!r}]={supplied} disagrees with "
                        f"total_units={total_units}; pass one consistent value"
                    )
        elif total_units is not None:
            dimensions = {mirror: int(total_units)}
        else:
            raise ValueError(
                "a capacity declaration must name at least one dimension"
            )
        return self.register_declaration_in_session(
            db,
            CapacityDeclaration(
                resource_id=resource_id,
                pool_id=pool_id,
                resource_type=resource_type,
                resource_subtype=resource_subtype,
                host_id=host_id,
                capacity=dimensions,
                attributes=dict(attributes or {}),
                enabled=enabled,
            ),
        )

    def register_declaration_in_session(
        self, db: Session, declaration: CapacityDeclaration
    ) -> dict[str, Any]:
        """Insert or replace one whole declaration inside the caller's transaction.

        The declaration is already valid in itself; what is refused here is
        what only stored state can decide: a pool the site does not have
        (``UnknownPoolError``), a host another resource already names, and a
        pool move while the resource holds a live obligation. Every refusal
        happens before anything is written. See
        :meth:`register_resource_in_session` for the event it emits.
        """
        self._require_serialized("register_declaration_in_session")
        if not self._pool_facts.pool_facts(db, declaration.pool_id).exists:
            raise UnknownPoolError(
                f"resource pool {declaration.pool_id!r} does not exist"
            )
        resource_id = declaration.resource_id
        bucket = self._bucket_by_backing_resource(db, resource_id)
        old_capacity = (
            _resource_capacity(bucket, self._mirror_dimension)
            if bucket is not None else {}
        )
        old_enabled = bool(bucket.enabled) if bucket is not None else None
        if declaration.host_id is not None:
            holder = (
                db.query(CapacityBucket)
                .filter(CapacityBucket.host_id == declaration.host_id)
                .one_or_none()
            )
            if holder is not None and holder.backing_resource_id != resource_id:
                raise CapacityConflictError(
                    f"host {declaration.host_id!r} already carries resource "
                    f"{holder.backing_resource_id!r}"
                )
        # A stored row recording no pool belongs to none, so naming any pool
        # for it is a move.
        if bucket is not None and bucket.pool_id != declaration.pool_id:
            self._refuse_reassignment_under_obligation(db, bucket, declaration.pool_id)
        is_new = bucket is None
        if bucket is None:
            bucket = CapacityBucket(
                capacity_bucket_id=str(uuid.uuid4()),
                backing_resource_id=resource_id,
            )
            db.add(bucket)
        self._write_declaration(bucket, declaration)
        new_capacity = dict(declaration.capacity)
        delta = {
            key: new_capacity.get(key, Decimal(0))
            - old_capacity.get(key, Decimal(0))
            for key in set(new_capacity) | set(old_capacity)
        }
        kind = (
            "released"
            if is_new
            else _capacity_change_kind(
                delta,
                old_enabled=old_enabled,
                new_enabled=declaration.enabled,
            )
        )
        db.add(
            CapacityEvent(
                kind=kind,
                resource_id=resource_id,
                dimensions=_serialize_dimensions(delta),
            )
        )
        db.flush()
        return self._resource_payload(db, bucket)

    def _write_declaration(
        self, bucket: CapacityBucket, declaration: CapacityDeclaration
    ) -> None:
        """Store a declaration on its row, replacing every declared field.

        ``total_units`` is the service-maintained mirror of the composition's
        mirror dimension, absent when the declaration does not name it.
        """
        mirror = self._mirror_dimension
        bucket.pool_id = declaration.pool_id
        bucket.resource_type = declaration.resource_type
        bucket.resource_subtype = declaration.resource_subtype
        bucket.host_id = declaration.host_id
        bucket.capacity = _serialize_dimensions(declaration.capacity)
        bucket.total_units = (
            int(declaration.capacity[mirror]) if mirror in declaration.capacity else None
        )
        bucket.attributes = dict(declaration.attributes)
        bucket.enabled = declaration.enabled

    def _stored_declaration(self, bucket: CapacityBucket) -> CapacityDeclaration:
        """A row read back as the declaration it stores, without revalidating:
        stored state is compared as it is, including a row written before a
        rule it would now fail."""
        return CapacityDeclaration.model_construct(
            resource_id=bucket.backing_resource_id,
            pool_id=bucket.pool_id,
            resource_type=bucket.resource_type,
            resource_subtype=bucket.resource_subtype,
            host_id=bucket.host_id,
            capacity=_resource_capacity(bucket, self._mirror_dimension),
            attributes=dict(bucket.attributes or {}),
            enabled=bool(bucket.enabled),
        )

    def declaration_change_in_session(
        self, db: Session, declaration: CapacityDeclaration
    ) -> str:
        """Classify a whole declaration against the stored one.

        Returns ``"created"`` when nothing is stored under its resource id,
        ``"unchanged"`` when registering it would store exactly what is
        stored, and ``"updated"`` otherwise. Registration appends a capacity
        event even when it changes nothing, so a caller reconciling many
        declarations registers only those this does not call unchanged.
        Capacity compares as stored, so ``8`` and ``8.0`` are equal.
        """
        bucket = self._bucket_by_backing_resource(db, declaration.resource_id)
        if bucket is None:
            return "created"
        if self._stored_declaration(bucket) == declaration:
            return "unchanged"
        return "updated"

    def _refuse_reassignment_under_obligation(
        self, db: Session, bucket: CapacityBucket, new_pool_id: str
    ) -> None:
        """Refuse to move a resource between pools while it holds a live obligation.

        A reservation's pool is not recorded on the reservation; it is
        resolved through the resource's current ``pool_id``
        (``backing_pool_id_in_session``). Moving the resource would therefore
        change which pool governs an existing reservation without the
        reservation changing. A live obligation is a reservation in a
        capacity-holding state that is debited against this resource or
        assigned to it for settlement; every running workload holds one, so
        the rule needs no knowledge of fulfillment state.
        """
        debited = (
            db.query(CapacityReservation.capacity_reservation_id)
            .join(
                CapacityReservationDebit,
                CapacityReservationDebit.capacity_reservation_id
                == CapacityReservation.capacity_reservation_id,
            )
            .filter(
                CapacityReservationDebit.capacity_bucket_id
                == bucket.capacity_bucket_id,
                CapacityReservation.state.in_(HELD_RESERVATION_STATES),
            )
            .first()
        )
        assigned = (
            db.query(CapacityReservation.capacity_reservation_id)
            .filter(
                CapacityReservation.settlement_resource_id
                == bucket.backing_resource_id,
                CapacityReservation.state.in_(HELD_RESERVATION_STATES),
            )
            .first()
        )
        live = debited or assigned
        if live is not None:
            origin = (
                f"pool {bucket.pool_id!r}" if bucket.pool_id else "no recorded pool"
            )
            raise CapacityConflictError(
                f"resource {bucket.backing_resource_id!r} cannot move from "
                f"{origin} to {new_pool_id!r} while reservation {live[0]!r} holds it"
            )

    def list_resources(self) -> list[dict[str, Any]]:
        """Every declaration with availability and its own stored ``enabled``.

        The operator's view: it reports what was declared, so a declaration
        that is not offered for want of a usable host still reads as enabled
        here. Projections are built from :meth:`list_offered_resources`.
        """
        with self.serialized(), self._session_factory() as db:
            self._expire_stale_holds(db)
            rows = (
                db.query(CapacityBucket).order_by(CapacityBucket.updated_at.asc()).all()
            )
            return [self._resource_payload(db, row) for row in rows]

    def list_offered_resources(self) -> list[dict[str, Any]]:
        """Every declaration as :meth:`list_resources` gives it, with ``enabled``
        replaced by whether the site offers it.

        A declaration is offered when it is itself enabled and has a usable
        host, judged with its pool's facts — whether it needs a host and the
        offering modes it delivers — and the hosts taking new delivery, all
        read in this one transaction. A declaration recording no pool is in
        none and admitted against by nothing, so it is not offered. Every
        projection and the snapshot are
        built from this read, so a storefront is never shown as sellable what
        admission refuses. Nothing here records a capacity event or advances
        the capacity version: a change of host state reaches storefronts when
        they next read a projection.
        """
        with self.serialized(), self._session_factory() as db:
            self._expire_stale_holds(db)
            _begin_decision_transaction(db)
            rows = (
                db.query(CapacityBucket).order_by(CapacityBucket.updated_at.asc()).all()
            )
            payloads = [self._resource_payload(db, row) for row in rows]
            pools: dict[str, PoolFacts] = {}
            # The report is read at most once, and only once a pool needs a
            # host, so a composition under which no pool needs one never
            # reads it.
            deliverable: frozenset[str] | None = None
            report_read = False
            for row, payload in zip(rows, payloads):
                if not payload["enabled"]:
                    continue
                pool_id = row.pool_id
                if not pool_id:
                    _log_poolless_declaration(row, "not offered")
                    payload["enabled"] = False
                    continue
                if pool_id not in pools:
                    pools[pool_id] = self._pool_facts.pool_facts(db, pool_id)
                facts = pools[pool_id]
                # The host rule bounds only supply an admission authority
                # stands behind. The site reads no pool's backing: an unbacked
                # pool must deliver nothing, as its declarations' resolution
                # enforces, so a pool delivering no offering mode is judged
                # unbacked, as admission judges it, and its declarations keep
                # their own ``enabled`` whatever host they name. A pool whose
                # modes cannot be read, a missing pool among them, is judged
                # to deliver, so wherever it needs a host the host rule
                # applies rather than being skipped: its declarations are
                # offered enabled only with a usable host. Admission refuses them whatever their host,
                # since such a pool delivers no mode it can read, so this
                # read can show enabled a declaration admission refuses.
                backed = facts.deliverable_modes is None or bool(
                    facts.deliverable_modes
                )
                if facts.needs_host and backed and not report_read:
                    deliverable = self._deliverable_host_ids(db)
                    report_read = True
                payload["enabled"] = declaration_has_usable_host(
                    row.host_id,
                    needs_host=facts.needs_host,
                    backed=backed,
                    deliverable=deliverable,
                )
            return payloads

    # ------------------------------------------------------------------
    # SiteCapacityAuthority verbs
    # ------------------------------------------------------------------

    def snapshot(self) -> list[dict[str, Any]]:
        """Advisory availability view: the declarations the site offers."""
        return [r for r in self.list_offered_resources() if r.get("enabled")]

    def probe(
        self,
        *,
        claim: Mapping[str, Any] | None = None,
        lease_start_utc: str | None = None,
        lease_duration_seconds: int | None = None,
    ) -> dict[str, Any] | None:
        """Dry-run match for ``claim`` — consumes nothing."""
        _requested_offering_mode(claim, required=True)
        requested = _requested_dimensions(
            claim,
            unit_claim_keys=self._unit_claim_keys,
            mirror_dimension=self._mirror_dimension,
        )
        window_start, window_end = _lease_window(
            lease_start_utc=lease_start_utc,
            lease_duration_seconds=lease_duration_seconds,
        )
        with self.serialized(), self._session_factory() as db:
            self._expire_stale_holds(db)
            _begin_decision_transaction(db)
            match = self._find_candidate(db, claim, requested, window_start, window_end)
            if match is None:
                return None
            resource, available = match
            return self._match_payload(resource, available, requested)

    def reserve(
        self,
        *,
        placement_key: str,
        claim: Mapping[str, Any] | None = None,
        deal_ref: Mapping[str, Any] | None = None,
        ttl_seconds: float | None = None,
        lease_start_utc: str | None = None,
        lease_duration_seconds: int | None = None,
    ) -> dict[str, Any] | None:
        """Atomically check-and-reserve capacity matching ``claim``.

        Idempotent by ``placement_key``, which names one placement: a replay
        under a recorded key returns that reservation in whatever state it
        has reached -- held, committed, released, or lapsed -- and admits
        nothing, and a replay that asks for anything the recorded
        reservation was not admitted for is refused with
        :class:`CapacityConflictError` and nothing written. A released
        reservation still answers its key: a caller whose acknowledgement was
        lost must learn that its own placement lapsed, not receive a fresh
        hold in its place, and a new placement for the same deal names a new
        key. ``deal_ref`` is bookkeeping recorded on the reservation; a
        reserve whose ``escrow_uid`` another held reservation already holds
        is refused.
        """
        placement_key = _placement_key(placement_key)
        requested = _requested_dimensions(
            claim,
            unit_claim_keys=self._unit_claim_keys,
            mirror_dimension=self._mirror_dimension,
        )
        requested_mode = _requested_offering_mode(claim, required=True)
        # The same split `_find_candidate` matches on, recorded rather than
        # left to be recomputed. Admission already evaluates these; scheduling
        # later needs the same constraints and has no way to re-derive them,
        # because the claim is gone by then and the reservation kept only its
        # `dimensions`.
        #
        # A resource-pinned claim comes along for free: `resource_feasibility_view`
        # normalizes `resource_id` into the matched attribute mapping, so a
        # listing that named one resource is carried here as an ordinary
        # categorical constraint rather than needing a second mechanism.
        resource_kind, claim_attributes = _split_claim_requirement(
            claim, unit_claim_keys=self._unit_claim_keys
        )
        deal = dict(deal_ref or {})
        escrow_uid = deal.get("escrow_uid")
        placement_request = _placement_request(
            resource_kind=resource_kind,
            claim_attributes=claim_attributes,
            requested=requested,
            requested_mode=requested_mode,
            lease_start_utc=lease_start_utc,
            lease_duration_seconds=lease_duration_seconds,
        )
        window_start, window_end = _lease_window(
            lease_start_utc=lease_start_utc,
            lease_duration_seconds=lease_duration_seconds,
        )
        with self.serialized(), self._session_factory() as db:
            self._expire_stale_holds(db)
            _begin_decision_transaction(db)
            recorded = (
                db.query(CapacityReservation)
                .filter(CapacityReservation.placement_key == placement_key)
                .one_or_none()
            )
            if recorded is not None:
                if recorded.placement_request != placement_request:
                    raise CapacityConflictError(
                        f"placement {placement_key!r} was reserved for a "
                        "different claim, offering mode or lease window"
                    )
                return self._reservation_payload_for_reserve(db, recorded)
            if escrow_uid:
                # The escrow's held reservation belongs to another placement:
                # it is not this one's to answer with, nor to hold beside.
                existing = self._find_reservation(db, escrow_uid=escrow_uid)
                if existing is not None:
                    raise CapacityConflictError(
                        f"escrow {escrow_uid!r} is held by reservation "
                        f"{existing.capacity_reservation_id!r}, not by "
                        f"placement {placement_key!r}"
                    )
            match = self._find_candidate(db, claim, requested, window_start, window_end)
            if match is None:
                return None
            resource, available = match
            hold_expires_at = None
            if ttl_seconds is not None:
                hold_expires_at = (
                    injected_time.now_datetime() + timedelta(seconds=float(ttl_seconds))
                ).isoformat()
            mirrored_units = int(requested.get(self._mirror_dimension, Decimal(0)))
            reservation = CapacityReservation(
                capacity_reservation_id=str(uuid.uuid4()),
                units=mirrored_units,
                dimensions=_serialize_dimensions(requested),
                claim_attributes=dict(claim_attributes),
                state=ReservationState.reserved.value,
                deal_ref=deal,
                escrow_uid=deal.get("escrow_uid"),
                placement_key=placement_key,
                placement_request=placement_request,
                hold_expires_at=hold_expires_at,
                executor_ref=_executor_ref_for_resource(resource),
                offering_mode=requested_mode,
                lease_start_utc=window_start.isoformat() if window_start else None,
                lease_end_utc=window_end.isoformat() if window_end else None,
            )
            db.add(reservation)
            db.flush()
            db.add(
                CapacityReservationDebit(
                    capacity_reservation_id=reservation.capacity_reservation_id,
                    capacity_bucket_id=resource.capacity_bucket_id,
                    dimensions=_serialize_dimensions(requested),
                )
            )
            db.add(
                CapacityEvent(
                    kind="reserved",
                    resource_id=resource.backing_resource_id,
                    dimensions=_serialize_dimensions(
                        {k: -v for k, v in requested.items()}
                    ),
                )
            )
            db.commit()
            available_after = {
                key: available.get(key, Decimal(0)) - requested.get(key, Decimal(0))
                for key in set(available) | set(requested)
            }
            payload = self._match_payload(resource, available_after, requested)
            payload["capacity_reservation_id"] = reservation.capacity_reservation_id
            payload["settlement_resource_id"] = reservation.settlement_resource_id
            payload["hold_expires_at"] = hold_expires_at
            payload["offering_mode"] = requested_mode
            return payload

    def assign_settlement_resource(
        self, *, capacity_reservation_id: str, settlement_resource_id: str
    ) -> dict[str, Any] | None:
        """Atomically bind a held reservation to the selected physical resource.

        Opens and commits its own transaction. Callers that must combine this
        rebind with another repository's write in one transaction (for
        example, persisting a settlement/fulfillment assignment alongside it)
        should use ``assign_settlement_resource_in_session`` against a session
        they already hold open, not this method.
        """
        with self.serialized(), self._session_factory() as db:
            self._expire_stale_holds(db)
            _begin_decision_transaction(db)
            result = self.assign_settlement_resource_in_session(
                db,
                capacity_reservation_id=capacity_reservation_id,
                settlement_resource_id=settlement_resource_id,
            )
            db.commit()
            return result

    def assign_settlement_resource_in_session(
        self, db: Session, *, capacity_reservation_id: str, settlement_resource_id: str
    ) -> dict[str, Any] | None:
        """Session-scoped core of ``assign_settlement_resource``.

        Does not commit or expire stale holds: the caller owns the
        transaction boundary and decides when those happen relative to its
        own writes in the same session, and holds :meth:`serialized` around
        it through the commit, because an assignment creates the live
        obligation a concurrent pool move checks for. Availability accounting is
        unchanged by this method: it still keys off ``resource_id``, which
        this method still moves on an actual reassignment, exactly as
        before ``settlement_resource_id`` existed. ``settlement_resource_id``
        is a scheduling-state marker, not a second accounting key. After
        assignment it identifies the concrete resource selected for
        fulfillment. Repeating the same assignment is idempotent.
        """
        self._require_serialized("assign_settlement_resource_in_session")
        reservation = self._find_reservation(
            db, capacity_reservation_id=capacity_reservation_id
        )
        if reservation is None:
            return None
        if reservation.state not in HELD_RESERVATION_STATES:
            raise CapacityConflictError(
                f"reservation {capacity_reservation_id} is {reservation.state}; cannot assign settlement resource"
            )
        destination = self._bucket_by_backing_resource(db, settlement_resource_id)
        if destination is None or not destination.enabled:
            raise CapacityConflictError(
                f"settlement resource {settlement_resource_id!r} is unavailable"
            )
        if not destination.pool_id:
            _log_poolless_declaration(destination, "not assigned for settlement")
            raise CapacityConflictError(
                f"settlement resource {settlement_resource_id!r} records no pool"
            )
        requested_mode = reservation.offering_mode
        if not requested_mode:
            raise CapacityConflictError(
                f"reservation {capacity_reservation_id} has no executor identity"
            )
        facts = self._pool_facts.pool_facts(db, destination.pool_id)
        if not _pool_delivers_mode(facts, requested_mode):
            raise UndeclaredOfferingModeError(
                f"offering mode {requested_mode!r} is not declared by pool "
                f"{destination.pool_id!r}"
            )
        # The destination has passed the deliverable-mode check above, which an
        # unbacked pool, delivering nothing, never passes; so it is judged as
        # backed. The recheck refuses a destination with no usable host
        # whatever its caller checked first.
        if not declaration_has_usable_host(
            destination.host_id,
            needs_host=facts.needs_host,
            backed=True,
            deliverable=self._deliverable_host_ids(db),
        ):
            if not destination.host_id:
                reason = "names no host"
            else:
                reason = (
                    f"names host {destination.host_id!r}, which is not taking "
                    "new delivery"
                )
            raise CapacityConflictError(
                f"settlement resource {settlement_resource_id!r} {reason}, "
                f"and pool {destination.pool_id!r} delivers through a host"
            )
        if (
            self._backing_resource_id(db, reservation.capacity_reservation_id)
            == settlement_resource_id
        ):
            if reservation.settlement_resource_id != settlement_resource_id:
                reservation.settlement_resource_id = settlement_resource_id
            return self._reservation_payload(reservation)
        reservation_dims = _reservation_dimensions(reservation, self._mirror_dimension)
        held = self._held_dimensions(db, settlement_resource_id)
        capacity = _resource_capacity(destination, self._mirror_dimension)
        insufficient = any(
            capacity.get(dim, Decimal(0)) - held.get(dim, Decimal(0)) < amount
            for dim, amount in reservation_dims.items()
        )
        if insufficient:
            raise CapacityConflictError(
                f"settlement resource {settlement_resource_id!r} lacks capacity"
            )
        source_id = self._backing_resource_id(db, reservation.capacity_reservation_id)
        debit = self._debit_for_reservation(db, reservation.capacity_reservation_id)
        if debit is None:
            raise CapacityConflictError(
                f"reservation {capacity_reservation_id} has no capacity debit"
            )
        debit.capacity_bucket_id = destination.capacity_bucket_id
        reservation.settlement_resource_id = settlement_resource_id
        reservation.executor_ref = _executor_ref_for_resource(destination)
        serialized_dims = _serialize_dimensions(reservation_dims)
        db.add(
            CapacityEvent(
                kind="capacity_released_for_reassignment",
                resource_id=source_id,
                dimensions=serialized_dims,
            )
        )
        db.add(
            CapacityEvent(
                kind="capacity_assigned_for_settlement",
                resource_id=settlement_resource_id,
                dimensions=_serialize_dimensions(
                    {k: -v for k, v in reservation_dims.items()}
                ),
            )
        )
        return self._reservation_payload(reservation)

    def lock_reservation(
        self, db: Session, capacity_reservation_id: str
    ) -> CapacityReservation | None:
        """Return the reservation row locked ``FOR UPDATE`` within ``db``.

        For callers building one transaction across the reservation and
        another repository's write (for example, a settlement/fulfillment
        assignment) — ``get_reservation`` and ``_find_reservation`` read
        without a row lock and are not a substitute for this when a
        concurrent scheduling attempt against the same reservation must be
        serialized rather than race.
        """
        return db.get(
            CapacityReservation, capacity_reservation_id, with_for_update=True
        )

    def backing_resource_id_in_session(
        self, db: Session, capacity_reservation_id: str
    ) -> str | None:
        """Public, session-scoped exposure of the private backing-resource lookup.

        Lets a caller already holding ``db`` open (for example, while
        evaluating scheduling eligibility inside one atomic transaction)
        read this without opening a second session.
        """
        return self._backing_resource_id(db, capacity_reservation_id)

    def backing_pool_id_in_session(
        self,
        db: Session,
        capacity_reservation_id: str,
    ) -> str | None:
        """Return the current reservation debit pool inside ``db``."""
        resource_id = self._backing_resource_id(db, capacity_reservation_id)
        if resource_id is None:
            return None
        resource = self._bucket_by_backing_resource(db, resource_id)
        if resource is None:
            return None
        return resource.pool_id or None

    def reservation_payload_in_session(
        self, reservation: CapacityReservation
    ) -> dict[str, Any]:
        """Public exposure of the private reservation-payload builder.

        Lets a caller holding a row obtained through ``lock_reservation``
        (for example, while validating a reservation inside an atomic
        scheduling transaction) build the same dict shape
        ``get_reservation``/``reserve`` already return, without needing to
        know the payload's internal field construction.
        """
        return self._reservation_payload(reservation)

    def iter_scheduling_candidates_in_session(
        self, db: Session, *, resource_kind: str, exclude_reservation_id: str
    ) -> list[ResourceFeasibilityView]:
        """Every enabled, ``resource_kind``-matching bucket recording a pool,
        as a canonical view.

        Session-scoped generalization of ``_find_candidate`` for scheduling:
        ``_find_candidate`` returns the first bucket that satisfies a claim,
        which is right for ``reserve()`` but not for round-robin selection,
        which must choose among every eligible candidate. Availability is
        computed the same way ``_resource_payload``/``_find_candidate``
        already do (instantaneous held-dimension snapshot, blocked by an
        exclusive physical-host conflict), so scheduling-time eligibility
        cannot silently diverge from admission-time or listing-time
        availability.

        ``exclude_reservation_id``'s own currently-debited dimensions are
        credited back into its backing resource's ``available`` map: that
        resource is still eligible for this reservation to be (re)assigned
        to, even though it is the reservation's own hold that would
        otherwise make it look full. Callers computing eligibility for a
        reservation that does not yet have a debit (there is always one by
        the time scheduling runs, since ``reserve()`` always creates it)
        would simply credit back nothing.
        """
        now = injected_time.now_datetime()
        instant_end = now + timedelta(microseconds=1)
        own_backing_resource_id = self._backing_resource_id(db, exclude_reservation_id)
        own_reservation = db.get(CapacityReservation, exclude_reservation_id)
        own_dimensions = (
            _reservation_dimensions(own_reservation, self._mirror_dimension)
            if own_reservation is not None
            else {}
        )
        rows = (
            db.query(CapacityBucket)
            .filter(
                CapacityBucket.enabled.is_(True),
                CapacityBucket.resource_type == resource_kind,
            )
            .order_by(CapacityBucket.backing_resource_id.asc())
            .all()
        )
        views: list[ResourceFeasibilityView] = []
        for resource in rows:
            if not resource.pool_id:
                _log_poolless_declaration(resource, "not a scheduling candidate")
                continue
            if self._has_physical_host_conflict(
                db,
                resource,
                now,
                instant_end,
                exclude_reservation_id=exclude_reservation_id,
            ):
                continue
            capacity = _resource_capacity(resource, self._mirror_dimension)
            held = self._held_dimensions(
                db, resource.backing_resource_id, now, instant_end
            )
            available = {
                key: capacity.get(key, Decimal(0)) - held.get(key, Decimal(0))
                for key in capacity
            }
            if resource.backing_resource_id == own_backing_resource_id:
                for key, amount in own_dimensions.items():
                    available[key] = available.get(key, Decimal(0)) + amount
            views.append(_resource_feasibility_view(resource, available, self._mirror_dimension))
        return views

    def commit(
        self,
        *,
        resource_id: str | None = None,
        capacity_reservation_id: str | None = None,
        lease_start_utc: str | None = None,
        lease_end_utc: str | None = None,
        idempotency_ref: str | None = None,
        deal_ref: Mapping[str, Any] | None = None,
        delivery_deadline_seconds: int | None = None,
    ) -> dict[str, Any] | None:
        """Confirm a reservation into an active lease, once.

        The first commit leaves the reservation ``leased`` with its window: the
        start named, else now, and the end named. A lease with no negotiated
        start begins at commit, because capacity reserved for a deal's
        exclusive use is consumed from then. A repeat on a ``leased``
        reservation returns it unchanged, whatever window it names, so a
        retried or late commit cannot move a window the lease lifecycle has
        since truncated; a lease's window moves only through
        ``truncate_lease``. A reservation the lease lifecycle is releasing, has
        failed to release, or has handed to an operator is refused, so a commit
        cannot undo what the lifecycle recorded. ``lease_end_utc=None`` commits
        an open-ended hold (no lease tail — the watchdog never sees it).

        The first commit of a lease, one naming a lease end, records its
        activation deadline on the site's own clock: the later of the commit's
        instant and the lease start, plus ``delivery_deadline_seconds``, the
        deal's accepted deadline, where the commit carries one, else plus the
        delivery deadline the reservation's pool resolves. The committer
        supplies no commitment instant: the anchor is the site's own commit or
        the lease start the commit records, so a storefront can only shorten
        its own deal's deadline, never move the site's. The pool
        read is that of the bucket the reservation is bound to, in this
        decision's transaction; an accepted deadline above what the pool
        resolves is refused as a conflict with nothing written, and a pool
        that resolves none bounds nothing. A commit naming no lease end records
        no deadline, since a deadline is a lease's. A repeat returns the
        recorded deadline, judged against nothing: refusing it would answer a
        deal already dispatched as though its commit had failed. See
        openspec/specs/site-capacity/spec.md, "Commit records an activation
        deadline on the site's own clock".

        ``deal_ref`` correlates the reservation with the deal it now serves:
        an escrow it names is recorded where the reservation has none, as
        ``reserve`` records it, so a hold placed before the deal had an escrow
        is found by that escrow from commit on. A repeat commit records it too.

        ``resource_id`` is used only when ``capacity_reservation_id`` is
        omitted — it selects which currently-held reservation to commit by
        looking up the resource's backing bucket instead (see
        ``_find_reservation``). No current caller does this: every real
        caller already has and supplies ``capacity_reservation_id``, so
        ``resource_id`` is ignored. This is deliberate future-facing surface
        for a caller that knows a physical resource but not the reservation
        holding it (e.g. a direct-resource-reservation admin/recovery path),
        not dead code to remove — but it is not what backs ordinary
        pool-scoped or resource-pinned-claim reservations, both of which
        always carry ``capacity_reservation_id`` by the time they commit.
        """
        window_start, window_end = _lease_window(
            lease_start_utc=lease_start_utc,
            lease_end_utc=lease_end_utc,
        )
        with self.serialized(), self._session_factory() as db:
            _begin_decision_transaction(db)
            reservation = self._find_reservation(
                db,
                capacity_reservation_id=capacity_reservation_id,
                resource_id=None if capacity_reservation_id else resource_id,
            )
            if reservation is None:
                return None
            if (
                reservation.state not in HELD_RESERVATION_STATES
                or reservation.state in _COMMIT_REFUSED_STATES
            ):
                raise CapacityConflictError(
                    f"reservation {reservation.capacity_reservation_id} is "
                    f"{reservation.state}; cannot commit"
                )
            escrow_uid = dict(deal_ref or {}).get("escrow_uid")
            if escrow_uid and not reservation.escrow_uid:
                reservation.escrow_uid = str(escrow_uid)
            if reservation.state == ReservationState.leased.value:
                db.commit()
                return self._reservation_payload(reservation)
            committed_at = injected_time.now_datetime()
            if window_start is not None:
                lease_start = window_start
            else:
                lease_start = parse_utc(reservation.lease_start_utc) or committed_at
            activation_deadline = (
                self._activation_deadline(
                    db,
                    reservation,
                    anchor=max(committed_at, lease_start),
                    accepted_seconds=delivery_deadline_seconds,
                )
                if window_end is not None
                else None
            )
            reservation.state = ReservationState.leased.value
            if window_end is not None:
                reservation.lease_end_utc = str(lease_end_utc)
            reservation.hold_expires_at = None
            if window_start is not None:
                reservation.lease_start_utc = window_start.isoformat()
            elif not reservation.lease_start_utc:
                reservation.lease_start_utc = committed_at.isoformat()
            if activation_deadline is not None:
                reservation.activation_deadline_utc = activation_deadline.astimezone(
                    timezone.utc
                ).isoformat()
            db.add(
                CapacityEvent(
                    kind="committed",
                    resource_id=self._backing_resource_id(
                        db, reservation.capacity_reservation_id
                    ),
                )
            )
            db.commit()
            return self._reservation_payload(reservation)

    def _observation_differs(
        self, reservation: CapacityReservation, observed: LeaseObservation | None
    ) -> bool:
        """Whether ``observed`` is given and the lease differs from it."""
        return observed is not None and observed != LeaseObservation.of(
            self._reservation_payload(reservation)
        )

    def _activation_deadline(
        self,
        db: Session,
        reservation: CapacityReservation,
        *,
        anchor: datetime,
        accepted_seconds: int | None,
    ) -> datetime | None:
        """The activation deadline a first commit records, or None for none.

        Raises :class:`CapacityConflictError` before anything is written when
        the accepted deadline exceeds the one the reservation's pool resolves,
        or when the deadline lies past any instant the site can record.
        """
        bucket = self._bucket_for_reservation(db, reservation.capacity_reservation_id)
        pool_seconds = (
            self._pool_facts.pool_facts(db, bucket.pool_id).delivery_deadline_seconds
            if bucket is not None and bucket.pool_id is not None
            else None
        )
        if (
            accepted_seconds is not None
            and pool_seconds is not None
            and accepted_seconds > pool_seconds
        ):
            raise CapacityConflictError(
                f"reservation {reservation.capacity_reservation_id}: accepted "
                f"delivery deadline {accepted_seconds}s exceeds the "
                f"{pool_seconds}s its pool resolves"
            )
        seconds = accepted_seconds if accepted_seconds is not None else pool_seconds
        if seconds is None:
            return None
        try:
            return anchor + timedelta(seconds=seconds)
        except OverflowError:
            raise CapacityConflictError(
                f"reservation {reservation.capacity_reservation_id}: a delivery "
                f"deadline of {seconds}s ends past any instant the site records"
            ) from None

    def release(
        self,
        *,
        capacity_reservation_id: str,
        forced: bool = False,
        failure_reason: str | None = None,
        failure_message: str | None = None,
        end_context: Mapping[str, Any] | None = None,
        lease_lifecycle: bool = False,
        observed: LeaseObservation | None = None,
    ) -> dict[str, Any] | None:
        """Return a held reservation's capacity to the pool, if the guard permits.

        The reservation ends ``released``, or ``force_released`` when
        ``forced``: an operator's override, which is not guarded and alone frees
        an ``unmanaged`` reservation, one an operator has taken over from the
        lease lifecycle. Returns ``None`` when no reservation matches, when it
        is not held, when the release guard refuses, and when ``observed`` is
        given and the lease differs from it; a refusal changes nothing.
        ``lease_lifecycle`` marks the release's ``site.capacity_released`` as
        the lease lifecycle's, made through the site authority port.
        """
        state = (
            ReservationState.force_released.value
            if forced
            else ReservationState.released.value
        )
        with self.serialized(), self._session_factory() as db:
            reservation = self._find_reservation(
                db, capacity_reservation_id=capacity_reservation_id
            )
            if reservation is None or self._observation_differs(reservation, observed):
                return None
            if reservation.state in {
                ReservationState.released.value,
                ReservationState.force_released.value,
            }:
                # An idempotent retry still offers the guard the reservation,
                # so an assignment stranded by an earlier release is abandoned;
                # its answer cannot un-release anything.
                self._release_permitted(db, reservation.capacity_reservation_id)
                db.commit()
                return self._reservation_payload(reservation)
            if reservation.state not in HELD_RESERVATION_STATES:
                return None
            if not forced and reservation.state == ReservationState.unmanaged.value:
                return None
            # A forced release is the operator's recorded override after
            # verifying the host themselves; every other release needs the
            # guard's proof.
            if not forced and not self._release_permitted(
                db, reservation.capacity_reservation_id
            ):
                return None
            self._record_lease_end(
                db, reservation, transition_key="force_release" if forced else "end",
                context=end_context, cause="force_release" if forced else "release",
                reason=failure_message or failure_reason,
            )
            after_release_failure = (
                reservation.state == ReservationState.release_failed.value
            )
            reservation.state = state
            reservation.released_at = injected_time.now_datetime().isoformat()
            reservation.failure_reason = failure_reason
            reservation.failure_message = failure_message
            self._run_release_effect(db, reservation.capacity_reservation_id, state)
            self._record_event(db, capacity_released_draft(
                CapacityReleasedDetails(
                    capacity_reservation_id=reservation.capacity_reservation_id,
                    site_id=self._site_id,
                    state=state,
                    released_at=reservation.released_at,
                    failure_reason=failure_reason,
                ),
                forced=forced,
                after_release_failure=after_release_failure,
                lease_lifecycle=lease_lifecycle,
            ))
            db.add(
                CapacityEvent(
                    kind="released",
                    resource_id=self._backing_resource_id(
                        db, reservation.capacity_reservation_id
                    ),
                    dimensions=_serialize_dimensions(
                        _reservation_dimensions(reservation, self._mirror_dimension)
                    ),
                )
            )
            db.commit()
            return self._reservation_payload(reservation)

    def resize_reservation(
        self,
        *,
        old_capacity_reservation_id: str,
        new_claim: Mapping[str, Any] | None = None,
        deal_ref: Mapping[str, Any] | None = None,
        ttl_seconds: float | None = None,
        lease_start_utc: str | None = None,
        lease_duration_seconds: int | None = None,
    ) -> dict[str, Any] | None:
        """Atomically supersede a held reservation with a changed claim shape.

        A negotiated shape change never mutates
        ``old_capacity_reservation_id``'s reservation, or any settlement
        assignment already bound to it, in place: it always produces a new
        ``capacity_reservation_id``. This method releases the old
        reservation and reserves the new shape inside one transaction that
        commits or rolls back together, never as two independently
        committed ``release()``/``reserve()`` calls in either order.

        Releasing first, inside the same open transaction, before checking
        the new shape's candidacy is what makes the new shape's
        availability evaluated as if the old hold had already cleared --
        a resource the old hold was consuming becomes visible to
        ``_find_candidate`` immediately, without a separate, already
        -committed release step. If the new shape then has no eligible
        candidate, the whole transaction rolls back and
        ``old_capacity_reservation_id`` is left exactly as it was: still
        held, never actually released. This is a single-database-
        transaction guarantee, not two independently-reversible steps.

        Returns ``None`` without changing anything if
        ``old_capacity_reservation_id`` does not name a currently
        held/leased reservation, or if the new shape has no eligible
        candidate.

        No production code calls this method. A caller must resize before
        ``schedule_resource()`` runs for the affected reservation, not
        after. VM fulfillment-request shape derivation
        (``VmFulfillmentPlan.prepare_create``) trusts the reservation's
        committed ``dimensions`` as authoritative precisely because nothing
        changes them once a hold exists
        (``compute_capacity_claim_from_order`` computes the claim from the
        terminal, post-negotiation order at acceptance time, so the initial
        reservation and any later shape-derivation always agree by
        construction). A caller that resizes *after* scheduling would
        silently break that invariant: the already-scheduled
        ``SettlementResource.dimensions`` would keep reflecting the old
        shape.
        """
        requested = _requested_dimensions(
            new_claim,
            unit_claim_keys=self._unit_claim_keys,
            mirror_dimension=self._mirror_dimension,
        )
        requested_mode = _requested_offering_mode(new_claim, required=True)
        deal = dict(deal_ref or {})
        window_start, window_end = _lease_window(
            lease_start_utc=lease_start_utc,
            lease_duration_seconds=lease_duration_seconds,
        )
        with self.serialized(), self._session_factory() as db:
            self._expire_stale_holds(db)
            _begin_decision_transaction(db)
            old_reservation = db.get(
                CapacityReservation, old_capacity_reservation_id, with_for_update=True
            )
            if (
                old_reservation is None
                or old_reservation.state not in HELD_RESERVATION_STATES
            ):
                return None
            if not self._release_permitted(db, old_capacity_reservation_id):
                return None
            old_backing_resource_id = self._backing_resource_id(
                db, old_capacity_reservation_id
            )
            old_dimensions = _reservation_dimensions(old_reservation, self._mirror_dimension)
            self._record_lease_end(db, old_reservation, cause="superseded")
            old_reservation.state = ReservationState.released.value
            old_reservation.released_at = injected_time.now_datetime().isoformat()
            old_reservation.failure_reason = "superseded"
            self._run_release_effect(
                db, old_capacity_reservation_id, ReservationState.released.value
            )
            db.add(
                CapacityEvent(
                    kind="released",
                    resource_id=old_backing_resource_id,
                    dimensions=_serialize_dimensions(old_dimensions),
                )
            )
            db.flush()

            match = self._find_candidate(
                db, new_claim, requested, window_start, window_end
            )
            if match is None:
                db.rollback()
                return None
            resource, available = match

            hold_expires_at = None
            if ttl_seconds is not None:
                hold_expires_at = (
                    injected_time.now_datetime() + timedelta(seconds=float(ttl_seconds))
                ).isoformat()
            mirrored_units = int(requested.get(self._mirror_dimension, Decimal(0)))
            new_reservation = CapacityReservation(
                capacity_reservation_id=str(uuid.uuid4()),
                units=mirrored_units,
                dimensions=_serialize_dimensions(requested),
                # Carried from the reservation being superseded, not re-split
                # from this call's claim. A resize changes how much was
                # committed; what kind of resource was sold was settled at
                # admission, and a resize is not an occasion to renegotiate it.
                claim_attributes=(
                    dict(old_reservation.claim_attributes)
                    if old_reservation.claim_attributes is not None
                    else None
                ),
                state=ReservationState.reserved.value,
                deal_ref=deal,
                escrow_uid=deal.get("escrow_uid"),
                # No placement key: a key names the reserve that admitted a
                # row, and stays on the superseded row, so a replay of that
                # reserve answers with what it recorded, now released.
                hold_expires_at=hold_expires_at,
                executor_ref=_executor_ref_for_resource(resource),
                offering_mode=requested_mode,
                lease_start_utc=window_start.isoformat() if window_start else None,
                lease_end_utc=window_end.isoformat() if window_end else None,
            )
            db.add(new_reservation)
            db.flush()
            db.add(
                CapacityReservationDebit(
                    capacity_reservation_id=new_reservation.capacity_reservation_id,
                    capacity_bucket_id=resource.capacity_bucket_id,
                    dimensions=_serialize_dimensions(requested),
                )
            )
            db.add(
                CapacityEvent(
                    kind="reserved",
                    resource_id=resource.backing_resource_id,
                    dimensions=_serialize_dimensions(
                        {k: -v for k, v in requested.items()}
                    ),
                )
            )
            db.commit()
            available_after = {
                key: available.get(key, Decimal(0)) - requested.get(key, Decimal(0))
                for key in set(available) | set(requested)
            }
            payload = self._match_payload(resource, available_after, requested)
            payload["capacity_reservation_id"] = new_reservation.capacity_reservation_id
            payload["settlement_resource_id"] = new_reservation.settlement_resource_id
            payload["hold_expires_at"] = hold_expires_at
            payload["superseded_capacity_reservation_id"] = old_capacity_reservation_id
            return payload

    def truncate_lease(
        self,
        *,
        capacity_reservation_id: str,
        lease_end_utc: str,
    ) -> dict[str, Any] | None:
        """End a leased reservation's lease early; injected compute lifecycle observes it.

        Only a ``leased`` reservation's end moves, and only earlier (or to the
        same end): an uncommitted hold is released rather than truncated, a
        lease the lifecycle is releasing, has failed to release, or has handed
        to an operator keeps the state the lifecycle recorded, and extending a
        lease is a deliberate operation of its own. Every refusal returns
        ``None``, as for a reservation that does not exist; the state is never
        changed.
        """
        with self.serialized(), self._session_factory() as db:
            reservation = self._find_reservation(
                db, capacity_reservation_id=capacity_reservation_id
            )
            if reservation is None or reservation.state != ReservationState.leased.value:
                return None
            current_end = parse_utc(reservation.lease_end_utc)
            new_end = parse_utc(str(lease_end_utc))
            if new_end is None or (current_end is not None and new_end > current_end):
                return None
            reservation.lease_end_utc = str(lease_end_utc)
            db.add(
                CapacityEvent(
                    kind="lease_truncated",
                    resource_id=self._backing_resource_id(
                        db, reservation.capacity_reservation_id
                    ),
                )
            )
            db.commit()
            return self._reservation_payload(reservation)

    def activate_lease(self, capacity_reservation_id: str) -> dict[str, Any] | None:
        """Record, once, that a lease began running against a provisioned resource.

        Admissible only on a lease: a ``leased`` reservation with a lease end.
        The first activation writes ``activated_at_utc`` from the site's clock;
        a retry returns the reservation unchanged, with the instant first
        recorded. Activation is a fact of the lease's lifecycle, not evidence of
        delivery, and it changes nothing else: not the state, not the window an
        earlier truncation may have shortened, not the debit admission
        accounts, and it records no capacity event, since availability does not
        move.

        Returns ``None`` for an unknown reservation. Any other state, and a
        ``leased`` reservation committed with no end -- an open-ended hold,
        which has no lease tail -- is refused with
        :class:`CapacityConflictError`; nothing is written, so activation can
        neither commit a hold nor undo a release that claimed the lease first.
        """
        with self.serialized(), self._session_factory() as db:
            reservation = self._find_reservation(
                db, capacity_reservation_id=capacity_reservation_id
            )
            if reservation is None:
                return None
            if reservation.state != ReservationState.leased.value:
                raise CapacityConflictError(
                    f"reservation {reservation.capacity_reservation_id} is "
                    f"{reservation.state}; cannot activate"
                )
            if reservation.lease_end_utc is None:
                raise CapacityConflictError(
                    f"reservation {reservation.capacity_reservation_id} has no "
                    "lease tail; cannot activate"
                )
            if reservation.activated_at_utc is None:
                reservation.activated_at_utc = injected_time.now_datetime().isoformat()
                db.commit()
            return self._reservation_payload(reservation)

    # ------------------------------------------------------------------
    # Lease tail (the merged vm_leases half of the reservation row)
    # ------------------------------------------------------------------

    def list_lease_due(self, now: datetime) -> list[dict[str, Any]]:
        """Leased reservations due at ``now``, as views stating what made each due.

        A lease is due once its lease end has passed, or, with an activation
        deadline and no recorded activation, once the earlier of the two has; an
        instant equal to ``now`` counts. A lease with a recorded activation, or
        with no deadline, is due only at its end, so a null ``activated_at_utc``
        alone never makes a lease due. Each view carries the lease's end, its
        deadline and its activation, which a caller may pass back, as a
        :class:`LeaseObservation`, with the transition it makes, so the ledger
        refuses it where the lease changed. Admission still accounts a due
        lease's whole window until its release succeeds.
        """
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        due: list[dict[str, Any]] = []
        with self.serialized(), self._session_factory() as db:
            rows = (
                db.query(CapacityReservation)
                .filter(
                    CapacityReservation.state == ReservationState.leased.value,
                    CapacityReservation.lease_end_utc.isnot(None),
                )
                .all()
            )
            for reservation in rows:
                due_at = parse_utc(reservation.lease_end_utc)
                deadline = parse_utc(reservation.activation_deadline_utc)
                if (
                    due_at is not None
                    and deadline is not None
                    and reservation.activated_at_utc is None
                ):
                    due_at = min(due_at, deadline)
                if due_at is not None and due_at <= now:
                    due.append(self._reservation_payload(reservation))
        return due

    def begin_releasing(
        self,
        capacity_reservation_id: str,
        *,
        release_job_id: str | None = None,
        end_context: Mapping[str, Any] | None = None,
        observed: LeaseObservation | None = None,
    ) -> dict[str, Any] | None:
        """Move a reservation into ``releasing``, if its state still allows it.

        A conditional transition, so a lease lifecycle acting on a stale read
        cannot undo what an operator or a completed release recorded: allowed
        from ``reserved``, ``leased``, and ``release_failed`` (a retry); a
        reservation already ``releasing`` under the same handle is
        returned unchanged. ``None`` means the transition was refused (an
        ``unmanaged`` or released reservation, one releasing under another
        handle, or a lease that differs from ``observed``) and nothing was
        written; the caller re-reads it.

        Entering ``releasing`` records when this release attempt began. No
        capacity event: releasing still holds the units — the workload may not
        be torn down yet.
        """
        with self.serialized(), self._session_factory() as db:
            reservation = db.get(CapacityReservation, capacity_reservation_id)
            if reservation is None or self._observation_differs(reservation, observed):
                return None
            if reservation.state == ReservationState.releasing.value:
                if release_job_id is not None and reservation.release_job_id not in (
                    None,
                    release_job_id,
                ):
                    return None
                self._set_release_job_id(reservation, release_job_id=release_job_id)
                db.commit()
                return self._reservation_payload(reservation)
            if reservation.state not in _BEGIN_RELEASING_FROM:
                return None
            self._record_lease_end(db, reservation, context=end_context)
            reservation.release_requested_at = injected_time.now_datetime().isoformat()
            reservation.state = ReservationState.releasing.value
            self._set_release_job_id(reservation, release_job_id=release_job_id)
            db.commit()
            return self._reservation_payload(reservation)

    def record_release_failed(
        self,
        capacity_reservation_id: str,
        *,
        reason: str,
        message: str | None = None,
        release_job_id: str | None = None,
        end_context: Mapping[str, Any] | None = None,
        event: EventDraft | None = None,
        observed: LeaseObservation | None = None,
    ) -> dict[str, Any] | None:
        """Record that a release failed, if the reservation is still releasable.

        A conditional transition: allowed from ``reserved``, ``leased``, and
        ``releasing``; a ``releasing`` reservation must still be
        releasing under ``release_job_id`` when one is given. A stale failure
        cannot reach a reservation an operator took over or force-released, nor
        one already released, nor a lease that differs from ``observed``.
        ``None`` means refused, and nothing was written. No capacity event: a
        failed release still holds the units.

        ``end_context`` describes the end the failed release followed. Its
        failure report states cause ``release_failed`` with that end's claimed
        deadline and phase. A failure taking a lease straight out of ``leased``
        first records, in this transaction, the end's own report under the key
        a release and ``begin_releasing`` record it under, as entering
        ``releasing`` would have: a failure never stands as the only report of
        the end it follows, so a storefront reading the failure as an echo
        always has the end it echoes.

        ``event`` is the caller's prepared event, recorded in this transaction
        when the transition is accepted, without the site reading its kind; a
        refused transition records nothing.
        """
        with self.serialized(), self._session_factory() as db:
            reservation = db.get(CapacityReservation, capacity_reservation_id)
            if reservation is None or reservation.state not in _RECORD_RELEASE_FAILED_FROM:
                return None
            if self._observation_differs(reservation, observed):
                return None
            if (
                reservation.state == ReservationState.releasing.value
                and release_job_id is not None
                and reservation.release_job_id != release_job_id
            ):
                return None
            if end_context is not None and reservation.state == ReservationState.leased.value:
                self._record_lease_end(db, reservation, context=end_context)
            self._record_lease_end(
                db, reservation, transition_key="release_failure",
                context={
                    **(end_context or {}),
                    "cause": "release_failed",
                    "reason": message or reason,
                },
            )
            reservation.state = ReservationState.release_failed.value
            reservation.failure_reason = reason
            reservation.failure_message = message
            if event is not None:
                self._record_event(db, event)
            db.commit()
            return self._reservation_payload(reservation)

    def record_unmanaged(
        self,
        capacity_reservation_id: str,
        *,
        reason: str,
        message: str | None = None,
    ) -> dict[str, Any] | None:
        """Hand a leased reservation to an operator, if it is still ``leased``.

        A conditional transition: a lease the lifecycle has begun releasing, or
        that is released, is not handed over. ``None`` means refused, and
        nothing was written. The units stay held until an operator
        force-releases them.
        """
        with self.serialized(), self._session_factory() as db:
            reservation = db.get(CapacityReservation, capacity_reservation_id)
            if reservation is None or reservation.state != ReservationState.leased.value:
                return None
            reservation.state = ReservationState.unmanaged.value
            reservation.failure_reason = reason
            reservation.failure_message = message
            db.commit()
            return self._reservation_payload(reservation)

    def record_create_handle_in_session(
        self,
        db: Session,
        capacity_reservation_id: str,
        create_job_id: str,
    ) -> dict[str, Any] | None:
        """Record the job that creates a reservation's workload, once.

        A recorded handle is never replaced: it is evidence of what was
        dispatched against the reservation. Returns ``None`` when the
        reservation does not exist or is terminal.

        Does not commit and does not take the ledger lock: the caller owns the
        transaction. A caller that has already written on another repository's
        behalf holds SQLite's single writer slot, so it records the handle in
        that same session rather than contending with itself from a second one.
        Nothing here raises after a write, so a best-effort caller may swallow
        an exception without rolling back its own writes.
        """
        reservation = db.get(CapacityReservation, capacity_reservation_id)
        terminal = {
            ReservationState.released.value,
            ReservationState.force_released.value,
        }
        if reservation is None or reservation.state in terminal:
            return None
        if not reservation.create_job_id:
            reservation.create_job_id = create_job_id
        return self._reservation_payload(reservation)

    def record_executor_target_in_session(
        self,
        db: Session,
        capacity_reservation_id: str,
        executor_target: str,
    ) -> dict[str, Any] | None:
        """Record what a reservation's fulfillment acts on, once.

        Written when the fulfillment becomes active, from what it provisioned,
        so the lease reports the target its teardown removes. A recorded target
        is never replaced: changing it could misreport what teardown addresses,
        so a different one is left in place and the caller is told by the
        returned payload. Changes no state and no window: commit already left
        the reservation ``leased`` with its window. Returns ``None`` when the
        reservation does not exist or is terminal.

        Does not commit and does not take the ledger lock: the caller owns the
        transaction, as for ``record_create_handle_in_session``. Nothing here
        raises after a write.
        """
        reservation = db.get(CapacityReservation, capacity_reservation_id)
        terminal = {
            ReservationState.released.value,
            ReservationState.force_released.value,
        }
        if reservation is None or reservation.state in terminal:
            return None
        if reservation.executor_target is None:
            self._sync_executor_fields(reservation, executor_target=executor_target)
        return self._reservation_payload(reservation)

    # ------------------------------------------------------------------
    # Event feed
    # ------------------------------------------------------------------

    def events_after(
        self, after_version: int, *, limit: int = 500
    ) -> tuple[list[dict[str, Any]], int]:
        """Return (events newer than ``after_version``, latest version).

        The latest version is reported even when ``limit`` truncates the
        page, so pollers know to keep paging; a subscriber that finds a
        gap versus what it last applied resyncs from a snapshot.
        """
        with self.serialized(), self._session_factory() as db:
            rows = (
                db.query(CapacityEvent)
                .filter(CapacityEvent.version > int(after_version))
                .order_by(CapacityEvent.version.asc())
                .limit(int(limit))
                .all()
            )
            latest = (
                db.query(CapacityEvent.version)
                .order_by(CapacityEvent.version.desc())
                .limit(1)
                .scalar()
            ) or 0
            events = [
                {
                    "version": row.version,
                    "kind": row.kind,
                    "resource_id": row.resource_id,
                    "dimensions": dict(row.dimensions) if row.dimensions else None,
                    "occurred_at": (
                        row.occurred_at.isoformat() if row.occurred_at else None
                    ),
                }
                for row in rows
            ]
            return events, int(latest)

    # ------------------------------------------------------------------
    # Reservation queries (watchdog / deal-event plumbing)
    # ------------------------------------------------------------------

    def get_reservation(self, capacity_reservation_id: str) -> dict[str, Any] | None:
        with self.serialized(), self._session_factory() as db:
            reservation = db.get(CapacityReservation, capacity_reservation_id)
            return self._reservation_payload(reservation) if reservation else None

    def get_reservation_by_escrow(self, escrow_uid: str) -> dict[str, Any] | None:
        with self.serialized(), self._session_factory() as db:
            reservation = self._find_reservation(db, escrow_uid=escrow_uid)
            return self._reservation_payload(reservation) if reservation else None

    def get_reservation_backing_resource_id(
        self, capacity_reservation_id: str
    ) -> str | None:
        """Return the private inventory resource currently backing a reservation.

        This lookup is for provisioning and scheduling bookkeeping. The backing
        resource is intentionally absent from the storefront-facing reservation
        payload because admission does not create a durable placement commitment.
        """
        with self.serialized(), self._session_factory() as db:
            return self._backing_resource_id(db, capacity_reservation_id)

    def list_reservations(self, *, state: str | None = None) -> list[dict[str, Any]]:
        with self.serialized(), self._session_factory() as db:
            q = db.query(CapacityReservation)
            if state is not None:
                q = q.filter(CapacityReservation.state == state)
            rows = q.order_by(CapacityReservation.created_at.asc()).all()
            return [self._reservation_payload(row) for row in rows]

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    @staticmethod
    def _debit_for_reservation(
        db: Session, capacity_reservation_id: str
    ) -> CapacityReservationDebit | None:
        return db.get(CapacityReservationDebit, capacity_reservation_id)

    @staticmethod
    def _bucket_by_backing_resource(
        db: Session, backing_resource_id: str
    ) -> CapacityBucket | None:
        return (
            db.query(CapacityBucket)
            .filter(CapacityBucket.backing_resource_id == backing_resource_id)
            .one_or_none()
        )

    def _bucket_for_reservation(
        self, db: Session, capacity_reservation_id: str
    ) -> CapacityBucket | None:
        debit = self._debit_for_reservation(db, capacity_reservation_id)
        return (
            db.get(CapacityBucket, debit.capacity_bucket_id)
            if debit is not None
            else None
        )


    def _record_lease_end(
        self, db: Session, reservation: CapacityReservation, *,
        transition_key: str = "end", context: Mapping[str, Any] | None = None,
        cause: str = "release", reason: str | None = None,
    ) -> None:
        if db.query(LeaseEndedEvent).filter_by(
            capacity_reservation_id=reservation.capacity_reservation_id, transition_key=transition_key,
        ).first() is not None:
            return
        context = dict(context or {})
        event_id = str(uuid.uuid4())
        payload = {
            "version": 1, "kind": "lease_ended", "event_id": event_id,
            "capacity_reservation_id": reservation.capacity_reservation_id,
            "site_id": self._site_id,
            "effective_at": context.get("effective_at", injected_time.now()),
            "source_state": reservation.state, "cause": context.get("cause", cause),
            "reason": context.get("reason", reason), "caller": context.get("caller"),
            "claimed_deadline": context.get("claimed_deadline"), "deadline_phase": context.get("deadline_phase"),
        }
        db.add(LeaseEndedEvent(
            event_id=event_id, capacity_reservation_id=reservation.capacity_reservation_id,
            transition_key=transition_key, payload=payload,
        ))
        # Flush before recording the event so duplicate transition checks in
        # this session see the immutable record. The recorder, and any
        # record-time hook of its kind, writes in this session and never
        # commits: its failure rolls the end back too.
        db.flush()
        self._record_event(db, lease_ended_draft(dict(payload), transition_key=transition_key))

    def _record_event(self, db: Session, draft: EventDraft) -> None:
        if self._event_recorder is not None:
            self._event_recorder.record(db, draft)

    def lease_end_events(self, capacity_reservation_id: str) -> list[dict[str, Any]]:
        with self.serialized(), self._session_factory() as db:
            return [dict(row.payload) for row in db.query(LeaseEndedEvent).filter_by(
                capacity_reservation_id=capacity_reservation_id,
            ).order_by(LeaseEndedEvent.event_id)]

    def _run_release_effect(self, db: Any, capacity_reservation_id: str, state: str) -> None:
        if self._release_effect is not None:
            self._release_effect(db, capacity_reservation_id, state)
    def _release_permitted(self, db: Session, capacity_reservation_id: str) -> bool:
        """Whether the composition's guard permits freeing this reservation."""
        if self._release_guard is None:
            return True
        return bool(self._release_guard(db, capacity_reservation_id))

    def _backing_resource_id(
        self, db: Session, capacity_reservation_id: str
    ) -> str | None:
        bucket = self._bucket_for_reservation(db, capacity_reservation_id)
        return bucket.backing_resource_id if bucket is not None else None

    def expire_due_holds(self) -> None:
        """Public entry point for a periodic watchdog to sweep expired holds.

        Every ``reserve``/``commit``/``release``/``probe`` call already runs
        :meth:`_expire_stale_holds` lazily against its own open session, so
        an uncommitted hold is self-healing the moment anything touches the
        ledger again. This method exists for the case where nothing does —
        an idle site with no incoming requests — so a hold doesn't sit
        expired-but-unreleased indefinitely.
        """
        with self.serialized(), self._session_factory() as db:
            self._expire_stale_holds(db)

    def _expire_stale_holds(self, db: Session) -> None:
        """Lapse TTL'd reservations whose hold expired without a commit.

        Runs lazily ahead of reads and reserves so expired holds never
        block capacity; each lapse emits a "released" event in the same
        transaction. A lapse the release guard refuses keeps its hold for a
        later sweep.
        """
        now = injected_time.now_datetime()
        stale = (
            db.query(CapacityReservation)
            .filter(
                CapacityReservation.state == ReservationState.reserved.value,
                CapacityReservation.hold_expires_at.isnot(None),
            )
            .all()
        )
        lapsed = False
        for reservation in stale:
            expires = parse_utc(reservation.hold_expires_at)
            if expires is None or expires > now:
                continue
            if not self._release_permitted(db, reservation.capacity_reservation_id):
                continue
            self._record_lease_end(db, reservation, cause="hold_expired", context={
                "effective_at": int(expires.timestamp()), "claimed_deadline": int(expires.timestamp()),
                "deadline_phase": "reservation",
            })
            reservation.state = ReservationState.released.value
            reservation.released_at = now.isoformat()
            reservation.failure_reason = "hold_expired"
            self._run_release_effect(
                db, reservation.capacity_reservation_id, ReservationState.released.value
            )
            db.add(
                CapacityEvent(
                    kind="released",
                    resource_id=self._backing_resource_id(
                        db, reservation.capacity_reservation_id
                    ),
                )
            )
            lapsed = True
            logger.info(
                "[CAPACITY] TTL hold expired for reservation %s (resource=%s)",
                reservation.capacity_reservation_id,
                self._backing_resource_id(db, reservation.capacity_reservation_id),
            )
        if lapsed:
            db.commit()

    def _held_dimensions(
        self,
        db: Session,
        resource_id: str,
        lease_start: datetime | None = None,
        lease_end: datetime | None = None,
    ) -> dict[str, Decimal]:
        """Sum held quantity per dimension across overlapping reservations.

        Generalizes the old single-dimension ``_held_units``.
        """
        bucket = self._bucket_by_backing_resource(db, resource_id)
        if bucket is None:
            return {}
        rows = (
            db.query(CapacityReservation)
            .join(
                CapacityReservationDebit,
                CapacityReservationDebit.capacity_reservation_id
                == CapacityReservation.capacity_reservation_id,
            )
            .filter(
                CapacityReservationDebit.capacity_bucket_id
                == bucket.capacity_bucket_id,
                CapacityReservation.state.in_(HELD_RESERVATION_STATES),
            )
            .all()
        )
        totals: dict[str, Decimal] = {}

        def _accumulate(row: CapacityReservation) -> None:
            for key, amount in _reservation_dimensions(row, self._mirror_dimension).items():
                totals[key] = totals.get(key, Decimal(0)) + amount

        if lease_start is None and lease_end is None:
            for row in rows:
                _accumulate(row)
            return totals
        for row in rows:
            if row.state in {
                ReservationState.releasing.value,
                ReservationState.release_failed.value,
                ReservationState.unmanaged.value,
            }:
                _accumulate(row)
                continue
            row_start = parse_utc(row.lease_start_utc)
            row_end = parse_utc(row.lease_end_utc)
            if row_start is None and row_end is None:
                # Legacy/current holds without a window block every window.
                _accumulate(row)
                continue
            if _windows_overlap(lease_start, lease_end, row_start, row_end):
                _accumulate(row)
        return totals

    def _held_units(
        self,
        db: Session,
        resource_id: str,
        lease_start: datetime | None = None,
        lease_end: datetime | None = None,
    ) -> int:
        """Legacy single-dimension accessor, kept for the primary mirror."""
        held = self._held_dimensions(db, resource_id, lease_start, lease_end)
        return int(held.get(self._mirror_dimension, Decimal(0)))
    def _deliverable_host_ids(self, db: Session) -> frozenset[str] | None:
        """The hosts taking new delivery, read in ``db``; ``None`` with no report."""
        if self._deliverable_hosts is None:
            return None
        return self._deliverable_hosts.deliverable_host_ids(db)

    def _find_candidate(
        self,
        db: Session,
        claim: Mapping[str, Any] | None,
        requested: Mapping[str, Decimal],
        lease_start: datetime | None = None,
        lease_end: datetime | None = None,
    ) -> tuple[CapacityBucket, dict[str, Decimal]] | None:
        rows = (
            db.query(CapacityBucket)
            .filter(CapacityBucket.enabled.is_(True))
            .order_by(CapacityBucket.updated_at.asc())
            .all()
        )
        required_resource_kind, required_attributes = _split_claim_requirement(
            claim, unit_claim_keys=self._unit_claim_keys
        )
        requested_mode = _requested_offering_mode(claim, required=False)
        undeclared_pools: set[str] = set()
        pools: dict[str, PoolFacts] = {}
        deliverable = self._deliverable_host_ids(db)
        for resource in rows:
            pool_id = resource.pool_id
            if not pool_id:
                _log_poolless_declaration(resource, "not admitted against")
                continue
            attrs = resource.attributes or {}
            if any(
                not isinstance(attrs.get(key), str) or not attrs[key].strip()
                for key in self._required_attributes
            ):
                continue
            capacity = _resource_capacity(resource, self._mirror_dimension)
            if not resource_satisfies_requirement(
                resource=_resource_feasibility_view(
                    resource, capacity, self._mirror_dimension
                ),
                required_resource_kind=required_resource_kind,
                required_dimensions=requested,
                required_attributes=required_attributes,
            ):
                continue
            if pool_id not in pools:
                pools[pool_id] = self._pool_facts.pool_facts(db, pool_id)
            facts = pools[pool_id]
            if requested_mode is not None and not _pool_delivers_mode(
                facts, requested_mode
            ):
                undeclared_pools.add(pool_id)
                continue
            # A declaration with no usable host — naming none, or naming one
            # that is disabled or unregistered — cannot be delivered in a pool
            # whose provider delivers through a host, so it is not a candidate
            # at all: the claim falls through to another declaration or to the
            # ordinary no-capacity answer, never to a hold that scheduling and
            # dispatch would then have to refuse. A candidate is judged as
            # backed: an unbacked pool delivers nothing, so its declarations
            # never pass the deliverable-mode check above.
            if not declaration_has_usable_host(
                resource.host_id,
                needs_host=facts.needs_host,
                backed=True,
                deliverable=deliverable,
            ):
                continue
            held = self._held_dimensions(
                db, resource.backing_resource_id, lease_start, lease_end
            )
            available = {
                key: capacity.get(key, Decimal(0)) - held.get(key, Decimal(0))
                for key in capacity
            }
            if not resource_satisfies_requirement(
                resource=_resource_feasibility_view(
                    resource, available, self._mirror_dimension
                ),
                required_resource_kind=required_resource_kind,
                required_dimensions=requested,
                required_attributes=required_attributes,
            ):
                continue
            if self._has_physical_host_conflict(
                db,
                resource,
                lease_start,
                lease_end,
            ):
                continue
            return resource, available
        if requested_mode is not None and undeclared_pools:
            pools = ", ".join(sorted(undeclared_pools))
            raise UndeclaredOfferingModeError(
                f"offering mode {requested_mode!r} is not declared by matching pool(s): {pools}"
            )
        return None

    def _find_reservation(
        self,
        db: Session,
        *,
        capacity_reservation_id: str | None = None,
        escrow_uid: str | None = None,
        resource_id: str | None = None,
    ) -> CapacityReservation | None:
        """Look up a held/leased reservation.

        ``resource_id`` (used only when both ``capacity_reservation_id`` and
        ``escrow_uid`` are absent) finds the most recently created held
        reservation currently debited against the named resource's bucket —
        "which reservation currently holds this physical resource" rather
        than "the reservation with this ID". No production caller reaches
        this branch: ordinary reservations, pool-scoped or resource-pinned,
        always carry their own ``capacity_reservation_id`` by commit time
        and use that branch instead.
        """
        if capacity_reservation_id:
            return db.get(CapacityReservation, capacity_reservation_id)
        q = db.query(CapacityReservation).filter(
            CapacityReservation.state.in_(HELD_RESERVATION_STATES)
        )
        if escrow_uid:
            q = q.filter(CapacityReservation.escrow_uid == escrow_uid)
        elif resource_id:
            bucket = self._bucket_by_backing_resource(db, resource_id)
            if bucket is None:
                return None
            q = q.join(
                CapacityReservationDebit,
                CapacityReservationDebit.capacity_reservation_id
                == CapacityReservation.capacity_reservation_id,
            ).filter(
                CapacityReservationDebit.capacity_bucket_id == bucket.capacity_bucket_id
            )
        else:
            return None
        return q.order_by(CapacityReservation.created_at.desc()).first()

    def _resource_payload(self, db: Session, row: CapacityBucket) -> dict[str, Any]:
        now = injected_time.now_datetime()
        capacity = _resource_capacity(row, self._mirror_dimension)
        held = self._held_dimensions(
            db,
            row.backing_resource_id,
            now,
            now + timedelta(microseconds=1),
        )
        mirror = self._mirror_dimension
        # The scalar fields report the mirror dimension only when the
        # declaration names it; a declaration without it has no scalar total,
        # and reporting zero would read as a declared empty resource.
        mirrored = mirror in capacity
        blocked = self._has_physical_host_conflict(
            db,
            row,
            now,
            now + timedelta(microseconds=1),
        )
        if blocked:
            available_map = {key: Decimal(0) for key in capacity}
        else:
            available_map = {
                key: max(
                    capacity.get(key, Decimal(0)) - held.get(key, Decimal(0)),
                    Decimal(0),
                )
                for key in capacity
            }
        nothing_held = not any(amount > 0 for amount in held.values())
        if blocked:
            state = "leased"
        elif mirrored:
            state = (
                "available"
                if available_map[mirror] > 0 or nothing_held
                else "leased"
            )
        else:
            state = (
                "available"
                if nothing_held or any(amount > 0 for amount in available_map.values())
                else "leased"
            )
        return {
            "resource_id": row.backing_resource_id,
            "pool_id": row.pool_id,
            "resource_type": row.resource_type,
            "resource_subtype": row.resource_subtype,
            "host_id": row.host_id,
            "unit": "count",
            "value": int(capacity[mirror]) if mirrored else None,
            "state": state,
            "available_units": int(available_map[mirror]) if mirrored else None,
            "capacity": _serialize_dimensions(capacity),
            "available": _serialize_dimensions(available_map),
            "attributes": dict(row.attributes or {}),
            "enabled": bool(row.enabled),
        }

    def _has_physical_host_conflict(
        self,
        db: Session,
        resource: CapacityBucket,
        lease_start: datetime | None = None,
        lease_end: datetime | None = None,
        *,
        exclude_reservation_id: str | None = None,
    ) -> bool:
        physical_host_id = self._physical_host_id(resource)
        mode = self._allocation_mode(resource)
        if not physical_host_id or mode is None:
            return False

        rows = (
            db.query(CapacityReservation)
            .filter(CapacityReservation.state.in_(HELD_RESERVATION_STATES))
            .all()
        )
        for reservation in rows:
            if reservation.capacity_reservation_id == exclude_reservation_id:
                continue
            held_resource = self._bucket_for_reservation(
                db, reservation.capacity_reservation_id
            )
            if held_resource is None:
                continue
            if self._physical_host_id(held_resource) != physical_host_id:
                continue
            held_mode = self._allocation_mode(held_resource)
            if held_mode is None:
                continue
            if not self._reservation_overlaps(reservation, lease_start, lease_end):
                continue
            if mode == ALLOCATION_MODE_EXCLUSIVE:
                return True
            if held_mode == ALLOCATION_MODE_EXCLUSIVE:
                return True
        return False

    @staticmethod
    def _reservation_overlaps(
        reservation: CapacityReservation,
        lease_start: datetime | None = None,
        lease_end: datetime | None = None,
    ) -> bool:
        if reservation.state in {
            ReservationState.releasing.value,
            ReservationState.release_failed.value,
            ReservationState.unmanaged.value,
        }:
            return True
        row_start = parse_utc(reservation.lease_start_utc)
        row_end = parse_utc(reservation.lease_end_utc)
        if row_start is None and row_end is None:
            return True
        return _windows_overlap(lease_start, lease_end, row_start, row_end)

    @staticmethod
    def _physical_host_id(resource: CapacityBucket) -> str | None:
        value = (resource.attributes or {}).get(PHYSICAL_HOST_ID_ATTR)
        return str(value) if value else None

    @staticmethod
    def _allocation_mode(resource: CapacityBucket) -> str | None:
        value = str((resource.attributes or {}).get(ALLOCATION_MODE_ATTR) or "")
        if value in {ALLOCATION_MODE_EXCLUSIVE, ALLOCATION_MODE_SHAREABLE}:
            return value
        return None

    def _match_payload(
        self,
        resource: CapacityBucket,
        available: Mapping[str, Decimal],
        requested: Mapping[str, Decimal],
    ) -> dict[str, Any]:
        """Shape a probe/reserve result like the embedded adapter's.

        pool/member are storefront (aggregator) concepts the site does not
        know; they are present-and-None for payload compatibility.
        ``requested``/``available`` are full per-dimension maps;
        ``allocated_units``/``available_units`` and the
        ``allocated_<mirror>``/``available_<mirror>`` aliases carry the mirror
        dimension, so a composition whose mirror is ``gpu_count`` keeps the
        ``allocated_gpu_count``/``available_gpu_count`` fields its callers read.
        """
        attrs = dict(resource.attributes or {})
        mirror = self._mirror_dimension
        allocated_primary = int(requested.get(mirror, Decimal(0)))
        available_primary = int(available.get(mirror, Decimal(0)))
        return {
            "resource_id": resource.backing_resource_id,
            "pool_id": None,
            "member_id": None,
            "host_id": resource.host_id,
            "resource_subtype": resource.resource_subtype,
            "unit": "count",
            "state": "available",
            "value": resource.total_units,
            "allocated_units": allocated_primary,
            "available_units": available_primary,
            f"allocated_{mirror}": allocated_primary,
            f"available_{mirror}": available_primary,
            "dimensions": _serialize_dimensions(requested),
            "available": _serialize_dimensions(available),
            "capacity": _serialize_dimensions(_resource_capacity(resource, self._mirror_dimension)),
            "attributes": attrs,
        }

    def _reservation_payload(self, reservation: CapacityReservation) -> dict[str, Any]:
        return {
            "capacity_reservation_id": reservation.capacity_reservation_id,
            "settlement_resource_id": reservation.settlement_resource_id,
            "pool_id": None,
            "units": int(reservation.units or 0),
            f"allocated_{self._mirror_dimension}": int(reservation.units or 0),
            "dimensions": _serialize_dimensions(_reservation_dimensions(reservation, self._mirror_dimension)),
            "state": reservation.state,
            "deal_ref": dict(reservation.deal_ref or {}),
            "escrow_uid": reservation.escrow_uid,
            "hold_expires_at": reservation.hold_expires_at,
            "offering_mode": reservation.offering_mode,
            "executor_target": reservation.executor_target,
            "release_job_id": reservation.release_job_id,
            "executor_ref": dict(reservation.executor_ref or {}),
            "host_id": (reservation.executor_ref or {}).get("host_id"),
            "lease_start_utc": reservation.lease_start_utc,
            "lease_end_utc": reservation.lease_end_utc,
            "create_job_id": reservation.create_job_id,
            "claim_attributes": (
                dict(reservation.claim_attributes)
                if reservation.claim_attributes is not None
                else None
            ),
            "failure_reason": reservation.failure_reason,
            "failure_message": reservation.failure_message,
            "released_at": reservation.released_at,
            "release_requested_at": reservation.release_requested_at,
            "activated_at_utc": reservation.activated_at_utc,
            "activation_deadline_utc": reservation.activation_deadline_utc,
        }

    def _reservation_payload_for_reserve(
        self,
        db: Session,
        reservation: CapacityReservation,
    ) -> dict[str, Any]:
        """``_reservation_payload`` plus ``resource_id``, matching the shape
        ``reserve()``'s fresh-reservation path returns (via
        ``_match_payload``), so an idempotent-hit return is byte-compatible
        with a fresh one for callers that read ``resource_id`` from
        either. ``resource_id`` is resolved via
        the same backing-resource lookup ``get_reservation_backing_resource_id``
        already exposes, not duplicated here.
        """
        payload = self._reservation_payload(reservation)
        payload["resource_id"] = self._backing_resource_id(
            db,
            reservation.capacity_reservation_id,
        )
        payload.setdefault("member_id", None)
        return payload

    @staticmethod
    def _sync_executor_fields(
        reservation: CapacityReservation,
        *,
        executor_target: str | None = None,
        executor_ref: Mapping[str, Any] | None = None,
    ) -> None:
        if reservation.offering_mode is None:
            raise CapacityConflictError(
                "reservation has no explicit requested executor identity"
            )
        if executor_target is not None:
            reservation.executor_target = executor_target
        if executor_ref is not None:
            reservation.executor_ref = dict(executor_ref)

    @staticmethod
    def _set_release_job_id(
        reservation: CapacityReservation,
        *,
        release_job_id: str | None,
    ) -> None:
        if release_job_id is None:
            return
        reservation.release_job_id = release_job_id
