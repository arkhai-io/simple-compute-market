"""The producer fixtures' messages verify, and their records verify as evidence.

Consumers' tests draw their signed version 3 messages from
``market_identity.fixtures.messages`` and their account certificates from
``market_identity.fixtures.accounts``; this holds every one to the verifiers, and
every published certificate vector to the verifier's answer. The account
service contract vectors, published as data, are held to the contract's rules and
to the certificate vectors they reconcile with.
"""

from __future__ import annotations

import base64
import json
from importlib import resources
from pathlib import Path

import pytest

from market_identity import (
    AccountCheck,
    AccountIssuer,
    AccountView,
    TrustedIdentitySet,
    account_thumbprint,
    verify_account_certificate,
    verify_market_request,
    verify_market_response,
    verify_request_evidence,
    verify_response_evidence,
)
from market_identity.accounts import ACCOUNT_AUDIENCE
from market_identity.fixtures.accounts import (
    build_account_certificate,
    build_account_certificate_vectors,
    development_account_issuer,
    development_issuer_key,
    load_account_certificate_vectors,
    validate_account_certificate,
)
from market_identity.fixtures.messages import (
    CREATED,
    READ_QUERY,
    SCHEMES,
    build_market_request,
    build_signed_request,
    build_signed_response,
    build_v2_request,
    build_v2_response,
    development_authority,
    development_signer,
    validate_request_record,
    validate_response_record,
)
from market_identity.records import principal_identity, principal_text
from conftest import ED25519_SEED, EIP191_KEY
from market_identity import Ed25519Signer, Eip191Signer

VECTORS = Path(__file__).parent / "vectors"


