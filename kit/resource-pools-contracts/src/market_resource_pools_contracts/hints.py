"""Domain-neutral Resource Pool policy-tag vocabulary.

Resource Pool ``policy_tags`` is the one administration and projection
channel for pool policy. This module owns the stable key names plus the
domain-neutral validation that can be applied without knowing a consumer's
market vocabulary.

``deliverable_modes`` is an authoritative set of opaque offering-mode names
the pool's provider can deliver; every execution layer rechecks it. This
package validates only that the declaration is a JSON-compatible set of
unique, non-empty strings. Domains decide which names are meaningful. Absence
and an explicit empty list both mean that the pool declares no deliverable
mode; neither is a permissive default.

``advertisable_modes`` and ``capacity_backing`` are the pool's advertisement
and admission declarations, and every pool must carry both:

- ``advertisable_modes`` names the modes the pool's listings may advertise.
  It has the same shape as ``deliverable_modes`` and is a separate claim:
  advertising a mode never requires proving delivery of it, because a seller
  trading by private arrangement can prove nothing and must still be able to
  list.
- ``capacity_backing`` is ``backed`` when an admission authority stands behind
  the pool and ``unbacked`` when none does. The label selects the pool's backing
  delegate (see :mod:`.backing`), so a label with no delegate is refused rather
  than resolved to either side.
- How the two sets may relate is the backing delegate's rule, judged here only
  once both sets and the label have parsed.

An absent declaration is reported as absent, never defaulted, so a consumer
reading projected tags can tell a producer that predates these tags from one
that omitted them for a single pool. For the same reason advertisement
membership is offered only on a resolved `PoolDeclarations`, never on raw
tags where absence would read as empty.

``max_reservation_hold_seconds`` and ``sla`` have universally interpretable
numeric values and are validated here, as is ``delivery_deadline_seconds``: a
number of seconds, nothing (the pool's provider's default), or ``none``. What
it resolves to is the pool authority's (``market_resource_pools``), which
alone knows the providers' defaults. ``unconfirmed_funding_seconds`` is
validated here too: a number of seconds or ``none``, with no provider default,
so a pool stating nothing bounds nothing; a storefront reads it verbatim from
the pool's projected tags. ``listing_cardinality_mode``, ``region``, and
``pricing`` remain domain-owned values exposed through raw readers.

``listing_cardinality_mode`` carries how many listing candidates a pool yields
and how each is independently identified -- not what is offered, how a deal
settles, or whether an admission authority backs the listing. The reader below
accepts one deprecated spelling of that key; see its docstring for why the
concession is on the read path only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

from market_capability_admissibility import split_listing_shapes

from .backing import (
    CapacityBacking,
    UnknownCapacityBackingError,
    capacity_backing,
    capacity_backing_labels,
)
# The tag names, problem codes, and problem record stay importable from here,
# where every reader of declarations has always found them.
from .vocabulary import (
    ADVERTISABLE_EXCEEDS_DELIVERABLE,
    ADVERTISABLE_MODES_POLICY_TAG,
    CAPACITY_BACKING_POLICY_TAG,
    DELIVERABLE_MODES_POLICY_TAG,
    INVALID_ADVERTISABLE_MODES,
    INVALID_CAPACITY_BACKING,
    INVALID_DELIVERABLE_MODES,
    MISSING_DECLARATION,
    UNBACKED_POOL_DELIVERS,
    PoolDeclarationProblem,
)

LISTING_CARDINALITY_MODE_POLICY_TAG = "listing_cardinality_mode"
# Producers emit LISTING_CARDINALITY_MODE_POLICY_TAG. This spelling is accepted
# on read so a pool written by an older producer resolves to the cardinality it
# declared instead of falling through to a consumer's structural default: the
# key is optional, so rejecting it would be indistinguishable from absence and
# would silently reclassify the pool rather than refuse it.
DEPRECATED_LISTING_MODE_POLICY_TAG = "listing_mode"
MAX_RESERVATION_HOLD_SECONDS_POLICY_TAG = "max_reservation_hold_seconds"
REGION_POLICY_TAG = "region"
SLA_POLICY_TAG = "sla"
PRICING_POLICY_TAG = "pricing"
LISTING_SHAPES_POLICY_TAG = "listing_shapes"
DELIVERY_DEADLINE_SECONDS_POLICY_TAG = "delivery_deadline_seconds"
#: The stated `delivery_deadline_seconds` by which a pool resolves no delivery
#: deadline, whatever its provider's default.
NO_DELIVERY_DEADLINE = "none"
UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG = "unconfirmed_funding_seconds"
#: The stated `unconfirmed_funding_seconds` by which a pool bounds nothing: its
#: deals serve on past a funded instant no read confirms, as a pool stating
#: nothing does.
NO_UNCONFIRMED_FUNDING_BOUND = "none"


def _declared_mode_set(policy_tags: Mapping[str, Any], tag: str) -> frozenset[str]:
    """Read one mode-set declaration, absent meaning empty.

    Stored as a JSON list so order is stable in exported pool documents, but
    its semantics are a set. Unknown mode names remain valid and opaque.
    Malformed declarations raise rather than widening or silently becoming
    empty.
    """
    if tag not in policy_tags:
        return frozenset()
    raw = policy_tags[tag]
    message = f"{tag} must be a list of unique non-empty strings"
    if not isinstance(raw, list):
        raise ValueError(message)
    modes: list[str] = []
    for value in raw:
        if not isinstance(value, str) or not value.strip() or value != value.strip():
            raise ValueError(message)
        modes.append(value)
    if len(modes) != len(set(modes)):
        raise ValueError(message)
    return frozenset(modes)


def declared_deliverable_modes(policy_tags: Mapping[str, Any]) -> frozenset[str]:
    """Return the pool's authoritative deliverable-mode declaration."""
    return _declared_mode_set(policy_tags, DELIVERABLE_MODES_POLICY_TAG)


