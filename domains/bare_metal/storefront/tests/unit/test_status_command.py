"""`bare-metal-storefront status` prints the storefront's signed status, telling a
storefront that does not report inactive principals from one that reports none.

The storefront in process always sends ``identity``, well formed, so a
storefront built before the field, which omits it, and a broken one, which
sends it malformed, are reached through the command's client factory; the
application integration tests in ``tests/integration/test_operator_cli.py``
read a real storefront's report.
"""

from __future__ import annotations

import json

import pytest
from storefront_client import StorefrontClientError
from storefront_client.fixtures.system_status import (
    build_identity_report,
    build_inactive_configured_entry,
)
from storefront_client.models import HealthResponse
from typer.testing import CliRunner

from arkhai_bare_metal_storefront import administrator_cli
from arkhai_bare_metal_storefront.cli import app as cli


class _Client:
    def __init__(self, status=None, error=None):
        self.status = status
        self.error = error

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_system_status(self):
        if self.error is not None:
            raise self.error
        return self.status


runner = CliRunner()


def _invoke(monkeypatch, client):
    monkeypatch.setattr(administrator_cli, "status_client", lambda _url: client)
    return runner.invoke(cli, ["status", "--storefront-url", "http://sf"])


def test_a_reported_list_is_printed_with_its_entries(monkeypatch):
    entry = build_inactive_configured_entry()
    status = HealthResponse.from_dict(
        {"status": "healthy", "identity": build_identity_report(entry)}
    )

    result = _invoke(monkeypatch, _Client(status))

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["identity"] == {"inactive_configured": [entry]}
    assert administrator_cli.NOT_REPORTED not in result.output


def test_a_storefront_omitting_the_report_is_said_not_to_report_it(
    monkeypatch,
):
    """Spec scenario "An operator reads status from a storefront that does not
    report inactive principals"."""
    status = HealthResponse.from_dict({"status": "healthy"})

    result = _invoke(monkeypatch, _Client(status))

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["identity"] is None
    assert administrator_cli.NOT_REPORTED in result.stderr


def test_a_malformed_report_exits_naming_the_field(monkeypatch):
    """Spec scenario "A storefront sends a malformed `identity`": the command
    reports the canonical client's contract refusal, which names the field, and
    not the not-reported message. That the client refuses the status is its own
    tests'; this one gives the command the refusal as the client raises it."""
    with pytest.raises(ValueError) as malformed:
        HealthResponse.from_dict({"status": "healthy", "identity": None})
    error = StorefrontClientError(f"storefront response broke its contract: {malformed.value}")

    result = _invoke(monkeypatch, _Client(error=error))

    assert result.exit_code == 1
    assert "the status's identity field is malformed" in result.output
    assert administrator_cli.NOT_REPORTED not in result.output
