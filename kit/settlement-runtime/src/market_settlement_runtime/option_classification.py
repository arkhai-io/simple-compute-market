"""How a listing's approved settlement options stand against the storefront now.

A fresh derivation cannot tell an option the storefront rules out from one
whose mechanism is merely unreachable: the payload builder drops both whenever
a peer is ready. Publication approval keeps a listing's approved terms while a
change waits, and withdraws only what the storefront cannot settle now, so
each approved option is classified on its own, its mechanism first:

- ``ruled_out`` -- its mechanism is not composed, not configured or not
  enabled, or unready with any blocker but a reachability one, since reaching a
  dependency would not clear a configuration or authority blocker;
- ``unknown`` -- its mechanism is unready with reachability blockers only;
- ``kept`` -- its mechanism is ready.

An option whose mechanism is kept or unknown is then ruled out when a per-option
check the publication door applies from the storefront's configuration refuses
it, such as the rate servicing declaration's ``RateServicing.require_option``:
configuration does not change when a dependency answers, so such an option is
withdrawn even beside an unknown mechanism. Both compute domains' publication
hooks classify through this module. See
openspec/specs/storefront-publication/spec.md, "An approved listing keeps its
approved terms while a change awaits approval".
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any

from market_core.schemas import SettlementOption

from .configuration import MechanismReadiness

#: A per-option check of the publication door: it raises ``ValueError`` to
#: refuse an option, as ``RateServicing.require_option`` does.
OptionCheck = Callable[[SettlementOption], None]


class OptionStanding(str, Enum):
    KEPT = "kept"
    UNKNOWN = "unknown"
    RULED_OUT = "ruled_out"


@dataclass(frozen=True)
class OptionClassification:
    """One approved option's standing, its mechanism, and why it is ruled out."""

    option_id: str
    mechanism: str
    standing: OptionStanding
    reason: str | None = None


def mechanism_standing(readiness: MechanismReadiness | None) -> OptionStanding:
    """A mechanism's standing from its readiness; ``None`` is one the
    storefront does not compose."""
    if readiness is None or not readiness.configured or not readiness.enabled:
        return OptionStanding.RULED_OUT
    if readiness.ready:
        return OptionStanding.KEPT
    if readiness.unknown:
        return OptionStanding.UNKNOWN
    return OptionStanding.RULED_OUT


def _mechanism_reason(readiness: MechanismReadiness | None) -> str:
    if readiness is None:
        return "mechanism_not_composed"
    if not readiness.configured:
        return "mechanism_not_configured"
    if not readiness.enabled:
        return "mechanism_not_enabled"
    return ",".join(blocker.code for blocker in readiness.blockers) or "mechanism_unready"


def classify_option(
    option: SettlementOption | Mapping[str, Any],
    *,
    readiness: Mapping[str, MechanismReadiness],
    checks: Iterable[OptionCheck] = (),
) -> OptionClassification:
    """Classify one approved option against each mechanism's ``readiness``,
    keyed by mechanism ID, and the publication door's per-option ``checks``."""
    selected = SettlementOption.model_validate(option)
    mechanism = selected.settlement_schema
    state = readiness.get(mechanism)
    standing = mechanism_standing(state)
    if standing is OptionStanding.RULED_OUT:
        return OptionClassification(
            selected.option_id, mechanism, standing, _mechanism_reason(state)
        )
    for check in checks:
        try:
            check(selected)
        except ValueError as exc:
            return OptionClassification(
                selected.option_id, mechanism, OptionStanding.RULED_OUT, str(exc)
            )
    return OptionClassification(selected.option_id, mechanism, standing)


def classify_options(
    options: Iterable[SettlementOption | Mapping[str, Any]],
    *,
    readiness: Mapping[str, MechanismReadiness],
    checks: Iterable[OptionCheck] = (),
) -> tuple[OptionClassification, ...]:
    """Classify each of ``options`` on its own, in order."""
    door = tuple(checks)
    return tuple(
        classify_option(option, readiness=readiness, checks=door) for option in options
    )


__all__ = [
    "OptionCheck",
    "OptionClassification",
    "OptionStanding",
    "classify_option",
    "classify_options",
    "mechanism_standing",
]
