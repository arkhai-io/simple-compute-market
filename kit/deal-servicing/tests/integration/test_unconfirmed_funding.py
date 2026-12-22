"""A funded instant no verified read confirms ends delivery at its pool's bound.

The delivery record keeps the bound of a deal's first registration, and an
unresolved bound is frozen once. The servicing cycle's local reconciliation
records the end at the saved view's deadline plus the bound, pending, and
resolves it on a later verified read.

Library integration: real SQLite under the storefront chain's tables, the end
journal over it, and the real servicing cycle, seller half and end service on
an injected clock. The payment authority is the rig's adapter double, answering
verified views shaped as the Arkhai payments adapter shapes a rate commitment's
-- each rate part's funded instant and stops, its snapshot reference, and the
view's deadline -- a refused view for a snapshot that cannot be verified, and a
raised error for an authority out of reach. The rig's deal starts at 100 and
ends at 1000; here it is a rate deal, available since 120.
"""

import logging
from unittest.mock import AsyncMock

import pytest
from market_deal_lifecycle.adapters import PaymentAdapterTable
from market_deal_lifecycle_contracts.models import (
    Accepted, AuthorityView, PaymentEvent, PaymentPartObservation, Rejected,
)
from market_identity import Ed25519Signer

from market_deal_servicing import (
    Classification, DeliveryRecord, EndSession, FinalRequest, PhysicalResult, PoolBound, SellerServicing, SellerSession,
    ServicingCycle, UnresolvedFundingBound, create_page_position, create_payment_observations, create_schema,
)
from market_deal_servicing.evidence import transaction
from market_deal_servicing.journal import stable_ref

# Public deterministic development seed; never use on a public network.
SELLER = Ed25519Signer(bytes([2]) * 32)
POOL = UnresolvedFundingBound(site_id="site-a", pool_id="pool-a")


def record(**changes) -> DeliveryRecord:
    values = dict(
        negotiation_id="deal", commitment_ref="commitment", seller=SELLER.identity,
        start_at=100, term_end=100_000, committed_at=100,
    )
    values.update(changes)
    return DeliveryRecord(**values)


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "storefront.sqlite"
    with transaction(path) as conn:
        # The storefront chain's migrations, which a session does not run.
        create_schema(conn)
        create_payment_observations(conn)
        create_page_position(conn)
    return path


def register(path, delivery: DeliveryRecord) -> None:
    with transaction(path) as conn:
        EndSession(conn).register(delivery)


def read(path) -> DeliveryRecord:
    with transaction(path) as conn:
        return EndSession(conn).read("deal")


def freeze(path, bound, *, expected_revision=None):
    with transaction(path) as conn:
        end = EndSession(conn)
        revision = end.read("deal").revision if expected_revision is None else expected_revision
        return end.freeze_unconfirmed_funding("deal", bound, expected_revision=revision)


# ---------------------------------------------------------------------------
# The delivery record's bound
# ---------------------------------------------------------------------------


def test_a_record_written_before_the_bound_existed_reads_as_none(path):
    """A deal registered before the bound existed carries none."""
    written = record()
    with transaction(path) as conn:
        # The record exactly as a storefront without the field wrote it.
        conn.execute(
            "INSERT INTO servicing_delivery VALUES (?,?,?)",
            ("deal", 0, written.model_dump_json(exclude={"unconfirmed_funding_seconds"})),
        )

    assert read(path).unconfirmed_funding_seconds is None


@pytest.mark.parametrize("first", [900, None, POOL], ids=["number", "none", "unresolved"])
@pytest.mark.parametrize("later", [
    3600, None, UnresolvedFundingBound(site_id="site-b", pool_id="pool-b"),
], ids=["another-number", "none", "another-pool"])
def test_a_later_registration_neither_changes_the_bound_nor_is_refused_for_it(path, first, later):
    """The pool's bound changing after registration leaves the record's."""
    register(path, record(unconfirmed_funding_seconds=first))
    register(path, record(unconfirmed_funding_seconds=later))

    assert read(path).unconfirmed_funding_seconds == first


