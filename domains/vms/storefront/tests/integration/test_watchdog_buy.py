"""``market buy --watchdog`` against the composed VM storefront on a recurring option.

Application integration: the production VM buyer command runs against the VM
storefront served on loopback, with its SQLite persistence and the installed
recurring wiring under a declaration listing ``charged`` and ``returned``
(``tests.recurring_world``), its payments settle path and lifecycle routes
mounted (``settlement``). The buyer negotiates the published on-demand option,
approves its mandate at the in-process payments engine, which both sides read,
and commits; the deal is delivered, and the watchdog the buyer opted into
probes the endpoint its delivery disclosed once the deal is available. The
buy's commit, its settlement wait and the watchdog run on the command's wait
clock, so the buy runs while the site is unreachable and waits for delivery on
a fake clock that advances only by the sleeps it is given: never delivered, the
wait times out in fake time; delivered while the command waits, the same
command reads the deal ready and enters its watchdog.

The buy command's own factories are its seam for the watchdog's probe and
clock (``buy_cli.watchdog_probe``, ``buy_cli.wait_clock``): the probe answers
from a script rather than a socket, and the clock's sleeps return at once,
having advanced its time. The buyer CLI's other collaborators are replaced as
``tests.buyer_command`` says.
"""

from __future__ import annotations

import asyncio
import json

from arkhai_vms import VmConnectionDetails
from arkhai_vms_buyer import buy_cli
from arkhai_vms_buyer.cli import app as buyer_app
from arkhai_vms_buyer.run_log import list_runs
from market_deal_lifecycle_buyer import FileEvidenceStore
from market_deal_servicing import EndSession
from market_deal_servicing.evidence import transaction
from typer.testing import CliRunner

from tests.buyer_command import (
    FakeWaitClock, WallClockPayments, buy_arguments, events, install_buyer, on_test_loop,
    registry_listing,
)
from tests.loopback import served
from tests.recurring_world import PAYMENTS_SERVICE, recurring_world, settlement


def _seams(monkeypatch, answers: list[bool], clock: FakeWaitClock) -> list:
    """Replace the buy command's probe factory with ``answers``, one per probe,
    and its wait clock with ``clock``; return the connection details each built
    probe was given."""
    built: list = []

    def watchdog_probe(connection_details):
        built.append(connection_details)
        remaining = iter(answers)

        async def probe() -> bool:
            return next(remaining)

        return probe

    monkeypatch.setattr(buy_cli, "watchdog_probe", watchdog_probe)
    monkeypatch.setattr(buy_cli, "wait_clock", clock.wait_clock)
    return built


def _negotiation(run_id: str) -> str:
    return next(
        event["negotiation_id"] for event in events(run_id) if event["event"] == "payment_approved"
    )


async def test_a_purchase_never_delivered_times_out_in_its_clocks_time(tmp_path, monkeypatch):
    payments = WallClockPayments(signer=PAYMENTS_SERVICE)
    runner = CliRunner()
    clock = FakeWaitClock()
    async with recurring_world(tmp_path) as world, settlement(world, payments=payments) as settled, \
            served(world.app.app) as url:
        await world.publish()
        (summary,) = (await world.app.client.list_listings(status="open")).listings
        listing = registry_listing(world, summary.listing_id, url)
        install_buyer(tmp_path, monkeypatch, listing, payments)
        probed = _seams(monkeypatch, [True], clock)
        # The site stays unreachable, so the deal is never delivered.
        settled.site.unreachable = True

        bought = await asyncio.to_thread(
            runner.invoke, buyer_app, buy_arguments(timeout=600, interval=30, watchdog=True),
        )

        # The commit is accepted and the deal never available: the settle
        # status is read every thirty seconds of the clock's time until the
        # ten minutes run out, and the command exits at its timeout with the
        # opt-in kept and nothing probed. Every pause went to the fake clock.
        assert bought.exit_code == 4, bought.output
        (run,) = list_runs()
        logged = events(run.run_id)
        negotiation_id = _negotiation(run.run_id)
        [submitted] = [event for event in logged if event["event"] == "settlement_submitted"]
        assert submitted["body"]["status"] == "committed"
        polls = [event for event in logged if event["event"] == "settlement_poll"]
        assert len(polls) == 21 and polls[-1]["body"]["status"] != "ready"
        assert clock.slept == [30] * 20
        assert logged[-1]["event"] == "run_ended" and logged[-1]["status"] == "timeout"
        assert "Watchdog running" not in bought.output and probed == []
        opted_in = FileEvidenceStore(tmp_path / "buyer" / "evidence").watchdog.state(negotiation_id)
        assert opted_in is not None and opted_in.last_probe_at is None
        await settled.delivered(negotiation_id)


