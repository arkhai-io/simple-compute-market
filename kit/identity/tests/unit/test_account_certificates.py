"""Account certificate verification, driven by the published certificate vectors.

Each scenario of "An account certificate binds an Ed25519 key to an Arkhai account"
is a vector under ``market_identity/fixtures/account_certificates/``, the vectors
every account service is held to.
"""

from __future__ import annotations

import base64

import pytest
from pydantic import ValidationError

from market_identity import (
    AccountCheck,
    AccountIssuer,
    AccountView,
    Identity,
    IdentityScheme,
    account_thumbprint,
    verify_account_certificate,
)
from market_identity.fixtures.accounts import (
    DEVELOPMENT_ISSUER,
    build_account_certificate,
    development_account_issuer,
    development_issuer_key,
    load_account_certificate_vectors,
)
from market_identity.fixtures.messages import development_signer
from market_identity.records import principal_identity

VECTORS = {vector["name"]: vector for vector in load_account_certificate_vectors()["vectors"]}
NOW = 1_795_000_000


def _verify(name: str) -> AccountView | AccountCheck:
    vector = VECTORS[name]
    return verify_account_certificate(
        vector["token"],
        principal=principal_identity(vector["principal"]),
        issuers=[AccountIssuer.model_validate(entry) for entry in vector["issuers"]],
        now=vector["now"],
    )


def test_a_certificate_bound_to_the_signing_key_verifies() -> None:
    view = _verify("valid")

    assert isinstance(view, AccountView)
    assert view.issuer == DEVELOPMENT_ISSUER
    assert view.subject == "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77"
    assert view.principal == development_signer("ed25519").identity
    assert view.expires_at == NOW + 1800


def test_a_certificate_presented_by_another_key_is_not_bound() -> None:
    assert _verify("not_bound") is AccountCheck.NOT_BOUND


def test_a_certificate_expiring_at_the_verifiers_instant_is_expired() -> None:
    assert _verify("expired_at_now") is AccountCheck.EXPIRED


@pytest.mark.parametrize("name", ["issuer_not_trusted", "issuer_not_trusted_no_issuers"])
def test_a_certificate_from_an_untrusted_issuer_is_refused(name: str) -> None:
    assert _verify(name) is AccountCheck.ISSUER_NOT_TRUSTED


@pytest.mark.parametrize("name", ["signature_unlisted_kid", "signature_wrong_key"])
def test_a_certificate_signed_by_an_unlisted_key_is_refused(name: str) -> None:
    assert _verify(name) is AccountCheck.SIGNATURE


def test_a_certificate_outliving_the_verifiers_bound_is_refused() -> None:
    assert VECTORS["lifetime"]["issuers"][0]["max_lifetime_seconds"] == 3600
    assert _verify("lifetime") is AccountCheck.LIFETIME


def test_a_certificate_dated_in_the_future_outlives_the_bound() -> None:
    assert _verify("lifetime_future_iat") is AccountCheck.LIFETIME


def test_a_fresh_certificate_from_an_issuer_300_seconds_ahead_verifies_at_the_least_bound() -> None:
    assert VECTORS["issuer_clock_ahead"]["issuers"][0]["max_lifetime_seconds"] == 2100
    view = _verify("issuer_clock_ahead")

    assert isinstance(view, AccountView) and view.expires_at == NOW + 2100


def test_a_claim_the_verifier_does_not_read_is_ignored() -> None:
    assert isinstance(_verify("unread_claim"), AccountView)


def test_a_certificate_presented_by_an_eip191_signer_is_refused() -> None:
    assert _verify("principal_scheme") is AccountCheck.PRINCIPAL_SCHEME


def test_a_certificate_for_another_audience_is_refused() -> None:
    assert _verify("audience") is AccountCheck.AUDIENCE


@pytest.mark.parametrize(
    "name",
    [
        "malformed_not_compact",
        "malformed_type",
        "malformed_algorithm",
        "malformed_missing_iat",
        "malformed_missing_cnf",
    ],
)
def test_a_certificate_not_in_the_certificates_form_is_malformed(name: str) -> None:
    assert _verify(name) is AccountCheck.MALFORMED


@pytest.mark.parametrize(
    ("claims", "omit"),
    [
        ({"exp": "1795001800"}, ()),
        ({"iat": True}, ()),
        ({"sub": ""}, ()),
        ({"aud": ["urn:arkhai:market", 7]}, ()),
        ({"aud": []}, ()),
        ({"cnf": {"jwk": {}}}, ()),
        ({}, ("iss",)),
        ({}, ("sub",)),
        ({}, ("aud",)),
        ({}, ("exp",)),
    ],
)
def test_a_claim_missing_or_of_another_type_is_malformed(claims: dict, omit: tuple[str, ...]) -> None:
    principal = development_signer("ed25519").identity
    token = build_account_certificate(principal, now=NOW, claims=claims, omit=omit)

    assert verify_account_certificate(
        token, principal=principal, issuers=[development_account_issuer()], now=NOW
    ) is AccountCheck.MALFORMED


def test_an_audience_listed_among_several_is_accepted() -> None:
    principal = development_signer("ed25519").identity
    token = build_account_certificate(principal, now=NOW, claims={"aud": ["urn:example:other", "urn:arkhai:market"]})

    assert isinstance(
        verify_account_certificate(token, principal=principal, issuers=[development_account_issuer()], now=NOW),
        AccountView,
    )


