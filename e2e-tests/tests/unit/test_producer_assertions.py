"""The payment rows' shared assertions hold on what the payments double emits.

Each output is the signed transaction snapshot of the payments kit's
``PaymentsAuthority`` engine, the engine the lanes' payments double serves,
driven through each row's input on the lane's own terms (``payments_engine``):
the payer stopping at once with its started period charged, a spot seller on two
minutes' notice with its period returned, funds running out, and the term ending
with its partial final period returned, and the setup charge of a setup-priced
deal kept once its payer stopped the rate part. Each assertion passes on its
row's output, fails naming the field and both values when an exact or a related
field is altered, and ignores identifiers, signatures, ``observedAt`` and the
latest event sequence. The setup charge's check reads an absent ``refunded``,
which the payments schema does not require, as nothing refunded, and reports
an absent required amount absent.
"""

from __future__ import annotations

import base64
import copy
import tomllib
from pathlib import Path
from typing import Any, Callable

import pytest
from joserfc import jwk
from market_identity import AccountIssuer, Ed25519Signer, account_thumbprint
from market_identity.fixtures.accounts import development_issuer_key, sign_certificate

from tests.e2e.roles.helpers.producer_assertions import (
    ABSENT,
    assert_account_login,
    assert_funds_exhausted,
    assert_payee_stop,
    assert_payee_stop_pending,
    assert_payer_stop,
    assert_setup_charge_kept,
    assert_term_end,
    field,
)
from tests.unit.payments_engine import (
    PAYEE,
    PAYER,
    PERIOD_SECONDS,
    PRICE,
    T0,
    TERM_END,
    Engine,
)

SPOT_NOTICE_SECONDS = 120


def payer_stop_output() -> dict[str, Any]:
    engine = Engine(funds=10 * PRICE)
    transaction = engine.approve_and_start(payee_notice_seconds=None)
    engine.now = T0 + 60
    engine.stop(transaction, PAYER)
    return engine.snapshot(transaction)


def funds_exhausted_output() -> tuple[dict[str, Any], int]:
    """The output once funds run out, and the funded boundary read before."""
    engine = Engine(funds=3 * PRICE)
    transaction = engine.approve_and_start(payee_notice_seconds=None)
    engine.authority.reserve(transaction, TERM_END)
    boundary = int(engine.snapshot(transaction)["fundedThrough"])
    engine.now = boundary
    return engine.snapshot(transaction), boundary


def preemption_outputs() -> tuple[dict[str, Any], dict[str, Any]]:
    """The output with the seller's notice pending, then once it takes effect."""
    engine = Engine(funds=10 * PRICE)
    transaction = engine.approve_and_start(payee_notice_seconds=SPOT_NOTICE_SECONDS)
    engine.stop(transaction, PAYEE)
    pending = engine.snapshot(transaction)
    engine.now = T0 + SPOT_NOTICE_SECONDS
    return pending, engine.snapshot(transaction)


def term_end_output() -> dict[str, Any]:
    engine = Engine(funds=20 * PRICE)
    transaction = engine.approve_and_start(payee_notice_seconds=None)
    engine.authority.reserve(transaction, TERM_END)
    engine.now = TERM_END
    return engine.snapshot(transaction)


def _payer_stop(output: dict[str, Any]) -> None:
    assert_payer_stop(output, payer=PAYER, period_price=PRICE, period_seconds=PERIOD_SECONDS)


def _funds_exhausted(output: dict[str, Any], boundary: int) -> None:
    assert_funds_exhausted(output, funded_boundary=boundary, funded_periods=3, period_price=PRICE)


def _pending(output: dict[str, Any]) -> None:
    assert_payee_stop_pending(output, payee=PAYEE, payee_notice_seconds=SPOT_NOTICE_SECONDS)


def _payee_stop(output: dict[str, Any]) -> None:
    assert_payee_stop(output, payee=PAYEE, payee_notice_seconds=SPOT_NOTICE_SECONDS,
                      period_price=PRICE, period_seconds=PERIOD_SECONDS)


def _term_end(output: dict[str, Any]) -> None:
    assert_term_end(output, agreement_end=TERM_END, period_price=PRICE,
                    period_seconds=PERIOD_SECONDS)


def _cases() -> list[tuple[str, dict[str, Any], Callable[[dict[str, Any]], None]]]:
    exhausted, boundary = funds_exhausted_output()
    pending, preempted = preemption_outputs()
    return [
        ("buyer's stop", payer_stop_output(), _payer_stop),
        ("funds running out", exhausted, lambda output: _funds_exhausted(output, boundary)),
        ("seller's notice pending", pending, _pending),
        ("seller's stop", preempted, _payee_stop),
        ("term end", term_end_output(), _term_end),
    ]


