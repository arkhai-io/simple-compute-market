import base64
import json
import uuid
from types import SimpleNamespace

import pytest
from core_buyer.buyer_config import ResolvedBuyerIdentity
from market_alkahest.schemas import EscrowProposal
from market_arkhai_payments import (
    ARKHAI_PAYMENTS_CONFIG_KEY, ARKHAI_PAYMENTS_MECHANISM, MandatePolicyError, PaymentApproval,
    PaymentSettlementData,
)
from market_arkhai_payments.fixtures import FakePaymentsClient
from market_arkhai_payments.settlement_config import ArkhaiPaymentsConfig
from market_core.schemas import (
    Agreement, SettlementOption, SettlementSelection, derive_settlement_option_id,
)
from market_deal_lifecycle.configuration import (
    DisputeConfig, DisputeEntry, authorities_by_registry,
)
from dispute_terms import lifecycle, authority
from rich.console import Console

from arkhai_apicredits_buyer import buy_cli, settle_cli
from arkhai_apicredits_buyer.disputes import buyer_authority_selection
from arkhai_apicredits_buyer.payments import (
    payment_approval, payment_selection_for_listing, settle_api_credit_payment,
)
from arkhai_apicredits_buyer.settlement_composition import (
    accepted_listing_record,
    buyer_settlement_registry,
    resolve_buyer_settlement_policy,
)
from market_identity import Ed25519Signer


def test_payments_only_registry_resolution_does_not_resolve_wallet(monkeypatch) -> None:
    """A wallet-free buyer is never asked for an EVM wallet."""
    monkeypatch.setattr(
        "arkhai_apicredits_buyer.settlement_stages.resolve_buyer_wallet",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("payments-only policy resolved wallet")
        ),
    )
    payments = {
        "enabled": True,
        "service_url": "https://payments.example",
        "service_identity": Ed25519Signer(bytes(range(32))).identity.model_dump(mode="json"),
        "fee_bps": 250,
        "api_key_env": "ARKHAI_PAYMENTS_API_KEY",
    }

    policy = resolve_buyer_settlement_policy(
        {
            "Settlement": {
                "schema_version": 1,
                "priority": ["arkhai.payments.v1"],
                "arkhai_payments": payments,
            }
        }
    )

    assert [item.mechanism_id for item in policy.ordered_registrations()] == [
        "arkhai.payments.v1"
    ]


_DEMANDS = [{
    "chain_name": "anvil", "arbiter": "0x" + "cc" * 20,
    "demand_data": {"recipient": "0x" + "dd" * 20},
}]


def test_an_escrow_proposal_records_its_listings_release_conditions() -> None:
    proposal = EscrowProposal(
        chain_name="anvil", escrow_address="0x" + "aa" * 20,
        literal_fields={"token": "0x" + "bb" * 20}, expiration_unix=1_800_000_000,
    )

    assert accepted_listing_record({"demands": _DEMANDS}, proposal) == {
        "release_conditions": _DEMANDS
    }


def test_a_payment_selection_records_nothing_about_its_listing() -> None:
    selection = SettlementSelection(
        option_id="a" * 64,
        settlement={"schema": ARKHAI_PAYMENTS_MECHANISM},
        expiration_unix=1_800_000_000,
    )

    assert accepted_listing_record({"demands": _DEMANDS}, selection) == {}


def test_buyer_registry_installs_alkahest_and_payments() -> None:
    assert {
        item.mechanism_id for item in buyer_settlement_registry().registrations
    } == {
        "alkahest.v1",
        "arkhai.payments.v1",
    }


