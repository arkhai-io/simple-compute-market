"""Narrowing a listing's approved settlement options to those still admitted.

A storefront that requires publication approval keeps a listing's approved
terms while a change waits, but withdraws, without approval, each approved
option its configuration or a mechanism's readiness rules out. Every compute
storefront reads the same two forms of an option -- the accepted escrows of one
mechanism, with their release conditions, and ``settlement_options`` each
naming its own mechanism -- and classifies them alike
(:mod:`market_settlement_runtime.option_classification`). The escrow mechanism
is the caller's to name, so nothing here names a mechanism. See
openspec/specs/storefront-publication/spec.md, "An approved listing keeps its
approved terms while a change awaits approval".
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from market_core.schemas import settlement_option_schema

from .configuration import MechanismReadiness
from .option_classification import (
    OptionCheck,
    OptionStanding,
    classify_options,
    mechanism_standing,
)

#: The name a withdrawn set of accepted escrows is reported under.
ACCEPTED_ESCROWS = "accepted_escrows"


@dataclass(frozen=True)
class NarrowedOptions:
    """A listing's options less those ruled out, and what was found on the way.

    ``ruled_out`` names each withdrawn option by its ID, and the accepted
    escrows as :data:`ACCEPTED_ESCROWS`. ``unknown`` lists the mechanisms of the
    approved options whose readiness could not be determined.
    """

    accepted_escrows: list[dict[str, Any]]
    demands: list[dict[str, Any]]
    settlement_options: list[dict[str, Any]]
    publication_clauses: list[dict[str, Any]]
    ruled_out: tuple[str, ...]
    unknown: tuple[str, ...]

    @property
    def remaining(self) -> int:
        """How many options the narrowed listing keeps."""
        return len(self.accepted_escrows) + len(self.settlement_options)


def unknown_mechanisms(
    mechanisms: Iterable[str], readiness: Mapping[str, MechanismReadiness]
) -> list[str]:
    """Those of ``mechanisms`` whose readiness could not be determined, sorted."""
    return sorted(
        mechanism
        for mechanism in set(mechanisms)
        if mechanism_standing(readiness.get(mechanism)) is OptionStanding.UNKNOWN
    )


def carries_dispute_authority(option: Any) -> bool:
    """Whether a settlement option names a dispute authority anywhere in its
    terms: a member ``dispute`` holding an object, as a lifecycle's terms carry
    the authority adjudicating it."""
    if isinstance(option, Mapping):
        return any(
            (key == "dispute" and isinstance(value, Mapping))
            or carries_dispute_authority(value)
            for key, value in option.items()
        )
    if isinstance(option, (list, tuple)):
        return any(carries_dispute_authority(item) for item in option)
    return False


def unread_authority_detail(
    disputes: Any, options: Sequence[Any]
) -> dict[str, Any] | None:
    """The unread registries a change to ``options`` waits on, or ``None``.

    ``disputes`` is a seller's dispute policy: ``config`` naming whether
    registry recommendations are used, and ``unread_registries()``. An unread
    registry matters only where an option carries a dispute authority its
    recommendations could move.
    """
    unread = disputes.unread_registries()
    if not (
        disputes.config.use_registry_dispute_authorities
        and unread
        and any(carries_dispute_authority(option) for option in options)
    ):
        return None
    return {"registries": [registry.public() for registry in unread]}


def _rate_marked(option: Mapping[str, Any]) -> bool:
    settlement = option.get("settlement")
    return isinstance(settlement, Mapping) and (
        "period" in settlement or "reserve_ahead_seconds" in settlement
    )


def _clause_kept(
    clause: Mapping[str, Any],
    readiness: Mapping[str, MechanismReadiness],
    kept_options: Sequence[Mapping[str, Any]],
) -> bool:
    """A clause survives while its mechanism does and, for a rate clause, while
    a rate option of that mechanism does: a clause stored with no option left to
    derive from it would be republished as a ghost."""
    mechanism = str(clause.get("mechanism"))
    if mechanism_standing(readiness.get(mechanism)) is OptionStanding.RULED_OUT:
        return False
    if clause.get("recurring"):
        return any(
            settlement_option_schema(option) == mechanism and _rate_marked(option)
            for option in kept_options
        )
    return True


def narrow_listing_options(
    listing: Mapping[str, Any],
    *,
    readiness: Mapping[str, MechanismReadiness],
    escrow_mechanism: str,
    checks: Iterable[OptionCheck] = (),
) -> NarrowedOptions:
    """Classify each option a stored listing carries and keep those not ruled
    out, the accepted escrows standing or falling with ``escrow_mechanism``."""
    escrows = list(listing.get("accepted_escrows") or ())
    demands = list(listing.get("demands") or ())
    options = list(listing.get("settlement_options") or ())
    classified = classify_options(options, readiness=readiness, checks=checks)
    ruled_out_ids = sorted(
        item.option_id for item in classified if item.standing is OptionStanding.RULED_OUT
    )
    escrow_standing = (
        mechanism_standing(readiness.get(escrow_mechanism))
        if escrows
        else OptionStanding.KEPT
    )
    keep_escrows = escrow_standing is not OptionStanding.RULED_OUT
    kept_options = [
        option
        for option, item in zip(options, classified, strict=True)
        if item.standing is not OptionStanding.RULED_OUT
    ]
    unknown = {
        item.mechanism for item in classified if item.standing is OptionStanding.UNKNOWN
    }
    if escrows and escrow_standing is OptionStanding.UNKNOWN:
        unknown.add(escrow_mechanism)
    return NarrowedOptions(
        accepted_escrows=escrows if keep_escrows else [],
        demands=demands if keep_escrows else [],
        settlement_options=kept_options,
        publication_clauses=[
            clause
            for clause in listing.get("publication_clauses") or ()
            if _clause_kept(clause, readiness, kept_options)
        ],
        ruled_out=tuple(
            ([ACCEPTED_ESCROWS] if escrows and not keep_escrows else []) + ruled_out_ids
        ),
        unknown=tuple(sorted(unknown)),
    )


__all__ = [
    "ACCEPTED_ESCROWS",
    "NarrowedOptions",
    "carries_dispute_authority",
    "narrow_listing_options",
    "unknown_mechanisms",
    "unread_authority_detail",
]
