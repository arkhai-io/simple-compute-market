"""What ``buy`` records is what the commands that recover a deal read back.

``market bare-metal buy`` writes the run log that ``access``, ``result``,
``teardown``, and the introduction commands recover a deal from, through
``_recovered_deal``. Producer and consumer are both run here: ``buy`` writes a
real run log under one temporary state directory, and the deal is recovered from
it, so a change to what the producer records that the consumer cannot read fails
this test.

Only the command module's own factories are replaced, as
``docs/guidance/engineering/testing-python.md``, "A command module's factories
are its seam", asks: ``fresh_identity``,
``registry_client``, and ``payment_approval`` for the purchase,
``recovery_identity`` for the recovery, ``watchdog_probe`` where a purchase
opts into the watchdog, and ``wait_clock`` where a purchase waits out a timeout.
Configuration is a real file read by the
real loader. The seller is a fake served over loopback HTTP: it verifies each
request's version 3 signature against the buyer's principal, derives the payment
mandate through the payments kit's seller stage, accepts the buyer's lifecycle
commit, and signs every response as the listing's publisher. Payment approval is
the payments kit's real ``PaymentApproval`` over its in-memory
``FakePaymentsClient``. Nothing here is a live purchase or a real storefront.
"""

from __future__ import annotations

import base64
import json
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from arkhai_bare_metal_buyer import cli
from core_buyer import ResolvedBuyerIdentity
from core_buyer.run_log import list_runs, read_run
from market_arkhai_payments import (
    ARKHAI_PAYMENTS_MECHANISM,
    ArkhaiPaymentsConfig,
    PaymentApproval,
    PreparedApproval,
)
from market_arkhai_payments.fixtures.payments_client import FakePaymentsClient
from market_arkhai_payments.seller import PaymentSellerStage
from market_deal_lifecycle_buyer import WaitClock
from market_core.schemas import (
    Agreement,
    RateValue,
    SettlementOption,
    derive_settlement_option_id,
)
from market_identity import (
    EMPTY_BODY,
    Ed25519Signer,
    TrustedIdentitySet,
    sign_market_response,
    verify_market_request,
)
from registry_client import ListingSummary
from typer.testing import CliRunner

# Deterministic development keys and accounts for this test only; never use
# them on any network.
_BUYER = Ed25519Signer(bytes([11]) * 32)
_SELLER = Ed25519Signer(bytes([12]) * 32)
_REGISTRY = Ed25519Signer(bytes([13]) * 32)
_PAYMENTS_SERVICE = Ed25519Signer(bytes([14]) * 32)
_PAYER_ACCOUNT = "11111111-1111-4111-8111-111111111111"
_PAYEE_ACCOUNT = "22222222-2222-4222-8222-222222222222"
_DISPUTE_AUTHORITY = "33333333-3333-4333-8333-333333333333"
_PROFILE_ID = uuid.UUID(int=11)

_LISTING_ID = "listing-0001"
_PUBLISHER_ID = 7
_NEGOTIATION_ID = "negotiation-0001"
_REGISTRY_URL = "https://registry.example"
_REGISTRY_AUTHORITY = "registry-test"
# A reserved documentation address standing in for the buyer's route to a host.
_ACCESS = {"host": "192.0.2.10", "port": 22, "user": "tenant0000"}

_PAYMENTS = {
    # Never contacted: the approval's payments client is the in-memory fake.
    "service_url": "http://127.0.0.1:9",
    "fee_bps": 250,
}

# A development dispute authority the option names and the buyer's configuration
# accepts; its origin is a documentation address and is never contacted here.
_DISPUTE = {
    "interface": "arkhai.mediation.v1",
    "origin": "https://dispute.example",
    "account": _DISPUTE_AUTHORITY,
    "record_key": "example-record-key",
    "params": {},
}
_OPTION_BODY = {
    "price": {"asset": "USD/6", "rates": [RateValue(field="amount", value="1000000", per="hour")]},
    "settlement": {
        "schema": ARKHAI_PAYMENTS_MECHANISM,
        "payee_account": _PAYEE_ACCOUNT,
        "window": "P7D",
        "deposit_agreement": False,
    },
    "lifecycle": {
        "adjudication": {
            "version": 1,
            "dispute": _DISPUTE,
            "dispute_window_seconds": 120,
            "case_hold_max_seconds": None,
        },
        "delivery_deadline_seconds": 60,
    },
}
_OPTION = SettlementOption(option_id=derive_settlement_option_id(**_OPTION_BODY), **_OPTION_BODY)