def test_a_later_registration_changing_accepted_timing_is_still_refused(path):
    register(path, record(unconfirmed_funding_seconds=900))

    with pytest.raises(ValueError, match="accepted timing or identity"):
        register(path, record(unconfirmed_funding_seconds=900, term_end=200_000))


@pytest.mark.parametrize("bound", [900, None], ids=["number", "none"])
def test_a_freeze_resolves_an_unresolved_bound_once(path, bound):
    register(path, record(unconfirmed_funding_seconds=POOL))

    assert freeze(path, bound).status == "admitted"
    assert read(path).unconfirmed_funding_seconds == bound

    # A second answer, whatever it says, changes nothing.
    revision = read(path).revision
    assert freeze(path, 3600).status == "admitted"
    assert read(path).unconfirmed_funding_seconds == bound
    assert read(path).revision == revision


def test_a_freeze_under_a_stale_revision_changes_nothing(path):
    register(path, record(unconfirmed_funding_seconds=POOL))
    stale = read(path).revision
    freeze(path, 900)

    answer = freeze(path, 3600, expected_revision=stale)

    assert answer.status == "retry"
    assert read(path).unconfirmed_funding_seconds == 900


def test_two_answers_read_under_one_revision_keep_the_first(path):
    register(path, record(unconfirmed_funding_seconds=POOL))
    revision = read(path).revision

    assert freeze(path, 900, expected_revision=revision).status == "admitted"
    assert freeze(path, None, expected_revision=revision).status == "retry"
    assert read(path).unconfirmed_funding_seconds == 900


@pytest.mark.parametrize("bound", [900, None], ids=["number", "none"])
def test_a_resolved_bound_is_never_replaced(path, bound):
    register(path, record(unconfirmed_funding_seconds=bound))
    revision = read(path).revision

    assert freeze(path, 3600).status == "admitted"
    assert read(path).unconfirmed_funding_seconds == bound
    assert read(path).revision == revision


# ---------------------------------------------------------------------------
# The rule in the servicing cycle
# ---------------------------------------------------------------------------

TERM_END = 1000
BOUND = 60


class NoDiscovery:
    """A respondent port leaving every deal out of discovery."""

    def credential_available(self, authority):
        return False

    def dispute_adapter(self, binding):
        return None


def part(funded=300, *, pending=None, final=None, sequence=1, end=TERM_END):
    return PaymentPartObservation(
        part="1", started_at=100, end_at=end, funded_through=funded, pending_stop=pending, final_stop=final,
        evidence_ref=f"commitment:snapshot:{sequence}",
    )


def view(funded=300, *, pending=None, final=None, sequence=1, end=TERM_END, extra_parts=()):
    """A verified rate view whose deadline is its parts' earliest instant."""
    parts = [part(funded, pending=pending, final=final, sequence=sequence, end=end), *extra_parts]
    instants = [
        instant for item in parts
        for instant in (item.end_at, item.funded_through,
                        item.pending_stop.at if item.pending_stop else None,
                        item.final_stop.at if item.final_stop else None)
        if instant is not None
    ]
    return AuthorityView(
        outcome=Accepted(), state="ended" if final else "running", parts=parts, deadline=min(instants),
        events=[final] if final else [],
    )


def stop(at, cause="terms", kind="stop", sequence=1):
    return PaymentEvent(
        negotiation_id="deal", commitment_ref="commitment", part="1", kind=kind, actor="authority",
        at=at, cause=cause, sequence=sequence, authority_record_ref=f"commitment:events:{sequence}:part:1",
    )


class Classifier:
    """The family's payment-stop rule as the tests need it: a ``terms`` stop
    is the term end at or after the Agreement's end and exhaustion before it;
    a party's stop is classified only once that party is ``entitled``."""

    def __init__(self, entitled=()):
        self.entitled = set(entitled)

    def __call__(self, event, service_end):
        if event.cause == "terms":
            kind = "terms" if event.at >= service_end else "exhaustion"
        elif event.cause in self.entitled:
            kind = "entitled_stop"
        else:
            return None
        return Classification(kind=kind, evidence_refs=[event.authority_record_ref])