def test_payment_selection_attaches_buyer_account_without_alkahest_resources() -> None:
    account = "00000000-0000-4000-8000-000000000011"
    terms = lifecycle()
    settlement = {"schema": ARKHAI_PAYMENTS_MECHANISM, "payee_account": account}
    option_id = derive_settlement_option_id(price={"asset": "USD/2", "rates": []}, settlement=settlement, lifecycle=terms)
    offered = SettlementOption(option_id=option_id, price={"asset": "USD/2", "rates": []},
                               settlement=settlement, lifecycle=terms).model_dump(mode="json")

    class Config:
        def mechanism_config(self, key):
            assert key == ARKHAI_PAYMENTS_CONFIG_KEY
            return SimpleNamespace(enabled=True)

    class Policy:
        config = Config()
        public_context = {"dispute_authorities_by_registry": {"": (authority(),)}}

        def compatible_options(self, advertised, *, listing):
            assert listing["settlement_options"] == list(advertised)
            assert tuple(advertised) == (offered,)
            registration = SimpleNamespace(mechanism_id=ARKHAI_PAYMENTS_MECHANISM)
            option = SimpleNamespace(
                settlement_schema=ARKHAI_PAYMENTS_MECHANISM, option_id=option_id
            )
            return ((registration, option),)

    selection = payment_selection_for_listing(
        Policy(),
        {"settlement_options": [offered]},
        expiration_unix=1_800_000_000,
        payer_account=account,
        prefer_payment=True,
    )

    assert selection is not None
    assert selection.settlement_schema == ARKHAI_PAYMENTS_MECHANISM
    assert selection.option_id == option_id
    assert selection.settlement_params == {"payer_account": account}


REGISTRY = "https://registry.example"
# Development accounts and keys, never used on a public network.
ACCOUNT = "11111111-1111-4111-8111-111111111111"
BUYER = Ed25519Signer(bytes([1]) * 32)
SELLER = Ed25519Signer(bytes([2]) * 32)


def _option(rule_system: str | None) -> SettlementOption:
    terms = lifecycle()
    if rule_system is not None:
        terms["adjudication"]["rule_system"] = rule_system
    body = {
        "price": {"asset": "USD/2", "rates": []},
        "settlement": {"schema": ARKHAI_PAYMENTS_MECHANISM, "window": "P7D", "deposit_agreement": False,
                       "payee_account": "22222222-2222-4222-8222-222222222222"},
        "lifecycle": terms,
    }
    return SettlementOption(option_id=derive_settlement_option_id(**body), **body)


def _accepted(option: SettlementOption, config: ArkhaiPaymentsConfig) -> tuple[bytes, dict]:
    """An Agreement on ``option`` and the mandate its seller derives for it."""
    agreement = Agreement.model_validate({
        "negotiation_id": "deal", "listing_id": "listing", "listing_hash": "a" * 64,
        "buyer": BUYER.identity.model_dump(mode="json"), "seller": SELLER.identity.model_dump(mode="json"),
        "settlement": option, "settlement_params": {"payer_account": ACCOUNT},
        "amount": 100, "asset": "USD/2", "duration_seconds": 3600,
        "accepted_at": "2027-01-15T08:00:00Z", "start_utc": "2027-01-15T08:00:00Z",
        "provision_terms": {"kind": "example.v1", "version": 1, "payload": {}},
    }).model_dump(mode="json", exclude_none=True)
    return json.dumps(agreement).encode(), PaymentSettlementData.for_agreement(agreement, config).to_wire()


@pytest.mark.parametrize("source", ["local", "registry"])
def test_selection_and_approval_refuse_an_option_outside_the_entrys_rule_system(source) -> None:
    stated = DisputeEntry.model_validate(
        authority().model_dump(mode="json", exclude_unset=True) | {"rule_system": "mechanical-only"}
    )
    local = source == "local"
    authorities = authorities_by_registry(
        DisputeConfig(entries=[stated] if local else [], use_registry_dispute_authorities=not local),
        {REGISTRY: [] if local else [stated]}, role="buyer", report=lambda _message: None,
    )
    config = ArkhaiPaymentsConfig(
        enabled=True, service_url="http://127.0.0.1:9", fee_bps=250, development_auth=True,
        service_identity=Ed25519Signer(bytes([7]) * 32).identity,
    )
    approval = payment_approval(config, ACCOUNT, authorities=authorities, registry_url=REGISTRY)

    def select(option: SettlementOption) -> int:
        return buyer_authority_selection(authorities).rank(
            option.settlement_schema, option.lifecycle, registry_url=REGISTRY,
        )

    same = _option("mechanical-only")
    assert select(same) == 0
    approval.check(*_accepted(same, config))

    for option, named in (
        (_option("arbiter-first"), "arbiter-first"), (_option(None), "the authority's default applies"),
    ):
        with pytest.raises(ValueError) as unselected:
            select(option)
        assert "mechanical-only alone" in str(unselected.value) and named in str(unselected.value)
        with pytest.raises(MandatePolicyError) as refused:
            approval.check(*_accepted(option, config))
        assert str(refused.value) == str(unselected.value)