CASES = _cases()
IDS = [name for name, _, _ in CASES]


@pytest.fixture
def account_login_output() -> tuple[dict, AccountIssuer, Ed25519Signer, dict, dict, jwk.OKPKey]:
    root = Path(__file__).resolve().parents[3]
    fixture = tomllib.loads((root / "tools/account-lane-double/fixtures/service.toml").read_text())
    signer = Ed25519Signer(b"a" * 32)
    subject = "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77"
    audience = "urn:arkhai:market"
    issuer = AccountIssuer.model_validate({
        "issuer": fixture["issuer"], "audience": audience,
        "keys": [{
            "kty": "OKP", "crv": "Ed25519", "kid": fixture["signing_kid"],
            "x": fixture["signing_key_x"],
        }],
    })
    profile = {
        "account": {"issuer": issuer.issuer, "subject": subject},
        "primary_principal": signer.identity.model_dump(mode="json"),
    }
    header = {"typ": "at+jwt", "alg": "EdDSA", "kid": fixture["signing_kid"]}
    claims = {
        "iss": issuer.issuer, "aud": audience, "sub": subject,
        "iat": T0, "exp": T0 + 1800, "cnf": {"jkt": account_thumbprint(signer.identity)},
    }
    seed = bytes.fromhex(fixture["signing_seed"])
    key = jwk.OKPKey.import_key({
        "kty": "OKP", "crv": "Ed25519", "kid": fixture["signing_kid"],
        "x": fixture["signing_key_x"], "d": base64.urlsafe_b64encode(seed).rstrip(b"=").decode(),
    })
    return profile, issuer, signer, header, claims, key


def test_login_assertion_accepts_the_issuer_signed_certificate(account_login_output) -> None:
    profile, issuer, signer, header, claims, key = account_login_output
    certificate = sign_certificate(header, claims, key)
    assert_account_login(profile, certificate, principal=signer.identity,
                         issuer=issuer, subject=claims["sub"], now=T0)


@pytest.mark.parametrize(("name", "value", "expected"), [
    ("typ", "JWT", "at+jwt"),
    ("alg", "RS256", "EdDSA"),
    ("iss", "https://accounts.example.net", "https://account-double:8443"),
    ("aud", "urn:example:other", "urn:arkhai:market"),
    ("sub", "another subject", "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77"),
])
def test_login_assertion_reports_both_values_of_an_exact_claim(
    account_login_output, name: str, value: str, expected: str,
) -> None:
    profile, issuer, signer, header, claims, key = account_login_output
    subject = claims["sub"]
    (header if name in header else claims)[name] = value
    certificate = sign_certificate(header, claims, key)
    with pytest.raises(AssertionError) as refused:
        assert_account_login(profile, certificate, principal=signer.identity,
                             issuer=issuer, subject=subject, now=T0)
    assert f"certificate.{name}: expected {expected!r}, got {value!r}" in str(refused.value)


def test_login_assertion_names_a_thumbprint_that_does_not_match(account_login_output) -> None:
    profile, issuer, signer, header, claims, key = account_login_output
    expected = claims["cnf"]["jkt"]
    differing = account_thumbprint(Ed25519Signer(b"b" * 32).identity)
    claims["cnf"]["jkt"] = differing
    with pytest.raises(AssertionError) as refused:
        assert_account_login(profile, sign_certificate(header, claims, key),
                             principal=signer.identity, issuer=issuer, subject=claims["sub"], now=T0)
    assert all(value in str(refused.value) for value in ("certificate.cnf.jkt", expected, differing))


def test_login_assertion_names_a_lifetime_other_than_thirty_minutes(account_login_output) -> None:
    profile, issuer, signer, header, claims, key = account_login_output
    claims["exp"] = T0 + 1200
    with pytest.raises(AssertionError, match=r"certificate.exp - iat: expected 1800 .*got 1200"):
        assert_account_login(profile, sign_certificate(header, claims, key),
                             principal=signer.identity, issuer=issuer, subject=claims["sub"], now=T0)


def test_login_assertion_requires_a_signature_from_the_pinned_issuer(account_login_output) -> None:
    profile, issuer, signer, header, claims, _ = account_login_output
    another_key = development_issuer_key(label=header["kid"])
    with pytest.raises(AssertionError, match="certificate verification: expected 'valid', got 'signature'"):
        assert_account_login(profile, sign_certificate(header, claims, another_key),
                             principal=signer.identity, issuer=issuer, subject=claims["sub"], now=T0)


