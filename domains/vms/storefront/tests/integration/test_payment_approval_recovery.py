"""A VM buyer's payment approval, lost and resumed from its run log, against the served storefront.

Application integration: the production VM buyer command runs against the VM
storefront served on loopback, with its SQLite persistence, the installed
recurring wiring and its payments settle path and lifecycle routes mounted
(``tests.recurring_world``). The buyer negotiates the published on-demand
option and approves its mandate at the in-process payments engine, which the
storefront's settlement reads too. The engine keeps every approval it answers
and loses its answer to each of the buy's sends, so the buy ends with the
operation's outcome unknown to it. ``market settle --from`` then resumes the
run from its log. The buyer CLI's collaborators are replaced as
``tests.buyer_command`` says, and its configuration is rewritten between the
buy and a resume to stand for an operator changing it.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace

import typer
from arkhai_vms_buyer import settle_cli
from arkhai_vms_buyer.cli import app as buyer_app
from arkhai_vms_buyer.run_log import list_runs
from core_buyer.deal_helpers import SETTLEMENT_REQUEST_PREPARED, open_run_log
from core_buyer.run_log import exclusive_run
from market_arkhai_payments import PaymentApproval, PreparedApproval
from market_arkhai_payments.buyer import APPROVAL_SEND_ATTEMPTS
from typer.testing import CliRunner

from tests.buyer_command import (
    IDENTITY, PAYMENTS_URL, FakeWaitClock, WallClockPayments, buy_arguments, events,
    install_buyer, on_test_loop, registry_listing, write_buyer_config,
)
from tests.loopback import served
from tests.recurring_world import PAYMENTS_SERVICE, recurring_world, settlement

#: Another payments origin than the one the approval was prepared for.
MOVED_PAYMENTS_URL = "http://127.0.0.1:10"


def _resume(run_id: str) -> list[str]:
    # The wait runs in fake time (``_resume_clock``): its bound is never spent.
    return ["settle", "--from", run_id, "--poll-interval", "30", "--settlement-timeout", "600"]


def _message(result) -> str:
    """The command's output with its error panel's border removed and its lines joined."""
    return " ".join(result.output.translate(str.maketrans("", "", "│╭╮╰╯─")).split())


def _resume_clock(monkeypatch, settled) -> FakeWaitClock:
    """The resume's wait clock in fake time, each pause awaiting the deliveries the storefront has begun.

    A resumed settlement polls until its deal is delivered; the storefront
    drives that delivery on the test's loop, so a pause waits for it to return,
    as the watchdog tests' pauses do.
    """
    loop = asyncio.get_running_loop()

    async def delivered() -> None:
        for task in list(settled.coordinator.tasks.values()):
            await task

    clock = FakeWaitClock(on_sleep=lambda: on_test_loop(loop, delivered()))
    monkeypatch.setattr(settle_cli, "wait_clock", clock.wait_clock)
    return clock


async def _lost_approval(
    tmp_path, monkeypatch, world, url, payments, *, approval_type=PaymentApproval,
) -> tuple[str, PreparedApproval]:
    """Buy, every send's answer lost; return the run and the request its log recorded."""
    await world.publish()
    (summary,) = (await world.app.client.list_listings(status="open")).listings
    install_buyer(
        tmp_path, monkeypatch, registry_listing(world, summary.listing_id, url), payments,
        approval_type=approval_type,
    )
    payments.lose_approval_responses = APPROVAL_SEND_ATTEMPTS

    bought = await asyncio.to_thread(
        CliRunner().invoke, buyer_app, buy_arguments(timeout=60, interval=1),
    )

    # The service approved once, and the buy never learned it: it sent the
    # same request under the same key each time, and stopped without starting
    # another operation.
    assert bought.exit_code != 0, bought.output
    (run,) = list_runs()
    logged = events(run.run_id)
    names = [event["event"] for event in logged]
    assert "payment_approved" not in names and "settlement_submitted" not in names
    [prepared] = [event for event in logged if event["event"] == "settlement_request_prepared"]
    recorded = PreparedApproval.from_wire(prepared["settlement_request"])
    assert names.index("settlement_request_prepared") > names.index("negotiation_completed")
    assert payments.count("approve") == 1 and list(payments.operations) == [recorded.operation_key]
    assert payments.sent_bodies == [recorded.body] * APPROVAL_SEND_ATTEMPTS
    assert recorded.authority.origin == PAYMENTS_URL
    return run.run_id, recorded


