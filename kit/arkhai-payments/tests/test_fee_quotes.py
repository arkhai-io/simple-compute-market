"""The one fee-quote verifier: each binding refuses alone, and a bound quote verifies.

Unit tests over the verifier and the answer parser, with quotes signed by the
receipt fixture's test key. Every rate is a generic synthetic rate.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from market_arkhai_payments.agreement import PaymentSettlementData
from market_arkhai_payments.fee_quotes import (
    FeeQuoteAnswer,
    FeeQuoteRefused,
    VerifiedFeeQuote,
    parse_fee_quote_answer,
    pre_fee_terms,
    terms_hash,
    verify_fee_quote,
)
from market_arkhai_payments.fixtures.fee_quotes import sign_fee_quote
from market_arkhai_payments.receipts import ReceiptIdentity, transaction_id

from payment_terms import IMPOSTOR, SERVICE, agreement

RATE_BPS = 175
OTHER_RATE_BPS = 225
TERM_SECONDS = 7 * 86_400


def _mandate(fee_bps: int = RATE_BPS, **changes: Any):
    return PaymentSettlementData.with_fee(agreement(**changes), fee_bps=fee_bps).mandate


def _at(mandate) -> int:
    return mandate.expires - TERM_SECONDS


def _quote(mandate, **changes: Any) -> dict[str, Any]:
    quote = {
        "terms": terms_hash(mandate),
        "transaction": transaction_id(mandate),
        "fee": {"bps": mandate.fee.bps},
        "at": _at(mandate),
        "termSeconds": TERM_SECONDS,
        "expires": mandate.expires,
        "issuedAt": _at(mandate) + 1,
        "issuer": SERVICE.identity.model_dump(mode="json"),
        "livemode": False,
    }
    quote.update(changes)
    return quote


def _answer(signed: dict[str, Any], status: str = "active") -> FeeQuoteAnswer:
    parsed = parse_fee_quote_answer(json.dumps({"status": status, "quote": signed}).encode())
    assert isinstance(parsed, FeeQuoteAnswer)
    return parsed


def _verify(answer: FeeQuoteAnswer, mandate, **overrides: Any):
    values: dict[str, Any] = {
        "mandate": mandate,
        "at": _at(mandate),
        "term_seconds": TERM_SECONDS,
        "trusted": SERVICE.identity,
        "livemode": False,
    }
    values.update(overrides)
    return verify_fee_quote(answer, **values)


def test_the_terms_hash_is_the_mandate_without_its_fee() -> None:
    quoted = _mandate(RATE_BPS)
    other = _mandate(OTHER_RATE_BPS)

    assert "fee" not in pre_fee_terms(quoted)
    assert pre_fee_terms(quoted) == pre_fee_terms(other)
    assert terms_hash(quoted) == terms_hash(other)
    assert transaction_id(quoted) != transaction_id(other)


def test_a_quote_bound_to_every_binding_verifies() -> None:
    mandate = _mandate()
    signed = sign_fee_quote(SERVICE, _quote(mandate))

    verified = _verify(_answer(signed), mandate)

    assert isinstance(verified, VerifiedFeeQuote)
    assert verified.fee_bps == RATE_BPS
    assert verified.terms_hash == terms_hash(mandate)
    assert verified.transaction_id == transaction_id(mandate)
    assert verified.deadline == mandate.expires
    assert json.loads(verified.signed_json) == signed


def _altered_signature(mandate) -> dict[str, Any]:
    signed = sign_fee_quote(SERVICE, _quote(mandate))
    # The body changes after signing, so the signature does not cover it.
    return {**signed, "quote": {**signed["quote"], "issuedAt": signed["quote"]["issuedAt"] + 1}}


_ALTERATIONS = {
    "signature": lambda m: _altered_signature(m),
    # The trusted key signs a quote naming another issuer, so only the issuer
    # comparison refuses it.
    "issuer": lambda m: sign_fee_quote(
        SERVICE, _quote(m, issuer=IMPOSTOR.identity.model_dump(mode="json"))
    ),
    "mode": lambda m: sign_fee_quote(SERVICE, _quote(m, livemode=True)),
    "terms hash": lambda m: sign_fee_quote(SERVICE, _quote(m, terms="0" * 64)),
    "fee": lambda m: sign_fee_quote(SERVICE, _quote(m, fee={"bps": OTHER_RATE_BPS})),
    "transaction": lambda m: sign_fee_quote(SERVICE, _quote(m, transaction="0" * 64)),
    "acceptance": lambda m: sign_fee_quote(SERVICE, _quote(m, at=_at(m) - 1)),
    "term": lambda m: sign_fee_quote(SERVICE, _quote(m, termSeconds=TERM_SECONDS - 1)),
    "deadline": lambda m: sign_fee_quote(SERVICE, _quote(m, expires=m.expires + 1)),
}


@pytest.mark.parametrize("binding", sorted(_ALTERATIONS))
def test_each_binding_refuses_alone(binding: str) -> None:
    mandate = _mandate()

    refused = _verify(_answer(_ALTERATIONS[binding](mandate)), mandate)

    assert isinstance(refused, FeeQuoteRefused)


def test_a_quote_for_another_acceptance_is_refused() -> None:
    mandate = _mandate()
    signed = sign_fee_quote(SERVICE, _quote(mandate))
    other = _mandate(accepted_at="2026-10-07T12:00:05.250000Z", start_utc="2026-10-07T12:00:15Z")

    assert isinstance(_verify(_answer(signed), other), FeeQuoteRefused)


def test_an_issuer_outside_its_validity_is_refused() -> None:
    mandate = _mandate()
    signed = sign_fee_quote(SERVICE, _quote(mandate))
    later = ReceiptIdentity(identity=SERVICE.identity, valid_from=_at(mandate) + 2)

    assert isinstance(_verify(_answer(signed), mandate, trusted=[later]), FeeQuoteRefused)


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (b"", "empty"),
        (b"   ", "empty"),
        (b"{not json", "malformed"),
        (b"[]", "malformed"),
        (b'{"status": "active"}', "malformed"),
        (b'{"status": "pending", "quote": {}}', "unknown quote status"),
        (b'{"status": "active", "quote": {"receipt": {}, "proof": {}}}', "another kind: receipt"),
        (b'{"status": "active", "quote": {"quote": {}, "proof": {}}}', "malformed quote"),
    ],
)
def test_an_answer_that_is_not_a_quote_is_refused_with_its_reason(body: bytes, reason: str) -> None:
    refused = parse_fee_quote_answer(body)

    assert isinstance(refused, FeeQuoteRefused)
    assert reason in refused.reason


def _signed_answer_body(mandate, **fee_changes: Any) -> bytes:
    signed = _altered_signature(mandate)
    signed["quote"]["fee"] = fee_changes
    return json.dumps({"status": "active", "quote": signed}).encode()


def test_a_fee_read_from_its_string_form_is_refused() -> None:
    mandate = _mandate()

    refused = parse_fee_quote_answer(_signed_answer_body(mandate, bps=str(mandate.fee.bps)))

    assert isinstance(refused, FeeQuoteRefused)
    assert "malformed quote" in refused.reason


def test_a_fee_read_from_its_float_form_is_refused() -> None:
    mandate = _mandate()
    body = json.loads(_signed_answer_body(mandate, bps=mandate.fee.bps))
    body["quote"]["quote"]["fee"]["bps"] = float(mandate.fee.bps)

    refused = parse_fee_quote_answer(json.dumps(body).encode())

    assert isinstance(refused, FeeQuoteRefused)
    assert "malformed quote" in refused.reason


@pytest.mark.parametrize(
    "repeat",
    [
        ('"status": "active"', '"status": "expired", "status": "active"'),
        ('"bps": ', '"bps": 1, "bps": '),
    ],
    ids=["top level", "inside the quote"],
)
def test_an_answer_repeating_a_name_is_refused(repeat: tuple[str, str]) -> None:
    """The last value of each repeat is the signed one, so only the repeat is wrong."""
    mandate = _mandate()
    body = json.dumps({"status": "active", "quote": _quote(mandate)})
    once, twice = repeat
    assert body.count(once) == 1

    refused = parse_fee_quote_answer(body.replace(once, twice).encode())

    assert isinstance(refused, FeeQuoteRefused)
    assert "malformed body" in refused.reason
