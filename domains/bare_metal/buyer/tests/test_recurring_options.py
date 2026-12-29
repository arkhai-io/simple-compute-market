"""The bare-metal buyer takes the spot and on-demand options a seller publishes, and
holds an option to the rule system its authority's entry states."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from market_arkhai_mediation.contract import INTERFACE as MEDIATION_INTERFACE
from market_arkhai_payments import MandatePolicyError, PaymentSettlementData
from market_arkhai_payments.fixtures import dispute_lifecycle, recurring_options
from market_arkhai_payments.settlement_config import ArkhaiPaymentsConfig
from market_core.schemas import Agreement, SettlementOption
from market_deal_lifecycle.configuration import (
    DisputeConfig,
    DisputeEntry,
    authorities_by_registry,
)
from market_identity import Ed25519Signer
from market_settlement_runtime.rate_servicing import RateServicing, RateServicingDeclaration

from arkhai_bare_metal_buyer.cli import payment_approval
from arkhai_bare_metal_buyer.settlement_composition import (
    buyer_lifecycle_disclosure,
    buyer_terms_policy,
    validate_authority,
)


@pytest.mark.parametrize("kind", ["spot", "on-demand"])
def test_a_recurring_option_a_seller_publishes_passes_the_buyers_authority_check(kind):
    # Development accounts, never used on a public network.
    authority = DisputeEntry.model_validate({
        **dispute_lifecycle("33333333-3333-4333-8333-333333333333")["adjudication"]["dispute"],
        "interface": MEDIATION_INTERFACE,
        "advertisement": {"mechanisms": ["arkhai.payments.v1"],
                          "minimum_dispute_window_seconds": 0, "minimum_case_hold_seconds": None},
    })
    option = SettlementOption.model_validate(recurring_options(
        authority, payee="22222222-2222-4222-8222-222222222222",
    )[kind])
    config = SimpleNamespace(
        registry_url="https://registry.example",
        dispute_authorities_by_registry={"https://registry.example": (authority,)},
    )

    validate_authority(option, config)

    rows = dict(buyer_lifecycle_disclosure(option))
    assert rows["Seller stop"].startswith(
        "Entitled with 120 seconds' notice" if kind == "spot" else "No entitled payment stop"
    )
    assert rows["Rule system"] == "none named; the authority's default applies"


MECHANISM = "arkhai.payments.v1"
REGISTRY = "https://registry.example"
# Development accounts, never used on a public network.
PAYER = "11111111-1111-4111-8111-111111111111"
PAYEE = "22222222-2222-4222-8222-222222222222"
#: Public development payments terms; nothing listens at the address.
PAYMENTS = ArkhaiPaymentsConfig(
    enabled=True, service_url="http://127.0.0.1:9", fee_bps=250, development_auth=True,
    service_identity=Ed25519Signer(bytes([7]) * 32).identity,
)


def _entry(**named: str) -> DisputeEntry:
    return DisputeEntry.model_validate({
        **dispute_lifecycle("33333333-3333-4333-8333-333333333333")["adjudication"]["dispute"],
        "interface": MEDIATION_INTERFACE, **named,
        "advertisement": {"mechanisms": [MECHANISM], "minimum_dispute_window_seconds": 0,
                          "minimum_case_hold_seconds": None},
    })


def _accepted(option: SettlementOption) -> tuple[bytes, dict]:
    """An Agreement on ``option`` and the mandate its seller derives for it."""
    parties = [Ed25519Signer(bytes([seed]) * 32).identity.model_dump(mode="json") for seed in (1, 2)]
    agreement = Agreement.model_validate({
        "negotiation_id": "rule-system-deal", "listing_id": "listing", "listing_hash": "a" * 64,
        "buyer": parties[0], "seller": parties[1], "settlement": option,
        "settlement_params": {"payer_account": PAYER},
        # One 15-minute period at the option's 60 USD/2 an hour.
        "amount": 1500, "asset": "USD/2", "duration_seconds": 3600,
        "accepted_at": "2027-01-15T08:00:00Z", "start_utc": "2027-01-15T08:00:00Z",
        "provision_terms": {"kind": "example.v1", "version": 1, "payload": {}},
    }).model_dump(mode="json", exclude_none=True)
    servicing = RateServicing({MECHANISM: RateServicingDeclaration(
        MECHANISM, frozenset({"charged", "returned"}),
    )})
    data = PaymentSettlementData.for_agreement(agreement, PAYMENTS, rate_servicing=servicing)
    return json.dumps(agreement).encode(), data.to_wire()


@pytest.mark.parametrize("source", ["local", "registry"])
def test_selection_and_approval_refuse_an_option_outside_the_entrys_rule_system(source):
    stated, local = _entry(rule_system="mechanical-only"), source == "local"
    config = SimpleNamespace(
        registry_url=REGISTRY, arkhai_payments=PAYMENTS, payer_account=PAYER,
        dispute_authorities_by_registry=authorities_by_registry(
            DisputeConfig(entries=[stated] if local else [], use_registry_dispute_authorities=not local),
            {REGISTRY: [] if local else [stated]}, role="buyer", report=lambda _message: None,
        ),
    )
    approval = payment_approval(config, terms_policy=buyer_terms_policy(config))

    def offered(**named: str) -> SettlementOption:
        return SettlementOption.model_validate(
            recurring_options(_entry(**named), payee=PAYEE)["on-demand"]
        )

    same = offered(rule_system="mechanical-only")
    validate_authority(same, config)
    approval.check(*_accepted(same))
    assert dict(buyer_lifecycle_disclosure(same))["Rule system"] == "mechanical-only"

    for option, named in (
        (offered(rule_system="arbiter-first"), "arbiter-first"),
        (offered(), "the authority's default applies"),
    ):
        with pytest.raises(ValueError) as unselected:
            validate_authority(option, config)
        assert "mechanical-only" in str(unselected.value) and named in str(unselected.value)
        with pytest.raises(MandatePolicyError) as refused:
            approval.check(*_accepted(option))
        assert str(refused.value) == str(unselected.value)