@pytest.fixture
def rate(rig):
    """The rig's deal as a delivered rate deal from a pool bounding 60 seconds."""
    with transaction(rig["path"]) as conn:
        conn.execute(
            "UPDATE servicing_seller_deals SET deal=? WHERE negotiation_id='deal'",
            (rig["deal"].model_copy(update={"once_only": False}).model_dump_json(),),
        )
    _update(rig, available_at=120, progress="active", unconfirmed_funding_seconds=BOUND)
    rig["physical"].apply_end.return_value = PhysicalResult(progress="tearing_down", done=False)
    rig["classifier"] = Classifier()
    return rig


def _update(rig, name="deal", **fields):
    with transaction(rig["path"]) as conn:
        record = EndSession(conn).read(name)
        updated = DeliveryRecord.model_validate({**record.model_dump(), **fields})
        conn.execute(
            "UPDATE servicing_delivery SET record=? WHERE negotiation_id=?", (updated.model_dump_json(), name),
        )


def cycle(rig, *, pool_bound=None, payments=None):
    payments = payments or {}
    seller = SellerServicing(
        rig["path"],
        payments=PaymentAdapterTable([(
            rig["deal"].payment, lambda binding: payments.get(binding.negotiation_id, rig["payment"]),
        )]),
        disputes=rig["service"]().disputes,
        credential_available=lambda _: True, clock=lambda: rig["clock"][0],
        watch_factory=lambda deal, payment, dispute: rig["watch"](
            deal, payment, dispute, classify_payment_end=rig["classifier"],
        ),
    )
    options = {} if pool_bound is None else {"pool_bound": pool_bound}
    return ServicingCycle(
        rig["path"], domain="fixture", loop="deal-servicing", seller=seller, end=rig["end"],
        respondents=NoDiscovery(), signer=rig["seller"], clock=lambda: rig["clock"][0],
        resolve_site_corrections=lambda *_: None, **options,
    )


async def run(rig, at, answer, **options):
    """One cycle at ``at`` whose payment read answers ``answer``: a view, or an
    exception for an authority out of reach."""
    rig["clock"][0] = at
    if isinstance(answer, BaseException):
        rig["payment"].read.side_effect = answer
    else:
        rig["payment"].read.side_effect = None
        rig["payment"].read.return_value = answer
    await cycle(rig, **options).cycle()


def journal(rig, name="deal"):
    """The deal's requests by source identity, their classifications, its
    selected end, its filings and its physical intents."""
    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        requests = {request.source_ref: request for request in end.requests(name)}
        return (
            requests, {ref: end.classification(name, ref) for ref in requests}, end.selected_end(name),
            [intent for intent in end.intents(name) if intent.kind == "filing"],
            [intent for intent in end.intents(name) if intent.kind in {"terminate", "truncate"}],
        )


OUT_OF_REACH = ConnectionError("payment authority out of reach")


async def test_the_authority_out_of_reach_past_the_funded_instant_ends_delivery_at_its_bound(rate):
    """Funded through 300, a 60-second bound: nothing at 359, the end recorded
    at 360 pending by a cycle at 361, nothing filed, the physical end driven."""
    await run(rate, 250, view(300))
    await run(rate, 340, OUT_OF_REACH)
    await run(rate, 359, OUT_OF_REACH)
    assert journal(rate)[0] == {}

    await run(rate, 361, OUT_OF_REACH)

    requests, classifications, selected, filings, physical = journal(rate)
    local = requests["funding-unconfirmed:300"]
    assert (local.ended_at, local.observed_at, local.cause, local.source) == (360, 361, "funding_unconfirmed", "pool")
    assert local.actor == rate["seller"].identity
    assert local.evidence_refs == ["commitment:snapshot:1"]
    assert classifications == {"funding-unconfirmed:300": None}
    assert selected == local
    assert filings == []
    # The physical end follows at once, without waiting for the classification.
    [terminate] = physical
    assert (terminate.kind, terminate.payload) == ("terminate", {"at": 360})
    rate["physical"].apply_end.assert_awaited()
    assert rate["physical"].apply_end.await_args.kwargs["at"] == 360