@pytest.mark.parametrize("name", ["account.issuer", "account.subject", "primary_principal"])
def test_login_assertion_names_a_disagreeing_profile_field(account_login_output, name: str) -> None:
    profile, issuer, signer, header, claims, key = account_login_output
    expected = field(profile, name)
    changed = _set(profile, name, "different")
    with pytest.raises(AssertionError) as refused:
        assert_account_login(changed, sign_certificate(header, claims, key),
                             principal=signer.identity, issuer=issuer, subject=claims["sub"], now=T0)
    assert all(value in str(refused.value) for value in (f"profile.{name}", repr(expected), "'different'"))


def _set(output: dict[str, Any], path: str, value: Any) -> dict[str, Any]:
    altered = copy.deepcopy(output)
    keys = path.split(".")
    target: Any = altered
    for key in keys[:-1]:
        target = target[int(key)] if key.isdigit() else target[key]
    target[keys[-1]] = value
    return altered


@pytest.mark.parametrize(("name", "output", "check"), CASES, ids=IDS)
def test_each_assertion_holds_on_the_engines_output(name, output, check):
    check(output)


def test_the_outputs_are_what_each_row_produces():
    """The rows' inputs reached the engine as each assertion expects: a charged
    stop of the started period, a funding stop after three periods, a pending
    then final seller stop returning its period, and the term end."""
    (_, payer, _), (_, exhausted, _), (_, pending, _), (_, preempted, _), (_, ended, _) = CASES
    assert field(payer, "parts.0.stop.settled.gross") == str(PRICE)
    assert field(exhausted, "parts.0.stop.settled.gross") == str(3 * PRICE)
    assert field(pending, "parts.0.stop") is ABSENT
    assert field(preempted, "parts.0.stop.settled.gross") == "0"
    assert field(ended, "parts.0.stop.effectiveAt") == TERM_END
    assert field(ended, "parts.0.stop.settled.gross") == str(12 * PRICE)


#: An exact field of each output, and a value it does not have.
EXACT = {
    "buyer's stop": ("parts.0.stop.partialPeriod", "returned"),
    "funds running out": ("parts.0.stop.cause", "payer"),
    "seller's notice pending": ("parts.0.pendingStop.cause", "authority"),
    "seller's stop": ("parts.0.stop.partialPeriod", "charged"),
    "term end": ("parts.0.stop.partialPeriod", "prorated"),
}


@pytest.mark.parametrize(("name", "output", "check"), CASES, ids=IDS)
def test_an_altered_exact_field_fails_naming_it_and_both_values(name, output, check):
    path, wrong = EXACT[name]
    expected = field(output, path)
    with pytest.raises(AssertionError) as failure:
        check(_set(output, path, wrong))
    message = str(failure.value)
    assert path in message, message
    assert repr(wrong) in message and repr(expected) in message, message


def test_an_amount_left_reserved_fails_naming_both_amounts():
    output = CASES[4][1]
    with pytest.raises(AssertionError) as failure:
        _term_end(_set(output, "parts.0.reserved", "250000"))
    assert "parts.0.reserved: expected 0, got 250000" in str(failure.value)


#: A field compared by relation in each output, shifted off its relation.
RELATED = {
    "buyer's stop": "parts.0.stop.effectiveAt",
    "funds running out": "parts.0.stop.effectiveAt",
    "seller's notice pending": "parts.0.pendingStop.at",
    "seller's stop": "parts.0.stop.effectiveAt",
    "term end": "parts.0.stop.effectiveAt",
}


@pytest.mark.parametrize(("name", "output", "check"), CASES, ids=IDS)
def test_an_instant_off_its_relation_fails_naming_it_and_both_values(name, output, check):
    path = RELATED[name]
    shifted = int(field(output, path)) + 1
    with pytest.raises(AssertionError) as failure:
        check(_set(output, path, shifted))
    message = str(failure.value)
    assert path in message and repr(shifted) in message and repr(shifted - 1) in message, message


def test_an_altered_refund_fails_naming_the_relation_and_both_values():
    output = CASES[0][1]
    refunded = int(field(output, "parts.0.refunded"))
    with pytest.raises(AssertionError) as failure:
        _payer_stop(_set(output, "parts.0.refunded", "1"))
    message = str(failure.value)
    assert (f"parts.0.refunded: expected {refunded!r} (parts.0.gross less the settled and "
            f"reversed amounts), got 1") in message, message


def test_a_term_end_charging_its_final_period_fails_naming_the_settlement():
    """The term end returns its partial final period: a settlement charging it
    as a whole period differs."""
    output = CASES[4][1]
    charged = str(13 * PRICE)
    with pytest.raises(AssertionError) as failure:
        _term_end(_set(output, "parts.0.stop.settled.gross", charged))
    assert f"parts.0.stop.settled.gross: expected {12 * PRICE!r}" in str(failure.value)


