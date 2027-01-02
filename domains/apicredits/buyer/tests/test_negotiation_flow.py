"""Credit negotiation through the core client: unit scaling, round-0
payload, and the answer_key_challenge pass-through.

Drives ``negotiate_with_seller`` over a stand-in seller as the credits CLI
does: the API-credits default guards, ``unit_count`` = requested quantity, and
the ``api_credits.v1`` provision terms fixed at round 0.
"""

from __future__ import annotations

import base64

from market_core.schemas import Agreement, SettlementOption, derive_settlement_option_id
from market_policy.negotiation_middleware import load_negotiation_chain

from arkhai_apicredits_buyer.buyer_client import negotiate_with_seller
from arkhai_apicredits.negotiation import make_api_credits_provision_terms
from arkhai_apicredits.negotiation.buyer_policies import (  # noqa: F401 — registers the middleware
    APICREDITS_BUYER_GUARDS,
    answer_key_challenge,
)
from market_alkahest.schemas import EscrowProposal
from market_identity import Eip191Signer, TrustedIdentitySet


_BUYER_SIGNER = Eip191Signer(bytes.fromhex("11" * 32))
_BUYER_ADDR = _BUYER_SIGNER.identity.identifier
_SELLER_SIGNER = Eip191Signer(bytes.fromhex("22" * 32))
_TOKEN = "0x" + "ab" * 20
_ESCROW = "0x" + "cd" * 20


def _chain():
    """The credits CLI's deterministic default chain (listed_price terminal).

    Built explicitly instead of through ``load_buyer_chain`` so the
    test never reads the developer's buyer.toml.
    """
    return load_negotiation_chain([*APICREDITS_BUYER_GUARDS, "listed_price"])


def _escrow_proposal() -> EscrowProposal:
    return EscrowProposal(
        chain_name="anvil",
        escrow_address=_ESCROW,
        fields={"token": _TOKEN},
        expiration_unix=1_800_000_000,
    )


def _seller_proposal(amount: int, **extra) -> dict:
    return {
        "chain_name": "anvil",
        "escrow_address": _ESCROW,
        "fields": {"amount": int(amount), "token": _TOKEN},
        "expiration_unix": 1_800_000_000,
        **extra,
    }


class _Seller:
    """Answers the buyer's negotiation calls with each of ``responses`` in turn, completed as
    a storefront completes it, and keeps the bodies in ``sent``."""

    def __init__(self, responses: list[dict], sent: list[dict]) -> None:
        self._responses = iter(responses)
        self._sent = sent
        self._opening: dict = {}

    def __call__(self, _seller_url, trusted) -> _Seller:
        self._trusted = trusted
        return self

    def negotiate_new(self, body: dict, *, request_id: str) -> dict:
        self._opening = body
        answer = self._answer(body)
        answer.setdefault("accepted_provision_terms", body["provision_terms"])
        answer.setdefault("accepted_escrow_proposal", body["proposal"])
        return self._agreed(answer, answer["negotiation_id"])

    def negotiate_continue(self, negotiation_id: str, body: dict, *, request_id: str) -> dict:
        return self._agreed(self._answer(body), negotiation_id)

    def _answer(self, body: dict) -> dict:
        assert _SELLER_SIGNER.identity in self._trusted()
        self._sent.append(body)
        return {
            "buyer_principal": _BUYER_SIGNER.identity.model_dump(mode="json"),
            "seller_principal": _SELLER_SIGNER.identity.model_dump(mode="json"),
            **next(self._responses),
        }

    def _agreed(self, answer: dict, negotiation_id: str) -> dict:
        if answer["action"] != "accept":
            return answer
        amount = int(answer["proposal"]["fields"]["amount"])
        escrow = answer.setdefault("accepted_escrow_proposal", _seller_proposal(amount))
        settlement = {"schema": "alkahest.v1", "accepted_escrow": escrow}
        price = {"asset": _TOKEN, "rates": []}
        agreement = Agreement(
            negotiation_id=negotiation_id,
            listing_id=self._opening["listing_id"],
            listing_hash="0" * 64,
            buyer=answer["buyer_principal"],
            seller=answer["seller_principal"],
            settlement=SettlementOption(
                option_id=derive_settlement_option_id(price=price, settlement=settlement),
                price=price,
                settlement=settlement,
            ),
            amount=amount,
            asset=_TOKEN,
            duration_seconds=0,
            start_utc="2025-01-01T00:00:00Z",
            provision_terms=self._opening["provision_terms"],
            accepted_at="2025-01-01T00:00:00Z",
        )
        return {
            **answer,
            "settlement_plan": {
                "obligations": [{"payer": "buyer", "claimant": "seller", "mechanism": "alkahest.v1",
                                 "amount": str(amount), "asset": _TOKEN, "expiration_unix": 1_800_000_000}],
            },
            "agreement": agreement.model_dump(mode="json", exclude_none=True),
            "agreement_bytes": base64.b64encode(
                agreement.model_dump_json(exclude_none=True).encode("utf-8")
            ).decode("ascii"),
        }


