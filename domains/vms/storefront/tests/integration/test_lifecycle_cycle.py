"""VM servicing cycles run the kit's order: they preserve admission CAS, keep
filings independent of physical failures, tear down a recorded end before any
authority read, keep a deal with an unanswered filing ending, observe an
unfiled Agreement as no case, resume from the durable page position and finish
report recovery. A deal's registration captures its pool's unconfirmed-funding
bound from its listing's trusted binding, and a cycle freezes a bound the pool
could not answer for at registration."""

import hashlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from compute_provisioning_contracts import LeaseEndedEvent, sign_lease_end
from core_storefront.service_peers import ServicePeerTrust
from market_arkhai_mediation.client import MediationClient, MediationCredential
from market_arkhai_mediation.fixtures.authority import MediationContractFake
from market_arkhai_payments.fixtures import FakePaymentsClient
from market_deal_lifecycle.terms import DisputeAuthority, decode_terms
from market_deal_lifecycle_client import LifecycleClient, SellerLifecycleClient
from market_deal_lifecycle_contracts.models import LifecycleCommand
from market_deal_servicing import EndSession, PhysicalResult, PoolBound, SellerSession, UnresolvedFundingBound
from market_deal_servicing.evidence import transaction
from market_identity import Ed25519Signer, TrustedIdentitySet, canonical_json
from market_storefront import container
from market_storefront.deal_lifecycle import VmDealLifecycle
from pydantic import SecretStr

from storefront_client import StorefrontClientError

from tests.integration.test_payment_settlement import BUYER, LISTING, NEGOTIATION, SELLER, make

# Public deterministic development identity; never use on a public network.
SITE = Ed25519Signer(b"\x51" * 32)
RESERVATION = "fixture-vm-reservation"
SITE_ID = "site-test"


@pytest.mark.asyncio
async def test_unchanged_cycles_preserve_a_concurrent_admission_revision(make):
    h = await make()
    h.serve()
    await h.settle()
    await h.delivered()
    with transaction(h.lifecycle.path) as conn:
        before = EndSession(conn).read(NEGOTIATION)
    await h.lifecycle.cycle()
    await h.lifecycle.cycle()
    with transaction(h.lifecycle.path) as conn:
        end = EndSession(conn)
        after = end.read(NEGOTIATION)
        assert after.revision == before.revision
        assert end.admit(NEGOTIATION, before.phase, before.revision, now=h.lifecycle.clock()).status == "admitted"


class UnreachableSite:
    """The end service's physical port when the site cannot be reached."""

    def __init__(self):
        self.calls = 0

    async def apply_end(self, negotiation_id, *, terminate, at, operation_key):
        self.calls += 1
        raise ConnectionError("site unreachable")


@pytest.mark.asyncio
async def test_a_physical_failure_does_not_skip_the_deals_filing(make):
    """A delivered deal ended by an administrator's failure end, its filing
    journaled, whose site cannot be reached: the cycle still dispatches the
    filing to the mediation authority and attempts the physical end again."""
    site = UnreachableSite()
    h = await make(physical=lambda *_: site)
    h.serve()
    await h.settle()
    await h.delivered()
    agreement, _ = h.lifecycle.accepted(NEGOTIATION)
    authority = decode_terms(agreement["settlement"]["lifecycle"]).adjudication.dispute
    mediation = MediationContractFake()
    h.lifecycle.clients[canonical_json(authority)] = MediationClient(
        authority, MediationCredential(authority.identity, token=SecretStr("fixture-payee")),
        transport=mediation.transport(),
    )
    h.lifecycle.credential_available = lambda candidate: candidate == authority
    h.lifecycle.seller.credential_available = h.lifecycle.credential_available
    command = LifecycleCommand(negotiation_id=NEGOTIATION, operation_key="operator-failure", kind="delivery_end")
    assert await h.lifecycle.seller.record_operator_end(
        command, actor=SELLER.identity, reason="fixture failure",
    ) is None
    assert site.calls == 0

    await h.lifecycle.cycle()

    # The leading pass, the deal's own physical end, and the one after its filing.
    assert site.calls == 3
    assert len(mediation.cases) == 1
    assert mediation.entries[0]["entry"]["filing"]["request"]["cause"] == "payee"
    with transaction(h.lifecycle.path) as conn:
        [filing] = [intent for intent in EndSession(conn).intents(NEGOTIATION) if intent.kind == "filing"]
    assert (filing.state, filing.result["status"]) == ("done", "accepted")


