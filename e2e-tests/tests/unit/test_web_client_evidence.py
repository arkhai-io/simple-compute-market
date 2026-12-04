"""The hosted web client's evidence: its signed request and the authority's answer.

Each record is signed here with the identity kit, as the web client and a market
authority sign theirs, and kept as the evidence file keeps it. A request under the
CLI's principal with role ``buyer`` and no account, answered 2xx by the run's
authority among its audience with the same request ID, method and operation,
passes; each other disagreement fails naming it, and a file that is missing,
unreadable or of another format is a blocked skip naming the requirement. Every
key is a development fixture, never used on any network.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import pytest
from market_identity import (
    Ed25519Signer,
    REQUEST_PROTOCOL,
    RESPONSE_PROTOCOL,
    MarketRequest,
    TrustedIdentitySet,
    sign_market_request,
    sign_market_response,
)

from tests.e2e.roles.helpers.web_client_evidence import (
    FORMAT,
    read_web_client_evidence,
    verify_web_client_evidence,
)

CLI = Ed25519Signer(bytes(range(0, 32)))
AUTHORITY = Ed25519Signer(bytes(range(32, 64)))
STRANGER = Ed25519Signer(bytes(range(64, 96)))
SIGNED_AT = 1_796_300_000
LISTINGS = MarketRequest(method="GET", role="buyer", operation="registry.listings.list",
                         request_id="01JF3K7Q2W9X8Y6Z5A4B3C2D1E", origin=SIGNED_AT)
ANSWER = b'{"listings":[]}'


def _kept(record: Any, body: bytes) -> dict[str, Any]:
    return {"body_base64": base64.b64encode(body).decode(),
            "record": json.loads(record.model_dump_json())}


def _evidence(*, signer: Ed25519Signer = CLI, request: MarketRequest = LISTINGS,
              audience: tuple[Ed25519Signer, ...] = (AUTHORITY,), account: str | None = None,
              answered_by: Ed25519Signer = AUTHORITY, status: int = 200,
              answered: MarketRequest | None = None) -> dict[str, Any]:
    signed = sign_market_request(
        signer=signer, request=request, body=b"", created=SIGNED_AT, query="?limit=5",
        audience=TrustedIdentitySet(identities=tuple(party.identity for party in audience)),
        account=account,
    ).record
    answer = sign_market_response(
        signer=answered_by, status=status, body=ANSWER,
        request=(answered or request).binding, created=SIGNED_AT + 1,
    ).record
    return {"format": FORMAT, "request": _kept(signed, b""), "response": _kept(answer, ANSWER)}


def _verify(document: dict[str, Any]):
    return verify_web_client_evidence(document, principal=CLI.identity,
                                      authority=AUTHORITY.identity)


def test_a_request_under_the_clis_principal_answered_by_the_runs_authority_passes() -> None:
    observed = _verify(_evidence())
    assert observed.request.principal == CLI.identity
    assert (observed.request.role, observed.request.request_id) == ("buyer", LISTINGS.request_id)
    assert (observed.response.principal, observed.response.status) == (AUTHORITY.identity, 200)


def test_the_file_is_read_whole(tmp_path: Path) -> None:
    path = tmp_path / "web-client.json"
    path.write_text(json.dumps(_evidence()), encoding="utf-8")
    assert _verify(dict(read_web_client_evidence(path))).response.status == 200


def test_a_request_signed_by_another_key_fails() -> None:
    with pytest.raises(AssertionError, match="does not verify under the CLI's principal.*wrong_principal"):
        _verify(_evidence(signer=STRANGER))


def test_a_request_of_another_role_fails() -> None:
    seller = LISTINGS.model_copy(update={"role": "seller"})
    with pytest.raises(AssertionError, match="with role buyer: context_mismatch"):
        _verify(_evidence(request=seller))


def test_a_request_carrying_an_account_fails() -> None:
    with pytest.raises(AssertionError, match="carries an account certificate"):
        _verify(_evidence(account="eyJhbGciOiJFZERTQSJ9.e30.c2ln"))


def test_an_altered_request_fails_its_proof() -> None:
    document = _evidence()
    document["request"]["record"]["query"] = "?limit=50"
    with pytest.raises(AssertionError, match="does not verify under the CLI's principal"):
        _verify(document)


def test_an_answer_signed_by_another_authority_fails() -> None:
    with pytest.raises(AssertionError, match="answer does not verify under"):
        _verify(_evidence(answered_by=STRANGER))


def test_an_authority_outside_the_requests_audience_fails() -> None:
    with pytest.raises(AssertionError, match="not the run's authority"):
        _verify(_evidence(audience=(STRANGER,)))


@pytest.mark.parametrize("status", [401, 500])
def test_an_answer_that_is_not_2xx_fails(status: int) -> None:
    with pytest.raises(AssertionError, match=f"answered the web client's request {status}"):
        _verify(_evidence(status=status))


@pytest.mark.parametrize(("change", "named"), [
    ({"request_id": "01JF3K7Q2W9X8Y6Z5A4B3C2D1F"}, "request ID"),
    ({"method": "POST"}, "method"),
    ({"operation": "registry.listings.get"}, "operation"),
])
def test_an_answer_to_another_request_fails_naming_the_field(change: dict, named: str) -> None:
    with pytest.raises(AssertionError, match=f"names {named} .* and the web client's request"):
        _verify(_evidence(answered=LISTINGS.model_copy(update=change)))


@pytest.mark.parametrize(("part", "protocol"), [
    ("request", REQUEST_PROTOCOL), ("response", RESPONSE_PROTOCOL),
])
def test_a_record_naming_version_2s_protocol_fails_naming_the_field(part: str, protocol: str) -> None:
    document = _evidence()
    document[part]["record"]["protocol"] = protocol
    with pytest.raises(AssertionError, match=f"{part} record is no version 3 record: protocol$"):
        _verify(document)


def test_a_malformed_record_fails_naming_its_fields() -> None:
    document = _evidence()
    del document["request"]["record"]["proof"]
    with pytest.raises(AssertionError, match="request record is no version 3 record: proof$"):
        _verify(document)


@pytest.mark.parametrize("part", ["request", "response"])
def test_a_body_that_is_not_base64_fails(part: str) -> None:
    document = _evidence()
    document[part]["body_base64"] = "not base64!"
    with pytest.raises(AssertionError, match=f"{part} body is not base64"):
        _verify(document)


def test_no_file_named_is_a_blocked_skip_naming_the_setting() -> None:
    with pytest.raises(pytest.skip.Exception, match="blocked: the run states no ACCOUNT.WEB_CLIENT_EVIDENCE"):
        read_web_client_evidence(None)


@pytest.mark.parametrize(("content", "named"), [
    (None, "cannot be read"),
    ("{not json", "cannot be read"),
    (b"\xff\xfe not utf-8", "cannot be read"),
    (json.dumps({"format": "another.format.v1"}), "holds format 'another.format.v1'"),
    (json.dumps(["a list"]), "holds format None"),
], ids=["missing", "not json", "not utf-8", "another format", "no object"])
def test_a_file_missing_unreadable_or_of_another_format_is_a_blocked_skip(
    tmp_path: Path, content: str | bytes | None, named: str,
) -> None:
    path = tmp_path / "web-client.json"
    if isinstance(content, bytes):
        path.write_bytes(content)
    elif content is not None:
        path.write_text(content, encoding="utf-8")
    with pytest.raises(pytest.skip.Exception, match=f"blocked: .*{named}.*hosted web client"):
        read_web_client_evidence(path)
