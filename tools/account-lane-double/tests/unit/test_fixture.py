"""The committed service fixture loads, and a fixture the double cannot serve is refused."""

from __future__ import annotations

import tomllib
from typing import Any

import pytest

from account_lane_double.fixture import FixtureError, load_fixture, parse_fixture
from conftest import FIXTURES


def _committed() -> dict[str, Any]:
    with (FIXTURES / "service.toml").open("rb") as handle:
        return tomllib.load(handle)


def test_the_committed_fixture_serves_the_lane_issuer_and_its_stated_key() -> None:
    fixture = load_fixture(FIXTURES / "service.toml")

    assert fixture.issuer == "https://account-double:8443"
    assert fixture.client_id == "arkhai-market-cli"
    assert fixture.refresh_reuse_grace_seconds == 10
    public = fixture.signing_key.as_dict(private=False)
    assert (public["kid"], public["x"]) == ("lane-2026-12-a", _committed()["signing_key_x"])


@pytest.mark.parametrize(("change", "reason"), [
    ({"signing_key_x": "A" * 43}, "signing_key_x is not the key of signing_seed"),
    ({"signing_seed": "00" * 31}, "signing_seed must be 32 bytes of hex"),
    ({"signing_seed": "zz" * 32}, "signing_seed must be 32 bytes of hex"),
    ({"issuer": "http://account-double:8443"}, "issuer must be an https URL"),
    ({"issuer": "https://account-double:8443/accounts"}, "issuer must be an https URL"),
    ({"control_token": "two words"}, "control_token must be nonempty text without whitespace"),
    ({"client_id": ""}, "client_id must be nonempty text"),
], ids=["key", "short-seed", "not-hex", "plain-http", "path", "token", "client"])
def test_a_fixture_the_double_cannot_serve_is_refused(change: dict[str, str], reason: str) -> None:
    with pytest.raises(FixtureError, match=reason):
        parse_fixture(_committed() | change)


def test_a_fixture_missing_a_value_names_it() -> None:
    document = _committed()
    del document["signing_kid"]

    with pytest.raises(FixtureError, match="'signing_kid'"):
        parse_fixture(document)


@pytest.mark.parametrize("grace", [-1, True, 1.5, "10"])
def test_a_fixture_refuses_a_negative_or_non_integer_refresh_grace(grace: object) -> None:
    with pytest.raises(FixtureError, match="refresh_reuse_grace_seconds"):
        parse_fixture(_committed() | {"refresh_reuse_grace_seconds": grace})


def test_a_fixture_missing_the_refresh_grace_names_it() -> None:
    document = _committed()
    del document["refresh_reuse_grace_seconds"]

    with pytest.raises(FixtureError, match="refresh_reuse_grace_seconds"):
        parse_fixture(document)


def test_the_refresh_grace_can_be_zero() -> None:
    assert parse_fixture(_committed() | {"refresh_reuse_grace_seconds": 0}).refresh_reuse_grace_seconds == 0
