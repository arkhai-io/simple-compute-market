"""Hold the account settings to the double's fixture and the registry's issuer pin,
and the lane's clock bound to 0."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest
import yaml
from dotenv import dotenv_values

from tests.e2e.roles.helpers.producer_assertions import Check, require


@pytest.fixture
def lane_account() -> tuple[dict, dict]:
    root = Path(__file__).resolve().parents[3]
    configuration = yaml.safe_load((root / "e2e-tests/config/config-vms-lane.yml").read_text())
    fixture = tomllib.loads((root / "tools/account-lane-double/fixtures/service.toml").read_text())
    registry = dotenv_values(root / "dev-env/registry/config-account-lane.env")
    issuer_entry, = json.loads(registry["REGISTRY_ACCOUNT_ISSUERS"])
    expected = {name: fixture[name] for name in ("issuer", "client_id", "refresh_reuse_grace_seconds")}
    return configuration["account"], expected | {"issuer_entry": issuer_entry}


def _check(account: dict, expected: dict) -> None:
    require("VM lane account settings", [
        Check(name, account.get(name), value) for name, value in expected.items()
    ])


def test_account_lane_settings(lane_account) -> None:
    _check(*lane_account)


@pytest.mark.parametrize("name", ["issuer", "client_id", "refresh_reuse_grace_seconds", "issuer_entry"])
@pytest.mark.parametrize("changed", [0, 1], ids=["lane", "source"])
def test_an_account_setting_mismatch_names_the_value(lane_account, name: str, changed: int) -> None:
    lane_account[changed][name] = None
    with pytest.raises(AssertionError, match=rf"{name}: expected .*got"):
        _check(*lane_account)


def test_the_lane_clock_bound_is_zero(lane_account) -> None:
    # The double runs on lane time, so its clock is the runner's.
    configured, _expected = lane_account
    assert configured["clock_bound_seconds"] == 0
