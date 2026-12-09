"""The CLI's listing command is a client of the running storefront, and no
command creates a listing.

The CLI's storefront client is replaced at ``_open_storefront``, the one place
the command reaches the storefront through, so these tests show the request it
makes and the signer it opens with, not the signed transport itself;
constructing the storefront's services or its database fails the test.
"""

from __future__ import annotations

import httpx
from storefront_client import StorefrontClientError
from storefront_client.models import ListingListResponse
from typer.testing import CliRunner

from apicredits_storefront import cli, server
from arkhai_api_selling.persistence import StorefrontSQLiteClient


class _Storefront:
    """The running storefront, as the typed client reaches it."""

    def __init__(self, *, refuse: Exception | None = None) -> None:
        self.opened: list[tuple[str, object]] = []
        self.requests: list[tuple[tuple, dict]] = []
        self.refuse = refuse

    def open(self, url, signer):
        self.opened.append((url, signer))
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def list_listings(self, *, status=None, limit=50, offset=0):
        if self.refuse is not None:
            raise self.refuse
        self.requests.append(((), {"status": status, "limit": limit, "offset": offset}))
        return ListingListResponse(listings=[], count=0, limit=limit, offset=offset)


def _never_composed(*_args, **_kwargs):
    raise AssertionError("a listing command composed the storefront's services")


def _never_opened(*_args, **_kwargs):
    raise AssertionError("a listing command opened the storefront's database")


def _cli(monkeypatch, storefront: _Storefront):
    monkeypatch.setattr(cli, "_open_storefront", storefront.open)
    monkeypatch.setattr(server, "_build_api_credit_services", _never_composed)
    monkeypatch.setattr(StorefrontSQLiteClient, "__init__", _never_opened)
    return CliRunner()


def test_the_listings_command_reads_the_running_storefront_without_a_credential(
    monkeypatch,
):
    storefront = _Storefront()

    result = _cli(monkeypatch, storefront).invoke(
        cli.app, ["listings", "--status", "open", "-a", "http://seller.test"]
    )

    assert result.exit_code == 0, result.output
    assert storefront.opened == [("http://seller.test", None)]
    assert storefront.requests == [((), {"status": "open", "limit": 50, "offset": 0})]


def test_a_command_no_storefront_answers_fails_naming_where_it_was_sent(monkeypatch):
    storefront = _Storefront(refuse=httpx.ConnectError("connection refused"))

    result = _cli(monkeypatch, storefront).invoke(
        cli.app,
        ["listings", "-a", "http://seller.test"],
    )

    assert result.exit_code == 1
    assert "no storefront answered at http://seller.test (ConnectError)" in result.output


def test_a_refused_read_fails_with_the_storefronts_reason(monkeypatch):
    storefront = _Storefront(
        refuse=StorefrontClientError("storefront persistence is not initialized", status_code=503)
    )

    result = _cli(monkeypatch, storefront).invoke(
        cli.app, ["listings", "-a", "http://seller.test"]
    )

    assert result.exit_code == 1
    assert "refused: storefront persistence is not initialized" in result.output


def test_no_command_publishes_a_listing(monkeypatch):
    """The storefront derives its listings from its authority's routes and its offers."""
    storefront = _Storefront()

    result = _cli(monkeypatch, storefront).invoke(
        cli.app, ["publish", "--resource-id", "svc-quota", "-a", "http://seller.test"]
    )

    assert result.exit_code == 2
    assert "No such command 'publish'" in result.output
    assert storefront.opened == []
