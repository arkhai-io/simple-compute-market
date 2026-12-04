"""A VM payment deal stays running while its pinned dispute authority cannot be reached.

Over ``test_payment_settlement``'s harness: the storefront's settle and lifecycle
routes in an in-process app, with real SQLite persistence and the real lifecycle
composition, and the payments service replaced at ``PaymentsClient`` by the
kit's fake. The Agreement pins an authority under ``.invalid``, and the
storefront holds an identity-bound dispute credential for it that resolves,
stated either as the token itself (``api_key``, as a secret overlay states it) or
as a variable; the harness passes the merged dispute document, not the files the
storefront's loader would merge it from. Every
mediation client sends through an injected transport raising the connection
error a name that never resolves produces, so no network is needed. Servicing is
stepped by calling the lifecycle's cycle, the step the ``deal-servicing``
loop runs; the deal is then read through the canonical lifecycle client, as a
buyer reads it. The servicing part of spec scenario "The VM lane has no
mediation target".

Over the recurring world, whose storefront publishes recurring payment options
from its site's projected pool and reads each deal's unconfirmed-funding bound
from that projection, as its runtime wires it: a rate deal whose payment
authority stays out of reach past its funded instant ends at the instant plus
its pool's bound, pending, and the authority's later read resolves it; a deal
from a pool stating ``none`` serves on. The payments service is the kit's
in-process engine behind ``FakePaymentsClient``, out of reach while its
``unavailable`` control is set; the storefront's clock is the lifecycle's,
stepped by the test.
"""

from __future__ import annotations

import json
import logging
import math
from datetime import datetime

import httpx
import pytest
from market_deal_lifecycle.terms import DisputeAuthority
from market_deal_lifecycle_client import LifecycleClient, SellerLifecycleClient
from market_deal_lifecycle_contracts.models import Accepted, Unknown
from market_deal_servicing import EndSession
from market_deal_servicing.evidence import transaction
from market_deal_servicing.watch import WatchSession, payment_record_ref
from market_identity import TrustedIdentitySet

from tests.integration.test_lifecycle_ends import filings, recorded_end
from tests.integration.test_payment_settlement import BUYER, NEGOTIATION, SELLER, make
from tests.integration.test_rate_delivery import PAYER, accepted_recurring_deal
from tests.recurring_world import recurring_world, settlement

# A dispute authority nothing can answer for, as the lanes pin one: its origin is
# under .invalid, a top-level domain reserved never to resolve, and its record
# key has no usable private half. Public development values; never use them on a
# public network.
UNREACHABLE = {
    "interface": "arkhai.mediation.v1",
    "origin": "https://dispute.invalid",
    "account": "00000000-0000-4000-8000-0000000000d1",
    "record_key": "ed25519:lMg0OhYvDsBJf2G3MtLHgbPX3spRLUCV20o7HY7AFOI",
    "params": {},
}
CREDENTIAL_ENV = "VM_LANE_DISPUTE_API_KEY"
# The seller's credential toward that authority: a public development value
# nothing at .invalid ever reads.
CREDENTIAL = "dev-vm-lane-dispute-credential"