class ReleasingSite:
    """The end service's physical port when the site releases the resource at once."""

    async def apply_end(self, negotiation_id, *, terminate, at, operation_key):
        return PhysicalResult(progress="released", done=True)


class UnansweringMediation:
    """A network under the mediation clients on which no request is answered."""

    def __init__(self):
        self.requests = []

    def transport(self):
        def refuse(request):
            self.requests.append(request)
            raise httpx.ConnectTimeout("mediation authority did not answer", request=request)

        return httpx.MockTransport(refuse)


def _dispute_credential(peer):
    # Public deterministic contract-fake credential; never use on a public network.
    return {"DisputeCredential": [{
        key: peer.authority[key] for key in ("interface", "origin", "account", "record_key")
    } | {"api_key": "fixture-payee"}]}


class WitnessingSite:
    """A physical port recording, at each call, how many authority requests had
    been made by then."""

    def __init__(self, payments, mediation):
        self.payments = payments
        self.mediation = mediation
        self.witnessed = []

    async def apply_end(self, negotiation_id, *, terminate, at, operation_key):
        self.witnessed.append((
            sum(name == "get_transaction" for name, _ in self.payments.calls), len(self.mediation.requests),
        ))
        return PhysicalResult(progress="tearing_down", done=False)


@pytest.mark.asyncio
async def test_a_recorded_end_is_torn_down_before_any_authority_read(make):
    """A deal whose administrator's failure end was recorded before the cycle,
    while neither authority answers: the cycle, stepped as the deal-servicing
    loop steps it, dispatches its termination before it reads the payments
    service or reaches the mediation authority, and the seller's typed read
    shows the resource tearing down."""
    payments = FakePaymentsClient()
    mediation = UnansweringMediation()
    site = WitnessingSite(payments, mediation)
    h = await make(
        payments=payments, physical=lambda *_: site,
        disputes=_dispute_credential(MediationContractFake()), mediation_transport=mediation.transport(),
    )
    h.serve()
    await h.settle()
    await h.delivered()
    command = LifecycleCommand(negotiation_id=NEGOTIATION, operation_key="operator-failure", kind="delivery_end")
    assert await h.lifecycle.seller.record_operator_end(
        command, actor=SELLER.identity, reason="fixture failure",
    ) is None
    reads = sum(name == "get_transaction" for name, _ in payments.calls)
    payments.unavailable = True

    await h.lifecycle.cycle()

    assert site.witnessed[0] == (reads, 0)
    read = await SellerLifecycleClient(h.administrator).read(NEGOTIATION)
    assert read.delivery.progress == "tearing_down"
    # The authorities were read after it, and answered nothing.
    assert sum(name == "get_transaction" for name, _ in payments.calls) > reads
    assert mediation.requests


@pytest.mark.asyncio
async def test_a_deal_ended_before_its_agreement_s_start_is_ending_with_its_filing_unanswered(make):
    """A deal whose Agreement starts in an hour, ended by an administrator's
    failure before then: its filing waits for the start, so the seller's typed
    list shows it ending with ``filing_unanswered`` though the authority's read
    shows no case."""
    peer = MediationContractFake()
    h = await make(
        start=datetime.now(timezone.utc) + timedelta(hours=1),
        physical=lambda *_: ReleasingSite(),
        disputes=_dispute_credential(peer), mediation_transport=peer.transport(),
    )
    h.serve()
    await h.settle()
    command = LifecycleCommand(negotiation_id=NEGOTIATION, operation_key="operator-failure", kind="delivery_end")
    assert await h.lifecycle.seller.record_operator_end(
        command, actor=SELLER.identity, reason="fixture failure",
    ) is None

    await h.lifecycle.cycle()

    assert peer.entries == []
    seller = SellerLifecycleClient(h.administrator)
    [summary] = (await seller.list()).deals
    assert (summary.state, summary.ending) == ("ending", ["filing_unanswered"])
    assert [filing.outcome.status for filing in summary.filings] == ["pending"]
    assert summary.ending_reasons == [
        ("filing_unanswered", "A filing of the deal's own has no answer from the dispute authority."),
    ]