FOREIGN = "https://accounts.example.org"


@pytest.mark.parametrize(
    ("presenter", "overrides", "expected"),
    [
        ("eip191", {"omit": ("iat",)}, AccountCheck.MALFORMED),
        ("eip191", {"claims": {"iss": FOREIGN}}, AccountCheck.PRINCIPAL_SCHEME),
        ("ed25519", {"claims": {"iss": FOREIGN}, "key": development_issuer_key("development-rogue")},
         AccountCheck.ISSUER_NOT_TRUSTED),
        ("ed25519", {"claims": {"aud": "urn:example:other"}, "key": development_issuer_key("development-rogue")},
         AccountCheck.SIGNATURE),
        ("ed25519", {"claims": {"aud": "urn:example:other"}, "issued_at": NOW - 7200}, AccountCheck.AUDIENCE),
        ("other", {"issued_at": NOW - 7200}, AccountCheck.EXPIRED),
        ("other", {"expires_at": NOW + 7200}, AccountCheck.LIFETIME),
    ],
)
def test_the_first_failed_check_is_named(presenter: str, overrides: dict, expected: AccountCheck) -> None:
    """A certificate failing two checks is refused for the earlier: each case fails
    the expected check and the next one D7 orders after it."""

    signer = development_signer("eip191") if presenter == "eip191" else development_signer("ed25519")
    bound_to = development_signer("ed25519", index=2) if presenter == "other" else development_signer("ed25519")
    token = build_account_certificate(bound_to.identity, now=NOW, **overrides)

    assert verify_account_certificate(
        token, principal=signer.identity, issuers=[development_account_issuer()], now=NOW
    ) is expected


def test_a_payload_that_is_not_a_json_object_is_malformed() -> None:
    principal = development_signer("ed25519").identity
    header, _, signature = build_account_certificate(principal, now=NOW).split(".")
    token = ".".join((header, base64.urlsafe_b64encode(b"[1]").rstrip(b"=").decode(), signature))

    assert verify_account_certificate(
        token, principal=principal, issuers=[development_account_issuer()], now=NOW
    ) is AccountCheck.MALFORMED


def test_a_rotated_issuer_key_verifies_beside_the_current_one() -> None:
    principal = development_signer("ed25519").identity
    issuer = development_account_issuer(labels=("development-2026-12-a", "development-2027-01-a"))
    token = build_account_certificate(principal, now=NOW, key=development_issuer_key("development-2027-01-a"))

    assert isinstance(verify_account_certificate(token, principal=principal, issuers=[issuer], now=NOW), AccountView)


def test_the_thumbprint_is_rfc_7638s_over_the_principals_jwk() -> None:
    # RFC 8037 section A.3's thumbprint of the key of its section A.2.
    principal = Identity(
        scheme=IdentityScheme.ED25519, identifier="11qYAYKxCrfVS_7TyWQHOg7hcvPapiMlrwIaaPcHURo"
    )

    assert account_thumbprint(principal) == "kPrK_qmxVWaYVA9wwBF6Iuo3vVzz7TxHCTwXBygrS4k"


def test_an_eip191_principal_has_no_thumbprint() -> None:
    with pytest.raises(ValueError, match="Ed25519"):
        account_thumbprint(development_signer("eip191").identity)


def _entry(**overrides: object) -> dict:
    return development_account_issuer().model_dump(mode="json") | overrides


@pytest.mark.parametrize(
    "overrides",
    [
        {"issuer": "http://accounts.example.net"},
        {"issuer": "https://"},
        {"keys": []},
        {"keys": [{"kty": "EC", "crv": "P-256", "kid": "a", "x": "11qYAYKxCrfVS_7TyWQHOg7hcvPapiMlrwIaaPcHURo"}]},
        {"keys": [{"kty": "OKP", "crv": "Ed448", "kid": "a", "x": "11qYAYKxCrfVS_7TyWQHOg7hcvPapiMlrwIaaPcHURo"}]},
        {"keys": [{"kty": "OKP", "crv": "Ed25519", "kid": "a", "x": "short"}]},
        {"max_lifetime_seconds": 2099},
        {"max_lifetime_seconds": 3600.0},
        {"max_lifetime_seconds": "3600"},
        {"extra": True},
    ],
)
def test_an_issuer_entry_outside_its_form_is_refused(overrides: dict) -> None:
    with pytest.raises(ValidationError):
        AccountIssuer.model_validate(_entry(**overrides))


def test_a_kid_repeated_within_an_issuer_entry_is_refused() -> None:
    key = _entry()["keys"][0]
    rotated = development_account_issuer(labels=("development-2027-01-a",)).model_dump(mode="json")["keys"][0]

    with pytest.raises(ValidationError, match="kid"):
        AccountIssuer.model_validate(_entry(keys=[key, rotated | {"kid": key["kid"]}]))


def test_an_issuer_entry_defaults_its_bound_and_accepts_the_least() -> None:
    entry = _entry()
    entry.pop("max_lifetime_seconds")

    assert AccountIssuer.model_validate(entry).max_lifetime_seconds == 3600
    assert AccountIssuer.model_validate(_entry(max_lifetime_seconds=2100)).max_lifetime_seconds == 2100