@pytest.mark.asyncio
@pytest.mark.parametrize("form", ["api-key", "variable"])
async def test_servicing_reads_running_while_the_pinned_authority_is_unreachable(
    make, monkeypatch, caplog, form,
):
    # One entry states the token itself and no variable is set; the other names
    # the variable holding it.
    if form == "api-key":
        monkeypatch.delenv(CREDENTIAL_ENV, raising=False)
        stated = {"api_key": CREDENTIAL}
    else:
        monkeypatch.setenv(CREDENTIAL_ENV, CREDENTIAL)
        stated = {"api_key_env": CREDENTIAL_ENV}
    attempts: list[tuple[str, str]] = []
    tokens: set[str] = set()

    def unresolvable(request: httpx.Request) -> httpx.Response:
        attempts.append((request.url.host, request.url.path))
        tokens.add(request.headers["Authorization"])
        # What httpx raises when the origin's name does not resolve.
        raise httpx.ConnectError("[Errno -2] Name or service not known", request=request)

    h = await make(
        authority=UNREACHABLE,
        disputes={"DisputeCredential": [{
            key: UNREACHABLE[key] for key in ("interface", "origin", "account", "record_key")
        } | stated]},
        mediation_transport=httpx.MockTransport(unresolvable),
    )
    h.serve()
    await h.settle()
    await h.delivered()

    # The respondent poll and the deal's watch both reach the authority and
    # fail there. The poll's transport failure is logged, naming the authority,
    # for the next cycle to retry, the cycle completes, and nothing marks the
    # deal for repair.
    with caplog.at_level(logging.ERROR, logger="market_deal_servicing.servicing"):
        assert await h.lifecycle.cycle() == 1
    assert {(host, path) for host, path in attempts} == {
        ("dispute.invalid", "/respondent"), ("dispute.invalid", "/record"),
    }
    assert tokens == {f"Bearer {CREDENTIAL}"}
    authority = DisputeAuthority.model_validate(UNREACHABLE)
    assert [
        record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR
    ] == [f"vms servicing step respondent discovery awaits recovery for authority {authority.identity}"]
    [summary] = (await h.lifecycle.seller.list()).deals
    assert summary.state == "running"

    async with LifecycleClient(
        "http://test", BUYER, TrustedIdentitySet(identities=(SELLER.identity,)),
        transport=h.transport,
    ) as buyer:
        view = await buyer.read(NEGOTIATION)

    assert view.commitment_ref == h.data.transaction_id
    assert view.authority.state == "running", view
    assert not isinstance(view.authority.outcome, Accepted), view
    assert isinstance(view.authority.outcome, Unknown), view
    assert "mediation transport" in view.authority.outcome.reason


#: The bound the world's pool states.
BOUND = 900
#: One period of the world's on-demand option, 2.5 an hour for fifteen minutes,
#: in its asset's base units.
PERIOD_AMOUNT = 625_000


async def _delivered_rate_deal(world, settled, clock):
    """Deliver the world's on-demand deal and save its first verified view; the
    deal's record, and the funded instant that view reports.

    The payer's balance funds two of the hour's four periods, so the deal is
    funded through half its term: the funded instant plus the bound falls
    before the Agreement's end, which the term end would end. The lifecycle's
    clock, which the site's activation is stamped at, and the payments engine's
    stand at the Agreement's start, its acceptance instant rounded up to the
    second, until the test moves them: an activation before the start would
    leave the deal's billing unstarted.
    """
    negotiation_id, data = await accepted_recurring_deal(world)
    thread = await world.app.db.load_negotiation_thread_row(negotiation_id=negotiation_id)
    start = json.loads(thread["agreement_bytes"])["start_utc"]
    clock[0] = math.ceil(datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp())
    settled.payments.observed_at = clock[0]
    settled.payments.engine.fund(PAYER, "USD/6", 2 * PERIOD_AMOUNT)
    settled.payments.receipt = settled.payments.engine.approve(data.mandate, account=PAYER)
    await world.app.buyer.settle_agreement(negotiation_id)
    await settled.delivered(negotiation_id)
    await world.app.client.admin_run_lifecycle_cycle("deal-servicing")
    with transaction(world.app.db.db_path) as conn:
        record = EndSession(conn).read(negotiation_id)
        view = WatchSession(conn).view(negotiation_id, payment_record_ref(record.commitment_ref))
    assert view is not None and view.deadline is not None
    return negotiation_id, record, view.deadline


def _unconfirmed(path, negotiation_id):
    with transaction(path) as conn:
        end = EndSession(conn)
        return [
            (request, end.classification(negotiation_id, request.source_ref))
            for request in end.requests(negotiation_id) if request.source == "pool"
        ]