@pytest.fixture(params=SCHEMES)
def scheme(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture(params=["targeted", "targetless"])
def fields(request: pytest.FixtureRequest) -> dict:
    return {} if request.param == "targeted" else {"operation": "listing.publish", "resource": None}


@pytest.fixture(params=["", READ_QUERY], ids=["no-query", "query"])
def query(request: pytest.FixtureRequest) -> str:
    return str(request.param)


def test_every_fixture_request_verifies_live_and_as_evidence(scheme: str, fields: dict, query: str) -> None:
    message = build_signed_request(scheme=scheme, query=query, **fields)
    live = verify_market_request(
        method=message.method, headers=message.headers, body=message.body, query=message.query
    )

    assert message.query == query
    assert live.verified and live.request is not None
    assert live.request.record == message.record
    assert message.record.query == (query or "?")
    assert live.request.addressed_to(development_authority(scheme).identity)
    evidence = verify_request_evidence(
        json.loads(message.record.model_dump_json()), body=message.body,
        trusted=TrustedIdentitySet(identities=(message.signer.identity,)),
    )
    assert evidence.verified
    validate_request_record(json.loads(message.record.model_dump_json()), resource=not fields)


def test_every_fixture_response_verifies_live_and_as_evidence(scheme: str, fields: dict) -> None:
    binding = build_market_request(**fields).binding
    message = build_signed_response(scheme=scheme, request=binding, status=409)
    trusted = TrustedIdentitySet(identities=(message.signer.identity,))
    live = verify_market_response(
        status=message.status, headers=message.headers, body=message.body, request=binding,
        expected_principals=trusted, now=CREATED, max_skew=300,
    )

    assert live.verified and live.record == message.record
    assert verify_response_evidence(json.loads(message.record.model_dump_json()), body=message.body, trusted=trusted).verified
    validate_response_record(json.loads(message.record.model_dump_json()), resource=not fields)


def test_development_signers_are_distinct_and_deterministic(scheme: str) -> None:
    assert development_signer(scheme).identity == development_signer(scheme).identity
    assert development_signer(scheme).identity != development_authority(scheme).identity
    with pytest.raises(ValueError):
        development_signer("rsa")


def test_a_request_signed_by_another_signer_and_audience(scheme: str) -> None:
    caller = development_signer(scheme, index=2)
    audience = TrustedIdentitySet(identities=(development_signer(scheme, index=3).identity,))
    message = build_signed_request(scheme=scheme, signer=caller, audience=audience, role="seller")
    assert message.record.principal.endswith(caller.identity.identifier)
    assert message.record.role == "seller"
    assert len(message.record.audience) == 1


def test_the_validators_refuse_a_record_naming_a_resource_it_should_not(scheme: str) -> None:
    request = build_signed_request(scheme=scheme)
    response = build_signed_response(scheme=scheme)
    with pytest.raises(AssertionError):
        validate_request_record(json.loads(request.record.model_dump_json()), resource=False)
    with pytest.raises(AssertionError):
        validate_response_record(json.loads(response.record.model_dump_json()), resource=False)


def _vector_signer(scheme: str):
    return Ed25519Signer(ED25519_SEED) if scheme == "ed25519" else Eip191Signer(EIP191_KEY)


@pytest.mark.parametrize("kind", ["request", "response"])
def test_a_version_2_fixture_message_is_the_retained_message_its_vector_records(scheme: str, kind: str) -> None:
    """The committed version 2 vectors are messages as version 2 signing produced
    them: the fixture reproduces each one exactly, so a consumer's version 2
    evidence is what a deployment retained."""
    vector = json.loads((VECTORS / f"market_{kind}_v2.json").read_text())[scheme]
    fields = {key: vector[key] for key in ("role", "method", "operation", "resource", "request_id")}
    build = build_v2_request if kind == "request" else build_v2_response
    if kind == "response":
        fields["status"] = vector["status"]
    message = build(signer=_vector_signer(scheme), body={"accepted": True}, timestamp=vector["timestamp"], **fields)

    assert message.model_dump(mode="json") == vector
    verify = verify_request_evidence if kind == "request" else verify_response_evidence
    assert verify(
        message, body=b'{"accepted": true}', trusted=TrustedIdentitySet(identities=(message.principal,))
    ).verified


ACCOUNT_VECTORS = load_account_certificate_vectors()


@pytest.mark.parametrize("vector", ACCOUNT_VECTORS["vectors"], ids=lambda vector: vector["name"])
def test_every_account_certificate_vector_expects_what_the_verifier_answers(vector: dict) -> None:
    principal = principal_identity(vector["principal"])
    result = verify_account_certificate(
        vector["token"],
        principal=principal,
        issuers=[AccountIssuer.model_validate(entry) for entry in vector["issuers"]],
        now=vector["now"],
    )

    if "check" in vector["expected"]:
        assert isinstance(result, AccountCheck) and result.value == vector["expected"]["check"]
    else:
        assert isinstance(result, AccountView)
        assert result.model_dump(mode="json") | {"principal": principal_text(result.principal)} == (
            vector["expected"]["view"]
        )


def test_the_account_certificate_vectors_cover_every_check() -> None:
    expected = {vector["expected"].get("check") for vector in ACCOUNT_VECTORS["vectors"]}

    assert expected == {check.value for check in AccountCheck} | {None}


def test_the_published_vectors_are_the_ones_the_fixture_builds() -> None:
    """Every published vector, its expected result included, is rebuilt from the
    fixture, so a certificate a consumer builds is one the vectors pin."""

    assert ACCOUNT_VECTORS == build_account_certificate_vectors()


def test_the_vectors_development_issuer_is_the_fixtures() -> None:
    published = ACCOUNT_VECTORS["development_issuer"]

    assert published["signing_key"] == development_issuer_key().as_dict(private=True)
    assert published["issuer"] == development_account_issuer().issuer


def test_the_fixture_certificate_is_the_valid_vector_and_keeps_its_shape() -> None:
    """The builder frames the valid vector byte for byte, so a consumer's certificate
    is one the published vectors pin, and the validator accepts it."""

    valid = next(vector for vector in ACCOUNT_VECTORS["vectors"] if vector["name"] == "valid")
    principal = principal_identity(valid["principal"])
    token = build_account_certificate(principal, now=valid["now"])

    assert token == valid["token"]
    validate_account_certificate(token, principal=principal, issuer=valid["expected"]["view"]["issuer"])
    with pytest.raises(AssertionError):
        validate_account_certificate(
            build_account_certificate(principal, now=valid["now"], expires_at=valid["now"] + 3600),
            principal=principal,
            issuer=valid["expected"]["view"]["issuer"],
        )


# The account service contract vectors are data alone, read where a client and
# a double of the account service find them: beside the certificate vectors.
SERVICE_VECTORS = json.loads(
    resources.files("market_identity.fixtures").joinpath("account_service/vectors.json").read_text("utf-8")
)
WRITEBACK_FORMAT = "arkhai.account-key-writeback.v1"
METADATA_ENDPOINTS = (
    "authorization_endpoint",
    "token_endpoint",
    "device_authorization_endpoint",
    "revocation_endpoint",
    "arkhai_key_writeback_endpoint",
)


def _writeback_defects(body: dict) -> list[str]:
    """The members a client refuses in a writeback answer, as the contract states
    them: the body is exactly format, sub and key, the format is this version's,
    and the key an Ed25519 private JWK whose x is the public key of its d."""

    defects = sorted(set(body) ^ {"format", "sub", "key"})
    if body.get("format", WRITEBACK_FORMAT) != WRITEBACK_FORMAT:
        defects.append("format")
    key = body.get("key", {})
    if key and set(key) != {"kty", "crv", "x", "d"}:
        defects.append("key")
    elif key and (key.get("kty"), key.get("crv")) != ("OKP", "Ed25519"):
        defects.append("key.crv")
    elif key and Ed25519Signer(_unpadded(key["d"])).identity.identifier != key["x"]:
        defects.append("key.x")
    return defects


def _unpadded(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def test_the_service_metadata_names_every_endpoint_over_https_under_its_issuer() -> None:
    metadata = SERVICE_VECTORS["metadata"]

    assert metadata["issuer"] == SERVICE_VECTORS["issuer"] == development_account_issuer().issuer
    for name in METADATA_ENDPOINTS:
        assert metadata[name].startswith(f"{SERVICE_VECTORS['issuer']}/"), name
    assert SERVICE_VECTORS["resources"] == {
        "market": ACCOUNT_AUDIENCE,
        "writeback": metadata["arkhai_key_writeback_endpoint"],
    }
    assert "S256" in metadata["code_challenge_methods_supported"]
    assert metadata["token_endpoint_auth_methods_supported"] == ["none"]


def test_the_writeback_answer_is_exactly_the_contracts_body_with_its_headers() -> None:
    writeback = SERVICE_VECTORS["writeback"]
    answer = writeback["answer"]

    assert writeback["request"]["method"] == "GET"
    assert writeback["request"]["url"] == SERVICE_VECTORS["metadata"]["arkhai_key_writeback_endpoint"]
    assert answer["status"] == 200
    assert answer["headers"] == {"Content-Type": "application/json", "Cache-Control": "no-store"}
    assert _writeback_defects(answer["body"]) == []
    assert answer["body"]["key"]["x"] == development_signer("ed25519").identity.identifier


@pytest.mark.parametrize("vector", SERVICE_VECTORS["writeback"]["refused_answers"], ids=lambda v: v["name"])
def test_each_refused_writeback_answer_has_exactly_the_defect_it_names(vector: dict) -> None:
    assert _writeback_defects(vector["body"]) == [vector["refused"]]


def test_the_defect_checker_refuses_a_key_with_another_member() -> None:
    body = SERVICE_VECTORS["writeback"]["answer"]["body"]

    assert _writeback_defects({**body, "key": {**body["key"], "kid": "k1"}}) == ["key"]


def test_the_refused_writeback_request_carries_a_query_and_the_errors_are_rfc_6750s() -> None:
    writeback = SERVICE_VECTORS["writeback"]
    (query,) = writeback["refused_requests"]

    assert query["status"] == 400
    assert query["url"].startswith(f"{writeback['request']['url']}?")
    assert {(error["name"], error["status"], error["headers"]["WWW-Authenticate"])
            for error in writeback["errors"]} == {
        ("invalid_token", 401, 'Bearer error="invalid_token"'),
        ("insufficient_scope", 403, 'Bearer error="insufficient_scope"'),
    }


@pytest.mark.parametrize("case", SERVICE_VECTORS["reconciliation"]["cases"], ids=lambda case: case["name"])
def test_each_reconciliation_case_expects_what_the_certificate_vector_binds(case: dict) -> None:
    """The contract reconciles a writeback answer with the market certificate of
    the same sign-in: the writeback ``sub`` is the certificate's ``sub`` and the
    key's thumbprint its ``cnf.jkt``. Each case names the one that disagrees."""

    named = SERVICE_VECTORS["reconciliation"]["certificate_vector"]
    certificate = next(vector for vector in ACCOUNT_VECTORS["vectors"] if vector["name"] == named)
    claims = json.loads(_unpadded(certificate["token"].split(".")[1]))
    answer = case["answer"]
    disagreeing = []
    if answer["sub"] != claims["sub"]:
        disagreeing.append("sub")
    if account_thumbprint(Ed25519Signer(_unpadded(answer["key"]["d"])).identity) != claims["cnf"]["jkt"]:
        disagreeing.append("cnf.jkt")

    assert _writeback_defects(answer) == []
    assert disagreeing == ([] if case["expected"] == "accepted" else [case["expected"]["refused"]])
