"""`market-storefront publish` is a client of the storefront's publication loop."""

from __future__ import annotations

import ast
import inspect
import json

import httpx
import pytest
import typer
from market_capacity_publication.approval_contract import (
    ApprovalListResponse,
    ApproveResponse,
)
from storefront_client import StorefrontClientError
from typer.testing import CliRunner

from market_storefront import cli_publish
from tests.fixtures.publication_cycle import build_cycle_report


class _Client:
    def __init__(self, report=None, pages=None, error=None):
        self.report = report
        self.pages = list(pages or [])
        self.calls: list[tuple] = []
        self.error = error

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def admin_run_lifecycle_cycle(self, loop):
        self.calls.append(("run", loop))
        if self.error is not None:
            raise self.error
        return self.report

    def admin_dry_run_lifecycle_cycle(self, loop):
        self.calls.append(("dry_run", loop))
        return self.report

    def list_listings(self, *, status, limit):
        self.calls.append(("list", status))
        listings = self.pages.pop(0) if self.pages else []
        return type("Page", (), {"listings": listings})()

    def close_listing(self, listing_id):
        self.calls.append(("close", listing_id))

    def authenticated_request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        if self.error is not None:
            raise self.error
        return self.report


@pytest.fixture
def app():
    application = typer.Typer()
    cli_publish.register(application)
    return application


def _invoke(app, monkeypatch, client, *args):
    monkeypatch.setattr(cli_publish, "_admin_client", lambda _url: client)
    monkeypatch.setattr(cli_publish, "_seller_client", lambda _url: client)
    monkeypatch.setattr(cli_publish, "_resolve_url", lambda _url: "http://sf")
    return CliRunner().invoke(app, ["publish", *args])


def test_a_run_advances_exactly_one_publication_cycle(app, monkeypatch):
    client = _Client(report=build_cycle_report())

    result = _invoke(app, monkeypatch, client)

    assert result.exit_code == 0, result.output
    assert client.calls == [("run", "publication")]
    assert "publish: 1" in result.output


def test_a_storefront_nothing_answers_for_is_reported_without_a_traceback(
    app, monkeypatch
):
    refused = httpx.ConnectError(
        "connection refused",
        request=httpx.Request("POST", "http://127.0.0.1:9/api/v1/admin/lifecycle"),
    )

    result = _invoke(app, monkeypatch, _Client(error=refused))

    assert result.exit_code == 1
    assert "no storefront answered at http://127.0.0.1:9 (ConnectError)" in result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)


def test_dry_run_previews_without_advancing(app, monkeypatch):
    client = _Client(report=build_cycle_report(dry_run=True))

    result = _invoke(app, monkeypatch, client, "--dry-run")

    assert result.exit_code == 0, result.output
    assert client.calls == [("dry_run", "publication")]


def test_abort_all_seller_closes_every_open_listing(app, monkeypatch):
    listing = type("L", (), {"listing_id": "l-1"})()
    client = _Client(pages=[[listing]])

    result = _invoke(app, monkeypatch, client, "--abort-all")

    assert result.exit_code == 0, result.output
    assert ("close", "l-1") in client.calls
    assert not any(call[0] in {"run", "dry_run"} for call in client.calls)


@pytest.mark.parametrize(
    "retired",
    ["--settlement", "--max-duration-seconds", "--watch", "--inventory", "--db"],
)
def test_retired_options_are_refused(app, monkeypatch, retired):
    result = _invoke(app, monkeypatch, _Client(report=build_cycle_report()), retired, "x")

    assert result.exit_code != 0


def test_the_command_never_opens_the_storefront_database():
    tree = ast.parse(inspect.getsource(cli_publish))
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    } | {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }

    assert "sqlite3" not in imported
    assert not any("sqlite_client" in name for name in imported)


_KEY = "storefront-derivation.v1:" + "a" * 62
_DIGEST = "sha256:" + "1" * 64
_CURRENT = "sha256:" + "2" * 64


def _refusal(status: int, **detail) -> StorefrontClientError:
    """A refused request as the client raises it, with the signed answer's body."""
    return StorefrontClientError(
        f"returned {status}",
        status_code=status,
        body={"detail": {"message": "refused", "retryable": False, **detail}},
    )


@pytest.mark.parametrize(
    "status, detail, shown",
    [
        (404, {"code": "candidate_unknown"}, ["candidate_unknown"]),
        (
            503,
            {
                "code": "candidate_unavailable", "retryable": True,
                "site_id": "site-a", "reason": "settlement_mechanism_unknown",
                "failed_sites": [{"site_id": "site-b", "reason": "site_projection_unknown"}],
            },
            [
                "candidate_unavailable, retryable", "site: site-a",
                "reason: settlement_mechanism_unknown",
                "failed site site-b: site_projection_unknown",
            ],
        ),
        (422, {"code": "terms_digest_malformed"}, ["terms_digest_malformed"]),
        (
            409,
            {"code": "terms_digest_stale", "current_digest": _CURRENT},
            ["terms_digest_stale", f"current terms digest: {_CURRENT}"],
        ),
    ],
    ids=["unknown", "unavailable", "malformed", "stale"],
)
def test_a_refused_approval_prints_its_code_and_fails(app, monkeypatch, status, detail, shown):
    client = _Client(error=_refusal(status, **detail))

    result = _invoke(app, monkeypatch, client, "approve", _KEY, "--terms", _DIGEST, "--epoch", "0")

    assert result.exit_code == 1
    for text in shown:
        assert text in result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)