def _ready(result) -> None:
    assert result.exit_code == 0, result.output
    assert "ready" in result.output


async def test_a_lost_approval_is_recovered_from_the_run_log(tmp_path, monkeypatch):
    payments = WallClockPayments(signer=PAYMENTS_SERVICE)
    async with recurring_world(tmp_path) as world, settlement(world, payments=payments) as settled, \
            served(world.app.app) as url:
        run_id, recorded = await _lost_approval(tmp_path, monkeypatch, world, url, payments)
        _resume_clock(monkeypatch, settled)

        resumed = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

        # The resume sent the recorded request again and the service answered
        # it from the original operation: one approval, and the deal it paid
        # for committed and delivered once.
        _ready(resumed)
        assert payments.sent_bodies[-1] == recorded.body
        assert payments.count("approve") == 1 and list(payments.operations) == [recorded.operation_key]
        logged = events(run_id)
        [approved] = [event for event in logged if event["event"] == "payment_approved"]
        assert approved["transaction_id"] == recorded.transaction_id
        assert [event["event"] for event in logged].count("settlement_request_prepared") == 1
        await settled.delivered(approved["negotiation_id"])
        assert payments.count("submit_event") == 1


async def test_a_resume_after_attach_agreement_changed_sends_the_recorded_request(tmp_path, monkeypatch):
    payments = WallClockPayments(signer=PAYMENTS_SERVICE)
    async with recurring_world(tmp_path) as world, settlement(world, payments=payments) as settled, \
            served(world.app.app) as url:
        run_id, recorded = await _lost_approval(tmp_path, monkeypatch, world, url, payments)
        _resume_clock(monkeypatch, settled)
        assert recorded.request.attachments is None
        # The operator turns on attaching the Agreement to approvals.
        write_buyer_config(tmp_path, attach_agreement=True)

        resumed = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

        # The request sent is the recorded one, without the Agreement the
        # current configuration would attach, so the service answered it from
        # the original operation rather than refusing its key as reused.
        _ready(resumed)
        assert payments.sent_bodies[-1] == recorded.body
        assert payments.calls.count(("approve", False)) == 1 and payments.count("approve") == 1
        [approved] = [event for event in events(run_id) if event["event"] == "payment_approved"]
        await settled.delivered(approved["negotiation_id"])


async def test_a_resume_to_another_payments_origin_sends_nothing_until_it_is_restored(tmp_path, monkeypatch):
    payments = WallClockPayments(signer=PAYMENTS_SERVICE)
    async with recurring_world(tmp_path) as world, settlement(world, payments=payments) as settled, \
            served(world.app.app) as url:
        run_id, recorded = await _lost_approval(tmp_path, monkeypatch, world, url, payments)
        _resume_clock(monkeypatch, settled)
        sent = len(payments.sent_bodies)
        # The operator points the buyer at another payments origin.
        write_buyer_config(tmp_path, service_url=MOVED_PAYMENTS_URL)

        refused = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

        # Refused before any send, naming the run, the recorded service and the
        # configured one: a key the configured service never received would
        # start a second operation there.
        assert refused.exit_code == 2, refused.output
        message = " ".join(refused.output.split())
        assert run_id in message and recorded.authority.describe() in message
        assert replace(recorded.authority, origin=MOVED_PAYMENTS_URL).describe() in message
        assert len(payments.sent_bodies) == sent and payments.count("send_prepared") == sent
        logged = events(run_id)
        assert logged[-1]["event"] == "run_ended" and logged[-1]["status"] == "error"
        assert "payment_approved" not in [event["event"] for event in logged]

        # The configuration names the recorded service again; resumed, the run
        # recovers the original operation.
        write_buyer_config(tmp_path)
        resumed = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

        _ready(resumed)
        assert payments.sent_bodies[-1] == recorded.body
        assert payments.count("approve") == 1 and list(payments.operations) == [recorded.operation_key]
        [approved] = [event for event in events(run_id) if event["event"] == "payment_approved"]
        await settled.delivered(approved["negotiation_id"])
        assert payments.count("submit_event") == 1


