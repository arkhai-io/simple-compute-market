"""The listing entry points: the publish route reaches the composed listing
service with what was asked, and the CLI's listing commands are clients of the
running storefront.

The commands' client sends through ``cli._transport``, which these tests give a
storefront that answers in memory; constructing the storefront's services or its database fails
the test. Every key is a deterministic development value, never for a public
network.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import injected_time
from market_identity import Ed25519Signer, RequestBinding
from market_identity.fixtures.messages import build_signed_response
from typer.testing import CliRunner

from apicredits_storefront import cli, server
from apicredits_storefront.controllers.listings_controller import publish_from_quota
from apicredits_storefront.generated.models import ListingPublication
from apicredits_storefront.utils import config as storefront_config
from apicredits_storefront.utils import sqlite_client as sqlite_module
from tests._settings_overrides import replaced_setting

SELLER = Ed25519Signer(b"\x22" * 32)


class _ListingService:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def publish_from_quota(self, **request):
        self.calls.append(request)
        return {"status": "created", "listing_id": "L-1"}


async def test_the_publish_route_passes_the_submitted_settlement_clauses():
    service = _ListingService()
    clauses = [{"mechanism": "arkhai.payments.v1", "asset": "usd"}]

    await publish_from_quota(
        ListingPublication(resource_id="svc-quota", service_name="Acme", settlement_clauses=clauses),
        service,
    )

    assert service.calls[0]["settlement_clauses"] == clauses


class _Storefront:
    """The running storefront, as the commands' client reaches it: it signs each answer
    whose request is signed."""

    def __init__(self, *, status: int = 200, body: object = None, unreachable: bool = False) -> None:
        self.status = status
        self.body = body or {"status": "created", "listing_id": "L-1"}
        self.unreachable = unreachable
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.unreachable:
            raise httpx.ConnectError("connection refused")
        self.requests.append(request)
        body = json.dumps(self.body).encode()
        if "Market-Operation" not in request.headers:
            return httpx.Response(self.status, content=body, headers={"Content-Type": "application/json"})
        signed = build_signed_response(
            signer=SELLER,
            request=RequestBinding(
                method=request.method,
                operation=request.headers["Market-Operation"],
                resource=request.headers.get("Market-Resource"),
                request_id=request.headers["Market-Request-ID"],
            ),
            status=self.status,
            body=body,
            created=injected_time.now(),
        )
        return httpx.Response(signed.status, headers=signed.headers, content=signed.body)


def _never_composed(*_args, **_kwargs):
    raise AssertionError("a listing command composed the storefront's services")


def _never_opened(*_args, **_kwargs):
    raise AssertionError("a listing command opened the storefront's database")


def _cli(monkeypatch, storefront: _Storefront):
    monkeypatch.setattr(cli, "_transport", lambda: httpx.MockTransport(storefront))
    monkeypatch.setattr(storefront_config, "resolve_identity_signer", lambda: SELLER)
    monkeypatch.setattr(
        storefront_config,
        "resolve_identity_config",
        lambda: SimpleNamespace(principal=SELLER.identity),
    )
    monkeypatch.setattr(server, "_build_api_credit_services", _never_composed)
    monkeypatch.setattr(sqlite_module.SQLiteClient, "__init__", _never_opened)
    return CliRunner()


def test_the_publish_command_creates_through_the_running_storefront(monkeypatch):
    storefront = _Storefront()

    result = _cli(monkeypatch, storefront).invoke(
        cli.app,
        [
            "publish",
            "--resource-id",
            "svc-quota",
            "--service-name",
            "Acme",
            "--storefront-url",
            "http://seller.test",
        ],
    )

    assert result.exit_code == 0, result.output
    (request,) = storefront.requests
    assert str(request.url) == "http://seller.test/api/v1/listings/publish-from-quota"
    assert (request.headers["Market-Role"], request.headers["Market-Operation"]) == ("seller", "create_listing")
    assert json.loads(request.content)["resource_id"] == "svc-quota"
    assert '"listing_id": "L-1"' in result.output


def test_the_listings_command_reads_the_running_storefront_without_a_credential(
    monkeypatch,
):
    storefront = _Storefront(body={"listings": [], "count": 0, "limit": 5, "offset": 0})

    result = _cli(monkeypatch, storefront).invoke(
        cli.app, ["listings", "--status", "open", "-a", "http://seller.test"]
    )

    assert result.exit_code == 0, result.output
    (request,) = storefront.requests
    assert request.url.path == "/api/v1/listings"
    assert dict(request.url.params) == {"status": "open", "limit": "50"}
    assert "Signature" not in request.headers


def test_a_command_no_storefront_answers_fails_naming_where_it_was_sent(monkeypatch):
    storefront = _Storefront(unreachable=True)

    result = _cli(monkeypatch, storefront).invoke(
        cli.app,
        ["publish", "--resource-id", "svc-quota", "--service-name", "Acme", "-a", "http://seller.test"],
    )

    assert result.exit_code == 1
    assert "no storefront answered at http://seller.test (ConnectError)" in result.output


def test_a_refused_create_fails_with_the_storefronts_reason(monkeypatch):
    storefront = _Storefront(
        status=503, body={"detail": "settlement mechanism alkahest.v1 cannot be reached yet"}
    )

    result = _cli(monkeypatch, storefront).invoke(
        cli.app,
        ["publish", "--resource-id", "svc-quota", "--service-name", "Acme", "-a", "http://seller.test"],
    )

    assert result.exit_code == 1
    assert "refused: settlement mechanism alkahest.v1 cannot be reached yet" in result.output


def test_publishing_an_alkahest_rate_refuses_a_retired_address_book_key(monkeypatch):
    """Spec scenario "A retired key is stated", through a command run without
    the server's startup refusal: the chain's escrow is not resolved from the
    built-in addresses, and the key and the table are named."""
    storefront = _Storefront()
    runner = _cli(monkeypatch, storefront)
    monkeypatch.setattr(storefront_config, "CHAINS", {"anvil": object()})
    monkeypatch.setattr(
        cli,
        "get_erc20_escrow_obligation_default",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("an escrow was resolved")
        ),
    )

    with replaced_setting(
        "chains",
        {"anvil": {"rpc_url": "http://anvil.test", "alkahest_address_config_path": "/book.json"}},
    ):
        result = runner.invoke(
            cli.app,
            [
                "publish",
                "--resource-id",
                "svc-quota",
                "--service-name",
                "Acme",
                "--price-per-token",
                "1",
                "--token",
                "0x0000000000000000000000000000000000000001",
                "--chain",
                "anvil",
                "-a",
                "http://seller.test",
            ],
        )

    assert result.exit_code == 2
    assert "[Chains.anvil].alkahest_address_config_path is retired" in result.output
    assert "[Settlement.alkahest.address_books]" in result.output
    assert "/book.json" not in result.output
    assert storefront.requests == []