class _Seller:
    """A storefront's signed negotiate, settle, and access routes, faked."""

    def __init__(self) -> None:
        self.stage = PaymentSellerStage(
            ArkhaiPaymentsConfig(
                enabled=True,
                service_identity=_PAYMENTS_SERVICE.identity,
                development_auth=True,
                **_PAYMENTS,
            )
        )
        self.transaction_id: str | None = None
        self.requests: list[tuple[str, str]] = []
        self.refusals: list[str] = []
        #: How the seller answers the buyer's commit: ``pending`` plays a seller
        #: that has not yet observed the verified receipt.
        self.commit_status = "accepted"

    def route(self, method: str, path: str, body: Any) -> tuple[str, str, dict[str, Any]]:
        """The operation and resource a route binds, and its answer."""

        if method == "POST" and path == "/api/v1/negotiate/new":
            return "negotiate_new", body["listing_id"], self._accept(body)
        lifecycle = f"/api/v1/negotiations/{_NEGOTIATION_ID}/lifecycle"
        if method == "POST" and path == lifecycle and body.get("kind") == "commit":
            outcome = ({"status": "accepted"} if self.commit_status == "accepted"
                       else {"status": "pending", "reason": "receipt not yet observed"})
            return "lifecycle_peer", _NEGOTIATION_ID, {"outcome": outcome}
        access = f"/api/v1/fulfillments/{_NEGOTIATION_ID}/access"
        if method == "GET" and path == access:
            return "bare_metal_fulfillment_access", _NEGOTIATION_ID, dict(_ACCESS)
        raise LookupError(f"{method} {path}")

    def _accept(self, body: dict[str, Any]) -> dict[str, Any]:
        proposal = body["proposal"]
        selection = proposal["settlement_selection"]
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        agreement = Agreement(
            negotiation_id=_NEGOTIATION_ID,
            listing_id=body["listing_id"],
            listing_hash="0" * 64,
            buyer=body["buyer_principal"],
            seller=_SELLER.identity.model_dump(mode="json"),
            settlement=_OPTION,
            settlement_params={
                key: value for key, value in selection["settlement"].items() if key != "schema"
            },
            amount=proposal["fields"]["amount"],
            asset=_OPTION.price_asset,
            duration_seconds=body["provision_terms"]["payload"]["duration_seconds"],
            start_utc=now,
            provision_terms=body["provision_terms"],
            accepted_at=now,
        ).model_dump(mode="json", exclude_none=True)
        data = self.stage.settlement_data(agreement)
        self.transaction_id = data.transaction_id
        return {
            "negotiation_id": _NEGOTIATION_ID,
            "action": "accept",
            "proposal": proposal,
            "accepted_provision_terms": body["provision_terms"],
            "settlement_selection": selection,
            "agreement": agreement,
            "agreement_bytes": base64.b64encode(
                json.dumps(agreement, sort_keys=True).encode("utf-8")
            ).decode("ascii"),
            "settlement_data": data.to_wire(),
            "buyer_principal": body["buyer_principal"],
            "seller_principal": _SELLER.identity.model_dump(mode="json"),
        }