@pytest.mark.asyncio
async def test_a_released_deal_whose_authority_holds_no_record_is_listed_ended(make):
    """A delivered once-only deal ended by its buyer and released, on which nobody
    has filed: the authority answers its record read 404 invalid_request, which
    the servicing cycle saves as a read showing no case, so the seller's typed
    list shows the deal ended and its read an accepted dispute outcome."""
    peer = MediationContractFake()
    authority = DisputeAuthority.model_validate(peer.authority)
    h = await make(
        physical=lambda *_: ReleasingSite(),
        # Public deterministic contract-fake credential; never use on a public network.
        disputes={"DisputeCredential": [{
            key: peer.authority[key] for key in ("interface", "origin", "account", "record_key")
        } | {"api_key": "fixture-payee"}]},
        mediation_transport=peer.transport(),
    )
    h.serve()
    await h.settle()
    await h.delivered()
    async with LifecycleClient("http://test", BUYER, TrustedIdentitySet(identities=(SELLER.identity,)),
                               transport=h.transport) as buyer:
        ack = await buyer.end_delivery(NEGOTIATION, operation_key="end")
    assert ack.delivery.progress == "released"
    seller = SellerLifecycleClient(h.administrator)
    [before] = (await seller.list()).deals
    assert (before.state, before.ending) == ("ending", ["case_unobserved"])

    # What the deal-servicing loop steps.
    await h.lifecycle.cycle()

    # The cycle read the Agreement's record at its pinned authority, which holds
    # none: nobody filed.
    agreement, _ = h.lifecycle.accepted(NEGOTIATION)
    assert decode_terms(agreement["settlement"]["lifecycle"]).adjudication.dispute == authority
    digest = hashlib.sha256(canonical_json(agreement)).hexdigest()
    assert ("/record", digest) in [
        (request.url.path, request.url.params.get("agreement")) for request in peer.requests
    ]
    assert peer.entries == []
    [summary] = (await seller.list()).deals
    assert (summary.negotiation_id, summary.state, summary.ending) == (NEGOTIATION, "ended", [])
    assert summary.open_cases == []
    read = await seller.read(NEGOTIATION)
    assert read.authority.outcome.status == "accepted"
    assert read.authority.cases == [] and read.authority.disputes == []


@pytest.mark.asyncio
async def test_the_page_position_survives_a_restart(make):
    """A restarted storefront's first cycle resumes after the page its last
    cycle serviced, and the page after the last starts again from the first."""
    h = await make()
    h.serve()
    await h.settle()
    await h.delivered()
    later = NEGOTIATION + "-later"
    now = h.lifecycle.clock()
    with transaction(h.lifecycle.path) as conn:
        end = EndSession(conn)
        # A second registered deal, past its Agreement's end, sorting after the first.
        end.register(end.read(NEGOTIATION).model_copy(update={
            "negotiation_id": later, "commitment_ref": "later-commitment", "start_at": now - 7200,
            "term_end": now - 3600, "committed_at": now - 7200, "delivery_deadline_seconds": None,
            "available_at": now - 7100, "progress": "active", "revision": 0,
        }))
        SellerSession(conn).register(SellerSession(conn).read(NEGOTIATION).model_copy(update={
            "negotiation_id": later, "commitment_ref": "later-commitment",
        }))

    assert await h.lifecycle.cycle(limit=1) == 1
    with transaction(h.lifecycle.path) as conn:
        assert not [request for request in EndSession(conn).requests(later)]
        assert conn.execute("SELECT loop, continuation FROM servicing_page_position").fetchall() == [
            ("deal-servicing", NEGOTIATION),
        ]

    restarted = VmDealLifecycle(h.db, h.lifecycle.signer, h.lifecycle.payments_coordinator,
                                SimpleNamespace(config=h.lifecycle.dispute_config),
                                fulfillment=h.lifecycle.fulfillment)
    try:
        assert await restarted.cycle(limit=1) == 1
        with transaction(h.lifecycle.path) as conn:
            assert [request.source_ref for request in EndSession(conn).requests(later)] == ["term-end"]
            assert conn.execute("SELECT loop, continuation FROM servicing_page_position").fetchall() == [
                ("deal-servicing", None),
            ]
        # After the last page, the next cycle starts again from the first deal.
        assert await restarted.cycle(limit=1) == 1
    finally:
        await restarted.close()
    with transaction(h.lifecycle.path) as conn:
        assert conn.execute("SELECT loop, continuation FROM servicing_page_position").fetchall() == [
            ("deal-servicing", NEGOTIATION),
        ]