async def test_the_end_is_recorded_at_the_deadline_plus_the_bound_though_the_cycle_runs_later(rate):
    await run(rate, 250, view(300))
    await run(rate, 700, OUT_OF_REACH)
    await run(rate, 800, OUT_OF_REACH)

    requests, _, _, _, physical = journal(rate)
    assert [(request.ended_at, request.observed_at) for request in requests.values()] == [(360, 700)]
    assert len(physical) == 1


@pytest.mark.parametrize("answer", [
    pytest.param(view(300, sequence=2), id="verified-showing-neither"),
    pytest.param(AuthorityView(outcome=Rejected(reason="snapshot cannot be verified")), id="unverified"),
])
async def test_a_read_after_the_instant_showing_neither_or_unverified_confirms_nothing(rate, answer):
    await run(rate, 250, view(300))
    await run(rate, 305, answer)
    await run(rate, 361, OUT_OF_REACH)

    requests, classifications, _, _, _ = journal(rate)
    assert [request.ended_at for request in requests.values()] == [360]
    assert list(classifications.values()) == [None]


async def test_a_top_up_read_in_time_replaces_the_instant_counted_from(rate):
    await run(rate, 250, view(300))
    await run(rate, 301, view(400, sequence=2))
    await run(rate, 361, OUT_OF_REACH)
    assert journal(rate)[0] == {}

    await run(rate, 461, OUT_OF_REACH)

    requests, _, _, _, _ = journal(rate)
    assert {ref: request.ended_at for ref, request in requests.items()} == {"funding-unconfirmed:400": 460}


async def test_a_pool_stating_nothing_serves_on(rate):
    _update(rate, unconfirmed_funding_seconds=None)
    await run(rate, 250, view(300))
    await run(rate, 900, OUT_OF_REACH)

    assert journal(rate)[0] == {}


async def test_a_deal_registered_before_the_bound_existed_serves_on(rate):
    with transaction(rate["path"]) as conn:
        record = EndSession(conn).read("deal")
        conn.execute(
            "UPDATE servicing_delivery SET record=? WHERE negotiation_id='deal'",
            (record.model_dump_json(exclude={"unconfirmed_funding_seconds"}),),
        )
    await run(rate, 250, view(300))
    await run(rate, 900, OUT_OF_REACH)

    assert journal(rate)[0] == {}


async def test_a_pending_stop_before_the_funded_instant_is_counted_from_and_never_recorded(rate):
    """Reserved through 400 with an irrevocable pending stop at 250: the end is
    recorded at 310, counted from 250, and nothing at 250 itself."""
    await run(rate, 200, view(400, pending=stop(250, cause="payer", kind="stop_request")))
    await run(rate, 311, OUT_OF_REACH)

    requests, classifications, selected, _, _ = journal(rate)
    assert list(requests) == ["funding-unconfirmed:250"]
    assert (selected.ended_at, classifications["funding-unconfirmed:250"]) == (310, None)


async def test_a_funded_instant_at_the_agreement_s_end_is_left_to_the_term_end(rate):
    await run(rate, 250, view(TERM_END))
    await run(rate, TERM_END + BOUND + 100, OUT_OF_REACH)

    requests, classifications, selected, _, _ = journal(rate)
    assert list(requests) == ["term-end"]
    assert classifications["term-end"].kind == "terms"
    assert selected.ended_at == TERM_END


async def test_a_once_only_commitment_with_no_deadline_is_not_the_rule_s(rate):
    await run(rate, 250, AuthorityView(outcome=Accepted(), state="running"))
    await run(rate, 900, OUT_OF_REACH)

    assert journal(rate)[0] == {}


async def test_a_deal_with_no_saved_verified_view_is_not_the_rule_s(rate):
    await run(rate, 250, OUT_OF_REACH)
    await run(rate, 900, OUT_OF_REACH)

    assert journal(rate)[0] == {}


async def test_the_rule_compares_the_saved_instant_with_the_clock_and_keeps_no_money(rate):
    """The authority's view carries money -- a collection -- yet the end is a
    comparison of instants, and the journal holds no money figure."""
    collect = PaymentEvent(
        negotiation_id="deal", commitment_ref="commitment", part="1", kind="collect", actor="payee-account",
        at=200, amount="250000", cause="period", sequence=1, authority_record_ref="commitment:events:1:part:1",
    )
    await run(rate, 250, view(300).model_copy(update={"events": [collect]}))
    await run(rate, 361, OUT_OF_REACH)

    with transaction(rate["path"]) as conn:
        stored = [row[0] for row in conn.execute(
            "SELECT request FROM servicing_final_requests WHERE negotiation_id='deal'",
        )]
    assert len(stored) == 1
    assert "250000" not in stored[0] and "amount" not in stored[0]


