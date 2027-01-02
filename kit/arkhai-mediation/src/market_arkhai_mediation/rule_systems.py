"""Which rule system of an authority a case takes, read from its public description."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RuleSystem:
    """One rule system an authority's description lists.

    ``chain`` holds its links in order of precedence, each as the published
    ``LinkEntry`` states it. A case no link rules waits for the authority's operator,
    so an empty chain is a rule system in which a person rules every case.
    """

    id: str
    accepted_dispute_types: tuple[str, ...]
    chain: tuple[Mapping[str, Any], ...]

    @property
    def mechanical_rules(self) -> Mapping[str, Any] | None:
        """What the authority rules by itself under this rule system, keyed by the
        kind of claim, or None where its chain has no mechanical link."""
        return next((link["rules"] for link in self.chain if link["id"] == "mechanical"), None)


def rule_system_taken(description: Mapping[str, Any], name: str | None) -> RuleSystem:
    """The rule system a case takes under an Agreement naming ``name``, or naming none.

    ``description`` is an authority's ``Description``, as ``MediationClient.describe``
    returns it. The authority refuses no name: a case under one it does not hold takes
    its default, as a case naming none does, so a caller tells a name that is not held
    by the result's ``id``. A case of a dispute type outside the result's
    ``accepted_dispute_types`` also goes to the default.
    """
    held = {entry["id"]: entry for entry in description["rule_systems"]}
    entry = held[name if name in held else description["default_rule_system"]]
    return RuleSystem(
        id=entry["id"],
        accepted_dispute_types=tuple(entry["accepted_dispute_types"]),
        chain=tuple(entry["chain"]),
    )
