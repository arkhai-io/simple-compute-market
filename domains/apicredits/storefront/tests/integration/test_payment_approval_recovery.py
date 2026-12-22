"""An API-credit buyer's payment approval, lost and resumed from its run log, against the served storefront.

Application integration: the production ``market credits buy`` and ``market
credits settle --from`` commands run against the storefront's negotiation and
settle routes, the admission core, the API-credit negotiation runtime, SQLite
persistence and the payment settlement service, served on loopback. The buyer
negotiates the payments option and approves its mandate at the kit's in-process
payments engine, which the storefront's settlement reads too. The engine keeps
every approval it answers and loses its answer to each of the buy's sends, so
the buy ends with the operation's outcome unknown to it; the resume then
recovers it from the run log.

The buyer's collaborators are replaced at the seams they resolve through: its
identity, registry configuration and discovery (``common``,
``buy_cli.query_registry_for_matches_multi``, and ``fetch_listing_dict`` in
core and ``common``, behind the publisher-trust refreshes), its configuration
(``load_user_config`` where the settlement policy and the payment approval read
it), and its payments service (``payments.payment_approval``, the command's
factory). The configuration is a mapping the test changes between the buy and
a resume, to stand for an operator editing it. The credits issuance authority
and the quota hold are controlled fakes. Every key and account is a
deterministic development value, never to be used on a network.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
import time
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
import typer
from arkhai_apicredits_buyer import buy_cli, common, payments, settle_cli, settlement_composition
from arkhai_apicredits_buyer.cli import app as buyer_app
from core_buyer import orchestration, orchestrator
from core_buyer.buyer_config import ResolvedBuyerIdentity
from core_buyer.registry_config import RegistryAuthority
from core_buyer.deal_helpers import SETTLEMENT_REQUEST_PREPARED, open_run_log
from core_buyer.run_log import exclusive_run, list_runs, read_run
from fastapi import FastAPI
from market_arkhai_payments import (
    ARKHAI_PAYMENTS_MECHANISM,
    ArkhaiPaymentsConfig,
    PaymentApproval,
    PreparedApproval,
    servicing_stage,
)
from market_arkhai_payments.buyer import APPROVAL_SEND_ATTEMPTS
from market_arkhai_payments.fixtures import FakePaymentsClient
from market_identity import TrustedIdentitySet
from typer.testing import CliRunner

import apicredits_storefront.container as container
from apicredits_storefront import settlement_stages as seller_settlement_stages
from apicredits_storefront.controllers.negotiate_controller import router as negotiate_router
from apicredits_storefront.controllers.settle_controller import router as settle_router
from apicredits_storefront.controllers.settle_controller import settlements_router
from apicredits_storefront.domain_runtime import get_market_domain_contract
from apicredits_storefront.negotiation_runtime import build_api_credit_negotiation_runtime
from apicredits_storefront.services.payment_settlement_service import (
    ApiCreditPaymentSettlementService,
)
from apicredits_storefront.settlement_composition import SELLER_STAGES
from tests._settings_overrides import settings_overrides
from tests.admission import admitted
from tests.integration.credit_negotiation import (
    BUYER_SIGNER,
    LISTING_ID,
    PAYER_ACCOUNT,
    PAYMENTS_SERVICE,
    SELLER_SIGNER,
    QuotaHolds,
    payment_authority,
    payment_option,
)
from tests.loopback import serving

_DOMAIN = get_market_domain_contract()
_IDENTITY = ResolvedBuyerIdentity(
    profile_id=uuid.UUID("11111111-1111-4111-8111-111111111111"),
    principal=BUYER_SIGNER.identity,
    signer=BUYER_SIGNER,
    source="primary",
)
_REGISTRY_URL = "http://registry"
#: The payments service the buyer's configuration names, and another. Nothing
#: calls either: approvals reach the in-process engine through the factory.
_PAYMENTS_URL = "http://127.0.0.1:9"
_MOVED_PAYMENTS_URL = "http://127.0.0.1:10"
_RATE = 70
_QUANTITY = 3
#: The issued key's public part; a secret would need the canonical issuance
#: identity only the real credits authority gives.
_CREDENTIALS = {"key_id": "ak_test"}


class WallClockPayments(FakePaymentsClient):
    """Approves at the engine's clock, set to the wall clock, as the payments service does.

    The kit fake's own approval signs at a fixed instant, which lies past a
    mandate accepted now and expiring after its approval window.
    """

    def approve(self, mandate, *, agreement=None):
        self.calls.append(("approve", agreement is not None))
        self.observed_at = int(time.time())
        self.engine.fund(PAYER_ACCOUNT, "USD/2", 10**12)
        self.receipt = self.engine.approve(mandate, account=PAYER_ACCOUNT)
        return self.receipt


class FakeWaitClock:
    """The resume's wait clock in fake time: each pause advances ``monotonic`` and returns at once."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds

    def wait_clock(self) -> payments.WaitClock:
        return payments.WaitClock(sleep=self.sleep, monotonic=lambda: self.now)