def _declared_advertisable_modes(policy_tags: Mapping[str, Any]) -> frozenset[str]:
    # Private on purpose: it reads absence as empty, which erases the
    # distinction a reader of projected declarations must keep. Readers go
    # through `resolve_pool_declarations` and `PoolDeclarations.advertises`.
    return _declared_mode_set(policy_tags, ADVERTISABLE_MODES_POLICY_TAG)


def pool_delivers_offering_mode(
    policy_tags: Mapping[str, Any],
    requested_mode: str,
) -> bool:
    """The shared reservation/scheduling/provisioning capability predicate."""
    if not isinstance(requested_mode, str) or not requested_mode.strip():
        return False
    return requested_mode in declared_deliverable_modes(policy_tags)


def validate_deliverable_modes(policy_tags: Mapping[str, Any]) -> list[str]:
    """Return a write-side problem for a malformed mode declaration."""
    try:
        declared_deliverable_modes(policy_tags)
    except ValueError as exc:
        return [str(exc)]
    return []


@dataclass(frozen=True)
class PoolDeclarations:
    """A pool's resolved advertisement and admission declarations."""

    advertisable_modes: frozenset[str]
    backing: CapacityBacking

    def advertises(self, requested_mode: str) -> bool:
        """Whether the pool's listings may advertise `requested_mode`.

        Advertisement only: whether the pool can deliver the mode is decided
        by every execution layer from `deliverable_modes`. Offered only on a
        resolved declaration, so no reader can test membership against a pool
        whose declaration was absent.
        """
        if not isinstance(requested_mode, str) or not requested_mode.strip():
            return False
        return requested_mode in self.advertisable_modes


class PoolDeclarationError(ValueError):
    """A pool's declarations cannot be resolved; carries every problem found."""

    def __init__(self, problems: tuple[PoolDeclarationProblem, ...]) -> None:
        self.problems = problems
        super().__init__("; ".join(problem.message for problem in problems))


class MissingPoolDeclarationError(PoolDeclarationError):
    """Every problem is an absent tag, none a malformed one.

    Kept distinct so a consumer can apply a producer-version rule to a
    producer that emits these tags for no pool, while a pool whose tags are
    present but wrong still fails closed.
    """


