"""A derived candidate's settlement terms are built from its offer under the storefront's settlement composition."""

from __future__ import annotations

from typing import Any

import pytest
from core_storefront.publication_runner import NoSettlementOption
from market_resource_pools_contracts import ResolvedPool
from market_resource_pools_contracts.backing import BACKED
from market_settlement_runtime import MechanismReadiness, ReadinessBlocker

from arkhai_api_selling.listings import OfferSettlementTerms
from arkhai_api_selling.offers import Offer
from arkhai_api_selling.quota_listing import QuotaPool
from tests.bundles import CLAIMANT

PAY = "example.pay.v1"
OTHER = "example.other.v1"
ESCROW = "example.escrow.v1"
POOL = QuotaPool("default", ResolvedPool(BACKED, frozenset({"example"}), True))

UNREACHED = ReadinessBlocker(code="example.unreachable", message="no answer", kind="reachability")
MISCONFIGURED = ReadinessBlocker(code="example.misconfigured", message="no key", kind="configuration")


def _status(mechanism: str, *blockers: ReadinessBlocker) -> MechanismReadiness:
    return MechanismReadiness(
        mechanism=mechanism, configured=True, enabled=True, ready=not blockers, blockers=blockers
    )


def _option(mechanism: str) -> dict[str, Any]:
    return {"option_id": mechanism, "settlement": {"schema": mechanism}}


class _Stage:
    fulfils_through_capacity = True


class _Composition:
    """A settlement composition compiling one option for each ready clause it is given."""

    def __init__(self, *unready: MechanismReadiness) -> None:
        self.stages = {name: _Stage() for name in (PAY, OTHER, ESCROW)}
        self._unready = {status.mechanism: status for status in unready}
        self.compiled: list[list[dict[str, Any]] | None] = []

    def _readiness(self, mechanism: str) -> MechanismReadiness:
        return self._unready.get(mechanism) or _status(mechanism)

    async def publication_artifacts(self, _context, clauses):
        self.compiled.append(clauses)
        names = [clause["mechanism"] for clause in clauses or ()]
        readiness = tuple(self._readiness(name) for name in names)
        return [], [_option(status.mechanism) for status in readiness if status.ready], readiness

    async def readiness(self, *, accepted_escrows=()):
        return (self._readiness(ESCROW),)

    def canonical_mechanism(self, name: str) -> str:
        return name


def _escrows(terms) -> list[dict[str, Any]]:
    return [{"chain_name": "dev", "token": terms["token"]}] if "token" in terms else []


def _terms(composition: _Composition, *, defaults=(), escrow_mechanism=None) -> OfferSettlementTerms:
    return OfferSettlementTerms(
        composition=lambda: composition,
        seller_principal=lambda: CLAIMANT,
        settlement_defaults=lambda: defaults,
        escrow_mechanism=escrow_mechanism,
        offer_escrows=_escrows,
        release_conditions=lambda escrows, *, readiness: [
            {"chain_name": escrow["chain_name"]} for escrow in escrows
        ],
    )


def _candidate(**offer) -> dict[str, Any]:
    return {"offer": Offer(service_identity="alpha", **offer), "pool": POOL, "resource_id": "quota-a"}


async def test_a_ready_clause_publishes_its_option():
    payload = await _terms(_Composition())(_candidate(settlement_clauses=({"mechanism": PAY},)))

    assert payload.settlement_options == (_option(PAY),)
    assert (payload.accepted_escrows, payload.demands) == ((), ())


async def test_a_mechanism_not_yet_reached_refuses_the_candidate_naming_it_unknown():
    composition = _Composition(_status(PAY, UNREACHED))

    with pytest.raises(NoSettlementOption) as refused:
        await _terms(composition)(
            _candidate(settlement_clauses=({"mechanism": PAY}, {"mechanism": OTHER}))
        )

    assert refused.value.unknown == (PAY,)
    assert set(refused.value.mechanisms) == {PAY, OTHER}


async def test_a_configuration_ruling_every_mechanism_out_refuses_the_candidate_with_none_unknown():
    composition = _Composition(_status(PAY, MISCONFIGURED))

    with pytest.raises(NoSettlementOption) as refused:
        await _terms(composition)(_candidate(settlement_clauses=({"mechanism": PAY},)))

    assert refused.value.unknown == ()
    assert refused.value.mechanisms == (PAY,)


async def test_an_offers_token_escrow_publishes_through_the_escrow_mechanism():
    composition = _Composition()

    payload = await _terms(composition, escrow_mechanism=ESCROW)(_candidate(terms={"token": "usd"}))

    assert payload.accepted_escrows == ({"chain_name": "dev", "token": "usd"},)
    assert payload.demands == ({"chain_name": "dev"},)
    assert payload.settlement_options == ()
    assert composition.compiled == []


async def test_an_offers_escrow_is_refused_where_no_escrow_mechanism_is_composed():
    with pytest.raises(ValueError, match="publishes no accepted escrows"):
        await _terms(_Composition())(_candidate(terms={"token": "usd"}))


async def test_an_unreached_escrow_mechanism_refuses_the_candidate_naming_it_unknown():
    composition = _Composition(_status(ESCROW, UNREACHED))

    with pytest.raises(NoSettlementOption) as refused:
        await _terms(composition, escrow_mechanism=ESCROW)(_candidate(terms={"token": "usd"}))

    assert refused.value.unknown == (ESCROW,)


async def test_the_offers_clauses_take_precedence_over_the_configured_defaults():
    composition = _Composition()
    terms = _terms(composition, defaults=({"mechanism": OTHER},))

    stated = await terms(_candidate(settlement_clauses=({"mechanism": PAY},)))
    defaulted = await terms(_candidate())

    assert stated.settlement_options == (_option(PAY),)
    assert defaulted.settlement_options == (_option(OTHER),)
    assert composition.compiled == [[{"mechanism": PAY}], [{"mechanism": OTHER}]]


async def test_a_composition_not_yet_built_holds_the_candidate_as_waiting():
    terms = OfferSettlementTerms(
        composition=lambda: None,
        seller_principal=lambda: CLAIMANT,
        settlement_defaults=lambda: (),
    )

    with pytest.raises(NoSettlementOption) as refused:
        await terms({"offer": None, "pool": None, "resource_id": "quota-a"})

    assert refused.value.unknown == ("settlement_composition",)
