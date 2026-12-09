"""The settlement terms a derived listing publishes, built from its offer under the storefront's settlement composition."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from core_storefront.publication_runner import NoSettlementOption, PublicationPayload
from market_core.schemas import settlement_option_schema
from market_identity import Identity
from market_settlement_runtime import MechanismReadiness

from arkhai_api_selling.offers import Offer
from arkhai_api_selling.quota_listing import QuotaPool

ReleaseConditions = Callable[..., list[dict[str, Any]]]
"""The release conditions a listing advertising accepted escrows publishes, given
the ``readiness`` they were published under."""

OfferEscrows = Callable[[Mapping[str, Any]], list[dict[str, Any]]]
"""The accepted escrows an offer's terms state, by the escrow mechanism's own settings."""

#: Named as unknown while the storefront's settlement composition is not built.
_COMPOSITION = "settlement_composition"


def _clause_name(clause: Any) -> str:
    if isinstance(clause, Mapping):
        return str(clause.get("mechanism") or "")
    return str(getattr(clause, "mechanism", "") or "")


def _ready(readiness: Sequence[MechanismReadiness], mechanism: str | None) -> bool:
    """Whether ``readiness`` reports ``mechanism`` ready."""
    return any(status.mechanism == mechanism and status.ready for status in readiness)


def _unknown(status: MechanismReadiness) -> bool:
    """Whether an enabled mechanism's readiness could not be determined: it is
    unready, and every blocker it reports is a reachability blocker."""
    return (
        status.enabled
        and not status.ready
        and bool(status.blockers)
        and all(blocker.kind == "reachability" for blocker in status.blockers)
    )


def _unreached_mechanisms(
    used: tuple[MechanismReadiness, ...], *, every: bool
) -> tuple[str, ...]:
    """The unknown mechanisms among ``used``, each the readiness of a mechanism
    the request uses. With ``every``, none unless every unready one is unknown:
    a mechanism unready for its configuration makes the refusal a configuration
    one."""
    unready = [status for status in used if status.enabled and not status.ready]
    unknown = [status for status in unready if _unknown(status)]
    if not unknown or (every and len(unknown) != len(unready)):
        return ()
    return tuple(sorted({status.mechanism for status in unknown}))


def _admitted(pool: QuotaPool, stages: Mapping[str, Any], mechanism: str) -> bool:
    """Whether the pool's backing lets a listing publish ``mechanism``'s options."""
    _, dropped = pool.declaration.backing.admissible_settlement(
        (mechanism,),
        mechanism=str,
        fulfils_through_capacity=lambda name: stages[name].fulfils_through_capacity,
    )
    return not dropped


def admissible_settlement_terms(
    pool: QuotaPool,
    stages: Mapping[str, Any],
    *,
    accepted_escrows: list[dict[str, Any]],
    settlement_options: list[dict[str, Any]],
    escrow_mechanism: str | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The settlement terms the pool's backing lets a listing publish.

    Without an admission authority, a stage that issues against quota would take funds
    for credits that cannot be reserved, so its terms are dropped.
    """
    backing = pool.declaration.backing

    def fulfils_through_capacity(mechanism: str) -> bool:
        return stages[mechanism].fulfils_through_capacity

    kept_options, dropped = backing.admissible_settlement(
        settlement_options,
        mechanism=lambda option: str(settlement_option_schema(option)),
        fulfils_through_capacity=fulfils_through_capacity,
    )
    if accepted_escrows:
        if escrow_mechanism is None:
            raise ValueError("this storefront publishes no accepted escrows")
        _, escrow_dropped = backing.admissible_settlement(
            (escrow_mechanism,),
            mechanism=str,
            fulfils_through_capacity=fulfils_through_capacity,
        )
        if escrow_dropped:
            accepted_escrows = []
            dropped = (*dropped, *escrow_dropped)
    if not kept_options and not accepted_escrows:
        raise ValueError(
            f"pool {pool.pool_id!r} leaves no settlement option its "
            f"{backing.label} listings may publish"
            + (f" (dropped: {', '.join(dict.fromkeys(dropped))})" if dropped else "")
        )
    return accepted_escrows, list(kept_options)


