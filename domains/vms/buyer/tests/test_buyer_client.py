"""Unit tests for the buyer-as-client negotiation library.

Mocks the HTTP transport and verifies that the negotiation loop:
- handles the seller's immediate-accept short-circuit on round 0
- propagates seller-initiated exits
- terminates after max_rounds
- signs every request with a timestamp + EIP-191 signature

The pure decision logic lives in ``bisection_middleware`` / ``rl_middleware``
and is exercised in kit/policy/tests/unit/test_negotiation_strategy.py —
this file just covers the HTTP loop wrapping the chain.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

import pytest


from market_policy import negotiation_middleware
from market_policy.negotiation_middleware import (
    NegotiationContext,
    NegotiationRound,
    load_negotiation_chain,
    run_negotiation_chain,
)
from market_policy.scalar_policies import parse_wire_amount

from market_core.schemas import (
    EscrowProposal,
    RateValue,
    SettlementOption,
    SettlementSelection,
    derive_settlement_option_id,
)
from market_identity import principal_text
from arkhai_vms_buyer.buyer_client import (
    NegotiationOutcome,
    _rl_policy_settings,
    load_buyer_chain,
    negotiate_with_seller,
)
from arkhai_vms_negotiation.rl.settings import (
    DEFAULT_BUYER_MODEL_PATH,
    RL_DIRECTORY,
    RlPolicySettings,
)
from arkhai_vms import VmProvisionTerms, make_vm_provision_terms
from identity_helpers import (
    BUYER_SIGNER,
    alkahest_option,
    seller_principals,
    signed_response_headers,
)
from market_core.schemas import (
    Agreement,
    EscrowProposal,
    RateValue,
    SettlementOption,
    SettlementSelection,
    derive_settlement_option_id,
)
from market_policy.negotiation_middleware import NegotiationDecision, load_negotiation_chain

from arkhai_vms_buyer.buyer_client import NegotiationOutcome, ResumeState, negotiate_with_seller


# Canonical provision / escrow proposals used by every negotiate test —
# kept here so individual tests don't need to repeat the boilerplate.
def _provision(duration_seconds: int = 3600) -> VmProvisionTerms:
    return make_vm_provision_terms(
        duration_seconds=duration_seconds,
        ssh_public_key="ssh-rsa AAAA",
    )


def _escrow_proposal() -> EscrowProposal:
    return EscrowProposal(
        chain_name="anvil",
        escrow_address="0x" + "cd" * 20,
        fields={"token": "0x" + "ab" * 20},
        expiration_unix=1_800_000_000,
    )


def _seller_proposal(amount: int) -> dict:
    """Mirror of ``_escrow_proposal`` with ``fields["amount"]`` set.

    The buyer's chain default includes ``buyer_escrow_shape_guard`` which
    vetoes if the seller's response diverges from the buyer's pinned
    shape on any non-amount field. Tests use this helper for realistic
    counter / accept echoes.
    """
    return {
        "chain_name": "anvil",
        "escrow_address": "0x" + "cd" * 20,
        "fields": {"amount": int(amount), "token": "0x" + "ab" * 20},
        "expiration_unix": 1_800_000_000,
    }


def _example_option() -> SettlementOption:
    seller = seller_principals().identities[0]
    rates = [RateValue(field="amount", per="hour", value=50)]
    params = {
        "condition": {"kind": "vm_delivery"},
        "claimant_principal": seller.model_dump(mode="json"),
    }
    return SettlementOption(
        option_id=derive_settlement_option_id(
            price={"asset": "usd", "rates": rates},
            settlement={"schema": "alkahest.v1", **(params or {})},
        ),
        price={"asset": "usd", "rates": rates},
        settlement={"schema": "alkahest.v1", **(params or {})},
    )


def _example_accept_reply(
    *,
    negotiation_id: str,
    selection: SettlementSelection,
    option: SettlementOption,
    amount: int,
) -> dict:
    buyer = BUYER_SIGNER.identity
    seller = seller_principals().identities[0]
    params = dict(option.settlement_params)
    params["payer_principal"] = buyer.model_dump(mode="json")
    params["claimant_principal"] = seller.model_dump(mode="json")
    agreement = Agreement(
        negotiation_id=negotiation_id,
        listing_id="seller-1",
        listing_hash="0" * 64,
        buyer=buyer.model_dump(mode="json"),
        seller=seller.model_dump(mode="json"),
        settlement=option,
        amount=amount,
        asset=option.price_asset,
        duration_seconds=3600,
        start_utc="2025-01-01T00:00:00Z",
        provision_terms=_provision().model_dump(mode="json"),
        accepted_at="2025-01-01T00:00:00Z",
    )
    return {
        "negotiation_id": negotiation_id,
        "action": "accept",
        "buyer_principal": buyer.model_dump(mode="json"),
        "seller_principal": seller.model_dump(mode="json"),
        "proposal": {
            "settlement_selection": selection.model_dump(mode="json"),
            "fields": {"amount": amount},
        },
        "settlement_selection": selection.model_dump(mode="json"),
        "accepted_escrow_proposal": _escrow_proposal().model_dump(mode="json"),
        "settlement_plan": {
            "buyer_principal": buyer.model_dump(mode="json"),
            "seller_principal": seller.model_dump(mode="json"),
            "obligations": [
                {
                    "payer": "buyer",
                    "claimant": "seller",
                    "payer_principal": buyer.model_dump(mode="json"),
                    "claimant_principal": seller.model_dump(mode="json"),
                    "amount": amount,
                    "asset": option.price_asset,
                    "expiration_unix": selection.expiration_unix,
                    "conditions": [dict(option.settlement_params["condition"])],
                    "mechanism": option.settlement_schema,
                    "params": params,
                }
            ],
            "service_terms": {},
        },
        "agreement": agreement.model_dump(mode="json", exclude_none=True),
        "agreement_bytes": base64.b64encode(
            agreement.model_dump_json(exclude_none=True).encode("utf-8")
        ).decode("ascii"),
    }


# ---------------------------------------------------------------------------
# negotiate_with_seller — integration through mocked HTTP
# ---------------------------------------------------------------------------


@dataclass
class _MockResponse:
    status: int
    text: str
    headers: dict[str, str] | None = None

    def read(self):
        return self.text.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


def _with_round_zero_provision(req, body):
    if (
        req.full_url.endswith("/api/v1/negotiate/new")
        and body.get("action") in {"counter", "accept"}
        and "accepted_provision_terms" not in body
    ):
        return {
            **body,
            "accepted_provision_terms": _provision().model_dump(mode="json"),
        }
    return body


def _with_accepted_agreement(req, body):
    if body.get("action") != "accept" or body.get("agreement") is not None:
        return body
    request_body = json.loads(req.data.decode("utf-8")) if req.data else {}
    negotiation_id = body.get("negotiation_id") or req.full_url.rstrip("/").rsplit("/", 1)[-1]
    listing_id = request_body.get("listing_id") or "seller-1"
    proposal = body.get("proposal")
    fields = proposal.get("fields") if isinstance(proposal, dict) else None
    amount = int(fields.get("amount", 0)) if isinstance(fields, dict) else 0
    provision_terms = body.get("accepted_provision_terms") or request_body.get("provision_terms") or _provision().model_dump(mode="json")
    payload = provision_terms.get("payload", {}) if isinstance(provision_terms, dict) else {}
    duration_seconds = payload.get("duration_seconds", 3600) if isinstance(payload, dict) else 3600
    start_utc = payload.get("start_utc") if isinstance(payload, dict) else None
    accepted_at = "2025-01-01T00:00:00Z"
    if not isinstance(start_utc, str) or start_utc.strip().lower() in {"", "now"}:
        start_utc = accepted_at
    selection = body.get("settlement_selection")
    if not isinstance(selection, dict) and isinstance(proposal, dict):
        selection = proposal.get("settlement_selection")
    settlement = None
    if isinstance(selection, dict):
        selected = SettlementSelection.model_validate(selection)
        option = _example_option()
        if (
            selected.option_id == option.option_id
            and selected.settlement_schema == option.settlement_schema
        ):
            settlement = option
    if settlement is None:
        settlement = alkahest_option()
    body = dict(body)
    body.setdefault("accepted_escrow_proposal", _escrow_proposal().model_dump(mode="json"))
    buyer = BUYER_SIGNER.identity
    seller = seller_principals().identities[0]
    asset = (
        settlement.price_asset
        if settlement is not None
        else (fields.get("token") if isinstance(fields, dict) else None)
    )
    agreement = Agreement(
        negotiation_id=negotiation_id,
        listing_id=listing_id,
        listing_hash="0" * 64,
        buyer=buyer.model_dump(mode="json"),
        seller=seller.model_dump(mode="json"),
        settlement=settlement,
        amount=amount,
        asset=asset,
        duration_seconds=int(duration_seconds),
        start_utc=start_utc,
        provision_terms=provision_terms,
        accepted_at=accepted_at,
    )
    return {
        **body,
        "buyer_principal": buyer.model_dump(mode="json"),
        "seller_principal": seller.model_dump(mode="json"),
        "agreement": agreement.model_dump(mode="json", exclude_none=True),
        "agreement_bytes": base64.b64encode(
            agreement.model_dump_json(exclude_none=True).encode("utf-8")
        ).decode("ascii"),
    }


def _signed_mock_response(req, body):
    body = _with_round_zero_provision(req, body)
    body = _with_accepted_agreement(req, body)
    return _MockResponse(
        status=200,
        text=json.dumps(body),
        headers=signed_response_headers(req, body),
    )


def _urlopen_fake(responses):
    """Return a urlopen replacement that yields the given responses in order."""
    it = iter(responses)

    def _fn(req, timeout=None):
        body = next(it)
        body = _with_round_zero_provision(req, body)
        body = _with_accepted_agreement(req, body)
        return _MockResponse(
            status=200,
            text=json.dumps(body),
            headers=signed_response_headers(req, body),
        )

    return _fn


_BUYER_PK = "0x" + "11" * 32
_BUYER_ADDR = "0x" + "cc" * 20


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_round_0_seller_accepts_immediately(mock_urlopen):
    mock_urlopen.side_effect = _urlopen_fake(
        [
            {
                "negotiation_id": "neg-1",
                "action": "accept",
                "proposal": _seller_proposal(50),
            },
        ]
    )
    outcome = negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=50,
        max_price=100,
        provision_terms=_provision(3600),
        escrow_proposal=_escrow_proposal(),
    )
    assert outcome.status == "agreed"
    assert outcome.agreed_amount == 50
    assert outcome.rounds == 0
    assert outcome.negotiation_id == "neg-1"


@pytest.mark.parametrize("listing", [None, {"listing_id": "seller-1", "max_duration_seconds": 7200}],
                         ids=["without-a-listing", "with-a-listing"])
@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_the_accepted_disclosure_names_the_run_s_waivers(mock_urlopen, listing, capsys):
    mock_urlopen.side_effect = _urlopen_fake(
        [{"negotiation_id": "neg-1", "action": "accept", "proposal": _seller_proposal(50)}]
    )
    outcome = negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=50,
        max_price=100,
        provision_terms=_provision(3600),
        escrow_proposal=_escrow_proposal(),
        listing=listing,
        waivers=frozenset({"no_penalty"}),
    )

    assert outcome.status == "agreed"
    shown = capsys.readouterr().err
    assert "Accepted Agreement" in shown
    assert "Waivers in force: --allow-no-penalty" in shown


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_round_0_example_selection_is_pinned_and_returned(mock_urlopen):
    seen_body = {}
    option = _example_option()
    selection = SettlementSelection(
        option_id=option.option_id,
        settlement={"schema": option.settlement_schema},
        expiration_unix=1_800_000_000,
    )

    def _capture(req, timeout=None):
        seen_body.update(json.loads(req.data.decode("utf-8")))
        return _signed_mock_response(
            req,
            _example_accept_reply(
                negotiation_id="neg-hosted",
                selection=selection,
                option=option,
                amount=50,
            ),
        )

    mock_urlopen.side_effect = _capture
    outcome = negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=50,
        max_price=100,
        provision_terms=_provision(3600),
        settlement_selection=selection,
        policy_params={"_selected_settlement_option": option.model_dump(mode="json")},
        validate_acceptance=None,  # This synthetic option exercises core's selection pin, not an escrow codec.
    )

    assert seen_body["proposal"]["settlement_selection"] == selection.model_dump()
    assert outcome.settlement_selection == selection
    assert outcome.settlement_plan is not None
    assert outcome.settlement_plan.obligations[0].mechanism == "alkahest.v1"


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_round_0_delegates_domain_plan_semantics_after_universal_checks(
    mock_urlopen,
):
    base = _example_option()
    params = {**base.settlement_params, "domain_binding": {"resource": "resource-1"}}
    option = SettlementOption(
        option_id=derive_settlement_option_id(
            price={"asset": base.price_asset, "rates": base.price_rates},
            settlement={"schema": base.settlement_schema, **(params or {})},
        ),
        price={"asset": base.price_asset, "rates": base.price_rates},
        settlement={"schema": base.settlement_schema, **(params or {})},
    )
    selection = SettlementSelection(
        option_id=option.option_id,
        settlement={"schema": option.settlement_schema},
        expiration_unix=1_800_000_000,
    )
    reply = _example_accept_reply(
        negotiation_id="neg-domain",
        selection=selection,
        option=option,
        amount=50,
    )
    reply["settlement_plan"]["obligations"][0]["params"].pop("domain_binding")
    reply["settlement_plan"]["service_terms"] = {
        "domain.v1": {"resource": "resource-1"}
    }
    mock_urlopen.side_effect = _urlopen_fake([reply])
    validated = []

    outcome = negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=50,
        max_price=100,
        provision_terms=_provision(3600),
        settlement_selection=selection,
        policy_params={"_selected_settlement_option": option.model_dump(mode="json")},
        validate_advertised_plan=lambda plan: validated.append(plan),
        validate_acceptance=None,  # Domain-owned validation is the injected plan hook above.
    )

    assert outcome.status == "agreed"
    assert validated == [outcome.settlement_plan]


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_a_purchase_holds_the_signed_horizon_to_the_listing_it_negotiated(mock_urlopen):
    mock_urlopen.side_effect = _urlopen_fake(
        [{"negotiation_id": "neg-1", "action": "accept", "proposal": _seller_proposal(50)}]
    )
    with pytest.raises(RuntimeError, match="accepted horizon refused: .*bound of 1800"):
        negotiate_with_seller(
            seller_url="http://seller:8001",
            principal=BUYER_SIGNER.identity,
            signer=BUYER_SIGNER,
            resolve_seller_principals=seller_principals,
            listing_id="seller-1",
            initial_price=50,
            max_price=100,
            provision_terms=_provision(3600),
            escrow_proposal=_escrow_proposal(),
            listing={"listing_id": "seller-1", "max_duration_seconds": 1800},
        )


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_a_resumed_purchase_holds_the_horizon_to_the_terms_it_opened_with(mock_urlopen):
    # The seller signs the default 3600-second terms; the run opened with 7200.
    mock_urlopen.side_effect = _urlopen_fake(
        [{"negotiation_id": "neg-1", "action": "accept", "proposal": _seller_proposal(50)}]
    )

    def accept(_history, context):
        return NegotiationDecision(action="accept", proposal=_seller_proposal(50)), context

    with pytest.raises(RuntimeError, match="differs from the requested 7200"):
        negotiate_with_seller(
            seller_url="http://seller:8001",
            principal=BUYER_SIGNER.identity,
            signer=BUYER_SIGNER,
            resolve_seller_principals=seller_principals,
            listing_id="seller-1",
            initial_price=0,
            max_price=100,
            chain=[accept],
            resume=ResumeState(
                negotiation_id="neg-1", transcript=[], last_seller_proposal=_seller_proposal(50),
                rounds_completed=1, accepted_provision_terms=_provision(7200).model_dump(mode="json"),
            ),
            listing={"listing_id": "seller-1", "max_duration_seconds": 7200},
        )


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_round_0_rejects_signed_seller_selection_substitution(mock_urlopen):
    option = _example_option()
    selection = SettlementSelection(
        option_id=option.option_id,
        settlement={"schema": option.settlement_schema},
        expiration_unix=1_800_000_000,
    )
    substituted = selection.model_copy(update={"option_id": "f" * 64})
    reply = _example_accept_reply(
        negotiation_id="neg-substituted",
        selection=substituted,
        option=option,
        amount=50,
    )
    mock_urlopen.side_effect = _urlopen_fake([reply])

    with pytest.raises(RuntimeError, match="settlement_selection differs"):
        negotiate_with_seller(
            seller_url="http://seller:8001",
            principal=BUYER_SIGNER.identity,
            signer=BUYER_SIGNER,
            resolve_seller_principals=seller_principals,
            listing_id="seller-1",
            initial_price=50,
            max_price=100,
            provision_terms=_provision(3600),
            settlement_selection=selection,
            policy_params={
                "_selected_settlement_option": option.model_dump(mode="json")
            },
        )


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_later_accept_rejects_plan_amount_substitution_before_observer(mock_urlopen):
    option = _example_option()
    selection = SettlementSelection(
        option_id=option.option_id,
        settlement={"schema": option.settlement_schema},
        expiration_unix=1_800_000_000,
    )
    final_reply = _example_accept_reply(
        negotiation_id="neg-later",
        selection=selection,
        option=option,
        amount=90,
    )
    final_reply["settlement_plan"]["obligations"][0]["amount"] = 91
    mock_urlopen.side_effect = _urlopen_fake(
        [
            {
                **_example_accept_reply(
                    negotiation_id="neg-later",
                    selection=selection,
                    option=option,
                    amount=90,
                ),
                "action": "counter",
            },
            final_reply,
        ]
    )
    observed = []

    with pytest.raises(RuntimeError, match="negotiated amount"):
        negotiate_with_seller(
            seller_url="http://seller:8001",
            principal=BUYER_SIGNER.identity,
            signer=BUYER_SIGNER,
            resolve_seller_principals=seller_principals,
            listing_id="seller-1",
            initial_price=50,
            max_price=100,
            provision_terms=_provision(3600),
            settlement_selection=selection,
            on_round=lambda *args: observed.append(args),
            policy_params={
                "_selected_settlement_option": option.model_dump(mode="json")
            },
        )

    assert len(observed) == 1


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_round_0_request_preserves_literal_fields(mock_urlopen):
    seen_body = {}

    def _capture(req, timeout=None):
        seen_body.update(json.loads(req.data.decode("utf-8")))
        return _signed_mock_response(
            req,
            {
                "negotiation_id": "neg-1",
                "action": "accept",
                "proposal": _seller_proposal(50),
            },
        )

    mock_urlopen.side_effect = _capture
    token = "0x" + "ef" * 20
    negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=50,
        max_price=100,
        provision_terms=_provision(3600),
        escrow_proposal=EscrowProposal(
            chain_name="anvil",
            escrow_address="0x" + "cd" * 20,
            fields={},
            literal_fields={"token": token},
            rates=[{"field": "amount", "per": "hour", "value": "50"}],
            expiration_unix=1_800_000_000,
        ),
    )

    proposal = seen_body["proposal"]
    # Read back through the production reader rather than restating the
    # encoding. The amount travels as a decimal-digit string -- canonical JSON
    # has no number form above 2^53-1 -- so an assertion spelling the literal
    # `50` was asserting the wire convention, not this test's subject, and
    # would have to be edited again the next time that convention moved. What
    # this test is actually about is that round 0 carries the arithmetic the
    # caller asked for, alongside untouched literal fields.
    assert set(proposal["fields"]) == {"amount"}
    assert parse_wire_amount(proposal["fields"]["amount"]) == 50
    assert proposal["literal_fields"] == {"token": token}
    assert seen_body["provision_terms"] == {
        "kind": "compute.v1",
        "version": 1,
        "payload": {
            "duration_seconds": 3600,
            "ssh_public_key": "ssh-rsa AAAA",
        },
    }


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_round_0_request_omits_amount_for_amountless_escrow(mock_urlopen):
    seen_body = {}

    def _capture(req, timeout=None):
        seen_body.update(json.loads(req.data.decode("utf-8")))
        return _signed_mock_response(
            req,
            {
                "negotiation_id": "neg-1",
                "action": "accept",
                "proposal": {
                    "chain_name": "anvil",
                    "escrow_address": "0x" + "cd" * 20,
                    "fields": {},
                    "literal_fields": {"attestationUid": "0x" + "aa" * 32},
                    "rates": [],
                    "expiration_unix": 1_800_000_000,
                },
            },
        )

    mock_urlopen.side_effect = _capture
    negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=0,
        max_price=0,
        provision_terms=_provision(3600),
        escrow_proposal=EscrowProposal(
            chain_name="anvil",
            escrow_address="0x" + "cd" * 20,
            fields={},
            literal_fields={"attestationUid": "0x" + "aa" * 32},
            rates=[],
            expiration_unix=1_800_000_000,
        ),
        chain=load_negotiation_chain(["accept_exact_listing"]),
    )

    proposal = seen_body["proposal"]
    assert proposal["fields"] == {}
    assert proposal["literal_fields"] == {"attestationUid": "0x" + "aa" * 32}


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_round_0_request_preserves_rates(mock_urlopen):
    seen_body = {}

    def _capture(req, timeout=None):
        seen_body.update(json.loads(req.data.decode("utf-8")))
        return _signed_mock_response(
            req,
            {
                "negotiation_id": "neg-1",
                "action": "accept",
                "proposal": _seller_proposal(50),
            },
        )

    mock_urlopen.side_effect = _capture
    rates = [{"field": "amount", "per": "hour", "value": "50"}]
    negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=50,
        max_price=100,
        provision_terms=_provision(3600),
        escrow_proposal=EscrowProposal(
            chain_name="anvil",
            escrow_address="0x" + "cd" * 20,
            fields={"token": "0x" + "ab" * 20},
            literal_fields={"token": "0x" + "ab" * 20},
            rates=rates,
            expiration_unix=1_800_000_000,
        ),
    )

    assert seen_body["proposal"]["rates"] == rates


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_round_0_seller_exits(mock_urlopen):
    mock_urlopen.side_effect = _urlopen_fake(
        [
            {
                "negotiation_id": "neg-1",
                "action": "exit",
                "reason": "price_unreasonable",
            },
        ]
    )
    outcome = negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=10,
        max_price=20,
        provision_terms=_provision(3600),
        escrow_proposal=_escrow_proposal(),
    )
    assert outcome.status == "exited"
    assert outcome.reason == "price_unreasonable"


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_counter_loop_converges_to_accept(mock_urlopen):
    """Seller keeps countering, buyer accepts when under ceiling."""
    mock_urlopen.side_effect = _urlopen_fake(
        [
            # Round 0: seller counters at 90
            {
                "negotiation_id": "neg-1",
                "action": "counter",
                "proposal": _seller_proposal(90),
            },
            # Round 1: buyer accepts (90 < ceiling 100) → seller echoes accept
            {"action": "accept", "proposal": _seller_proposal(90)},
        ]
    )
    outcome = negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=50,
        max_price=100,
        provision_terms=_provision(3600),
        escrow_proposal=_escrow_proposal(),
    )
    assert outcome.status == "agreed"
    assert outcome.agreed_amount == 90
    assert outcome.rounds == 1


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_default_listed_price_buyer_exits_above_bound(mock_urlopen):
    """The listed_price default never haggles: a seller counter above the
    buyer's bound ends the negotiation with the buyer's exit."""
    mock_urlopen.side_effect = _urlopen_fake(
        [
            # Round 0: seller counters at 150 (buyer bound 100 → buyer exits)
            {
                "negotiation_id": "neg-1",
                "action": "counter",
                "proposal": _seller_proposal(150),
            },
            # Round 1: the buyer's exit POST gets an ack
            {"action": "exit", "reason": "buyer_exit"},
        ]
    )
    outcome = negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=50,
        max_price=100,
        provision_terms=_provision(3600),
        escrow_proposal=_escrow_proposal(),
    )
    assert outcome.status == "exited"
    assert outcome.reason == "price_above_bound"


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_default_listed_price_accepts_counter_within_bound(mock_urlopen):
    """A seller counter at/under the bound is accepted immediately."""
    mock_urlopen.side_effect = _urlopen_fake(
        [
            {
                "negotiation_id": "neg-1",
                "action": "counter",
                "proposal": _seller_proposal(90),
            },
            {"action": "accept", "proposal": _seller_proposal(90)},
        ]
    )
    outcome = negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=50,
        max_price=100,
        provision_terms=_provision(3600),
        escrow_proposal=_escrow_proposal(),
    )
    assert outcome.status == "agreed"
    assert outcome.agreed_amount == 90


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_counter_loop_seller_walks_away(mock_urlopen):
    """Opt-in bisection haggles: buyer counters, seller exits."""
    mock_urlopen.side_effect = _urlopen_fake(
        [
            # Round 0: seller counters at 150 (buyer ceiling 100 → buyer counters at 100 clamp)
            {
                "negotiation_id": "neg-1",
                "action": "counter",
                "proposal": _seller_proposal(150),
            },
            # Round 1: seller exits
            {"action": "exit", "reason": "price_unreasonable"},
        ]
    )
    outcome = negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=50,
        max_price=100,
        provision_terms=_provision(3600),
        escrow_proposal=_escrow_proposal(),
        chain=load_negotiation_chain(["buyer_escrow_shape_guard", "bisection"]),
    )
    assert outcome.status == "exited"
    assert outcome.reason == "price_unreasonable"
    assert outcome.rounds == 1


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_buyer_exits_when_seller_unreasonable(mock_urlopen):
    """Seller counters far above ceiling → buyer exits."""
    mock_urlopen.side_effect = _urlopen_fake(
        [
            {
                "negotiation_id": "neg-1",
                "action": "counter",
                "proposal": _seller_proposal(500),
            },
            # Seller receives our exit and echoes terminal.
            {"action": "exit", "reason": "buyer_exit"},
        ]
    )
    outcome = negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=50,
        max_price=100,
        provision_terms=_provision(3600),
        escrow_proposal=_escrow_proposal(),
    )
    assert outcome.status == "exited"
    # Exit was buyer-initiated (seller priced above the buyer's bound).
    assert outcome.reason == "price_above_bound"


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_signed_requests_carry_the_version_3_signature(mock_urlopen):
    seen_headers = []

    def _capture(req, timeout=None):
        seen_headers.append(dict(req.header_items()))
        return _signed_mock_response(
            req,
            {
                "negotiation_id": "neg-1",
                "action": "accept",
                "proposal": _seller_proposal(50),
            },
        )

    mock_urlopen.side_effect = _capture
    negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=50,
        max_price=100,
        provision_terms=_provision(3600),
        escrow_proposal=_escrow_proposal(),
    )
    # One round, one request.
    assert len(seen_headers) == 1
    hdrs = seen_headers[0]
    # urllib capitalizes — normalize.
    hdrs_lower = {k.lower(): v for k, v in hdrs.items()}
    assert hdrs_lower["market-role"] == "buyer"
    assert hdrs_lower["market-operation"] == "negotiate_new"
    assert hdrs_lower["market-resource"] == "seller-1"
    signature_input = hdrs_lower["signature-input"]
    assert 'tag="arkhai.market-request-signature.v3"' in signature_input
    assert f'keyid="{principal_text(BUYER_SIGNER.identity)}"' in signature_input
    assert "created=" in signature_input
    assert hdrs_lower["signature"]


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_on_round_hook_receives_each_round(mock_urlopen):
    mock_urlopen.side_effect = _urlopen_fake(
        [
            {
                "negotiation_id": "neg-1",
                "action": "counter",
                "proposal": _seller_proposal(90),
            },
            {"action": "accept", "proposal": _seller_proposal(90)},
        ]
    )
    seen = []
    negotiate_with_seller(
        seller_url="http://seller:8001",
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        resolve_seller_principals=seller_principals,
        listing_id="seller-1",
        initial_price=50,
        max_price=100,
        provision_terms=_provision(3600),
        escrow_proposal=_escrow_proposal(),
        on_round=lambda i, msg, reply: seen.append((i, msg, reply)),
    )
    assert len(seen) == 2
    assert seen[0][0] == 0  # round index
    assert seen[1][0] == 1


def test_outcome_to_dict_shape():
    o = NegotiationOutcome(
        status="agreed",
        negotiation_id="neg-1",
        agreed_amount=99,
        rounds=3,
    )
    assert o.to_dict() == {
        "status": "agreed",
        "negotiation_id": "neg-1",
        "agreed_amount": 99,
        "rounds": 3,
    }
    assert NegotiationOutcome(
        status="exited", negotiation_id="neg-1", reason="max_rounds", rounds=10
    ).to_dict() == {
        "status": "exited",
        "negotiation_id": "neg-1",
        "reason": "max_rounds",
        "rounds": 10,
    }


# ---------------------------------------------------------------------------
# The RL policy's settings, read from the buyer's environment
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stated", "count"),
    [(None, 5), ("3", 3), ("0", 1), ("-2", 1), ("three", 5), ("", 5)],
)
def test_the_buyers_rl_node_type_count_falls_back_rather_than_refusing(
    monkeypatch, stated, count
):
    monkeypatch.delenv("ARKHAI_NEGOTIATOR_BUYER_MODEL_PATH", raising=False)
    monkeypatch.delenv("ARKHAI_NODE_TYPES", raising=False)
    if stated is not None:
        monkeypatch.setenv("ARKHAI_NODE_TYPES", stated)
    assert _rl_policy_settings() == RlPolicySettings(node_types=count)


@pytest.mark.parametrize(
    ("stated", "path"),
    [
        (None, DEFAULT_BUYER_MODEL_PATH),
        (" ", DEFAULT_BUYER_MODEL_PATH),
        ("/models/buyer.pt", Path("/models/buyer.pt")),
        ("models/other.pt", RL_DIRECTORY / "models" / "other.pt"),
    ],
)
def test_the_buyers_rl_checkpoint_resolves_against_the_package(monkeypatch, stated, path):
    monkeypatch.delenv("ARKHAI_NODE_TYPES", raising=False)
    monkeypatch.delenv("ARKHAI_NEGOTIATOR_BUYER_MODEL_PATH", raising=False)
    if stated is not None:
        monkeypatch.setenv("ARKHAI_NEGOTIATOR_BUYER_MODEL_PATH", stated)
    assert _rl_policy_settings() == RlPolicySettings(buyer_model_path=path)


def test_an_rl_policy_in_the_buyers_chain_runs_with_the_buyers_settings(monkeypatch, tmp_path):
    """The core loader calls the registrar this package installs, and the
    registered policy looks for the checkpoint the variable names."""
    pytest.importorskip("torch")
    monkeypatch.setattr(
        negotiation_middleware, "_REGISTRY", dict(negotiation_middleware._REGISTRY)
    )
    monkeypatch.setenv("ARKHAI_NEGOTIATOR_BUYER_MODEL_PATH", str(tmp_path / "missing.pt"))
    chain = load_buyer_chain(policies=["rl"], chain_config_paths={})
    proposal = _seller_proposal(9_500)
    decision = run_negotiation_chain(
        chain,
        [NegotiationRound(round_number=0, sender="them", action="initial", proposal=proposal)],
        NegotiationContext(
            direction="minimize", our_reference_amount=10_000, our_escrow_proposal=proposal
        ),
    )
    assert decision.reason == "rl_model_unavailable"