@pytest.mark.asyncio
@pytest.mark.parametrize("partial_push", [False, True])
async def test_released_delivery_recovers_a_lost_report_then_stops_polling(make, partial_push):
    h = await make()
    h.serve()
    await h.settle()
    await h.delivered()
    await h.db.save_capacity_hold(negotiation_id=NEGOTIATION, listing_id=LISTING,
                                  capacity_reservation_id=RESERVATION)
    await h.db.update_vm_delivery(negotiation_id=NEGOTIATION, capacity_reservation_id=RESERVATION)
    trust = ServicePeerTrust(h.db.db_path, {
        "fixture-provisioner": ("service", SITE_ID, TrustedIdentitySet(identities=(SITE.identity,))),
    })
    trust.seed()
    old = container.resolved_service_peer_trust
    container.resolved_service_peer_trust = trust
    try:
        h.lifecycle.capacity_released(RESERVATION, SITE_ID)
        report = sign_lease_end(LeaseEndedEvent(
            event_id="recovered-end", capacity_reservation_id=RESERVATION, site_id=SITE_ID,
            effective_at=h.lifecycle.clock(), cause="expiry", source_state="active",
        ), SITE)
        later = sign_lease_end(LeaseEndedEvent(
            event_id="later-release-failure", capacity_reservation_id=RESERVATION, site_id=SITE_ID,
            effective_at=h.lifecycle.clock() + 1, cause="release_failed", source_state="releasing",
        ), SITE)
        if partial_push:
            h.lifecycle.ingress.site_report(NEGOTIATION, body=later.model_dump_json().encode(), headers={})
        get_lease = AsyncMock(return_value=SimpleNamespace(end_reports=[]))
        h.lifecycle.fulfillment = SimpleNamespace(get_lease=get_lease)
        await h.lifecycle.recover_site_reports(NEGOTIATION)
        get_lease.return_value = SimpleNamespace(end_reports=[report, later])
        await h.lifecycle.recover_site_reports(NEGOTIATION)
        await h.lifecycle.recover_site_reports(NEGOTIATION)
        assert get_lease.await_count == 2
        with transaction(h.lifecycle.path) as conn:
            end = EndSession(conn)
            view = end.view(NEGOTIATION)
            assert next(request for request in end.requests(NEGOTIATION)
                        if request.source_ref == "site-event:later-release-failure").cause == "release_failed"
        assert view.progress == "released"
        assert {item.evidence_id for item in view.site_reports} == {
            "site-event:recovered-end", "site-event:later-release-failure",
        }
        # A new composition must use the durable reconciliation marker too.
        restarted = VmDealLifecycle(h.db, h.lifecycle.signer, h.lifecycle.payments_coordinator,
                                    SimpleNamespace(config=h.lifecycle.dispute_config),
                                    fulfillment=h.lifecycle.fulfillment)
        await restarted.recover_site_reports(NEGOTIATION)
        assert get_lease.await_count == 2
        await restarted.close()
    finally:
        container.resolved_service_peer_trust = old