class Issuer:
    """The credits authority: issues each paid negotiation's credits, and counts them."""

    def __init__(self) -> None:
        self.issued: list[str] = []

    async def fulfill(self, *, evidence, retry_uncertain, db, credits_client):
        self.issued.append(evidence.negotiation_id)
        return {
            "status": "fulfilled",
            "fulfillment_uid": "grant-1",
            "connection_details": "credits issued",
            "tenant_credentials": dict(_CREDENTIALS),
        }


def _payments_config(*, service_url: str = _PAYMENTS_URL, attach_agreement: bool = False) -> dict:
    return {
        "enabled": True,
        "service_url": service_url,
        "service_identity": PAYMENTS_SERVICE.identity.model_dump(mode="json"),
        "fee_bps": 250,
        "development_auth": True,
        "attach_agreement": attach_agreement,
    }


@pytest.fixture
async def storefront(db, fake_capacity, key_records, monkeypatch):
    """The served negotiation and settle routes, approving at one shared payments engine."""
    engine = WallClockPayments(signer=PAYMENTS_SERVICE)
    stage = servicing_stage(
        ArkhaiPaymentsConfig.model_validate(_payments_config()), client_for_owner=engine,
    )
    issuer = Issuer()
    composition = SimpleNamespace(
        arkhai_payments_stage=stage, domain=SimpleNamespace(fulfillment=issuer),
    )
    composition.payment_service = lambda store: ApiCreditPaymentSettlementService(
        db=store, composition=composition, stage=stage, mechanism=ARKHAI_PAYMENTS_MECHANISM,
    )
    runtime = build_api_credit_negotiation_runtime(
        _DOMAIN,
        accepted_obligation_dispatch={ARKHAI_PAYMENTS_MECHANISM: None},
        settlement_artifacts_builder=lambda agreement: SELLER_STAGES[
            agreement["settlement"]["settlement"]["schema"]
        ].agreement_artifacts(agreement, composition),
    )
    monkeypatch.setattr(seller_settlement_stages, "build_capacity_runtime", lambda _factory: QuotaHolds())
    monkeypatch.setattr(container, "resolved_sqlite_client", db)
    monkeypatch.setattr(container, "resolved_negotiation_runtime", runtime)
    monkeypatch.setattr(container, "resolved_marketplace_signer", SELLER_SIGNER)
    monkeypatch.setattr(container, "resolved_settlement_composition", composition)
    await db.update_listing(
        listing_id=LISTING_ID,
        settlement_options=[payment_option(_RATE).model_dump(mode="json")],
    )
    app = FastAPI()
    app.include_router(negotiate_router)
    app.include_router(settle_router)
    app.include_router(settlements_router)
    with settings_overrides(**{
        "identity.scheme": "ed25519",
        "identity.identifier": SELLER_SIGNER.identity.identifier,
        "capacity.hold_ttl_seconds": 300,
    }):
        with serving(admitted(app)) as base_url:
            yield SimpleNamespace(base_url=base_url, db=db, engine=engine, issuer=issuer)


