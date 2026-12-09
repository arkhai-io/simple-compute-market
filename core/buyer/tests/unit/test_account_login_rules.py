"""The login's pure rules, over the account service contract's published vectors:
the configuration and metadata it refuses, the writeback answers it refuses, and
the reconciliation of a written-back key with the market certificate."""

from __future__ import annotations

import json
from importlib.resources import files
from pathlib import Path

import pytest
from market_identity.fixtures.accounts import load_account_certificate_vectors

from core_buyer.account_login import (
    AccountLoginError,
    account_settings,
    certificate_claims,
    check_metadata,
    parse_writeback,
    reconcile,
)
from market_identity import Ed25519Signer, account_thumbprint

_SERVICE = json.loads(
    files("market_identity.fixtures")
    .joinpath("account_service", "vectors.json")
    .read_text(encoding="utf-8")
)
_ISSUER = _SERVICE["issuer"]


def _certificate(name: str) -> str:
    vectors = load_account_certificate_vectors()["vectors"]
    return next(vector["token"] for vector in vectors if vector["name"] == name)


# --- [Account] ---------------------------------------------------------------------


def test_the_account_table_is_read() -> None:
    settings = account_settings(
        {"Account": {"issuer": _ISSUER, "client_id": "arkhai-market-cli",
                     "ca_bundle_path": "/etc/arkhai/lane-ca.pem"}}
    )
    assert (settings.issuer, settings.client_id, settings.ca_bundle_path) == (
        _ISSUER, "arkhai-market-cli", Path("/etc/arkhai/lane-ca.pem"),
    )
    assert account_settings(
        {"Account": {"issuer": _ISSUER, "client_id": "c"}}
    ).ca_bundle_path is None


@pytest.mark.parametrize(
    ("config", "named"),
    (
        ({}, r"\[Account\] issuer is not configured"),
        ({"Account": {"issuer": "http://accounts.example.net", "client_id": "c"}}, "'http'"),
        ({"Account": {"issuer": "accounts.example.net", "client_id": "c"}}, "'none'"),
        ({"Account": {"issuer": _ISSUER}}, r"\[Account\] client_id"),
        ({"Account": {"issuer": _ISSUER, "client_id": "c", "ca_bundle_path": "ca.pem"}},
         "ca_bundle_path"),
    ),
)
def test_an_unusable_account_table_is_refused_naming_the_setting(
    config: dict, named: str
) -> None:
    with pytest.raises(AccountLoginError, match=named):
        account_settings(config)


# --- metadata ----------------------------------------------------------------------


def test_the_published_metadata_is_accepted() -> None:
    metadata = check_metadata(_SERVICE["metadata"], issuer=_ISSUER)
    assert metadata.writeback_endpoint == _SERVICE["resources"]["writeback"]
    assert metadata.revocation_endpoint == _SERVICE["metadata"]["revocation_endpoint"]


@pytest.mark.parametrize(
    ("change", "named"),
    (
        ({"issuer": "https://accounts.example.net/"}, "https://accounts.example.net/"),
        ({"authorization_endpoint": "http://accounts.example.net/authorize"},
         "authorization_endpoint"),
        ({"device_authorization_endpoint": None}, "device_authorization_endpoint"),
        ({"revocation_endpoint": "https:///revoke"}, "revocation_endpoint"),
        ({"arkhai_key_writeback_endpoint": "http://accounts.example.net/writeback"},
         "arkhai_key_writeback_endpoint"),
    ),
)
def test_metadata_naming_another_issuer_or_no_https_endpoint_is_refused(
    change: dict, named: str
) -> None:
    document = {
        key: value
        for key, value in (_SERVICE["metadata"] | change).items()
        if value is not None
    }
    with pytest.raises(AccountLoginError, match=named):
        check_metadata(document, issuer=_ISSUER)


# --- writeback ---------------------------------------------------------------------


def test_the_accepted_writeback_answer_yields_its_key() -> None:
    body = _SERVICE["writeback"]["answer"]["body"]
    key = parse_writeback(body)
    assert key.subject == body["sub"]
    assert key.principal.identifier == body["key"]["x"]
    assert key.secret == body["key"]["d"].encode("ascii")
    assert body["key"]["d"] not in repr(key)


@pytest.mark.parametrize(
    "vector", _SERVICE["writeback"]["refused_answers"], ids=lambda vector: vector["name"]
)
def test_each_refused_writeback_answer_is_refused_naming_its_member(vector: dict) -> None:
    with pytest.raises(AccountLoginError, match=vector["refused"].replace(".", r"\.")):
        parse_writeback(vector["body"])


@pytest.mark.parametrize(
    ("change", "named"),
    (
        ({"key": {"kty": "EC", "crv": "Ed25519", "x": "x", "d": "d"}}, "key.kty"),
        ({"key": "not an object"}, "key is not"),
        ({"sub": ""}, "sub"),
    ),
)
def test_another_malformed_writeback_answer_is_refused(change: dict, named: str) -> None:
    with pytest.raises(AccountLoginError, match=named):
        parse_writeback(_SERVICE["writeback"]["answer"]["body"] | change)


def test_a_writeback_key_not_of_32_bytes_is_refused() -> None:
    body = _SERVICE["writeback"]["answer"]["body"]
    short = body | {"key": body["key"] | {"d": body["key"]["d"][:-2]}}
    with pytest.raises(AccountLoginError, match="key.d"):
        parse_writeback(short)


# --- reconciliation ----------------------------------------------------------------


@pytest.mark.parametrize(
    "case", _SERVICE["reconciliation"]["cases"], ids=lambda case: case["name"]
)
def test_the_written_back_key_is_reconciled_with_the_certificate(case: dict) -> None:
    claims = certificate_claims(_certificate(_SERVICE["reconciliation"]["certificate_vector"]))
    key = parse_writeback(case["answer"])
    if case["expected"] == "accepted":
        reconcile(key, claims)
        return
    refused = case["expected"]["refused"]
    with pytest.raises(AccountLoginError) as error:
        reconcile(key, claims)
    message = str(error.value)
    if refused == "sub":
        assert key.subject in message and claims.subject in message
    else:
        assert account_thumbprint(key.principal) in message
        assert claims.key_thumbprint in message


def test_a_repeat_login_receiving_another_key_than_the_bound_primary_is_refused() -> None:
    claims = certificate_claims(_certificate("valid"))
    key = parse_writeback(_SERVICE["writeback"]["answer"]["body"])
    bound = Ed25519Signer(b"p" * 32).identity
    with pytest.raises(AccountLoginError) as error:
        reconcile(key, claims, bound_primary=bound)
    assert key.principal.identifier in str(error.value)
    assert bound.identifier in str(error.value)
    reconcile(key, claims, bound_primary=key.principal)


@pytest.mark.parametrize(
    "token",
    ("not-a-jwt", "a.b", "a.e30.c", "a." + "eyJzdWIiOiAxfQ" + ".c"),
)
def test_a_certificate_without_sub_and_cnf_jkt_is_malformed(token: str) -> None:
    with pytest.raises(AccountLoginError, match="malformed"):
        certificate_claims(token)


def test_certificate_claims_are_read() -> None:
    vector = next(
        vector
        for vector in load_account_certificate_vectors()["vectors"]
        if vector["name"] == "valid"
    )
    claims = certificate_claims(vector["token"])
    assert claims.subject == vector["expected"]["view"]["subject"]
    assert claims.key_thumbprint == account_thumbprint(
        parse_writeback(_SERVICE["writeback"]["answer"]["body"]).principal
    )