async def test_overlapping_resumes_send_one_request_and_the_second_refuses(tmp_path, monkeypatch):
    payments = WallClockPayments(signer=PAYMENTS_SERVICE)
    async with recurring_world(tmp_path) as world, settlement(world, payments=payments) as settled, \
            served(world.app.app) as url:
        run_id, recorded = await _lost_approval(tmp_path, monkeypatch, world, url, payments)
        _resume_clock(monkeypatch, settled)
        sent = len(payments.sent_bodies)

        # Another process is resuming the run.
        with exclusive_run(run_id):
            refused = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

        assert refused.exit_code != 0
        assert f"run {run_id} is in use by another command" in _message(refused)
        assert len(payments.sent_bodies) == sent
        assert [event["event"] for event in events(run_id)].count("settlement_request_prepared") == 1

        # Once that ends, the resume sends the one recorded request.
        resumed = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

        _ready(resumed)
        assert payments.sent_bodies[sent:] == [recorded.body]
        assert payments.count("approve") == 1 and list(payments.operations) == [recorded.operation_key]
        [approved] = [event for event in events(run_id) if event["event"] == "payment_approved"]
        await settled.delivered(approved["negotiation_id"])


async def test_a_resume_during_the_buy_is_refused_and_recovers_once_it_ends(tmp_path, monkeypatch):
    payments = WallClockPayments(signer=PAYMENTS_SERVICE)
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
                        run_id=run.run_id, poll_interval=30, settlement_timeout=600,
                    )
                except typer.BadParameter as refusal:
                    overlapping.append(str(refusal))
            return super().approve(*args, **kwargs)

    async with recurring_world(tmp_path) as world, settlement(world, payments=payments) as settled, \
            served(world.app.app) as url:
        run_id, recorded = await _lost_approval(
            tmp_path, monkeypatch, world, url, payments, approval_type=ResumedBeside,
        )
        _resume_clock(monkeypatch, settled)

        assert overlapping == ["started", f"run {run_id} is in use by another command; "
                               "run it again once that ends"]

        resumed = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

        _ready(resumed)
        assert payments.sent_bodies[-1] == recorded.body
        assert payments.count("approve") == 1 and list(payments.operations) == [recorded.operation_key]
        [approved] = [event for event in events(run_id) if event["event"] == "payment_approved"]
        await settled.delivered(approved["negotiation_id"])


async def test_a_run_whose_recorded_requests_conflict_sends_nothing_on_resume(tmp_path, monkeypatch):
    payments = WallClockPayments(signer=PAYMENTS_SERVICE)
    async with recurring_world(tmp_path) as world, settlement(world, payments=payments) as settled, \
            served(world.app.app) as url:
        run_id, recorded = await _lost_approval(tmp_path, monkeypatch, world, url, payments)
        _resume_clock(monkeypatch, settled)
        sent = len(payments.sent_bodies)
        [prepared] = [
            event for event in events(run_id) if event["event"] == "settlement_request_prepared"
        ]
        # A second, different request for the negotiation, as a racing resume would have left.
        open_run_log(run_id, signer=IDENTITY.signer, profile_id=IDENTITY.profile_id).event(
            SETTLEMENT_REQUEST_PREPARED,
            negotiation_id=prepared["negotiation_id"],
            settlement_request={**prepared["settlement_request"], "body": "{}"},
        )

        refused = await asyncio.to_thread(CliRunner().invoke, buyer_app, _resume(run_id))

        assert refused.exit_code != 0
        assert "conflicting recorded settlement requests" in _message(refused)
        assert len(payments.sent_bodies) == sent