def _negotiate(
    *,
    responses,
    captured=None,
    quantity=100,
    initial=3,
    ceiling=3,
    key_mode="new",
    key_id=None,
    max_rounds=10,
):
    return negotiate_with_seller(
        seller_url="http://seller:8002",
        principal=_BUYER_SIGNER.identity,
        storefront_calls=_Seller(responses, captured if captured is not None else []),
        listing_id="lst-credits-1",
        initial_price=initial,
        max_price=ceiling,
        unit_count=float(quantity),
        provision_terms=make_api_credits_provision_terms(
            quantity=quantity,
            key_mode=key_mode,
            key_id=key_id,
        ),
        escrow_proposal=_escrow_proposal(),
        max_rounds=max_rounds,
        chain=_chain(),
        resolve_seller_principals=lambda: TrustedIdentitySet(
            identities=(_SELLER_SIGNER.identity,),
        ),
    )


def test_round0_payload_carries_quantity_key_and_scaled_amount():
    """The opening request: provision terms are the api_credits.v1 payload
    and the proposal amount is per-token rate × quantity."""
    captured: list[dict] = []
    outcome = _negotiate(
        responses=[
            {
                "negotiation_id": "neg-1",
                "action": "accept",
                "proposal": _seller_proposal(300),
            },
        ],
        captured=captured,
        quantity=100,
        initial=3,
        ceiling=3,
        key_mode="existing",
        key_id="ak_42",
    )
    assert outcome.status == "agreed"
    assert outcome.agreed_amount == 300
    assert outcome.unit_count == 100.0

    round0 = captured[0]
    assert round0["provision_terms"] == {
        "kind": "api_credits.v1",
        "version": 1,
        "payload": {"quantity": 100, "key": {"mode": "existing", "key_id": "ak_42"}},
    }
    # listed_price opens at initial_price × quantity, absolute, and in the
    # wire form every amount travels in: a decimal-digit string, since a
    # uint256 has no JSON number form and this body is signed.
    assert round0["proposal"]["fields"]["amount"] == "300"


def test_seller_counter_above_scaled_ceiling_exits():
    """listed_price never counters: a seller above quantity × ceiling
    ends the negotiation."""
    outcome = _negotiate(
        responses=[
            {
                "negotiation_id": "neg-2",
                "action": "counter",
                "proposal": _seller_proposal(500),
            },
            # The buyer's exit is POSTed; the seller echoes.
            {"negotiation_id": "neg-2", "action": "exit"},
        ],
        quantity=100,
        initial=3,
        ceiling=3,
    )
    assert outcome.status == "exited"
    assert outcome.reason == "price_above_bound"


def test_answer_key_challenge_is_inert_against_v1_sellers():
    """No challenge in the seller's counter → the pass-through defers
    and listed_price accepts at the bound."""
    outcome = _negotiate(
        responses=[
            {
                "negotiation_id": "neg-3",
                "action": "counter",
                "proposal": _seller_proposal(300),
            },
            {
                "negotiation_id": "neg-3",
                "action": "accept",
                "proposal": _seller_proposal(300),
            },
        ],
        quantity=100,
        initial=3,
        ceiling=3,
    )
    assert outcome.status == "agreed"
    assert outcome.agreed_amount == 300


def test_answer_key_challenge_exits_cleanly_when_challenged():
    """A seller key-possession challenge is unanswerable without an
    owner keypair: clean exit naming the reason — never chain
    exhaustion, never a silent pass."""
    outcome = _negotiate(
        responses=[
            {
                "negotiation_id": "neg-4",
                "action": "counter",
                "proposal": _seller_proposal(300, key_challenge={"nonce": "abc123"}),
            },
            # The buyer's exit is POSTed; the seller acknowledges.
            {"negotiation_id": "neg-4", "action": "exit"},
        ],
        quantity=100,
        initial=3,
        ceiling=3,
        key_mode="existing",
        key_id="ak_42",
    )
    assert outcome.status == "exited"
    assert outcome.reason is not None
    assert outcome.reason.startswith("key_challenge_unanswerable")