class _PoolReader:
    """The storefront's pool-bound port, answering what a test sets: the site
    projection's read is the lifecycle's injected collaborator."""

    def __init__(self, answer) -> None:
        self.answer = answer
        self.calls: list[tuple[str, str]] = []

    def __call__(self, site_id: str, pool_id: str):
        self.calls.append((site_id, pool_id))
        return self.answer


def _bound(h):
    with transaction(h.db.db_path) as conn:
        return EndSession(conn).read(NEGOTIATION).unconfirmed_funding_seconds


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [900, None])
async def test_registration_records_the_bound_its_listing_s_pool_states(make, answer):
    """The pool the listing's trusted binding names is read once, at the deal's
    first registration; a pool stating ``none`` or nothing records none."""
    reader = _PoolReader(answer)
    h = await make(pool_bound=reader)
    h.serve()
    await h.settle()
    await h.delivered()

    assert _bound(h) == answer
    assert reader.calls == [("site-test", "pool-test")]
    # A later registration neither reads the pool again nor changes the bound.
    reader.answer = 3600
    await h.settle()
    assert _bound(h) == answer
    assert reader.calls == [("site-test", "pool-test")]


@pytest.mark.asyncio
async def test_a_pool_unreadable_at_registration_is_frozen_by_a_later_cycle(make):
    """Registered while the projection holds no generation, the deal is
    delivered without waiting, its record keeps the pool's identity, and the
    first cycle whose read answers freezes that answer for good."""
    reader = _PoolReader(PoolBound.UNAVAILABLE)
    h = await make(pool_bound=reader)
    h.serve()
    await h.settle()
    await h.delivered()

    assert h.delivery.starts == [NEGOTIATION]
    assert _bound(h) == UnresolvedFundingBound(site_id="site-test", pool_id="pool-test")
    await h.lifecycle.cycle()
    assert _bound(h) == UnresolvedFundingBound(site_id="site-test", pool_id="pool-test")

    reader.answer = 900
    await h.lifecycle.cycle()
    assert _bound(h) == 900
    reader.answer = 3600
    await h.lifecycle.cycle()
    await h.settle()
    assert _bound(h) == 900


@pytest.mark.asyncio
async def test_a_listing_bound_to_no_pool_registers_no_bound(make):
    reader = _PoolReader(900)
    h = await make(pool_bound=reader, listing_pool=None)
    h.serve()
    await h.settle()
    await h.delivered()

    assert h.delivery.starts == [NEGOTIATION]
    assert _bound(h) is None
    assert reader.calls == []


@pytest.mark.asyncio
async def test_a_deal_whose_listing_has_no_trusted_binding_is_refused_with_its_diagnosis(make):
    """The refusal names the listing; nothing is registered as stating none,
    and nothing is delivered."""
    reader = _PoolReader(900)
    h = await make(pool_bound=reader, unbound=True)
    h.serve()

    with pytest.raises(StorefrontClientError) as refused:
        await h.settle()
    await h.delivered()

    assert refused.value.status_code == 409
    assert f"listing '{LISTING}' has no trusted binding" in str(refused.value)
    assert h.delivery.starts == []
    assert reader.calls == []
    with transaction(h.db.db_path) as conn, pytest.raises(KeyError):
        EndSession(conn).read(NEGOTIATION)


@pytest.mark.asyncio
@pytest.mark.parametrize("settled_first", [True, False])
async def test_a_deal_refused_for_its_listing_s_binding_is_still_refunded(make, settled_first):
    """A refund reverses the payment of a deal its registration refused, whether
    the refused settle recorded its payment or the refund records it, and
    journals no end: the deal was never registered or delivered."""
    h = await make(pool_bound=_PoolReader(900), unbound=True)
    h.serve()
    if settled_first:
        with pytest.raises(StorefrontClientError):
            await h.settle()

    refunded = await h.refund()

    assert refunded.status == "refunded"
    assert h.payments.count("reverse") == 1
    evidence = await h.db.load_vm_settlement_evidence(negotiation_id=NEGOTIATION)
    assert evidence.status == "refunded"
    assert h.delivery.starts == []
    with transaction(h.db.db_path) as conn, pytest.raises(KeyError):
        EndSession(conn).read(NEGOTIATION)