@contextmanager
def _served(seller: _Seller) -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self._answer()

        def do_POST(self) -> None:
            self._answer()

        def _answer(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            body = json.loads(raw) if raw else EMPTY_BODY
            path, _, query = self.path.partition("?")
            operation, resource, payload = seller.route(self.command, path, body)
            verification = verify_market_request(
                method=self.command,
                headers=dict(self.headers),
                body=raw,
                query="?" + query if query else "",
            )
            request = verification.request
            verified = (
                request is not None
                and verification.verified
                and request.principal == _BUYER.identity
                and request.role == "buyer"
                and (request.operation, request.resource) == (operation, resource)
                and request.addressed_to(_SELLER.identity)
                and request.fresh(now=int(time.time()), max_skew=300)
            )
            seller.requests.append((self.command, path))
            if not verified:
                seller.refusals.append(f"{path}: {verification.code.value}")
            status = 200 if verified else 401
            answer = payload if verified else {"detail": verification.code.value}
            encoded = json.dumps(answer).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            # A refusal of a request with no readable identity goes unsigned, as
            # the storefront answers it.
            if request is not None:
                signed = sign_market_response(
                    signer=_SELLER,
                    status=status,
                    body=encoded,
                    request=request.binding,
                    created=int(time.time()),
                )
                for name, value in signed.headers.items():
                    self.send_header(name, value)
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, *_args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    # shutdown() returns only at serve_forever's next poll, and the library
    # has no way to wake it, so the poll is short rather than the default 0.5s.
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _config_file(path: Path) -> Path:
    identity = _REGISTRY.identity
    service = _PAYMENTS_SERVICE.identity
    path.write_text(
        f"""
[bare_metal]
registry_url = "{_REGISTRY_URL}/"
registry_authority = "{_REGISTRY_AUTHORITY}"
registry_principals = [{{scheme = "{identity.scheme.value}", identifier = "{identity.identifier}"}}]
payer_account = "{_PAYER_ACCOUNT}"

[bare_metal.arkhai_payments]
enabled = true
service_url = "{_PAYMENTS["service_url"]}"
service_identity = {{scheme = "{service.scheme.value}", identifier = "{service.identifier}"}}
fee_bps = {_PAYMENTS["fee_bps"]}
development_auth = true

[[Dispute]]
interface = "{_DISPUTE["interface"]}"
origin = "{_DISPUTE["origin"]}"
account = "{_DISPUTE["account"]}"
record_key = "{_DISPUTE["record_key"]}"
params = {{}}

[Dispute.advertisement]
mechanisms = ["{ARKHAI_PAYMENTS_MECHANISM}"]
minimum_dispute_window_seconds = 60
""".strip(),
        encoding="utf-8",
    )
    return path


def _identity(source: str) -> ResolvedBuyerIdentity:
    return ResolvedBuyerIdentity(
        profile_id=_PROFILE_ID,
        principal=_BUYER.identity,
        signer=_BUYER,
        source=source,  # type: ignore[arg-type]
    )


class _LogReadingPayments(FakePaymentsClient):
    """The kit's fake, reading the buyer's run log as each approval arrives.

    What the log holds when a request reaches the service is what a run that
    crashed then could resume from.
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.logged_at_send: list[list[dict[str, Any]]] = []

    def send_prepared(self, prepared: PreparedApproval) -> Any:
        (run,) = list_runs()
        self.logged_at_send.append(list(read_run(run.run_id, signer=_BUYER, profile_id=_PROFILE_ID)))
        return super().send_prepared(prepared)


def test_a_deal_bought_is_recovered_from_the_run_log_buy_wrote(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    # No buyer.toml: the negotiation policy is the default one.
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    config = _config_file(tmp_path / "bare-metal-buyer.toml")
    seller = _Seller()
    payments = _LogReadingPayments(signer=_PAYMENTS_SERVICE)
    listing_reads: list[str] = []

    with _served(seller) as seller_url:
        publisher = TrustedIdentitySet(identities=(_SELLER.identity,))
        listing = ListingSummary(
            id=_LISTING_ID,
            status="open",
            publisher_id=_PUBLISHER_ID,
            publisher_principals=publisher,
            storefront_url=seller_url,
            settlement_options=[_OPTION.model_dump(mode="json")],
        )

        @contextmanager
        def registry_client(buyer_config: Any, identity: ResolvedBuyerIdentity) -> Iterator[Any]:
            assert buyer_config.registry_url == _REGISTRY_URL
            assert identity.principal == _BUYER.identity

            class Registry:
                def get_listing(self, listing_id: str) -> ListingSummary:
                    listing_reads.append(listing_id)
                    return listing

            yield Registry()

        def payment_approval(buyer_config: Any, *, terms_policy: Any = None) -> PaymentApproval:
            return PaymentApproval(
                buyer_config.arkhai_payments,
                buyer_config.payer_account,
                client_for_owner=payments,
                terms_policy=terms_policy,
            )

        def no_fresh_identity() -> ResolvedBuyerIdentity:
            raise AssertionError("recovery resolved a fresh identity")

        recovered_runs: list[str] = []

        def recovery_identity(run_id: str) -> ResolvedBuyerIdentity:
            recovered_runs.append(run_id)
            return _identity("recovery")

        monkeypatch.setattr(cli, "fresh_identity", lambda: _identity("fresh"))
        monkeypatch.setattr(cli, "registry_client", registry_client)
        monkeypatch.setattr(cli, "payment_approval", payment_approval)
        monkeypatch.setattr(cli, "recovery_identity", no_fresh_identity)

        bought = CliRunner().invoke(cli.bare_metal_app, [
            "buy", _LISTING_ID, "--option-id", _OPTION.option_id,
            # A placeholder key, never a credential.
            "--ssh-public-key", "ssh-ed25519 AAAAPLACEHOLDER",
            "--duration-seconds", "3600", "--payment-timeout-seconds", "5",
            "--config", str(config),
        ])
        assert bought.exit_code == 0, bought.output
        purchase = json.loads(bought.output.strip().splitlines()[-1])
        run_id = purchase["run_id"]
        assert purchase["transaction_id"] == seller.transaction_id
        assert payments.count("approve") == 1

        monkeypatch.setattr(cli, "fresh_identity", no_fresh_identity)
        monkeypatch.setattr(cli, "recovery_identity", recovery_identity)
        reads_before_recovery = len(listing_reads)

        deal, identity, trust = cli._recovered_deal(run_id, str(config))

        # Recovery checks the recorded publisher against the registry's current
        # listing before it trusts it.
        assert listing_reads[reads_before_recovery:] == [_LISTING_ID]
        assert recovered_runs == [run_id]
        assert identity.source == "recovery"
        assert deal.buyer_principal == _BUYER.identity
        assert deal.publisher_principals == publisher
        assert deal.publisher_id == str(_PUBLISHER_ID)
        assert deal.source_registry_url == _REGISTRY_URL
        assert deal.source_registry_authority == _REGISTRY_AUTHORITY
        assert deal.seller_url == seller_url
        assert deal.listing_id == _LISTING_ID
        assert deal.negotiation_id == _NEGOTIATION_ID
        assert trust() == publisher
        # The registry's current trust equals what buy recorded, so recovery
        # records no refreshed trust.
        events = read_run(run_id, signer=_BUYER, profile_id=_PROFILE_ID)
        assert "publisher_trust_refreshed" not in {event["event"] for event in events}
        # What a completed purchase records, in order, and how its run ends: the
        # real-host bare-metal deal reads exactly these from the log buy wrote.
        assert [event["event"] for event in events] == [
            "run_started",
            "negotiation_completed",
            "settlement_request_prepared",
            "payment_approved",
            "run_ended",
        ]
        assert events[-1]["status"] == "agreed"
        # The approval request was in the log when it reached the service: the
        # body sent, under its key, for the configured service, beside the
        # Agreement bytes and settlement data it approves.
        ([*_, logged],) = payments.logged_at_send
        assert logged["event"] == "settlement_request_prepared"
        assert logged == next(event for event in events if event["event"] == "settlement_request_prepared")
        recorded = PreparedApproval.from_wire(logged["settlement_request"])
        assert payments.sent_bodies == [recorded.body]
        assert recorded.operation_key == f"approve-{seller.transaction_id}"
        assert recorded.authority.origin == _PAYMENTS["service_url"]
        assert recorded.authority.service_identity == _PAYMENTS_SERVICE.identity
        assert recorded.authority.livemode is False
        completed = next(event for event in events if event["event"] == "negotiation_completed")
        assert logged["negotiation_id"] == _NEGOTIATION_ID
        assert logged["agreement_bytes"] == completed["agreement_bytes"]
        assert logged["settlement_data"] == completed["settlement_data"]

        accessed = CliRunner().invoke(cli.bare_metal_app, [
            "access", "--run-id", run_id, "--config", str(config),
        ])
        assert accessed.exit_code == 0, accessed.output
        assert json.loads(accessed.output.strip().splitlines()[-1]) == _ACCESS

    assert seller.refusals == []
    assert seller.requests == [
        ("POST", "/api/v1/negotiate/new"),
        ("POST", f"/api/v1/negotiations/{_NEGOTIATION_ID}/lifecycle"),
        ("GET", f"/api/v1/fulfillments/{_NEGOTIATION_ID}/access"),
    ]


class _FakeWaits:
    """``buy``'s waits in fake time: sleeping advances the clock at once."""

    def __init__(self) -> None:
        self.now = 1000.0

    async def sleep(self, seconds: float) -> None:
        self.now += seconds

    def clock(self) -> WaitClock:
        return WaitClock(now=lambda: int(self.now), monotonic=lambda: self.now, sleep=self.sleep)


def _purchase(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, seller: _Seller, *options: str) -> Any:
    """Run ``buy`` against ``seller`` with ``options``, recovering as the same buyer,
    its waits in fake time."""
    monkeypatch.setattr(cli, "wait_clock", _FakeWaits().clock)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    config = _config_file(tmp_path / "bare-metal-buyer.toml")
    payments = FakePaymentsClient(signer=_PAYMENTS_SERVICE)

    with _served(seller) as seller_url:
        listing = ListingSummary(
            id=_LISTING_ID, status="open", publisher_id=_PUBLISHER_ID,
            publisher_principals=TrustedIdentitySet(identities=(_SELLER.identity,)),
            storefront_url=seller_url, settlement_options=[_OPTION.model_dump(mode="json")],
        )

        @contextmanager
        def registry_client(buyer_config: Any, identity: ResolvedBuyerIdentity) -> Iterator[Any]:
            yield type("Registry", (), {"get_listing": lambda self, listing_id: listing})()

        monkeypatch.setattr(cli, "fresh_identity", lambda: _identity("fresh"))
        monkeypatch.setattr(cli, "recovery_identity", lambda run_id: _identity("recovery"))
        monkeypatch.setattr(cli, "registry_client", registry_client)
        monkeypatch.setattr(cli, "payment_approval", lambda buyer_config, *, terms_policy=None: PaymentApproval(
            buyer_config.arkhai_payments, buyer_config.payer_account, client_for_owner=payments,
            terms_policy=terms_policy,
        ))
        return CliRunner().invoke(cli.bare_metal_app, [
            "buy", _LISTING_ID, "--option-id", _OPTION.option_id,
            # A placeholder key, never a credential.
            "--ssh-public-key", "ssh-ed25519 AAAAPLACEHOLDER",
            "--duration-seconds", "3600", *options, "--config", str(config),
        ])


def test_a_monitored_purchase_persists_its_opt_in_and_never_watches_an_unavailable_deal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``buy --watchdog`` persists the opt-in, interval and threshold for the deal
    before approval, then waits for availability. The fake seller answers no
    delivery read, so the deal never becomes available: the command exits at its
    timeout with nothing probed and the bound never stated."""
    probed: list[Any] = []
    monkeypatch.setattr(cli, "watchdog_probe", lambda access: probed.append(access))

    bought = _purchase(
        monkeypatch, tmp_path, _Seller(), "--payment-timeout-seconds", "5",
        "--watchdog", "--watchdog-interval", "7", "--watchdog-threshold", "2",
        "--delivery-timeout-seconds", "10", "--poll-interval", "5",
    )

    assert bought.exit_code == cli.UNAVAILABLE_EXIT_CODE, bought.output
    purchase, watched = (json.loads(line) for line in bought.stdout.strip().splitlines()[-2:])
    assert watched == {"run_id": purchase["run_id"], "negotiation_id": _NEGOTIATION_ID,
                       "available": False, "watchdog": None}
    state = cli.watchdog_journal().state(_NEGOTIATION_ID)
    assert (state.settings.interval_seconds, state.settings.threshold) == (7, 2)
    assert state.last_probe_at is None and state.stop is None
    assert probed == [] and "Watchdog running" not in bought.stderr
    events = [event["event"] for event in read_run(purchase["run_id"], signer=_BUYER, profile_id=_PROFILE_ID)]
    assert events.index("watchdog_opted_in") < events.index("payment_approved")


def test_a_commit_the_seller_never_acknowledges_ends_the_run_at_its_timeout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A commit still pending when the payment timeout runs out ends the run
    ``timeout`` with exit status 4, its approved payment kept at the authority."""
    seller = _Seller()
    seller.commit_status = "pending"

    bought = _purchase(monkeypatch, tmp_path, seller, "--payment-timeout-seconds", "5")

    assert bought.exit_code == cli.UNAVAILABLE_EXIT_CODE, bought.output
    ended = json.loads(bought.stdout.strip().splitlines()[-1])
    assert ended["status"] == "timeout" and ended["negotiation_id"] == _NEGOTIATION_ID
    events = read_run(ended["run_id"], signer=_BUYER, profile_id=_PROFILE_ID)
    assert [event["event"] for event in events][-2:] == ["payment_approved", "run_ended"]
    assert events[-1]["status"] == "timeout"