def pool_declaration_problems(
    policy_tags: Mapping[str, Any],
) -> tuple[PoolDeclarationProblem, ...]:
    """Every problem with a pool's mode and backing declarations.

    The one owner of the declaration invariant: deliverable shape, the
    presence and shape of both advertisement and backing, and the backing
    delegate's rule relating the two sets. The pool models, the service, document validation, and
    the resolver all use it, so they cannot disagree about what a valid
    declaration is. A cross-tag rule is not judged against a set or value
    that did not parse; the parse failure is reported instead.
    """
    problems: list[PoolDeclarationProblem] = []

    try:
        deliverable: frozenset[str] | None = declared_deliverable_modes(policy_tags)
    except ValueError as exc:
        deliverable = None
        problems.append(PoolDeclarationProblem(
            DELIVERABLE_MODES_POLICY_TAG, INVALID_DELIVERABLE_MODES, str(exc),
        ))

    advertisable: frozenset[str] | None = None
    if ADVERTISABLE_MODES_POLICY_TAG not in policy_tags:
        problems.append(PoolDeclarationProblem(
            ADVERTISABLE_MODES_POLICY_TAG,
            MISSING_DECLARATION,
            f"{ADVERTISABLE_MODES_POLICY_TAG} is required",
        ))
    else:
        try:
            advertisable = _declared_advertisable_modes(policy_tags)
        except ValueError as exc:
            problems.append(PoolDeclarationProblem(
                ADVERTISABLE_MODES_POLICY_TAG, INVALID_ADVERTISABLE_MODES, str(exc),
            ))

    backing: CapacityBacking | None = None
    if CAPACITY_BACKING_POLICY_TAG not in policy_tags:
        problems.append(PoolDeclarationProblem(
            CAPACITY_BACKING_POLICY_TAG,
            MISSING_DECLARATION,
            f"{CAPACITY_BACKING_POLICY_TAG} is required",
        ))
    else:
        try:
            backing = capacity_backing(policy_tags[CAPACITY_BACKING_POLICY_TAG])
        except UnknownCapacityBackingError:
            labels = " or ".join(f"'{label}'" for label in sorted(capacity_backing_labels()))
            problems.append(PoolDeclarationProblem(
                CAPACITY_BACKING_POLICY_TAG,
                INVALID_CAPACITY_BACKING,
                f"{CAPACITY_BACKING_POLICY_TAG} must be {labels}",
            ))

    if backing is not None and advertisable is not None and deliverable is not None:
        problems.extend(backing.declaration_problems(advertisable, deliverable))
    return tuple(problems)


def validate_pool_declarations(policy_tags: Mapping[str, Any]) -> list[str]:
    """Return write-side problems with the pool's mode and backing declarations."""
    return [problem.message for problem in pool_declaration_problems(policy_tags)]


def resolve_pool_declarations(policy_tags: Mapping[str, Any]) -> PoolDeclarations:
    """Resolve a pool's advertisement and backing declarations, or fail.

    The one reader of these tags for any consumer, including a storefront
    reading the resource-pool projection, so the site that writes a
    declaration and every reader agree on what a valid one is. Nothing is
    defaulted: absence raises `MissingPoolDeclarationError`, and anything
    malformed or inconsistent raises `PoolDeclarationError`. How to treat a
    producer that emits these tags for no pool is the caller's decision.
    """
    problems = pool_declaration_problems(policy_tags)
    if problems:
        if all(problem.code == MISSING_DECLARATION for problem in problems):
            raise MissingPoolDeclarationError(tuple(problems))
        raise PoolDeclarationError(tuple(problems))
    return PoolDeclarations(
        advertisable_modes=_declared_advertisable_modes(policy_tags),
        backing=capacity_backing(policy_tags[CAPACITY_BACKING_POLICY_TAG]),
    )


def raw_listing_cardinality_mode(policy_tags: Mapping[str, Any]) -> Any:
    """The unvalidated `listing_cardinality_mode` value, or None if absent.

    Returned as-is -- this package does not know which values a domain
    accepts. Callers resolve it through their own domain-owned resolver.

    The deprecated spelling is read only when the settled key is absent, so a
    pool carrying both resolves to the settled one. A caller that needs to tell
    an operator the deprecated key was taken uses
    `listing_cardinality_mode_source` rather than re-reading both keys.
    """
    if LISTING_CARDINALITY_MODE_POLICY_TAG in policy_tags:
        return policy_tags[LISTING_CARDINALITY_MODE_POLICY_TAG]
    return policy_tags.get(DEPRECATED_LISTING_MODE_POLICY_TAG)


def listing_cardinality_mode_source(policy_tags: Mapping[str, Any]) -> str | None:
    """Which key supplied the cardinality value, or None when neither did.

    Exists so a consumer can emit a deprecation notice without duplicating the
    precedence rule above. Returning the key name rather than a boolean keeps
    the notice able to name what an operator must change.
    """
    if LISTING_CARDINALITY_MODE_POLICY_TAG in policy_tags:
        return LISTING_CARDINALITY_MODE_POLICY_TAG
    if DEPRECATED_LISTING_MODE_POLICY_TAG in policy_tags:
        return DEPRECATED_LISTING_MODE_POLICY_TAG
    return None