async def test_a_watched_purchase_is_monitored_from_available(tmp_path, monkeypatch):
    payments = WallClockPayments(signer=PAYMENTS_SERVICE)
    runner = CliRunner()
    loop = asyncio.get_running_loop()
    async with recurring_world(tmp_path) as world, settlement(world, payments=payments) as settled, \
            served(world.app.app) as url:
        await world.publish()
        (summary,) = (await world.app.client.list_listings(status="open")).listings
        listing = registry_listing(world, summary.listing_id, url)
        install_buyer(tmp_path, monkeypatch, listing, payments)
        delivered_at: list[int] = []

        async def deliver() -> None:
            # The first delivery drive, held back by the unreachable site, has
            # returned; the site answers again and a settle drives the delivery
            # to its end: the deal is available and billing started.
            (run,) = list_runs()
            negotiation_id = _negotiation(run.run_id)
            await settled.delivered(negotiation_id)
            settled.site.unreachable = False
            await world.app.buyer.settle_agreement(negotiation_id)
            await settled.delivered(negotiation_id)
            with transaction(world.app.db.db_path) as conn:
                assert EndSession(conn).read(negotiation_id).available_at is not None
            assert payments.count("submit_event") == 1

        async def deliver_after_two_polls() -> None:
            (run,) = list_runs()
            polls = [event for event in events(run.run_id) if event["event"] == "settlement_poll"]
            if len(polls) == 2 and not delivered_at:
                delivered_at.append(len(clock.slept))
                await on_test_loop(loop, deliver())

        clock = FakeWaitClock(on_sleep=deliver_after_two_polls)
        # The endpoint answers once, then stops answering for the threshold.
        probed = _seams(monkeypatch, [True, False, False], clock)
        # The site is unreachable while the buy starts, so its delivery waits.
        settled.site.unreachable = True

        bought = await asyncio.to_thread(
            runner.invoke, buyer_app, buy_arguments(timeout=600, interval=30, watchdog=True),
        )

        # The command waited for delivery on its clock, two settle reads
        # finding the deal not yet available; delivered during its second
        # pause, the deal reads ready, and the same command enters the
        # watchdog it opted into: it states its bound, probes the endpoint
        # the delivery disclosed, and after the threshold of failures sends
        # the buyer's stop.
        assert bought.exit_code == 0, bought.output
        assert delivered_at == [2] and clock.slept[:2] == [30, 30]
        assert "Watchdog running" in bought.output
        (run,) = list_runs()
        negotiation_id = _negotiation(run.run_id)
        [details] = probed
        endpoint = (VmConnectionDetails.model_validate_json(details) if isinstance(details, str)
                    else VmConnectionDetails.model_validate(details))
        # The endpoint ``vm_fulfillment_result`` delivers by default.
        assert (endpoint.host, endpoint.port) == ("203.0.113.10", 2222)
        logged = events(run.run_id)
        polls = [event for event in logged if event["event"] == "settlement_poll"]
        assert len(polls) == 3 and polls[-1]["body"]["status"] == "ready"
        [exited] = [event for event in logged if event["event"] == "watchdog_exited"]
        assert exited["reason"] == "stopped"
        # The watchdog paused on the same clock after the settle wait, between
        # its one-second probes.
        watchdog_pauses = clock.slept[2:]
        assert watchdog_pauses and all(0 < pause <= 1 for pause in watchdog_pauses)
        # The rate start, then the watchdog's stop.
        assert payments.count("submit_event") == 2

        read = await asyncio.to_thread(runner.invoke, buyer_app, ["delivery", "--run", run.run_id])
        assert read.exit_code == 0, read.output

    # The last probe is journaled, and the stop with the two failures it rests on.
    state = FileEvidenceStore(tmp_path / "buyer" / "evidence").watchdog.state(negotiation_id)
    assert state is not None and state.stop is not None
    assert [probe.detail for probe in state.stop.probes] == ["access did not answer"] * 2
    assert state.last_probe_at == state.stop.probes[-1].at
    view = json.loads(read.stdout.strip().splitlines()[-1])
    assert view["watchdog"]["status"] == "stopped"