@pytest.fixture
def buyer(storefront, monkeypatch, tmp_path):
    """The buyer's identity, registry and payments service; returns its configuration."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    publishers = TrustedIdentitySet(identities=(SELLER_SIGNER.identity,))
    listing = {
        "listing_id": LISTING_ID,
        "storefront_url": storefront.base_url,
        "publisher_id": 7,
        "source_registry_url": _REGISTRY_URL,
        "source_registry_authority": "registry",
        "publisher_principals": publishers.model_dump(mode="json"),
        "settlement_options": [payment_option(_RATE).model_dump(mode="json")],
    }
    seams = {
        "resolve_fresh_buyer_identity": lambda: _IDENTITY,
        "resolve_recovery_buyer_identity": lambda _run_id: _IDENTITY,
        "resolve_indexer_urls": lambda **_kw: [_REGISTRY_URL],
        "resolve_indexer_urls_for_schema": lambda *_a, **_kw: [_REGISTRY_URL],
        "resolve_registry_authorities": lambda urls: {
            url: RegistryAuthority(authority="registry", principals=publishers) for url in urls
        },
        "resolve_registry_api_keys": lambda: {},
    }
    for name, seam in seams.items():
        monkeypatch.setattr(common, name, seam)
    monkeypatch.setattr(buy_cli, "query_registry_for_matches_multi", lambda *_a, **_kw: [dict(listing)])
    for module in (orchestrator, orchestration, common):
        monkeypatch.setattr(module, "fetch_listing_dict", lambda *_a, **_kw: dict(listing))
    config: dict[str, Any] = {
        "Settlement": {
            "schema_version": 1,
            "priority": [ARKHAI_PAYMENTS_MECHANISM],
            "arkhai_payments": _payments_config(),
        },
        "apicredits": {"payer_account": PAYER_ACCOUNT},
        "Dispute": [payment_authority()],
    }
    for module in (settlement_composition, payments):
        monkeypatch.setattr(module, "load_user_config", lambda: config)
    monkeypatch.setattr(
        payments, "payment_approval",
        lambda settings, payer: PaymentApproval(settings, payer, client_for_owner=storefront.engine),
    )
    # The resume's settlement wait runs in fake time: its bound is never spent.
    monkeypatch.setattr(settle_cli, "wait_clock", FakeWaitClock().wait_clock)
    return config


def _message(result) -> str:
    """The command's output with its error panel's border removed and its lines joined."""
    return " ".join(result.output.translate(str.maketrans("", "", "│╭╮╰╯─")).split())


def _events(run_id: str) -> list[dict]:
    return list(read_run(run_id, signer=BUYER_SIGNER))


def _resume(run_id: str) -> list[str]:
    return [
        "credits", "settle", "--from", run_id,
        "--poll-interval", "5", "--settlement-timeout", "600",
    ]


async def _lost_approval(storefront) -> tuple[str, PreparedApproval]:
    """Buy, every send's answer lost; return the run and the request its log recorded."""
    engine = storefront.engine
    engine.lose_approval_responses = APPROVAL_SEND_ATTEMPTS

    bought = await asyncio.to_thread(
        CliRunner().invoke, buyer_app,
        ["credits", "buy", "--quantity", str(_QUANTITY), "--yes", "--poll-interval", "0.1"],
    )

    # The service approved once, and the buy never learned it: it sent the
    # same request under the same key each time, and started no other operation.
    assert bought.exit_code != 0, bought.output
    (run,) = list_runs()
    logged = _events(run.run_id)
    names = [event["event"] for event in logged]
    assert "payment_approved" not in names and "settlement_submitted" not in names
    [prepared] = [event for event in logged if event["event"] == "settlement_request_prepared"]
    recorded = PreparedApproval.from_wire(prepared["settlement_request"])
    assert names.index("settlement_request_prepared") > names.index("negotiation_completed")
    assert engine.count("approve") == 1 and list(engine.operations) == [recorded.operation_key]
    assert engine.sent_bodies == [recorded.body] * APPROVAL_SEND_ATTEMPTS
    assert recorded.authority.origin == _PAYMENTS_URL
    assert storefront.issuer.issued == []
    return run.run_id, recorded


def _issued_once(storefront, run_id: str, recorded: PreparedApproval) -> None:
    """One approval at the engine, answered to the resume, and one issuance."""
    engine = storefront.engine
    assert engine.sent_bodies[-1] == recorded.body
    assert engine.count("approve") == 1 and list(engine.operations) == [recorded.operation_key]
    logged = _events(run_id)
    [approved] = [event for event in logged if event["event"] == "payment_approved"]
    assert approved["transaction_id"] == recorded.transaction_id
    assert [event["event"] for event in logged].count("settlement_request_prepared") == 1
    assert len(storefront.issuer.issued) == 1
    [delivered] = [event for event in logged if event["event"] == "credentials_delivered"]
    assert delivered["credentials"]["key_id"] == _CREDENTIALS["key_id"]


async def test_a_lost_approval_is_recovered_from_the_run_log(storefront, buyer) -> None:
    run_id, recorded = await _lost_approval(storefront)

    resumed = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

    # The resume sent the recorded request again and the service answered it
    # from the original operation: one approval, and one issuance of credits.
    assert resumed.exit_code == 0, resumed.output
    _issued_once(storefront, run_id, recorded)


async def test_a_resume_after_attach_agreement_changed_sends_the_recorded_request(
    storefront, buyer,
) -> None:
    run_id, recorded = await _lost_approval(storefront)
    assert recorded.request.attachments is None
    # The operator turns on attaching the Agreement to approvals.
    buyer["Settlement"]["arkhai_payments"] = _payments_config(attach_agreement=True)

    resumed = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

    # The request sent is the recorded one, without the Agreement the current
    # configuration would attach, so the service answered it from the original
    # operation rather than refusing its key as reused.
    assert resumed.exit_code == 0, resumed.output
    _issued_once(storefront, run_id, recorded)
    assert storefront.engine.calls.count(("approve", False)) == 1


