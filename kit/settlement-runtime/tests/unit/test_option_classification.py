"""Each approved settlement option classified on its own: its mechanism, then the
publication door's per-option checks."""

from __future__ import annotations

import pytest
from market_core.schemas import RateValue, SettlementOption, SettlementPrice, derive_settlement_option_id
from market_deal_lifecycle.terms import (
    Adjudication, DisputeAuthority, EarlyTermination, Entitlement, LifecycleTerms, encode_terms,
)
from market_settlement_runtime.configuration import MechanismReadiness, ReadinessBlocker
from market_settlement_runtime.option_classification import (
    OptionStanding, classify_option, classify_options, mechanism_standing,
)
from market_settlement_runtime.rate_servicing import (
    TREATMENTS, RateServicing, RateServicingDeclaration, option_treatments,
)

RATED = "fixture.rate.v1"
ONCE = "fixture.once.v1"
# A fictional authority: the origin is a reserved name that resolves nowhere.
AUTHORITY = DisputeAuthority(
    interface="fixture.mediation.v1", origin="https://mediation.invalid",
    account="fixture-account", record_key="fixture-record", params={},
)


def _option(mechanism: str, *, rate: bool) -> SettlementOption:
    lifecycle = encode_terms(LifecycleTerms(
        adjudication=Adjudication(version=1, dispute=AUTHORITY, dispute_window_seconds=604800,
                                  case_hold_max_seconds=None),
        early_termination=EarlyTermination(
            version=1, settles_through="last_boundary",
            entitlements={"payer": Entitlement(notice_seconds=0, settles_through="started_period")},
        ),
        delivery_deadline_seconds=1200,
    ))
    price = SettlementPrice(asset="USD/6", rates=[RateValue(field="amount", per="hour", value=2500000)])
    settlement: dict = {"schema": mechanism}
    if rate:
        settlement |= {"period": "PT15M", "reserve_ahead_seconds": 1800}
    return SettlementOption(
        option_id=derive_settlement_option_id(price=price, settlement=settlement, lifecycle=lifecycle),
        price=price, settlement=settlement, lifecycle=lifecycle,
    )


def _blocker(kind: str, code: str = "blocked") -> ReadinessBlocker:
    return ReadinessBlocker(code=code, message=f"{kind} blocker", kind=kind)  # type: ignore[arg-type]


def _readiness(mechanism: str, *, configured=True, enabled=True, ready=True, blockers=()):
    return MechanismReadiness(
        mechanism=mechanism, configured=configured, enabled=enabled, ready=ready,
        blockers=tuple(blockers),
    )


@pytest.mark.parametrize(
    ("readiness", "standing"),
    [
        (None, OptionStanding.RULED_OUT),
        (_readiness(RATED, configured=False, enabled=False, ready=False), OptionStanding.RULED_OUT),
        (_readiness(RATED, enabled=False, ready=False), OptionStanding.RULED_OUT),
        (_readiness(RATED, ready=False, blockers=[_blocker("configuration")]), OptionStanding.RULED_OUT),
        (_readiness(RATED, ready=False), OptionStanding.RULED_OUT),
        (_readiness(RATED, ready=False, blockers=[_blocker("reachability")]), OptionStanding.UNKNOWN),
        (_readiness(RATED), OptionStanding.KEPT),
    ],
    ids=["not-composed", "not-configured", "not-enabled", "configuration-blocker",
         "unready-with-no-blocker", "reachability-only", "ready"],
)
def test_each_mechanism_state_has_its_standing(readiness, standing):
    assert mechanism_standing(readiness) is standing
    readiness_map = {} if readiness is None else {RATED: readiness}
    assert classify_option(_option(RATED, rate=False), readiness=readiness_map).standing is standing


def test_a_configuration_blocker_beside_a_reachability_one_rules_the_mechanism_out():
    readiness = _readiness(
        RATED, ready=False,
        blockers=[_blocker("reachability", "chain_unreachable"), _blocker("configuration", "no_key")],
    )

    classified = classify_option(_option(RATED, rate=False), readiness={RATED: readiness})

    assert classified.standing is OptionStanding.RULED_OUT
    assert classified.reason == "chain_unreachable,no_key"
    assert classified.mechanism == RATED


@pytest.mark.parametrize(
    "readiness",
    [_readiness(RATED), _readiness(RATED, ready=False, blockers=[_blocker("reachability")])],
    ids=["ready", "unknown"],
)
def test_a_rate_option_whose_treatment_is_no_longer_serviced_is_ruled_out(readiness):
    rated = _option(RATED, rate=True)
    once = _option(RATED, rate=False)
    treatments = option_treatments(rated)
    serviced = RateServicing({RATED: RateServicingDeclaration(RATED, frozenset(TREATMENTS))})
    withdrawn = RateServicing({
        RATED: RateServicingDeclaration(RATED, frozenset(TREATMENTS - treatments) or frozenset())
    })

    kept = classify_options(
        [rated, once], readiness={RATED: readiness}, checks=[serviced.require_option]
    )
    ruled = classify_options(
        [rated, once], readiness={RATED: readiness}, checks=[withdrawn.require_option]
    )

    mechanism = mechanism_standing(readiness)
    assert [item.standing for item in kept] == [mechanism, mechanism]
    assert [item.standing for item in ruled] == [OptionStanding.RULED_OUT, mechanism]
    assert "settlement_option_withdrawn_refetch" in (ruled[0].reason or "")
    assert ruled[0].option_id == rated.option_id


def test_each_option_is_judged_on_its_own():
    readiness = {
        RATED: _readiness(RATED, ready=False, blockers=[_blocker("reachability")]),
        ONCE: _readiness(ONCE, ready=False, blockers=[_blocker("configuration")]),
    }

    classified = classify_options(
        [_option(RATED, rate=False).model_dump(mode="json"), _option(ONCE, rate=False)],
        readiness=readiness,
    )

    assert [(item.mechanism, item.standing) for item in classified] == [
        (RATED, OptionStanding.UNKNOWN), (ONCE, OptionStanding.RULED_OUT),
    ]