def raw_region(policy_tags: Mapping[str, Any]) -> Any:
    """The unvalidated `region` value, or None if absent.

    A free-form descriptive value (e.g. "California, US") -- there is no
    universal validity rule for a region string this package can usefully
    enforce, so this is a bare read, matching
    `raw_listing_cardinality_mode`.
    """
    return policy_tags.get(REGION_POLICY_TAG)


def raw_pricing(policy_tags: Mapping[str, Any]) -> Any:
    """The unvalidated `pricing` value, or None if absent.

    Structured per resource family (e.g. `{"gpu": {"H100": {...}}}`) --
    the accepting domain owns both the family/dimension vocabulary and
    validating its contents, so this is a bare read, the same as
    `raw_listing_cardinality_mode` and `raw_region`.
    """
    return policy_tags.get(PRICING_POLICY_TAG)


_RATE_TEXT = re.compile(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")
_RATE_UNIT = re.compile(r"[a-z][a-z0-9_-]*")
_RATE_ENTRY_KEYS = frozenset({"asset", "rate", "per"})


def _rate_list_problems(path: str, rates: Any) -> list[str]:
    if not isinstance(rates, list):
        return [f"{path} must be a list of rate entries"]
    problems: list[str] = []
    seen: set[str] = set()
    for index, entry in enumerate(rates):
        where = f"{path}[{index}]"
        if not isinstance(entry, Mapping) or set(entry) != _RATE_ENTRY_KEYS:
            problems.append(f"{where} must be a mapping of exactly asset, rate, and per")
            continue
        asset, rate, per = entry["asset"], entry["rate"], entry["per"]
        if not isinstance(asset, str) or not asset or asset != asset.strip():
            problems.append(f"{where}.asset must be a trimmed, non-empty string")
        elif asset in seen:
            problems.append(f"{where}.asset {asset!r} appears more than once")
        else:
            seen.add(asset)
        if (
            not isinstance(rate, str)
            or not _RATE_TEXT.fullmatch(rate)
            or not rate.strip("0.")
        ):
            problems.append(
                f"{where}.rate must be positive decimal text without a sign or an exponent"
            )
        if not isinstance(per, str) or not _RATE_UNIT.fullmatch(per):
            problems.append(f"{where}.per must be a canonical lowercase unit token")
    return problems


def validate_pricing_rates(policy_tags: Mapping[str, Any]) -> list[str]:
    """Human-readable structural problems with the rate lists in ``pricing``.

    Empty means valid, including absent. A ``rates`` value may sit under a
    family (``pricing.cpu.rates``) or under a key within one
    (``pricing.gpu.H100.rates``); each must be a list of ``asset``/``rate``/``per``
    entries with no asset twice. Which families are priced, by what key, and in
    which units is the reading domain's to validate, so no family name is known
    here, and the rest of ``pricing`` is left to its reader too.
    """
    pricing = policy_tags.get(PRICING_POLICY_TAG)
    if not isinstance(pricing, Mapping):
        return []
    problems: list[str] = []
    for family, body in pricing.items():
        if not isinstance(body, Mapping):
            continue
        base = f"{PRICING_POLICY_TAG}.{family}"
        if "rates" in body:
            problems.extend(_rate_list_problems(f"{base}.rates", body["rates"]))
        for key, item in body.items():
            if isinstance(item, Mapping) and "rates" in item:
                problems.extend(
                    _rate_list_problems(f"{base}.{key}.rates", item["rates"])
                )
    return problems


def raw_listing_shapes(policy_tags: Mapping[str, Any], offering_mode: str) -> Any:
    """The unvalidated shape list a pool states for ``offering_mode``, or None.

    None when the pool states no ``listing_shapes`` at all, when the value is
    not a mapping, or when it names no list for this mode. The domain selling
    ``offering_mode`` owns the shape vocabulary and validates each shape; this
    package checks only structure, at write time (``validate_listing_shapes``).
    """
    shapes = policy_tags.get(LISTING_SHAPES_POLICY_TAG)
    if not isinstance(shapes, Mapping):
        return None
    return shapes.get(offering_mode)


def max_reservation_hold_seconds(policy_tags: Mapping[str, Any]) -> int | None:
    """The pool's advisory hold-TTL cap, or None if absent or invalid.

    Invalid here means "not a nonnegative integer" -- the same rule
    `validate_hold_preference` enforces at write time. A pool written before
    validation existed, or written through a path that doesn't call it,
    could still carry a bad value; a caller must not raise on it, only
    ignore it, matching the "unknown/invalid hint never changes admission
    authority" requirement.
    """
    raw = policy_tags.get(MAX_RESERVATION_HOLD_SECONDS_POLICY_TAG)
    if raw is None or isinstance(raw, bool):
        return None
    if not isinstance(raw, int):
        return None
    if raw < 0:
        return None
    return raw


def sla_value(policy_tags: Mapping[str, Any]) -> float | None:
    """The pool's declared SLA, or None if absent or invalid.

    Invalid means "not a nonnegative number" -- the same rule
    `validate_sla_preference` enforces at write time. Consumers decide for
    themselves whether and how to trust this value (see
    `domains/vms/listings`' region/SLA resolver, which gates it behind a
    storefront-wide trust setting before ever reading it) -- this function
    only performs the domain-neutral type/sign check, the same posture
    `max_reservation_hold_seconds` already takes.
    """
    raw = policy_tags.get(SLA_POLICY_TAG)
    if raw is None or isinstance(raw, bool):
        return None
    if not isinstance(raw, (int, float)):
        return None
    if raw < 0:
        return None
    return float(raw)


def capped_hold_seconds(requested_seconds: float, policy_tags: Mapping[str, Any]) -> float:
    """Cap a caller-requested hold TTL by the pool's advisory preference.

    Falls back to `requested_seconds` unchanged whenever the preference is
    absent or invalid -- this hint is advisory, never authoritative, and a
    missing/bad value must never block hold placement (the caller's own
    fail-open posture, preserved here rather than re-implemented per call
    site).
    """
    cap = max_reservation_hold_seconds(policy_tags)
    if cap is None:
        return requested_seconds
    return min(requested_seconds, float(cap))


def validate_hold_preference(policy_tags: Mapping[str, Any]) -> list[str]:
    """Return human-readable problems with a supplied hold preference.

    Empty list means valid (including "not supplied at all" -- this hint
    is optional). A present value must be a nonnegative integer; `bool` is
    rejected even though it is technically an `int` subtype, since a
    True/False hold preference is never a meaningful value.
    """
    if MAX_RESERVATION_HOLD_SECONDS_POLICY_TAG not in policy_tags:
        return []
    raw = policy_tags[MAX_RESERVATION_HOLD_SECONDS_POLICY_TAG]
    if isinstance(raw, bool) or not isinstance(raw, int):
        return [
            f"{MAX_RESERVATION_HOLD_SECONDS_POLICY_TAG} must be a nonnegative integer",
        ]
    if raw < 0:
        return [
            f"{MAX_RESERVATION_HOLD_SECONDS_POLICY_TAG} must be a nonnegative integer",
        ]
    return []


def validate_sla_preference(policy_tags: Mapping[str, Any]) -> list[str]:
    """Return human-readable problems with a supplied SLA value.

    Empty list means valid (including "not supplied at all" -- this hint
    is optional). A present value must be a nonnegative number; `bool` is
    rejected for the same reason `validate_hold_preference` rejects it.
    No upper bound is enforced here -- what counts as a sensible SLA
    ceiling (a percentage, a nines-of-uptime count, or something else
    entirely) is a domain-owned interpretation question, not something
    this domain-neutral package should guess at.
    """
    if SLA_POLICY_TAG not in policy_tags:
        return []
    raw = policy_tags[SLA_POLICY_TAG]
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return [f"{SLA_POLICY_TAG} must be a nonnegative number"]
    if raw < 0:
        return [f"{SLA_POLICY_TAG} must be a nonnegative number"]
    return []


def _is_positive_whole_seconds(raw: Any) -> bool:
    # `bool` is an `int` subtype and never a meaningful number of seconds.
    return isinstance(raw, int) and not isinstance(raw, bool) and raw > 0


def stated_delivery_deadline(policy_tags: Mapping[str, Any]) -> int | str | None:
    """What a pool states of its delivery deadline.

    A positive whole number of seconds, `NO_DELIVERY_DEADLINE`, or None when the
    pool states nothing. A value `validate_delivery_deadline` refuses reads as
    nothing stated: every pool write refuses one, so only a pool stored before
    the tag was read can carry it, and it then resolves as a pool stating
    nothing does rather than failing a decision.
    """
    raw = policy_tags.get(DELIVERY_DEADLINE_SECONDS_POLICY_TAG)
    if raw == NO_DELIVERY_DEADLINE or _is_positive_whole_seconds(raw):
        return raw
    return None


def validate_delivery_deadline(policy_tags: Mapping[str, Any]) -> list[str]:
    """Return human-readable problems with a supplied delivery deadline.

    Empty list means valid, including "not supplied at all": a pool stating
    nothing resolves its provider's default. A present value must be a positive
    whole number of seconds or the word `none`. Zero would read as "at once",
    and an explicit null is hard to tell from absence, so both are refused, as
    are fractions, booleans and any other string.
    """
    if DELIVERY_DEADLINE_SECONDS_POLICY_TAG not in policy_tags:
        return []
    raw = policy_tags[DELIVERY_DEADLINE_SECONDS_POLICY_TAG]
    if raw == NO_DELIVERY_DEADLINE or _is_positive_whole_seconds(raw):
        return []
    return [
        f"{DELIVERY_DEADLINE_SECONDS_POLICY_TAG} must be a positive whole number "
        f"of seconds or '{NO_DELIVERY_DEADLINE}'"
    ]


def validate_unconfirmed_funding(policy_tags: Mapping[str, Any]) -> list[str]:
    """Return human-readable problems with a supplied unconfirmed-funding bound.

    Empty list means valid, including "not supplied at all": a pool stating
    nothing bounds nothing, and no provider declares a default. A present value
    must be a positive whole number of seconds or the word `none`. Zero would
    end delivery the moment a funded instant passes, before any read could
    confirm it, and an explicit null is hard to tell from absence, so both are
    refused, as are fractions, booleans and any other string.
    """
    if UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG not in policy_tags:
        return []
    raw = policy_tags[UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG]
    if raw == NO_UNCONFIRMED_FUNDING_BOUND or _is_positive_whole_seconds(raw):
        return []
    return [
        f"{UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG} must be a positive whole number "
        f"of seconds or '{NO_UNCONFIRMED_FUNDING_BOUND}'"
    ]


def validate_listing_shapes(policy_tags: Mapping[str, Any]) -> list[str]:
    """Return human-readable problems with a supplied ``listing_shapes`` value.

    Empty list means valid, including "not supplied at all": the hint is
    optional. A present value must map each offering mode to a non-empty list
    of structurally well-formed stated listing shapes, whose fields are
    scalars or structurally valid ``{offer, min, max}`` constraint mappings.
    Which families and fields exist, which are required, and which may carry
    constraints is the reading domain's to validate, so a well-formed shape
    naming a field no domain defines, or constraining one, is accepted here.
    An empty list is refused because stopping sales is done by closing
    listings, not by declaring nothing.

    A list stating one base shape twice with different constraints is refused
    naming both entries: it contradicts itself whichever storefront reads it,
    and the admissibility kit's list-level split finds it without a schema.
    Identical entries are accepted. No shape is judged against any
    storefront's configured constraints.
    """
    if LISTING_SHAPES_POLICY_TAG not in policy_tags:
        return []
    raw = policy_tags[LISTING_SHAPES_POLICY_TAG]
    tag = LISTING_SHAPES_POLICY_TAG
    if not isinstance(raw, Mapping):
        return [f"{tag} must be a mapping of offering mode to a list of shapes"]
    problems: list[str] = []
    for mode, shapes in raw.items():
        if not isinstance(mode, str) or not mode:
            problems.append(f"{tag} offering modes must be non-empty strings, not {mode!r}")
            continue
        if not isinstance(shapes, list) or not shapes:
            problems.append(f"{tag}.{mode} must be a non-empty list of shapes")
            continue
        split = split_listing_shapes(shapes, tier=LISTING_SHAPES_POLICY_TAG)
        for problem in split.problems:
            location = f"{tag}.{mode}[{', '.join(str(entry) for entry in problem.entries)}]"
            if len(problem.paths) == 1:
                location += f".{problem.paths[0]}"
            elif problem.paths:
                location += f" ({', '.join(problem.paths)})"
            problems.append(f"{location}: {problem.message}")
    return problems
