"""A stored listing's options narrowed to those the storefront does not rule
out: the accepted escrows with their mechanism, each settlement option on its
own, and the publication clauses left with something to derive."""

from __future__ import annotations

from market_core.schemas import RateValue, SettlementPrice, derive_settlement_option_id
from market_settlement_runtime.configuration import MechanismReadiness, ReadinessBlocker
from market_settlement_runtime.option_narrowing import (
    ACCEPTED_ESCROWS,
    carries_dispute_authority,
    narrow_listing_options,
    unknown_mechanisms,
)

ESCROW = "fixture.escrow.v1"
PAID = "fixture.paid.v1"


def _ready(mechanism: str) -> MechanismReadiness:
    return MechanismReadiness(
        mechanism=mechanism, configured=True, enabled=True,
        ready=True,
    )


def _blocked(mechanism: str, kind: str) -> MechanismReadiness:
    return MechanismReadiness(
        mechanism=mechanism, configured=True, enabled=True,
        ready=False,
        blockers=[ReadinessBlocker(code=f"{mechanism}.x", message="blocked", kind=kind)],
    )


def _option(mechanism: str, *, rate: bool = False) -> dict:
    price = SettlementPrice(
        asset="USD/6", rates=[RateValue(field="amount", per="hour", value=2)]
    )
    settlement: dict = {"schema": mechanism}
    if rate:
        settlement["period"] = "hour"
    return {
        "option_id": derive_settlement_option_id(
            settlement=settlement, price=price, lifecycle={}
        ),
        "price": price.model_dump(mode="json"),
        "settlement": settlement,
        "lifecycle": {},
    }


def _listing() -> dict:
    return {
        "accepted_escrows": [{"chain_name": "anvil"}],
        "demands": [{"arbiter": "a"}],
        "settlement_options": [_option(PAID), _option(PAID, rate=True)],
        "publication_clauses": [
            {"mechanism": ESCROW},
            {"mechanism": PAID},
            {"mechanism": PAID, "recurring": {"preset": "on_demand"}},
        ],
    }


def _narrow(listing, readiness, checks=()):
    return narrow_listing_options(
        listing, readiness=readiness, escrow_mechanism=ESCROW, checks=checks
    )


def test_ready_mechanisms_keep_everything():
    listing = _listing()

    narrowed = _narrow(listing, {ESCROW: _ready(ESCROW), PAID: _ready(PAID)})

    assert narrowed.ruled_out == () and narrowed.unknown == ()
    assert narrowed.accepted_escrows == listing["accepted_escrows"]
    assert narrowed.demands == listing["demands"]
    assert narrowed.settlement_options == listing["settlement_options"]
    assert narrowed.publication_clauses == listing["publication_clauses"]
    assert narrowed.remaining == 3


def test_a_ruled_out_escrow_mechanism_withdraws_escrows_demands_and_its_clause():
    narrowed = _narrow(
        _listing(), {ESCROW: _blocked(ESCROW, "configuration"), PAID: _ready(PAID)}
    )

    assert narrowed.ruled_out == (ACCEPTED_ESCROWS,)
    assert narrowed.accepted_escrows == [] and narrowed.demands == []
    assert [clause["mechanism"] for clause in narrowed.publication_clauses] == [PAID, PAID]
    assert narrowed.remaining == 2


def test_an_unreachable_mechanism_withdraws_nothing_and_is_named_unknown():
    narrowed = _narrow(
        _listing(), {ESCROW: _blocked(ESCROW, "reachability"), PAID: _ready(PAID)}
    )

    assert narrowed.ruled_out == () and narrowed.unknown == (ESCROW,)
    assert narrowed.remaining == 3


def test_a_refused_rate_option_takes_its_recurring_clause_with_it():
    listing = _listing()

    def no_rates(option):
        if "period" in option.settlement:
            raise ValueError("rate servicing is not declared")

    narrowed = _narrow(
        listing, {ESCROW: _ready(ESCROW), PAID: _ready(PAID)}, checks=(no_rates,)
    )

    assert narrowed.ruled_out == (listing["settlement_options"][1]["option_id"],)
    assert narrowed.settlement_options == listing["settlement_options"][:1]
    assert narrowed.publication_clauses == listing["publication_clauses"][:2]


def test_a_mechanism_the_storefront_does_not_compose_is_ruled_out():
    narrowed = _narrow(_listing(), {ESCROW: _ready(ESCROW)})

    assert narrowed.settlement_options == []
    assert len(narrowed.ruled_out) == 2
    assert narrowed.remaining == 1


def test_unknown_mechanisms_are_those_only_a_dependency_stands_in_the_way_of():
    readiness = {
        ESCROW: _blocked(ESCROW, "reachability"),
        PAID: _blocked(PAID, "configuration"),
    }

    assert unknown_mechanisms([PAID, ESCROW, "fixture.absent.v1"], readiness) == [ESCROW]


def test_a_dispute_authority_is_found_at_any_depth():
    assert carries_dispute_authority({"lifecycle": {"a": [{"dispute": {"x": 1}}]}})
    assert not carries_dispute_authority({"lifecycle": {"dispute": None}})
    assert not carries_dispute_authority({"settlement": {"schema": ESCROW}})