@pytest.mark.parametrize("rule_system, shown", [
    ("mechanical-only", "mechanical-only"),
    (None, "none named; the authority's default applies"),
])
def test_both_payment_displays_show_the_options_rule_system(rule_system, shown) -> None:
    option = _option(rule_system)
    agreement = json.loads(_accepted(option, ArkhaiPaymentsConfig(enabled=True, fee_bps=250))[0])
    deal = SimpleNamespace(
        seller_url="http://seller", negotiation_id="deal", agreed_amount=100, agreement=agreement,
    )
    console = Console(record=True, width=120)

    console.print(buy_cli.payment_panel(transaction_id="tx_1", listing={}, option=option, quantity=1))
    console.print(settle_cli.payment_header("run-1", deal))

    rows = [line for line in console.export_text().splitlines() if "Rule system" in line]
    assert len(rows) == 2 and all(shown in row for row in rows)


class _Approved(Exception):
    """Raised by a settlement's observer to end it once its payment is approved."""


def test_a_settlement_is_refused_under_another_rule_system_unless_already_approved(
    monkeypatch, tmp_path,
) -> None:
    """The buyer's own ``buyer.toml`` states another rule system than the accepted option."""
    service = Ed25519Signer(bytes([7]) * 32)
    entry = authority()
    (tmp_path / "arkhai").mkdir()
    (tmp_path / "arkhai" / "buyer.toml").write_text(
        "[Settlement]\nschema_version = 1\n"
        f'priority = ["{ARKHAI_PAYMENTS_MECHANISM}"]\n'
        "[Settlement.arkhai_payments]\nenabled = true\n"
        'service_url = "http://127.0.0.1:9"\nfee_bps = 250\ndevelopment_auth = true\n'
        f'service_identity = {{scheme = "ed25519", identifier = "{service.identity.identifier}"}}\n'
        "[[Dispute]]\n"
        f'interface = "{entry.interface}"\norigin = "{entry.origin}"\n'
        f'account = "{entry.account}"\nrecord_key = "{entry.record_key}"\n'
        'params = {}\nrule_system = "mechanical-only"\n'
        "[Dispute.advertisement]\n"
        f'mechanisms = ["{ARKHAI_PAYMENTS_MECHANISM}"]\nminimum_dispute_window_seconds = 0\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    settlement = resolve_buyer_settlement_policy().config
    config = settlement.mechanism_config(ARKHAI_PAYMENTS_CONFIG_KEY)
    option = _option("arbiter-first")
    raw, data = _accepted(option, config)
    payments = FakePaymentsClient(signer=service)

    def observe(event: str, _fields: dict) -> None:
        if event == "payment_approved":
            raise _Approved

    def settle() -> None:
        settle_api_credit_payment(
            seller_url="http://127.0.0.1:9", negotiation_id="deal", buy_config=None,
            listing={"listing_id": "listing", "source_registry_url": REGISTRY,
                     "settlement_options": [option.model_dump(mode="json", exclude_none=True)]},
            buyer=ResolvedBuyerIdentity(
                profile_id=uuid.UUID(int=1), principal=BUYER.identity, signer=BUYER, source="recovery",
            ),
            settlement_config=settlement, payer_account=ACCOUNT, agreement=json.loads(raw),
            agreement_bytes=base64.b64encode(raw).decode(), settlement_data=data,
            settlement_selection=SettlementSelection(
                option_id=option.option_id, expiration_unix=1_900_000_000,
                settlement={"schema": ARKHAI_PAYMENTS_MECHANISM, "payer_account": ACCOUNT},
            ),
            poll_interval=1, total_timeout=1, on_event=observe, client_for_owner=payments,
        )

    with pytest.raises(MandatePolicyError, match="mechanical-only alone, and the option names arbiter-first"):
        settle()
    assert payments.count("approve") == 0

    PaymentApproval(config, ACCOUNT, client_for_owner=payments).approve(raw, data)
    with pytest.raises(_Approved):
        settle()
