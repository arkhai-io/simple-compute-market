"""The live account login's ``ACCOUNT`` settings, its provenance and its reuse wait.

The settings are read whole, the issuer entry from a mapping or the JSON an
environment variable carries; each missing or malformed required setting fails
naming it, and so do a CA bundle or control token, which a live run never
states; a missing web-client evidence file is left to that observation's skip.
A run stating no provenance is a blocked skip naming each missing setting, with
no payments revision asked. The reuse probe's wait must reach past the grace,
the clock bound and one second. Every value below is a development fixture,
never used on any network.
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from market_identity.records import principal_text

from tests.e2e.roles.helpers.lane_time import MAX_CLOCK_WAIT
from tests.e2e.roles.helpers.live_verification import (
    AccountProvenance,
    account_live_settings,
    account_provenance,
    require_reuse_wait,
)

Failed = pytest.fail.Exception
Skipped = pytest.skip.Exception

ISSUER = "https://accounts.example.test"
KEY = "sJNa-Vb3aiq5-b1eVM1RPMmSGzXzyHyP6UzQfaORhtE"
ENTRY = {"issuer": ISSUER, "audience": "urn:arkhai:market",
         "keys": [{"kty": "OKP", "crv": "Ed25519", "kid": "dev-1", "x": KEY}]}
AUTHORITY = f"ed25519:{KEY}"
SETTINGS = {
    "ISSUER": ISSUER, "CLIENT_ID": "arkhai-market-cli-test",
    "SUBJECT": "7b0d3f53-29d2-4c6c-9a51-6a3c1d6e2f10",
    "REFRESH_REUSE_GRACE_SECONDS": 60, "CLOCK_BOUND_SECONDS": 5, "ISSUER_ENTRY": ENTRY,
    "WEB_CLIENT_EVIDENCE": "/run/evidence/web-client.json", "WEB_CLIENT_AUTHORITY": AUTHORITY,
}
PROVENANCE = {"SOURCE_REVISION": "0123abcd", "TARGET_ALIAS": "dev-a",
              "ACCOUNT_SERVICE_REVISION": "acct-build-7", "WEB_CLIENT_REVISION": "web-build-9"}


def _reader(section: str, **values: Any):
    def read(path: str) -> Any:
        found, _, name = path.partition(".")
        assert found == section, path
        return values.get(name)
    return read


def _settings(**changes: Any):
    values = {**SETTINGS, **changes}
    return account_live_settings(setting=_reader("ACCOUNT", **{
        name: value for name, value in values.items() if value is not None
    }))


def test_the_settings_are_read_whole() -> None:
    read = _settings(PROXY_URL=" http://127.0.0.1:3128 ")

    assert (read.issuer, read.client_id, read.subject) == (
        ISSUER, "arkhai-market-cli-test", SETTINGS["SUBJECT"])
    assert (read.grace_seconds, read.clock_bound_seconds) == (60, 5)
    assert read.issuer_entry.issuer == ISSUER and read.issuer_entry.keys[0].x == KEY
    assert read.web_client_evidence == Path("/run/evidence/web-client.json")
    assert principal_text(read.web_client_authority) == AUTHORITY
    assert read.proxy_url == "http://127.0.0.1:3128"


def test_an_issuer_entry_from_an_environment_variable_is_json() -> None:
    assert _settings(ISSUER_ENTRY=json.dumps(ENTRY)).issuer_entry.keys[0].kid == "dev-1"


def test_no_evidence_file_and_no_proxy_are_left_unset() -> None:
    read = _settings(WEB_CLIENT_EVIDENCE=None)
    assert (read.web_client_evidence, read.proxy_url) == (None, None)


@pytest.mark.parametrize("name", [
    "ISSUER", "CLIENT_ID", "SUBJECT", "REFRESH_REUSE_GRACE_SECONDS", "CLOCK_BOUND_SECONDS",
    "ISSUER_ENTRY", "WEB_CLIENT_AUTHORITY",
])
def test_a_missing_required_setting_fails_naming_it(name: str) -> None:
    with pytest.raises(Failed, match=f"ACCOUNT.{name}"):
        _settings(**{name: None})


def test_no_account_section_fails_naming_the_issuer() -> None:
    with pytest.raises(Failed, match="ACCOUNT.ISSUER is required"):
        account_live_settings(setting=_reader("ACCOUNT"))


@pytest.mark.parametrize("name", ["CA_BUNDLE_PATH", "CONTROL_TOKEN"])
def test_a_ca_bundle_or_control_token_fails_naming_it(name: str) -> None:
    with pytest.raises(Failed, match=f"trusts the system roots and calls no control.*ACCOUNT.{name}"):
        _settings(**{name: "/run/lane-doubles/lane-ca.pem"})


@pytest.mark.parametrize(("change", "named"), [
    ({"REFRESH_REUSE_GRACE_SECONDS": -1}, "ACCOUNT.REFRESH_REUSE_GRACE_SECONDS must be a whole"),
    ({"CLOCK_BOUND_SECONDS": 1.5}, "ACCOUNT.CLOCK_BOUND_SECONDS must be a whole"),
    ({"SUBJECT": "test-account"}, "ACCOUNT.SUBJECT is the test account's UUID"),
    ({"ISSUER_ENTRY": "{not json"}, "ACCOUNT.ISSUER_ENTRY is neither a mapping nor JSON"),
    ({"ISSUER_ENTRY": {**ENTRY, "keys": []}}, "ACCOUNT.ISSUER_ENTRY is no issuer entry: keys"),
    ({"ISSUER_ENTRY": {**ENTRY, "issuer": "https://other.example.test"}},
     "ACCOUNT.ISSUER_ENTRY names the issuer 'https://other.example.test'"),
    ({"WEB_CLIENT_AUTHORITY": KEY}, "ACCOUNT.WEB_CLIENT_AUTHORITY is no complete principal"),
])
def test_a_malformed_setting_fails_naming_it(change: dict, named: str) -> None:
    with pytest.raises(Failed, match=named):
        _settings(**change)


def test_the_provenance_is_read_whole() -> None:
    assert account_provenance(setting=_reader("LIVE", **PROVENANCE)) == AccountProvenance(
        source_revision="0123abcd", target_alias="dev-a",
        account_service_revision="acct-build-7", web_client_revision="web-build-9",
    )


def test_a_run_stating_no_provenance_is_a_blocked_skip_naming_each_missing_setting() -> None:
    partial = {"SOURCE_REVISION": "0123abcd", "PAYMENTS_REVISION": "pay-1"}
    with pytest.raises(Skipped, match="LIVE.TARGET_ALIAS, LIVE.ACCOUNT_SERVICE_REVISION, "
                                      "LIVE.WEB_CLIENT_REVISION$") as skipped:
        account_provenance(setting=_reader("LIVE", **partial))
    assert "PAYMENTS_REVISION" not in str(skipped.value)


@pytest.mark.parametrize(("grace", "clock_bound"), [(60, 5), (113, 5)])
def test_the_reuse_wait_reaches_past_the_grace_and_the_clock_bound(
    grace: int, clock_bound: int,
) -> None:
    account = _settings(REFRESH_REUSE_GRACE_SECONDS=grace, CLOCK_BOUND_SECONDS=clock_bound)
    require_reuse_wait(account, bound=MAX_CLOCK_WAIT)


@pytest.mark.parametrize(("grace", "clock_bound"), [(114, 5), (100, 30)])
def test_a_grace_and_clock_bound_the_wait_cannot_pass_fail_naming_both(
    grace: int, clock_bound: int,
) -> None:
    account = _settings(REFRESH_REUSE_GRACE_SECONDS=grace, CLOCK_BOUND_SECONDS=clock_bound)
    with pytest.raises(Failed, match=r"waits at most 120 seconds.*REFRESH_REUSE_GRACE_SECONDS "
                                     rf"\({grace}\).*CLOCK_BOUND_SECONDS \({clock_bound}\)"):
        require_reuse_wait(account, bound=timedelta(seconds=120))
