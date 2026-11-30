"""The producer fixture's messages verify, and its records verify as evidence.

Consumers' tests draw their signed version 3 messages from
``market_identity.fixtures.messages``; this holds every one to the verifiers.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from market_identity import (
    TrustedIdentitySet,
    verify_market_request,
    verify_market_response,
    verify_request_evidence,
    verify_response_evidence,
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
