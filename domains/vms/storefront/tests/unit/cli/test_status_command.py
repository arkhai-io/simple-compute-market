"""`market-storefront status` prints the storefront's signed status, telling a
storefront that does not report inactive principals from one that reports none.

The storefront in process always sends ``identity``, well formed, so a
storefront built before the field, which omits it, and a broken one, which
sends it malformed, are reached through the command's client factory; the
application integration tests in ``tests/integration/test_operator_cli.py``
read a real storefront's report.
"""

from __future__ import annotations

import json

import httpx
from market_identity import Ed25519Signer

from market_storefront import cli_administrator


class _Client:
    """Its status is what the storefront sent, which the command reads as it came."""

    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_system_status_sync_without_preload_content(self):
        return httpx.Response(200, json=self.status)


def _invoke(runner, app, monkeypatch, client):
    monkeypatch.setattr(cli_administrator, "status_client", lambda _url: client)
    return runner.invoke(app, ["status", "--storefront-url", "http://sf"])


def test_a_reported_list_is_printed_with_its_entries(runner, app, monkeypatch):
    entry = {
        "authority": "storefront.administrator",
        "subject": "operator",
        "principal": Ed25519Signer(b"\x61" * 32).identity.model_dump(mode="json"),
        "cause": "never_bound",
    }
    status = {"status": "ok", "identity": {"inactive_configured": [entry]}}

    result = _invoke(runner, app, monkeypatch, _Client(status))

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["identity"] == {"inactive_configured": [entry]}
    assert cli_administrator.NOT_REPORTED not in result.output


def test_a_storefront_omitting_the_report_is_said_not_to_report_it(
    runner, app, monkeypatch
):
    """Spec scenario "An operator reads status from a storefront that does not
    report inactive principals"."""
    result = _invoke(runner, app, monkeypatch, _Client({"status": "ok"}))

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["identity"] is None
    assert cli_administrator.NOT_REPORTED in result.stderr


def test_a_malformed_report_exits_naming_the_field(runner, app, monkeypatch):
    """Spec scenario "A storefront sends a malformed `identity`": the command
    names the field, and does not say that the storefront reports nothing."""
    result = _invoke(runner, app, monkeypatch, _Client({"status": "ok", "identity": None}))

    assert result.exit_code == 1
    assert "the status's identity field is malformed" in result.output
    assert cli_administrator.NOT_REPORTED not in result.output
