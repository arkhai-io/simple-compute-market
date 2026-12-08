"""The offers a storefront's configuration states: what it sells each route's service for.

An offer is keyed by its route's service identity and carries the commercial
terms alone: a display name, price terms, and settlement clauses or escrows.
What is served is the route's, so an offer stating a served fact is refused.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from arkhai_api_selling.contributions import RoutePublication

#: The entry, or the offers table, cannot be read.
OFFER_UNREADABLE = "offer_unreadable"
#: The entry states a field its route's publication view states.
OFFER_STATES_SERVED_FACT = "offer_states_served_fact"
#: An earlier entry names the same service identity.
OFFER_DUPLICATE = "offer_duplicate"


class Offer(BaseModel):
    """One offer: the settlement terms the selling library reads, and the domain's own in ``terms``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    service_identity: str = Field(min_length=1, max_length=255)
    settlement_clauses: tuple[dict[str, Any], ...] | None = None
    accepted_escrows: tuple[dict[str, Any], ...] = ()
    terms: dict[str, Any] = Field(default_factory=dict)


@dataclass(frozen=True)
class OfferProblem:
    """Why one entry of the offers table yields no offer.

    ``service_identity`` is None where the entry names none that can be read.
    """

    index: int
    reason: str
    detail: str
    service_identity: str | None = None


@dataclass(frozen=True)
class Offers:
    """The readable offers by service identity, and every entry refused.

    ``unattributed`` is set when the table, or an entry naming no readable
    identity, could not be read: the refused entry may be any listing's offer.
    """

    by_identity: Mapping[str, Offer]
    problems: tuple[OfferProblem, ...] = ()
    unattributed: bool = False

    def offer(self, service_identity: str) -> Offer | None:
        return self.by_identity.get(service_identity)

    def unreadable(self, service_identity: str) -> bool:
        """Whether ``service_identity`` has no offer only because one could not be read."""
        if service_identity in self.by_identity:
            return False
        return self.unattributed or any(
            problem.service_identity == service_identity for problem in self.problems
        )

    def refused(self, service_identity: str) -> tuple[OfferProblem, ...]:
        """Why ``service_identity`` has no offer, where an entry naming it was refused."""
        if service_identity in self.by_identity:
            return ()
        return tuple(
            problem for problem in self.problems if problem.service_identity == service_identity
        )

    def duplicates(self, service_identity: str) -> tuple[OfferProblem, ...]:
        return tuple(
            problem
            for problem in self.problems
            if problem.reason == OFFER_DUPLICATE and problem.service_identity == service_identity
        )


def _tables(value: Any) -> tuple[dict[str, Any], ...]:
    if not isinstance(value, (list, tuple)) or not all(hasattr(item, "items") for item in value):
        raise ValueError("must be a list of tables")
    return tuple(dict(item) for item in value)


def read_offers(raw: Any, route_publication: RoutePublication) -> Offers:
    """The configuration's ``offers`` value as validated offers; refused by key, never by value."""
    if raw is None:
        return Offers({})
    if not isinstance(raw, (list, tuple)):
        return Offers(
            {}, (OfferProblem(-1, OFFER_UNREADABLE, "offers must be a list of tables"),), True
        )
    key = route_publication.identity_field
    offers: dict[str, Offer] = {}
    named: set[str] = set()
    problems: list[OfferProblem] = []
    unattributed = False
    for index, entry in enumerate(raw):
        values = dict(entry) if hasattr(entry, "items") else None
        identity = values.get(key) if values is not None else None
        if not isinstance(identity, str) or not 1 <= len(identity) <= 255:
            unattributed = True
            problems.append(
                OfferProblem(index, OFFER_UNREADABLE, f"offers[{index}] names no {key}")
            )
            continue
        if identity in named:
            problems.append(
                OfferProblem(
                    index,
                    OFFER_DUPLICATE,
                    f"offers[{index}] names a {key} an earlier offer names",
                    identity,
                )
            )
            continue
        named.add(identity)
        stated = sorted(route_publication.served_facts & values.keys())
        if stated:
            problems.append(
                OfferProblem(
                    index,
                    OFFER_STATES_SERVED_FACT,
                    f"offers[{index}] states what its route serves: {', '.join(stated)}",
                    identity,
                )
            )
            continue
        clauses = values.pop("settlement_clauses", None)
        escrows = values.pop("accepted_escrows", None)
        values.pop(key)
        try:
            offers[identity] = Offer(
                service_identity=identity,
                settlement_clauses=None if clauses is None else _tables(clauses),
                accepted_escrows=() if escrows is None else _tables(escrows),
                terms=values,
            )
        except (ValidationError, ValueError):
            # The refused value may hold a credential, so only its keys are named.
            problems.append(
                OfferProblem(
                    index,
                    OFFER_UNREADABLE,
                    f"offers[{index}] settlement_clauses and accepted_escrows must each be a list of tables",
                    identity,
                )
            )
    return Offers(offers, tuple(problems), unattributed)


__all__ = [
    "OFFER_DUPLICATE",
    "OFFER_STATES_SERVED_FACT",
    "OFFER_UNREADABLE",
    "Offer",
    "OfferProblem",
    "Offers",
    "read_offers",
]