async def test_a_resume_to_another_payments_origin_sends_nothing_until_it_is_restored(
    storefront, buyer,
) -> None:
    run_id, recorded = await _lost_approval(storefront)
    engine = storefront.engine
    sent = len(engine.sent_bodies)
    # The operator points the buyer at another payments origin.
    buyer["Settlement"]["arkhai_payments"] = _payments_config(service_url=_MOVED_PAYMENTS_URL)

    refused = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

    # Refused before any send, naming the run, the recorded service and the
    # configured one: a key the configured service never received would start a
    # second operation there.
    assert refused.exit_code == 2, refused.output
    message = " ".join(refused.output.split())
    assert run_id in message and recorded.authority.describe() in message
    assert replace(recorded.authority, origin=_MOVED_PAYMENTS_URL).describe() in message
    assert len(engine.sent_bodies) == sent and engine.count("send_prepared") == sent
    logged = _events(run_id)
    assert logged[-1]["event"] == "run_ended" and logged[-1]["status"] == "error"
    assert "payment_approved" not in [event["event"] for event in logged]
    assert storefront.issuer.issued == []

    # The configuration names the recorded service again; resumed, the run
    # recovers the original operation.
    buyer["Settlement"]["arkhai_payments"] = _payments_config()
    resumed = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

    assert resumed.exit_code == 0, resumed.output
    _issued_once(storefront, run_id, recorded)


async def test_overlapping_resumes_send_one_request_and_the_second_refuses(storefront, buyer) -> None:
    run_id, recorded = await _lost_approval(storefront)
    sent = len(storefront.engine.sent_bodies)

    # Another process is resuming the run.
    with exclusive_run(run_id):
        refused = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

    assert refused.exit_code != 0
    assert f"run {run_id} is in use by another command" in _message(refused)
    assert len(storefront.engine.sent_bodies) == sent
    assert storefront.issuer.issued == []

    # Once that ends, the resume sends the one recorded request.
    resumed = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

    assert resumed.exit_code == 0, resumed.output
    assert storefront.engine.sent_bodies[sent:] == [recorded.body]
    _issued_once(storefront, run_id, recorded)


async def test_a_resume_during_the_buy_is_refused_and_recovers_once_it_ends(
    storefront, buyer, monkeypatch,
) -> None:
    overlapping: list[str] = []

    class ResumedBeside(PaymentApproval):
        def approve(self, *args, **kwargs):
            # The buy has logged its acceptance and recorded no request yet: a
            # resume starting now would find none and prepare its own.
            if not overlapping:
                overlapping.append("started")
                (run,) = list_runs()
                try:
                    settle_cli.run_settle_from_log(
                        identity=_IDENTITY, run_id=run.run_id, escrow_uid=None,
                        evm_address=None, evm_private_key=None, chain_name=None,
                        poll_interval=5, settlement_timeout=600,
                    )
                except typer.BadParameter as refusal:
                    overlapping.append(str(refusal))
            return super().approve(*args, **kwargs)

    monkeypatch.setattr(
        payments, "payment_approval",
        lambda settings, payer: ResumedBeside(settings, payer, client_for_owner=storefront.engine),
    )

    run_id, recorded = await _lost_approval(storefront)

    assert overlapping == [
        "started", f"run {run_id} is in use by another command; run it again once that ends",
    ]

    resumed = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

    assert resumed.exit_code == 0, resumed.output
    _issued_once(storefront, run_id, recorded)


@pytest.mark.parametrize(
    ("damage", "refusal"),
    [
        (lambda wire: {**wire, "body": "{}"}, "conflicting recorded settlement requests"),
        (lambda wire: "not a request", "malformed recorded settlement request"),
    ],
    ids=["conflicting", "malformed"],
)
async def test_a_run_whose_recorded_requests_are_unsound_sends_nothing_on_resume(
    storefront, buyer, damage, refusal,
) -> None:
    run_id, _ = await _lost_approval(storefront)
    sent = len(storefront.engine.sent_bodies)
    [prepared] = [event for event in _events(run_id) if event["event"] == "settlement_request_prepared"]
    # A second record for the negotiation that is not the first: a different
    # request, as a racing resume would have left, or one that is no request at all.
    open_run_log(run_id, signer=BUYER_SIGNER, profile_id=_IDENTITY.profile_id).event(
        SETTLEMENT_REQUEST_PREPARED,
        negotiation_id=prepared["negotiation_id"],
        settlement_request=damage(prepared["settlement_request"]),
    )

    refused = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

    assert refused.exit_code != 0
    assert refusal in _message(refused)
    assert len(storefront.engine.sent_bodies) == sent
    assert storefront.issuer.issued == []