def test_approve_sends_one_signed_approval_as_the_administrator(app, monkeypatch):
    """The command signs through the administrator client, the operator's, and
    never the seller's."""
    client = _Client(report=ApproveResponse(
        derivation_key=_KEY, terms_digest=_DIGEST, epoch=0, approved_by="operator",
        approved_at="2026-01-01T00:00:00.000Z", recorded=True, site_id="site-a",
    ).model_dump(mode="json"))
    monkeypatch.setattr(cli_publish, "_admin_client", lambda _url: client)
    monkeypatch.setattr(cli_publish, "_resolve_url", lambda _url: "http://sf")
    monkeypatch.setattr(
        cli_publish, "_seller_client",
        lambda _url: pytest.fail("an approval is not the seller's"),
    )

    result = CliRunner().invoke(app, ["publish", "approve", _KEY, "--terms", _DIGEST, "--epoch", "2"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["recorded"] is True
    ((method, path, kwargs),) = client.calls
    assert (method, path) == ("POST", "/api/v1/admin/publication-approvals")
    assert (kwargs["role"], kwargs["operation"]) == ("admin", "admin_approve_publication")
    assert kwargs["body"] == {"derivation_key": _KEY, "terms_digest": _DIGEST, "epoch": 2}


def test_approvals_prints_what_the_storefront_lists(app, monkeypatch):
    client = _Client(report=ApprovalListResponse(
        mode="operator", sites=[{"site_id": "site-a", "status": "derived"}]
    ).model_dump(mode="json"))

    result = _invoke(app, monkeypatch, client, "approvals")

    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["sites"][0]["site_id"] == "site-a"
    ((method, _path, kwargs),) = client.calls
    assert (method, kwargs["operation"]) == ("GET", "admin_list_publication_approvals")


def test_a_preview_prints_each_awaiting_entry_with_its_approval_command(app, monkeypatch):
    report = build_cycle_report(dry_run=True, actions=[
        {
            "action": "awaiting_approval", "reason": "awaiting_approval",
            "site_id": "site-a", "pool_id": "broker-a", "derivation_key": _KEY,
            "terms_digest": _DIGEST, "epoch": 3, "terms": {"gpu_model": "H100"},
        },
        {
            "action": "awaiting_approval", "reason": "awaiting_approval",
            "site_id": "site-a", "pool_id": "broker-b", "listing_id": "l-1",
            "derivation_key": "storefront-derivation.v1:" + "b" * 62,
            "approved_digest": _DIGEST, "pending_digest": _CURRENT,
            "fields": ["accepted_escrows"], "epoch": 1, "terms": {"gpu_model": "H100"},
        },
    ])

    result = _invoke(
        app, monkeypatch, _Client(report=report), "--dry-run", "-a", "http://seller"
    )

    assert result.exit_code == 0, result.output
    assert (
        f"market-storefront publish approve {_KEY} --terms {_DIGEST} --epoch 3 "
        "--storefront-url http://seller"
        in result.output
    )
    assert f"--terms {_CURRENT} --epoch 1 " in result.output
    assert "epoch: 3" in result.output
    assert f"pending digest: {_CURRENT}" in result.output
    assert "differing fields: accepted_escrows" in result.output
    assert '"gpu_model": "H100"' in result.output


def test_an_approval_without_an_epoch_sends_nothing(app, monkeypatch):
    client = _Client()

    result = _invoke(app, monkeypatch, client, "approve", _KEY, "--terms", _DIGEST)

    assert result.exit_code == 2, result.output
    assert client.calls == []


def test_a_withdrawn_approval_is_printed_and_fails_without_being_resent(app, monkeypatch):
    client = _Client(error=_refusal(
        503, code="candidate_unavailable", retryable=True,
        reason="withdrawn_during_approval",
    ))

    result = _invoke(
        app, monkeypatch, client, "approve", _KEY, "--terms", _DIGEST, "--epoch", "0"
    )

    assert result.exit_code == 1
    assert "Refused: candidate_unavailable, retryable" in result.output
    assert "reason: withdrawn_during_approval" in result.output
    assert len(client.calls) == 1


def test_approvals_prints_each_awaiting_entrys_approval_command(app, monkeypatch):
    client = _Client(report=ApprovalListResponse(mode="operator", sites=[{
        "site_id": "site-a", "status": "derived",
        "awaiting": [{"derivation_key": _KEY, "terms_digest": _DIGEST, "epoch": 4}],
    }]).model_dump(mode="json"))

    result = _invoke(app, monkeypatch, client, "approvals")

    assert result.exit_code == 0, result.output
    (entry,) = json.loads(result.output)["sites"][0]["awaiting"]
    assert entry["approve_command"] == (
        f"market-storefront publish approve {_KEY} --terms {_DIGEST} --epoch 4"
    )