async def test_a_deal_already_ended_earlier_records_no_later_end(rate):
    await run(rate, 250, view(300))
    with transaction(rate["path"]) as conn:
        EndSession(conn).record_end(
            journal_request(rate, "surrender", 330), now=330,
            classification=Classification(kind="buyer_surrender", evidence_refs=["surrender"]),
        )
    await run(rate, 400, OUT_OF_REACH)

    assert list(journal(rate)[0]) == ["surrender"]


async def test_a_missed_delivery_deadline_awaiting_its_observation_holds_the_rule(rate):
    """An undelivered deal past its delivery deadline at 200, its authority out
    of reach after a view funded through 300: nothing is recorded at 361, and
    once a read observes the deal the deadline alone is filed."""
    _update(rate, available_at=None, progress="unstarted", delivery_deadline_seconds=100)
    await run(rate, 150, view(300))
    await run(rate, 361, OUT_OF_REACH)
    assert journal(rate)[0] == {}

    await run(rate, 400, view(600, sequence=2))

    requests, _, selected, filings, _ = journal(rate)
    assert not any(ref.startswith("funding-unconfirmed:") for ref in requests)
    assert selected.ended_at == 200
    assert len(filings) == 1


def journal_request(rig, ref, at):
    return FinalRequest(
        negotiation_id="deal", source_ref=ref, ended_at=at, observed_at=at, actor=rig["buyer"].identity,
        cause="buyer_surrender", source="end_delivery", evidence_refs=[ref],
    )


# ---------------------------------------------------------------------------
# An unresolved bound read again each cycle
# ---------------------------------------------------------------------------


async def test_a_deal_registered_unresolved_is_delivered_until_its_pool_can_be_read(rate):
    _update(rate, unconfirmed_funding_seconds=POOL)
    asked = []

    def unavailable(site_id, pool_id):
        asked.append((site_id, pool_id))
        return PoolBound.UNAVAILABLE

    await run(rate, 250, view(300), pool_bound=unavailable)
    await run(rate, 900, OUT_OF_REACH, pool_bound=unavailable)

    assert journal(rate)[0] == {}
    assert asked == [("site-a", "pool-a")] * 2
    with transaction(rate["path"]) as conn:
        assert EndSession(conn).read("deal").unconfirmed_funding_seconds == POOL


async def test_a_cycle_composed_with_no_pool_bound_reader_keeps_the_bound_unresolved(rate):
    _update(rate, unconfirmed_funding_seconds=POOL)

    await run(rate, 250, view(300))
    await run(rate, 900, OUT_OF_REACH)

    assert journal(rate)[0] == {}
    with transaction(rate["path"]) as conn:
        assert EndSession(conn).read("deal").unconfirmed_funding_seconds == POOL


@pytest.mark.parametrize("answer", [0, -60, 60.0, True], ids=["zero", "negative", "float", "bool"])
async def test_a_pool_bound_reader_answering_no_bound_is_refused_and_logged(rate, caplog, answer):
    _update(rate, unconfirmed_funding_seconds=POOL)

    with caplog.at_level(logging.ERROR):
        await run(rate, 250, view(300), pool_bound=lambda *_: answer)

    assert f"refuses bound {answer!r} of pool pool-a at site site-a for deal" in caplog.text
    with transaction(rate["path"]) as conn:
        assert EndSession(conn).read("deal").unconfirmed_funding_seconds == POOL


