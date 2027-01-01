"""The buyer helper's term context takes what a seller's rate presets publish, and
selection and approval hold it to the rule system the buyer's entry states."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from market_core.schemas import SettlementOption, derive_settlement_option_id
from market_deal_lifecycle.configuration import (
    DisputeConfig, DisputeEntry, authorities_by_registry,
)
from market_deal_lifecycle.selection import AuthoritySelection
from market_deal_lifecycle.terms import TermContext, validate_terms
from market_settlement_runtime.buyer_terms import BuyerTermsPolicy

from market_arkhai_payments import MandatePolicyError, PaymentApproval, PaymentsAPIError
from market_arkhai_payments.buyer import approvable_terms
from market_arkhai_payments.fixtures import FakePaymentsClient, dispute_lifecycle, recurring_options

from payment_terms import BUYER, DISPUTE, OTHER, SERVICE, agreement, config
from rate_terms import rate_agreement, rate_data

REGISTRY = "https://registry.example"


def test_the_buyer_term_context_takes_the_spot_and_on_demand_options_a_seller_publishes():
    authority = DisputeEntry.model_validate({
        **dispute_lifecycle(OTHER)["adjudication"]["dispute"],
        "advertisement": {"mechanisms": ["arkhai.payments.v1"],
                          "minimum_dispute_window_seconds": 0, "minimum_case_hold_seconds": None},
    })
    plain = TermContext(
        mechanism="arkhai.payments.v1", has_adapter=True, compute=True,
        dispute_interfaces=frozenset({authority.interface}), authority=authority.requirements,
    )
    for option in recurring_options(authority, payee=OTHER).values():
        with pytest.raises(ValueError, match="stoppable part"):
            validate_terms(option["lifecycle"], plain)
        assert validate_terms(option["lifecycle"], approvable_terms(plain)) is not None
    with pytest.raises(ValueError):
        approvable_terms(replace(plain, mechanism="alkahest.v1"))


def _naming(raw: dict, rule_system: str | None) -> dict:
    """The accepted Agreement ``raw``, its option naming ``rule_system``."""
    option = raw["settlement"]
    if rule_system is not None:
        option["lifecycle"]["adjudication"]["rule_system"] = rule_system
    option["option_id"] = derive_settlement_option_id(
        **{key: value for key, value in option.items() if key != "option_id"}
    )
    return raw


def _policy(source: str, *, compute: bool) -> BuyerTermsPolicy:
    """A buyer stating ``mechanical-only``, in its own entry or by its registry's."""
    stated = DisputeEntry.model_validate({
        **dispute_lifecycle(DISPUTE)["adjudication"]["dispute"], "rule_system": "mechanical-only",
        "advertisement": {"mechanisms": ["arkhai.payments.v1"],
                          "minimum_dispute_window_seconds": 0, "minimum_case_hold_seconds": None},
    })
    local = source == "local"
    authorities = authorities_by_registry(
        DisputeConfig(entries=[stated] if local else [], use_registry_dispute_authorities=not local),
        {REGISTRY: [] if local else [stated]}, role="buyer", report=lambda _message: None,
    )
    return BuyerTermsPolicy(AuthoritySelection(authorities, contexts={
        "arkhai.payments.v1": approvable_terms(TermContext(
            mechanism="arkhai.payments.v1", has_adapter=True, compute=compute,
            dispute_interfaces=frozenset({"example.dispute.v1"}),
        )),
    }))


@pytest.mark.parametrize("kind", ["once", "recurring"])
@pytest.mark.parametrize("source", ["local", "registry"])
def test_selection_and_approval_hold_an_option_to_the_rule_system_the_entry_states(source, kind):
    policy = _policy(source, compute=kind == "recurring")

    def accepted(rule_system: str | None) -> dict:
        raw = agreement() if kind == "once" else rate_agreement(treatment="last_boundary")
        raw["settlement"]["lifecycle"]["delivery_deadline_seconds"] = 30
        return _naming(raw, rule_system)

    def select(raw: dict) -> int:
        return policy.rank(SettlementOption.model_validate(raw["settlement"]), registry_url=REGISTRY)

    def approve(raw: dict, registry_url: str | None = REGISTRY):
        return PaymentApproval(
            config(), BUYER, terms_policy=policy, registry_url=registry_url,
        ).check(json.dumps(raw), rate_data(raw).to_wire())

    same = accepted("mechanical-only")
    assert select(same) == 0
    assert approve(same)[1] == rate_data(same)
    for other, shown in (("arbiter-first", "arbiter-first"), (None, "the authority's default applies")):
        raw = accepted(other)
        with pytest.raises(ValueError, match=f"mechanical-only alone.*{shown}"):
            select(raw)
        with pytest.raises(MandatePolicyError, match=f"mechanical-only alone.*{shown}"):
            approve(raw)
        # An approval given no registry leaves the authority to selection.
        assert approve(raw, registry_url=None)[1] == rate_data(raw)


def test_only_a_payment_already_approved_is_resumed_under_another_rule_system():
    """The buyer's entry changed after the approval whose acknowledgement it lost."""
    raw = _naming(agreement(), "arbiter-first")
    data = rate_data(raw)
    payments = FakePaymentsClient(signer=SERVICE)
    approval = PaymentApproval(
        config(), BUYER, client_for_owner=payments,
        terms_policy=_policy("local", compute=False), registry_url=REGISTRY,
    )

    with pytest.raises(MandatePolicyError, match="mechanical-only alone"):
        approval.approve(json.dumps(raw), data.to_wire())
    assert payments.count("approve") == 0

    # Whether it is approved is unknown while the service does not answer for it.
    payments.read_error = (503, "unavailable")
    with pytest.raises(PaymentsAPIError):
        approval.approve(json.dumps(raw), data.to_wire())
    assert payments.count("approve") == 0

    payments.read_error = None
    PaymentApproval(config(), BUYER, client_for_owner=payments).approve(json.dumps(raw), data.to_wire())
    assert approval.approve(json.dumps(raw), data.to_wire()) == data.transaction_id