def test_a_payer_stop_in_the_parts_start_second_fails_rather_than_passing_on_nothing():
    """A payer's stop taking effect in the second the part started has no
    started period to charge — the engine settles nothing for it — so the
    buyer's-stop observation fails naming the start and the stop, rather than
    passing on zero periods settled."""
    engine = Engine(funds=10 * PRICE)
    transaction = engine.approve_and_start(payee_notice_seconds=None)
    engine.stop(transaction, PAYER)
    output = engine.snapshot(transaction)
    started = int(field(output, "parts.0.started"))
    assert int(field(output, "parts.0.stop.effectiveAt")) == started == T0
    assert field(output, "parts.0.stop.settled.gross") == "0"
    with pytest.raises(AssertionError) as failure:
        _payer_stop(output)
    message = str(failure.value)
    assert (f"parts.0.stop.effectiveAt later than parts.0.started: expected True (a started "
            f"period for the stop to charge: started {T0!r}, stop effective {T0!r}), "
            f"got False") in message, message


def test_every_differing_field_is_named():
    output = CASES[0][1]
    altered = _set(_set(output, "parts.0.stop.cause", "payee"),
                   "parts.0.stop.partialPeriod", "returned")
    with pytest.raises(AssertionError) as failure:
        _payer_stop(altered)
    message = str(failure.value)
    assert "parts.0.stop.cause: expected 'payer', got 'payee'" in message, message
    assert "parts.0.stop.partialPeriod: expected 'charged', got 'returned'" in message, message


@pytest.mark.parametrize(("name", "output", "check"), CASES, ids=IDS)
def test_identifiers_signatures_and_observed_at_are_ignored(name, output, check):
    altered = copy.deepcopy(output)
    altered["transaction"] = "cd" * 32
    altered["observedAt"] = int(altered["observedAt"]) + 86_400
    altered["latestEventSequence"] = 99
    altered["receipt"]["proof"]["value"] = "A" * 86
    altered["receipt"]["receipt"]["ledger"] = "another-ledger"
    for entry in altered["events"]:
        entry["requestId"] = f"renamed-{entry['requestId']}"
    check(altered)


def test_a_missing_stop_is_reported_absent():
    pending = CASES[2][1]
    with pytest.raises(AssertionError) as failure:
        _payee_stop(pending)
    assert "parts.0.stop.cause: expected 'payee', got <absent>" in str(failure.value)


# ---------------------------------------------------------------------------
# A setup charge kept once the payer stopped the rate part
# ---------------------------------------------------------------------------

#: The setup charge the engine's setup-priced deal is approved with.
SETUP = 100_000


def setup_kept_output() -> dict[str, Any]:
    """A delivered setup-priced on-demand deal whose payer stopped the rate
    part a minute into its first period: the setup once part first."""
    engine = Engine(funds=10 * PRICE + SETUP)
    transaction = engine.approve_on_demand(setup_amount=SETUP, start=True)
    engine.now = T0 + 60
    engine.submit(transaction, PAYER, "stop-rate", {"kind": "stop", "part": 1})
    return engine.snapshot(transaction)


def _setup_kept(output: dict[str, Any]) -> None:
    assert_setup_charge_kept(output, setup_amount=SETUP)


def test_a_setup_charge_kept_holds_on_the_engines_output():
    output = setup_kept_output()
    assert field(output, "parts.1.stop.cause") == "payer"
    _setup_kept(output)


@pytest.mark.parametrize(("path", "value", "message"), [
    ("parts.0.gross", str(2 * SETUP), f"parts.0.gross: expected {SETUP!r}, got {2 * SETUP!r}"),
    ("parts.0.reversed", str(SETUP), f"parts.0.reversed: expected 0, got {SETUP!r}"),
    ("parts.0.refunded", str(SETUP), f"parts.0.refunded: expected 0, got {SETUP!r}"),
    ("parts.0.held", "0", f"parts.0.held + parts.0.released: expected {SETUP!r} "
                          f"(parts.0.gross), got 0"),
], ids=["gross", "reversed", "refunded", "kept"])
def test_a_setup_charge_not_kept_fails_naming_the_field_and_both_values(path, value, message):
    with pytest.raises(AssertionError) as failure:
        _setup_kept(_set(setup_kept_output(), path, value))
    assert message in str(failure.value), str(failure.value)


def test_a_setup_part_carrying_no_refunded_amount_is_read_as_nothing_refunded():
    """The payments schema does not require a part's ``refunded``, and a
    snapshot dumped without ``None`` values omits it."""
    output = setup_kept_output()
    del output["parts"][0]["refunded"]
    _setup_kept(output)


def test_a_setup_part_missing_a_required_amount_is_reported_absent():
    output = setup_kept_output()
    del output["parts"][0]["reversed"]
    with pytest.raises(AssertionError) as failure:
        _setup_kept(output)
    assert "parts.0.reversed: expected 0, got <absent>" in str(failure.value)