async def test_a_bound_resolved_after_the_instant_plus_n_records_the_end_that_cycle(rate):
    """Paid through 300, the pool unreadable until a cycle at 500 reads 60: that
    cycle freezes 60 and records the end at 360."""
    _update(rate, unconfirmed_funding_seconds=POOL)
    await run(rate, 250, view(300), pool_bound=lambda *_: PoolBound.UNAVAILABLE)
    await run(rate, 400, OUT_OF_REACH, pool_bound=lambda *_: PoolBound.UNAVAILABLE)
    assert journal(rate)[0] == {}

    await run(rate, 500, OUT_OF_REACH, pool_bound=lambda *_: BOUND)

    requests, classifications, _, _, physical = journal(rate)
    assert {ref: request.ended_at for ref, request in requests.items()} == {"funding-unconfirmed:300": 360}
    assert list(classifications.values()) == [None]
    assert len(physical) == 1
    # Frozen: a later answer changes nothing.
    await run(rate, 600, OUT_OF_REACH, pool_bound=lambda *_: 3600)
    with transaction(rate["path"]) as conn:
        assert EndSession(conn).read("deal").unconfirmed_funding_seconds == BOUND


async def test_a_pool_bound_reader_that_raises_skips_no_other_deal(rate, caplog):
    with transaction(rate["path"]) as conn:
        end = EndSession(conn)
        end.register(end.read("deal").model_copy(update={"negotiation_id": "deal-b", "commitment_ref": "c-b"}))
        SellerSession(conn).register(rate["deal"].model_copy(update={
            "negotiation_id": "deal-b", "commitment_ref": "c-b", "once_only": False,
        }))
    _update(rate, unconfirmed_funding_seconds=POOL)

    def broken(site_id, pool_id):
        raise RuntimeError("projection read failed")

    other = AsyncMock()
    other.read.return_value = view(300)
    await run(rate, 250, view(300), pool_bound=broken, payments={"deal-b": other})
    other.read.side_effect = OUT_OF_REACH
    with caplog.at_level(logging.ERROR):
        await run(rate, 361, OUT_OF_REACH, pool_bound=broken, payments={"deal-b": other})

    assert journal(rate)[0] == {}
    assert {ref: request.ended_at for ref, request in journal(rate, "deal-b")[0].items()} == {
        "funding-unconfirmed:300": 360,
    }
    assert "awaits recovery of pool pool-a at site site-a for deal" in caplog.text
    with transaction(rate["path"]) as conn:
        assert EndSession(conn).read("deal").unconfirmed_funding_seconds == POOL

    # The rest of the deal's reconciliation still runs: its term end is recorded.
    await run(rate, TERM_END, OUT_OF_REACH, pool_bound=broken, payments={"deal-b": other})
    assert list(journal(rate)[0]) == ["term-end"]


# ---------------------------------------------------------------------------
# The end resolved on the authority's later read
# ---------------------------------------------------------------------------


async def _ended_at_360(rig):
    await run(rig, 250, view(300))
    await run(rig, 361, OUT_OF_REACH)
    assert journal(rig)[0]["funding-unconfirmed:300"].ended_at == 360


async def test_funds_had_run_out_the_authority_s_stop_governs_and_the_end_is_its_echo(rate):
    await _ended_at_360(rate)
    _, _, _, _, physical_before = journal(rate)

    await run(rate, 400, view(300, final=stop(300), sequence=2))

    requests, classifications, selected, filings, physical = journal(rate)
    stop_ref = "payment-stop:commitment:events:1:part:1"
    assert classifications[stop_ref].kind == "exhaustion"
    assert selected.source_ref == stop_ref and selected.ended_at == 300
    local = requests["funding-unconfirmed:300"]
    assert local.controlling_source_ref == stop_ref
    assert (local.ended_at, local.cause, local.source) == (360, "funding_unconfirmed", "pool")
    assert classifications["funding-unconfirmed:300"].kind == "exhaustion"
    assert filings == []
    # Teardown already begun is not restarted.
    assert physical == physical_before


async def test_the_deal_had_in_fact_been_funded_the_end_is_the_seller_s_failure(rate):
    await _ended_at_360(rate)

    await run(rate, 400, view(600, sequence=2))

    requests, classifications, selected, filings, _ = journal(rate)
    assert classifications["funding-unconfirmed:300"] == Classification(
        kind="unentitled_withdrawal", evidence_refs=["commitment:snapshot:2"],
    )
    assert selected.source_ref == "funding-unconfirmed:300"
    [filing] = filings
    assert filing.operation_key == stable_ref("deal", "filing", "funding-unconfirmed:300")
    claim = filing.payload["payload"]
    assert (claim["ended_at"], claim["delivered"], claim["cause"]) == (360, True, "payee")
    assert list(requests) == ["funding-unconfirmed:300"]