async def _summary(world, negotiation_id):
    page = await SellerLifecycleClient(world.app.client).list()
    return next(deal for deal in page.deals if deal.negotiation_id == negotiation_id)


@pytest.mark.asyncio
async def test_a_rate_deal_whose_funded_instant_no_read_confirms_ends_at_its_pool_s_bound(tmp_path):
    clock = [0]
    async with recurring_world(tmp_path, unconfirmed_funding_seconds=BOUND) as world, \
            settlement(world, clock=lambda: clock[0]) as settled:
        negotiation_id, record, funded = await _delivered_rate_deal(world, settled, clock)
        assert record.unconfirmed_funding_seconds == BOUND
        assert funded + BOUND < record.term_end

        # The payment authority is out of reach past the funded instant: nothing
        # is recorded until the bound has passed.
        settled.payments.unavailable = True
        clock[0] = funded + BOUND - 1
        await world.app.client.admin_run_lifecycle_cycle("deal-servicing")
        assert _unconfirmed(world.app.db.db_path, negotiation_id) == []

        clock[0] = funded + BOUND + 1
        await world.app.client.admin_run_lifecycle_cycle("deal-servicing")
        [(local, classification)] = _unconfirmed(world.app.db.db_path, negotiation_id)
        assert (local.source_ref, local.cause, local.ended_at) == (
            f"funding-unconfirmed:{funded}", "funding_unconfirmed", funded + BOUND,
        )
        assert classification is None
        with transaction(world.app.db.db_path) as conn:
            [termination] = [i for i in EndSession(conn).intents(negotiation_id) if i.kind == "terminate"]
        assert termination.payload["at"] == funded + BOUND
        assert [reason for _, reason in settled.provisioning.terminations] == [termination.intent_ref]
        assert filings(world.app.db.db_path, negotiation_id) == []
        # The seller's list shows the deal's end as its deadline; its unanswered
        # reads show it for repair until the authority answers again.
        summary = await _summary(world, negotiation_id)
        assert (summary.state, summary.deadline) == ("repair_required", funded + BOUND)

        # Readable again, the authority shows its terms stop at the funded
        # instant: the stop governs, classified exhaustion, and the local end
        # resolves as its echo with nothing filed.
        settled.payments.unavailable = False
        settled.payments.observed_at = clock[0]
        await world.app.client.admin_run_lifecycle_cycle("deal-servicing")
        stop, stop_classification = recorded_end(world.app.db.db_path, negotiation_id)
        [(local, classification)] = _unconfirmed(world.app.db.db_path, negotiation_id)

    assert (stop.source_ref.partition(":")[0], stop.cause, stop.ended_at) == ("payment-stop", "terms", funded)
    assert stop_classification.kind == "exhaustion"
    assert local.controlling_source_ref == stop.source_ref
    assert classification.kind == "exhaustion"
    assert filings(world.app.db.db_path, negotiation_id) == []


@pytest.mark.asyncio
async def test_a_rate_deal_from_a_pool_stating_none_serves_on_while_its_authority_is_out_of_reach(tmp_path):
    clock = [0]
    async with recurring_world(tmp_path, unconfirmed_funding_seconds="none") as world, \
            settlement(world, clock=lambda: clock[0]) as settled:
        negotiation_id, record, funded = await _delivered_rate_deal(world, settled, clock)
        assert record.unconfirmed_funding_seconds is None

        settled.payments.unavailable = True
        clock[0] = record.term_end - 1
        await world.app.client.admin_run_lifecycle_cycle("deal-servicing")

        assert clock[0] > funded + BOUND
        assert _unconfirmed(world.app.db.db_path, negotiation_id) == []
        with transaction(world.app.db.db_path) as conn:
            assert EndSession(conn).selected_end(negotiation_id) is None
        assert settled.provisioning.terminations == []
        # Its unanswered reads show the deal for repair; nothing ends it.
        summary = await _summary(world, negotiation_id)
        assert (summary.state, summary.ending) == ("repair_required", [])
