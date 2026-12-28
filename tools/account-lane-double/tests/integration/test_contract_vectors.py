"""The double held to the contract vectors the identity kit publishes.

No producer of the account service exists to mirror, so the double mirrors the
published contract: the account service vectors (metadata, writeback and its
refusals, reconciliation) and the account certificate vectors. The double is
configured as the vectors' issuer, holding the vectors' account and key, and its
own answers are compared with theirs. Its certificates, signed by the double with
its JOSE library, are verified by the market's verifier under each certificate
vector's issuers, principal and instant: a vector refused for what its
certificate carries is one the double's certificate passes, and a vector refused
for what the verifier is given is refused alike.
"""

from __future__ import annotations

import base64
import json
from importlib import resources
from typing import Any
from urllib.parse import urlsplit

import pytest

from account_lane_double.fixture import ServiceFixture, parse_fixture
from market_identity import (
    AccountCheck,
    AccountIssuer,
    AccountView,
    account_thumbprint,
    verify_account_certificate,
)
from market_identity.fixtures.accounts import (
    DEVELOPMENT_SUBJECT,
    load_account_certificate_vectors,
)
from market_identity.records import principal_identity, principal_text
from lane_double_controls.models import AccountPrivateKey
from support import Double, claims_of

SERVICE = json.loads(resources.files("market_identity.fixtures").joinpath(
    "account_service/vectors.json").read_text("utf-8"))
CERTIFICATES = load_account_certificate_vectors()
# The certificate vectors refused for what their certificate carries, which the
# double never issues; every other vector is refused, or accepted, for what the
# verifier is given: its principal, its issuers or its instant.
TOKEN_DEFECTS = {
    "malformed_not_compact", "malformed_type", "malformed_algorithm", "malformed_missing_iat",
    "malformed_missing_cnf", "issuer_not_trusted", "signature_unlisted_kid",
    "signature_wrong_key", "audience", "expired_at_now", "lifetime", "lifetime_future_iat",
    "not_bound",
}
# The certificate vector whose issuer's clock runs ahead of the verifier's.
CLOCK_AHEAD = {"issuer_clock_ahead": 300}


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _vectors_issuer() -> ServiceFixture:
    """The double answering as the vectors' development issuer, with its key."""

    published = CERTIFICATES["development_issuer"]
    key = published["signing_key"]
    return parse_fixture({
        "issuer": published["issuer"], "client_id": "arkhai-market-cli",
        "signing_kid": key["kid"], "signing_seed": _unb64(key["d"]).hex(),
        "signing_key_x": key["x"], "control_token": "control-token-for-tests",
        "refresh_reuse_grace_seconds": 10})


def _vectors_account(now: int) -> Double:
    """The vectors' issuer at ``now``, signing in the vectors' account with the
    writeback vector's key."""

    double = Double(_vectors_issuer(), now=now)
    key = SERVICE["writeback"]["answer"]["body"]["key"]
    with double.controls() as controls:
        controls.program_account(DEVELOPMENT_SUBJECT, AccountPrivateKey.model_validate(key))
    return double


def _writeback(double: Double, refresh_token: str) -> Any:
    token = double.access_token(refresh_token, double.writeback_endpoint)
    return double.http.get("/writeback", headers={"Authorization": f"Bearer {token}"})


def test_the_doubles_metadata_states_every_member_the_vectors_metadata_does() -> None:
    double = Double()
    metadata = double.http.get("/.well-known/oauth-authorization-server").json()

    assert set(metadata) == set(SERVICE["metadata"])
    issuer = double.fixture.issuer
    assert metadata["issuer"] == issuer
    for name, value in metadata.items():
        if name.endswith("_endpoint"):
            assert value.startswith(f"{issuer}/"), name
            assert value.removeprefix(issuer) == SERVICE["metadata"][name].removeprefix(
                SERVICE["issuer"]), name
        elif name != "issuer":
            assert value == SERVICE["metadata"][name], name


def test_the_doubles_writeback_answer_is_the_vectors_answer() -> None:
    double = _vectors_account(CERTIFICATES["vectors"][0]["now"])
    expected = SERVICE["writeback"]["answer"]

    answer = _writeback(double, double.sign_in()["refresh_token"])

    assert answer.status_code == expected["status"]
    assert {name: answer.headers[name] for name in expected["headers"]} == expected["headers"]
    assert answer.json() == expected["body"]
    assert all(answer.json() != refused["body"]
               for refused in SERVICE["writeback"]["refused_answers"])


@pytest.mark.parametrize("vector", SERVICE["writeback"]["refused_requests"], ids=lambda v: v["name"])
def test_a_refused_writeback_request_is_refused_with_the_vectors_status(vector: dict[str, Any]) -> None:
    double = _vectors_account(CERTIFICATES["vectors"][0]["now"])
    token = double.access_token(double.sign_in()["refresh_token"], double.writeback_endpoint)
    url = urlsplit(vector["url"])

    answer = double.http.get(f"{url.path}?{url.query}", headers={"Authorization": f"Bearer {token}"})

    assert answer.status_code == vector["status"]
    assert "key" not in answer.json()


def test_the_doubles_bearer_errors_are_the_vectors() -> None:
    double = _vectors_account(CERTIFICATES["vectors"][0]["now"])
    certificate = double.sign_in()["access_token"]
    errors = {error["name"]: error for error in SERVICE["writeback"]["errors"]}

    for name, token in (("invalid_token", "never-issued"), ("insufficient_scope", certificate)):
        answer = double.http.get("/writeback", headers={"Authorization": f"Bearer {token}"})
        assert answer.status_code == errors[name]["status"], name
        assert answer.headers["www-authenticate"] == errors[name]["headers"]["WWW-Authenticate"]


def test_the_doubles_writeback_and_certificate_reconcile_as_the_bound_case_does() -> None:
    double = _vectors_account(CERTIFICATES["vectors"][0]["now"])
    token = double.sign_in()
    answer = _writeback(double, token["refresh_token"]).json()
    claims = claims_of(token["access_token"])
    bound = next(case for case in SERVICE["reconciliation"]["cases"] if case["name"] == "bound")

    assert answer == bound["answer"]
    assert answer["sub"] == claims["sub"]
    key_principal = principal_identity(f"ed25519:{answer['key']['x']}")
    assert account_thumbprint(key_principal) == claims["cnf"]["jkt"]


@pytest.mark.parametrize("vector", CERTIFICATES["vectors"], ids=lambda vector: vector["name"])
def test_the_doubles_certificate_meets_every_certificate_vector(vector: dict[str, Any]) -> None:
    # The writeback vector's key is the key the valid certificate vector binds.
    bound = next(v for v in CERTIFICATES["vectors"] if v["name"] == "valid")["principal"]
    assert bound == f"ed25519:{SERVICE['writeback']['answer']['body']['key']['x']}"
    double = _vectors_account(vector["now"] + CLOCK_AHEAD.get(vector["name"], 0))
    certificate = double.sign_in()["access_token"]

    result = verify_account_certificate(
        certificate, principal=principal_identity(vector["principal"]),
        issuers=[AccountIssuer.model_validate(entry) for entry in vector["issuers"]],
        now=vector["now"])

    expected = vector["expected"]
    if vector["name"] in TOKEN_DEFECTS or "view" in expected:
        assert isinstance(result, AccountView), result
        assert (result.issuer, result.subject, principal_text(result.principal)) == (
            CERTIFICATES["development_issuer"]["issuer"], DEVELOPMENT_SUBJECT, bound)
        assert result.expires_at == double.time.now() + 1800
    else:
        assert isinstance(result, AccountCheck) and result.value == expected["check"]