class OfferSettlementTerms:
    """A derived candidate's settlement terms, built from its offer under the storefront's settlement composition.

    The offer's clauses, or the configured defaults where it states none,
    compile under the composition, whose registries' recommendations are read
    again first where a read failed; the escrows the offer states are the
    escrow mechanism's options, judged on their own chains. While a mechanism
    the offer uses and the pool's backing admits is unknown, the candidate is
    refused as waiting on it, so its open listing is held and none is first
    published without that mechanism's options. A mechanism the configuration
    rules out leaves the candidate refused as having no option.
    """

    def __init__(
        self,
        *,
        composition: Callable[[], Any | None],
        seller_principal: Callable[[], Identity],
        settlement_defaults: Callable[[], Sequence[Mapping[str, Any]]],
        escrow_mechanism: str | None = None,
        offer_escrows: OfferEscrows | None = None,
        release_conditions: ReleaseConditions | None = None,
    ) -> None:
        self._composition = composition
        self._seller_principal = seller_principal
        self._settlement_defaults = settlement_defaults
        self._escrow_mechanism = escrow_mechanism
        self._offer_escrows = offer_escrows
        self._release_conditions = release_conditions

    async def __call__(self, candidate: Mapping[str, Any]) -> PublicationPayload:
        composition = self._composition()
        if composition is None:
            raise NoSettlementOption(
                "the settlement composition is not built",
                mechanisms=(_COMPOSITION,),
                unknown=(_COMPOSITION,),
            )
        offer: Offer = candidate["offer"]
        pool: QuotaPool = candidate["pool"]
        supplied = [dict(escrow) for escrow in offer.accepted_escrows]
        if self._offer_escrows is not None:
            supplied.extend(self._offer_escrows(offer.terms))
        if supplied and self._escrow_mechanism is None:
            raise ValueError("this storefront publishes no accepted escrows")
        clauses = (
            tuple(self._settlement_defaults())
            if offer.settlement_clauses is None
            else tuple(offer.settlement_clauses)
        )
        configured_escrows, settlement_options, readiness = (
            await composition.publication_artifacts(
                {
                    "claimant_principal": self._seller_principal(),
                    "resource_id": str(candidate["resource_id"]),
                },
                list(clauses) if clauses else None,
            )
            if clauses or not supplied
            else ([], [], ())
        )
        escrow_readiness = (
            await composition.readiness(accepted_escrows=supplied) if supplied else ()
        )
        stages = composition.stages
        mechanisms = list(
            dict.fromkeys(composition.canonical_mechanism(_clause_name(clause)) for clause in clauses)
        )
        if supplied and self._escrow_mechanism is not None:
            mechanisms.append(self._escrow_mechanism)
        used = tuple(
            status
            for status in (
                *(s for s in readiness if s.mechanism in mechanisms),
                *(s for s in escrow_readiness if s.mechanism == self._escrow_mechanism),
            )
            if _admitted(pool, stages, status.mechanism)
        )
        unknown = _unreached_mechanisms(used, every=False)
        if unknown:
            raise NoSettlementOption(
                f"settlement mechanism {', '.join(unknown)} cannot be reached yet",
                mechanisms=mechanisms,
                unknown=unknown,
            )
        if supplied and not _ready(escrow_readiness, self._escrow_mechanism):
            supplied = []
        accepted_escrows = [*supplied, *configured_escrows]
        readiness = (*readiness, *escrow_readiness)
        try:
            accepted_escrows, settlement_options = admissible_settlement_terms(
                pool,
                stages,
                accepted_escrows=accepted_escrows,
                settlement_options=settlement_options,
                escrow_mechanism=self._escrow_mechanism,
            )
        except ValueError as exc:
            raise NoSettlementOption(str(exc), mechanisms=mechanisms) from exc
        demands = (
            self._release_conditions(accepted_escrows, readiness=readiness)
            if accepted_escrows and self._release_conditions is not None
            else []
        )
        return PublicationPayload(
            accepted_escrows=tuple(accepted_escrows),
            settlement_options=tuple(settlement_options),
            demands=tuple(demands),
        )