async def test_a_read_showing_the_instant_not_yet_past_the_end_decides_nothing(rate):
    await _ended_at_360(rate)

    await run(rate, 400, view(340, sequence=2))

    requests, classifications, _, filings, _ = journal(rate)
    assert list(requests) == ["funding-unconfirmed:300"]
    assert classifications["funding-unconfirmed:300"] is None
    assert filings == []


async def test_a_stop_decides_before_the_reserved_instant(rate):
    """An end at 310 counted from a pending stop at 250 on a deal reserved
    through 400 is the stop's echo once the stop is final, though still
    reserved through 400."""
    payer_stop = stop(250, cause="payer")
    rate["classifier"].entitled.add("payer")
    await run(rate, 200, view(400, pending=payer_stop.model_copy(update={"kind": "stop_request"})))
    await run(rate, 311, OUT_OF_REACH)

    await run(rate, 400, view(400, final=payer_stop, sequence=2))

    requests, classifications, selected, filings, _ = journal(rate)
    stop_ref = "payment-stop:commitment:events:1:part:1"
    assert selected.source_ref == stop_ref and selected.ended_at == 250
    assert requests["funding-unconfirmed:250"].controlling_source_ref == stop_ref
    assert classifications["funding-unconfirmed:250"].kind == "entitled_stop"
    assert filings == []


async def test_the_stop_the_end_echoes_is_itself_pending_until_classified(rate):
    """Nobody entitled: the buyer's stop at 250 is recorded pending, the end at
    310 stays pending with nothing filed and no other end, and once the stop is
    classified a later cycle links the end with the stop's classification."""
    payer_stop = stop(250, cause="payer")
    await run(rate, 200, view(400, pending=payer_stop.model_copy(update={"kind": "stop_request"})))
    await run(rate, 311, OUT_OF_REACH)

    await run(rate, 400, view(400, final=payer_stop, sequence=2))
    await run(rate, 500, view(400, final=payer_stop, sequence=2))

    stop_ref = "payment-stop:commitment:events:1:part:1"
    requests, classifications, _, filings, _ = journal(rate)
    assert set(requests) == {"funding-unconfirmed:250", stop_ref}
    assert classifications == {"funding-unconfirmed:250": None, stop_ref: None}
    assert requests["funding-unconfirmed:250"].controlling_source_ref is None
    assert filings == []

    rate["classifier"].entitled.add("payer")
    await run(rate, 600, view(400, final=payer_stop, sequence=2))

    requests, classifications, selected, filings, _ = journal(rate)
    assert classifications[stop_ref].kind == "entitled_stop"
    assert classifications["funding-unconfirmed:250"].kind == "entitled_stop"
    assert requests["funding-unconfirmed:250"].controlling_source_ref == stop_ref
    assert selected.source_ref == stop_ref
    assert filings == []


async def test_a_stop_exactly_at_the_recorded_end_is_selected_once_linked(rate):
    """While the stop at 360 waits for its classification the selected end is
    the local end at that same instant; once linked, the stop is selected."""
    await _ended_at_360(rate)
    payer_stop = stop(360, cause="payer")

    await run(rate, 400, view(300, final=payer_stop, sequence=2))

    stop_ref = "payment-stop:commitment:events:1:part:1"
    _, classifications, selected, filings, _ = journal(rate)
    assert classifications[stop_ref] is None
    assert (selected.source_ref, selected.ended_at) == ("funding-unconfirmed:300", 360)
    assert filings == []

    rate["classifier"].entitled.add("payer")
    await run(rate, 500, view(300, final=payer_stop, sequence=2))

    requests, _, selected, filings, _ = journal(rate)
    assert requests["funding-unconfirmed:300"].controlling_source_ref == stop_ref
    assert (selected.source_ref, selected.ended_at) == (stop_ref, 360)
    assert filings == []
