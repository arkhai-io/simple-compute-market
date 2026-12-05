"""Stages of the rate servicing rows, each ending a rate deal its own way.

Each row is a module of its own, in each compute lane that runs it, on a deal of
its own, bought through the shipped buyer with a default buyer under a shipped
preset, against a lane whose storefront declares rate servicing for ``charged``
and ``returned``. Most end a delivered deal: such a row shares the recurring
purchase's stages through ``Recurring07`` (``recurring_purchase_stages.py``):
the listing, the purchase, delivery at the Agreement's start and the rate
part's start. It then arms the teardown gate (``Stage09c2``) and ends the deal
one way:

- **funds running out** — an on-demand deal paid by the lane's second payer,
  funded before the purchase with one period's price beyond the part's first
  reservation (``Exhaustion00``): the part is reserved through the Agreement's
  end, which the balance stops one period further (``Reservation06``), and lane
  time is set to that funded boundary, where the payments double records a
  ``terms`` stop; the storefront records that end at the boundary and tears the
  deal down, and the buyer's read says a top-up cannot revive it
  (``Exhaustion07``, ``Exhaustion08``);
- **a spot seller's preemption** — the seller's notice, as ``deals preempt``
  sends it, held by the payments double as a pending stop until lane time
  reaches the request's time plus the Agreement's seller notice; the storefront
  then records the seller's stop at that instant and tears the deal down, and
  the period it stops in is returned (``Preemption07`` to ``Preemption09``).
  That instant falls inside the part's first reservation, so the row reserves
  nothing further;
- **the maximum term** — the part reserved through the Agreement's end
  (``Reservation06``) and lane time set there; the rate part ends with
  ``returned``, the storefront records the term end and tears the deal down, and
  the buyer's read does not call it funds running out (``MaximumTerm07``,
  ``MaximumTerm08``). Its late-start variant has the site activate the deal
  after the Agreement's start (``LateStart08``), so the part starts late and
  the Agreement's end falls inside a period, which is returned
  (``LateStart09``);
- **the buyer's stop during a spot notice** — the seller's notice held as a
  pending stop (``Preemption07``), then the buyer's own ``end`` before it is due
  (``Recurring08``): the payer's stop charges the started period, and once lane
  time passes the notice's instant the payer's end still stands, with no
  seller's stop (``NoticeBuyerStop09``);
- **the on-demand notice refused** — the seller's notice on an on-demand deal,
  whose option entitles no seller stop, refused by the storefront naming
  ``delivery_end``, the payments double recording no notice or stop
  (``NoticeRefused07``); the buyer then ends the deal by its own stop;
- **funds running out with the payment authority out of reach** — a deal from a
  pool whose ``unconfirmed_funding_seconds`` tag the row writes before the deal
  is registered. A servicing step saves the funded instant the storefront's
  read verifies, the part's first reservation (``Unconfirmed06``); the payments
  double's unavailable rule then answers no call at all (``Unconfirmed07``). On
  a pool stating 900 seconds, lane time set to that instant plus 900 has the
  storefront end delivery there, its classification pending, and tear the deal
  down (``Unconfirmed08_EndedAtTheBound``); with the rule removed, one more step
  resolves it. Where the payer's balance, funded through the first reservation
  alone (``Unconfirmed00``), let the further reservation add nothing, the
  authority's ``terms`` stop at the funded instant is recorded and governs,
  nothing filed, and the buyer's read says a top-up cannot revive the deal
  (``Unconfirmed09_FundsHadRunOut``, ``Exhaustion08``). Where the row reserved
  the part through the Agreement's end after the storefront's read, the pending
  end resolves as the seller's failure and its ``delivery_end(cause=payee)``
  filing is journaled (``Unconfirmed09_SellerFailureFiled``). On a pool stating
  ``none``, the same outage past the instant ends nothing, the deal still
  delivered, and the deal runs to the maximum term once the authority is read
  again (``Unconfirmed08_NoneServesOn``, ``Unconfirmed09_ReadableAgain``).

Those that end by the buyer's stop share the recurring purchase's ``Recurring08``
to ``Recurring10``. Each runs the canonical teardown, ``Stage11a2`` and
``Stage11b``. Every instant is reached by setting lane time straight to it,
never by waiting.

A setup row lists the lane's setup-priced option (``SETUP_AMOUNT``), its
mandate's once part beside the rate part; the recurring purchase's stages read
the rate part by its index (``RateTerms.rate_part``). The baseline's setup
variant ends by the buyer's stop, which leaves the setup charge with the seller
(``SetupBaseline11``).

The non-delivery rows share the recurring purchase's stages only through its
mandate, or its delivery re-drive at the Agreement's start, since their deal is
never available: the purchase command is left polling, and the purchase's
cleanup stops it. Each holds delivery back its own way:

- **undelivered** — the create job held at its gate past the deadline, so the
  site never activates the deal (``Undelivered05``), on the setup-priced
  option;
- **activated, no billing start** — a payments double rule losing the answers
  to the storefront's reads of the transaction, so delivery activates the deal
  and waits at the billing start's authorization (``Unstarted05``,
  ``Unstarted06``);
- **activated and billed, never available** — a payments double rule losing
  the answer to the billing start once the double has taken it, so billing
  starts before the deadline and the deal is never recorded available
  (``Unavailable05``, ``Unavailable06``), on the setup-priced option.

Each then installs a ruling held at its gate, as the dispute authority rules a
payee's ``delivery_end`` for a deal never delivered (``NonDelivery07``); sets
lane time past the deadline, removing any rule holding delivery back, and steps
servicing, which records non-delivery at the deadline and files with
``delivered: false`` for the Agreement's start (``NonDelivery08``); steps the
delivery re-drive once more where the deal was activated, which neither starts
billing nor records the deal available (``Unstarted09``, ``Unavailable09``);
resumes the ruling, which returns the setup charge and what the rate part
earned (``NonDelivery09``); and reads the storefront recording the ruled end at
the Agreement's start (``NonDelivery10``), the teardown, the payer's balance
back to what it was, and the seller's list (``NonDelivery11`` to
``NonDelivery13``).

The payments service reserves a started rate part further by its own
scheduler; the lane's payments double reserves only when its reservation
control is called, so a row setting lane time past the part's first
reservation first programs that reservation, as the service's scheduler would
have made it (``Reservation06``). That stage touches a control only the double
has, so it is a stage of its own, declared only by these rows, which run only
against a Compose lane's doubles on injected lane time; anywhere else it is a
blocked skip, and so is every row stage after it, which reads what it reserved.

What the payments double emits for each ending — the part's stop, pending or
final, its settled and refunded amounts — is asserted through the ending's
assertion in ``producer_assertions.py``, which states each field it compares
exactly, by relation, or not at all; the row reads the snapshot once after its
step, and the assertion is apart from that read. A non-delivery row's ruling is
asserted the same way, over the dispute authority's record read as the buyer
beside the snapshot (``assert_non_delivery_ruled``).

No storefront route reads how it classified an end, so a row observes what
follows from the classification: the end recorded with its cause and instant,
no filing for a lawful end and one for a seller's non-delivery, and the
teardown. An end on an unconfirmed funded instant is observed pending by
nothing filed while the authority is out of reach, and resolved by what the
next step shows: the authority's stop recorded as the deal's end with nothing
filed, or the seller's filing. That the storefront classifies a funds-running-out stop exhaustion, a
seller's stop entitled and the term end the term end is each storefront's
application evidence (``test_lifecycle_ends.py``); the buyer's read, which
classifies with the same compute-family classifier, is what a row reads of it.
Each row is lane-double evidence.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from typing import Any, Optional

import pytest
from lane_double_controls import Rule, Ruling
from market_deal_lifecycle.terms import decode_terms
from market_deal_lifecycle_buyer import FUNDING_STOP
from market_deal_lifecycle_client import SyncSellerLifecycleClient
from market_deal_lifecycle_contracts.models import Rejected

from tests.e2e.roles.helpers.compute_deal import advance_storefront, assert_lease_watchdog_held
from tests.e2e.roles.helpers.compute_deal_stages import reach_agreement_instant, utc_instant
from tests.e2e.roles.helpers.domain_deal import require_state
from tests.e2e.roles.helpers.lane_doubles import payments_controls
from tests.e2e.roles.helpers.lane_time import LaneTime
from tests.e2e.roles.helpers.mediation import read_record
from tests.e2e.roles.helpers.payments import payment_setting
from tests.e2e.roles.helpers.producer_assertions import (
    assert_funds_exhausted,
    assert_non_delivery_ruled,
    assert_payer_stop,
    assert_payee_stop,
    assert_payee_stop_pending,
    assert_seller_failure_filed,
    assert_term_end,
)
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    ASSET,
    DELIVERY_RECOVERY,
    PERIOD_GROSS,
    PERIOD_SECONDS,
    RecurringPurchaseDriver,
    RecurringPurchaseState,
    begin_teardown,
    buyer_read,
    lane_double_run,
    payer_available,
    reach_lane_instant,
    seller_deal,
    transaction_snapshot,
)

log = logging.getLogger(__name__)

#: The periods a rate part holds reserved once it starts: approval reserves the
#: option's one period of reserve ahead, and the start tops the part up to cover
#: that reserve ahead past its start, with the payments engine's minute of
#: slack, which reaches into a second period.
FIRST_RESERVATION_PERIODS = 2
#: The periods the funds-running-out row's payer can pay for: one beyond the
#: first reservation, so a further reservation adds exactly one.
FUNDED_PERIODS = FIRST_RESERVATION_PERIODS + 1
#: The spot row's seller notice: the shipped spot preset's realistic notice.
SPOT_NOTICE_SECONDS = 120
#: The setup charge a setup row's option prices, in USD/6 base units: USD 0.10.
SETUP_AMOUNT = 100_000
#: How long after the Agreement's start the late-start row's site activates
#: the deal: inside the lane's delivery deadline, and not a whole number of
#: periods, so the Agreement's end falls inside a period of the late part.
LATE_START_SECONDS = 120
#: Where a non-delivery row sets lane time once the delivery deadline has
#: passed: a minute into the Agreement's second period, inside the part's first
#: reservation, so a rate part started at the start has earned its first
#: period, which the ruling returns.
PAST_THE_DEADLINE_SECONDS = PERIOD_SECONDS + 60
#: The mediation double's rule for the storefront's non-delivery filing.
NON_DELIVERY_RULE = "rate-servicing-non-delivery"
#: The payments double's rule holding a deal's delivery back after activation.
DELIVERY_HELD_RULE = "rate-servicing-delivery-held"
#: The unconfirmed-funding bound an out-of-reach row's pool states, in seconds.
#: A part's first reservation plus this falls before the Agreement's end, so
#: the rule's end, not the term end, governs.
UNCONFIRMED_FUNDING_SECONDS = 900
#: How far past the instant a 900-second bound would end it the ``none`` row
#: sets lane time, still before the Agreement's end.
PAST_THE_BOUND_SECONDS = 300
#: The payments double's rule putting the payment authority out of reach: it
#: matches every call, whatever is installed beside it.
AUTHORITY_OUT_OF_REACH_RULE = "rate-servicing-authority-out-of-reach"


@dataclass
class RateServicingState(RecurringPurchaseState):
    """What a rate servicing row's stages hand each other, beside the recurring
    purchase's."""

    #: The instant the rate part's first reservation covered, read before
    #: ``Reservation06`` reserves further.
    first_reserved_through: Optional[int] = None
    #: The instant the payments double's reservation control answered the part
    #: reserved through: the funded boundary its snapshot then reports.
    reserved_through: Optional[int] = None
    #: The instant the payments double stopped funding the deal.
    funded_boundary: Optional[int] = None
    #: The seller's notice was submitted at this lane instant, and its stop
    #: takes effect at ``stop_effective_at``.
    notice_at: Optional[int] = None
    stop_effective_at: Optional[int] = None
    #: The deal's end is recorded and its teardown dispatched.
    _deal_ended: bool = False
    #: The instant non-delivery is established at: the delivery deadline the
    #: Agreement's start, the commitment and the accepted allowance fix.
    delivery_deadline: Optional[int] = None
    #: The Agreement's premature-stop penalty a ruling of a payee's
    #: ``delivery_end`` takes from what the parts hold, capped.
    penalty: Optional[int] = None
    #: The case the row's filing opened.
    case_ref: Optional[str] = None
    #: The storefront recorded non-delivery and filed for it.
    _non_delivery_filed: bool = False
    #: The authorities applied the ruling and closed the case.
    _ruling_applied: bool = False
    #: The funded instant the storefront's last verified read before the
    #: authority went out of reach saved for the deal.
    read_funded_through: Optional[int] = None
    #: The payments double's unavailable rule was installed, so the
    #: storefront's later reads confirmed nothing until a stage removed it.
    _authority_out_of_reach: bool = False
    #: The instant the storefront ended delivery at, the funded instant it read
    #: plus the pool's bound.
    unconfirmed_end_at: Optional[int] = None


def _the_snapshot(payments_config: Any, deal_state: RateServicingState) -> dict[str, Any]:
    """The deal's transaction snapshot, its one rate part checked to be its only part."""
    snapshot = transaction_snapshot(payments_config, deal_state.payer_account,
                                    deal_state.settlement_id)
    assert len(snapshot["parts"]) == 1, snapshot["parts"]
    return snapshot


def _the_part(payments_config: Any, deal_state: RateServicingState) -> dict[str, Any]:
    part: dict[str, Any] = _the_snapshot(payments_config, deal_state)["parts"][0]
    return part


def _snapshot_of(payments_config: Any, deal_state: RateServicingState) -> dict[str, Any]:
    """The deal's transaction snapshot, every part, as the payer reads it."""
    return transaction_snapshot(payments_config, deal_state.payer_account,
                                deal_state.settlement_id)


def _seller_events(snapshot: dict[str, Any]) -> list[str]:
    """The kinds of the payment events the seller's account sent."""
    seller = str(payment_setting("SELLER_ACCOUNT"))
    return [entry["event"]["kind"] for entry in snapshot["events"]
            if entry.get("account") == seller]


def _recorded_end_with_no_filing(deal_driver: RecurringPurchaseDriver,
                                 deal_state: RateServicingState, *, cause: str,
                                 at: int) -> Any:
    """The storefront's lifecycle read of the deal: its end recorded with
    ``cause`` at ``at``, and nothing filed for it."""
    read = deal_driver.lifecycle_read(deal_state.negotiation_id)
    end = read.delivery.recorded_end
    assert end is not None, f"the storefront recorded no end: {read.delivery}"
    assert (end.cause, end.ended_at) == (cause, at), (
        f"the storefront recorded the end {end.cause!r} at {end.ended_at}, not {cause!r} "
        f"at {at}: {end}"
    )
    assert read.filings == [], read.filings
    return read


def submit_the_sellers_notice(storefront_admin_client: Any,
                              deal_state: RateServicingState) -> None:
    """The seller's notice on the deal, which the payments authority accepted.

    The storefront's administrator sends it through the typed seller lifecycle
    client, the call ``deals preempt`` makes, with no instant asked: the
    payments authority enforces the Agreement's seller notice. The input a spot
    preemption gives the payments authority, which the lane's preemption row
    and a live preemption share.
    """
    answer = SyncSellerLifecycleClient(storefront_admin_client).notice(
        deal_state.negotiation_id, operation_key=f"preempt-{deal_state.negotiation_id}",
    )
    assert answer.outcome.status == "accepted", answer


def _require_lane_double(lane_time: LaneTime | None, what: str) -> None:
    """A blocked skip unless the run is a Compose lane's: injected lane time and
    the lane's own payments double, whose controls, or whose time, ``what``
    needs."""
    if not lane_double_run(lane_time):
        pytest.skip(f"blocked: {what} needs the lane's own doubles on injected lane time, "
                    "which only a Compose lane's injected run with its own payments target "
                    "reaches (PAYMENTS.LANE_OWNED)")


# ===========================================================================
# The payments double's further reservation
# ===========================================================================

class Reservation06_ThroughTheAgreementsEnd:
    def test_r06_the_payments_double_reserves_the_part_through_the_agreements_end(
        self, payments_config, lane_time, deal_driver: RecurringPurchaseDriver,
        deal_state: RateServicingState,
    ):
        """The payments double reserves the running rate part through the
        Agreement's end, as far as the payer's balance allows.

        The payments service's scheduler would have kept the part reserved
        ahead as lane time moved; the double reserves only when this control
        asks, so the row programs it before setting lane time past the first
        reservation. The control answers the one rate part, after the setup's
        once part where the option prices one, and the instant it is then
        reserved through, which the transaction's snapshot reports as its
        funded boundary; any refusal fails the stage where it runs. The
        Agreement's end is its start plus its duration, rounded up to the whole
        second the payments mandate ends the part at.
        """
        require_state(deal_state, "_accepted_money_shown", "payer_account", "settlement_id",
                      "agreement_end")
        _require_lane_double(lane_time, "the further reservation")
        rate_part = deal_driver.rate_terms.rate_part
        snapshot = _snapshot_of(payments_config, deal_state)
        assert len(snapshot["parts"]) == rate_part + 1, snapshot["parts"]
        first = int(snapshot["parts"][rate_part]["rate"]["reservedThrough"])
        end = math.ceil(deal_state.agreement_end.timestamp())
        with payments_controls() as controls:
            answer = controls.reserve(deal_state.settlement_id, end)
        assert answer.transaction == deal_state.settlement_id, answer
        (reserved,) = answer.parts
        assert reserved.part == rate_part, answer
        assert reserved.reserved_through <= end, answer
        snapshot = _snapshot_of(payments_config, deal_state)
        part = snapshot["parts"][rate_part]
        assert (int(part["rate"]["reservedThrough"]), snapshot.get("fundedThrough")) == (
            reserved.reserved_through, reserved.reserved_through), (answer, snapshot)
        deal_state.first_reserved_through = first
        deal_state.reserved_through = reserved.reserved_through
        log.info("[r06] Transaction %s's rate part, reserved through %s, reserved through %s "
                 "toward the Agreement's end %s: %s periods added", deal_state.settlement_id,
                 first, reserved.reserved_through, end, reserved.periods_added)


# ===========================================================================
# Funds running out
# ===========================================================================

def _fund_the_rate_payer(payments_config: Any, lane_time: LaneTime | None,
                         deal_state: RateServicingState, *, periods: int) -> str:
    """The lane's second payer funded with ``periods`` periods' price, which the
    purchase then pays from (``Purchase01`` reads it as the payer).

    It starts with nothing, and only the funds-running-out rows fund it,
    through the payments double's funding control. Each of them ends its deal
    by running the balance out, so a row before it on the same stack leaves it
    nothing; one that failed before then may leave more, which the check
    refuses rather than counting it.
    """
    _require_lane_double(lane_time, "funding the rate payer")
    payer = str(payment_setting("RATE_PAYER_ACCOUNT"))
    assert payer, "PAYMENTS.RATE_PAYER_ACCOUNT is required for funds running out"
    funded = periods * PERIOD_GROSS
    held = payer_available(payments_config, payer).get(ASSET, 0)
    assert held <= funded, (
        f"the rate payer {payer} already holds {held} {ASSET}, more than the "
        f"{funded} this row funds it to"
    )
    if held < funded:
        with payments_controls() as controls:
            controls.fund(payer, funded - held)
    assert payer_available(payments_config, payer) == {ASSET: funded}
    deal_state.payer_account = payer
    return payer


class Exhaustion00_PayerFundedOnePeriodBeyondTheFirstReservation:
    def test_e00_the_rate_payer_holds_one_period_beyond_the_first_reservation(
        self, payments_config, lane_time, deal_state: RateServicingState,
    ):
        """The lane's second payer is funded with one period's price beyond the
        part's first reservation (``_fund_the_rate_payer``)."""
        payer = _fund_the_rate_payer(payments_config, lane_time, deal_state,
                                     periods=FUNDED_PERIODS)
        log.info("[e00] Rate payer %s funded for %s periods", payer, FUNDED_PERIODS)


class Exhaustion07_FundsRunOut:
    def test_e07_the_deal_ends_at_its_funded_boundary(
        self, payments_config, provisioning_client, storefront_admin_client, lane_time,
        deal_driver: RecurringPurchaseDriver, deal_state: RateServicingState,
    ):
        """Lane time at the funded boundary stops the deal there.

        The part's first reservation covered its first two periods, and the
        further reservation through the Agreement's end added the one period
        the payer's balance still paid for, so the payments double funds the
        deal through three periods from its start: after the first
        reservation's end, before the Agreement's end. Lane time is set to that
        boundary and the storefront's servicing steps once: the double records
        a ``terms`` stop effective at the boundary, settling the three periods
        (``producer_assertions.assert_funds_exhausted``), and the storefront
        records that stop as the deal's end at the boundary,
        files nothing, and carries the end out at the site
        (``begin_teardown``).
        """
        require_state(deal_state, "_accepted_money_shown", "payer_account", "settlement_id",
                      "negotiation_id", "deal_lease", "agreement_end", "_teardown_gate_armed",
                      "first_reserved_through", "reserved_through")
        assert_lease_watchdog_held(provisioning_client)
        started = int(_the_part(payments_config, deal_state)["started"])
        first = deal_state.first_reserved_through
        boundary = deal_state.reserved_through
        assert first == started + FIRST_RESERVATION_PERIODS * PERIOD_SECONDS, (
            f"the part's first reservation covered through {first}, not "
            f"{FIRST_RESERVATION_PERIODS} periods from its start at {started}"
        )
        assert boundary == started + FUNDED_PERIODS * PERIOD_SECONDS, (
            f"the double funds the deal through {boundary}, not the {FUNDED_PERIODS} periods "
            f"from its start at {started} the payer paid for"
        )
        assert first < boundary < deal_state.agreement_end.timestamp(), (
            first, boundary, deal_state.agreement_end)
        deal_state._deal_ending = True
        reach_lane_instant(lane_time, boundary, fixed_by_agreement=False)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)

        assert_funds_exhausted(_the_snapshot(payments_config, deal_state),
                               funded_boundary=boundary, funded_periods=FUNDED_PERIODS,
                               period_price=PERIOD_GROSS)
        _recorded_end_with_no_filing(deal_driver, deal_state, cause="terms", at=boundary)
        fulfillment_id = begin_teardown(provisioning_client, storefront_admin_client,
                                        deal_driver, deal_state)
        deal_state.teardown_fulfillment_id = fulfillment_id
        deal_state.funded_boundary = boundary
        deal_state._deal_ended = True
        log.info("[e07] Agreement %s ran out of funds at %s: terms stop recorded with no "
                 "filing, fulfillment %s tearing down", deal_state.negotiation_id, boundary,
                 fulfillment_id)


class Exhaustion08_BuyerToldANewDealIsNeeded:
    def test_e08_the_buyers_read_says_a_top_up_cannot_revive_the_deal(
        self, purchase_cli, payments_config, deal_driver: RecurringPurchaseDriver,
        deal_state: RateServicingState,
    ):
        """The buyer's read of its deal says why the stop is final.

        The ``delivery`` read classifies the part's ``terms`` stop, effective
        before the Agreement's end, as funds running out, and says the balance
        could not reserve the next period, that a top-up cannot revive the
        deal, and that a new deal is needed. The payer holds nothing more.
        """
        require_state(deal_state, "funded_boundary", "purchase_run", "payer_account",
                      "_teardown_job_completed")
        read = buyer_read(purchase_cli, deal_driver, deal_state)
        assert read.get("funding_stop") == FUNDING_STOP, read
        assert payer_available(payments_config, deal_state.payer_account).get(ASSET, 0) == 0
        deal_state._payer_charged = True
        log.info("[e08] The buyer's read of Agreement %s says: %s", deal_state.negotiation_id,
                 read["funding_stop"])


# ===========================================================================
# Funds running out with the payment authority out of reach
# ===========================================================================

class Unconfirmed00_PayerFundedThroughTheFirstReservation:
    def test_uf00_the_rate_payer_holds_the_first_reservation_alone(
        self, payments_config, lane_time, deal_state: RateServicingState,
    ):
        """The lane's second payer is funded with the price of the part's first
        reservation and nothing beyond it (``_fund_the_rate_payer``), so the
        further reservation adds no period."""
        payer = _fund_the_rate_payer(payments_config, lane_time, deal_state,
                                     periods=FIRST_RESERVATION_PERIODS)
        log.info("[uf00] Rate payer %s funded for %s periods", payer, FIRST_RESERVATION_PERIODS)


class Unconfirmed06_StorefrontReadsTheFundedInstant:
    def test_uf06_the_storefront_reads_the_part_funded_through_its_first_reservation(
        self, payments_config, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateServicingState,
    ):
        """One servicing step reads the payment authority and saves its view,
        and the storefront's lifecycle read, itself a verified read, shows the
        part, and the view's deadline, funded through its first reservation,
        two periods from its start, as the transaction's snapshot reports it:
        the instant the pool's bound counts from once no read confirms it. That
        the step saved that instant is shown where the deal ends at it plus the
        bound (``Unconfirmed08_EndedAtTheBound``). Lane time is still inside the
        first period, so nothing ends."""
        require_state(deal_state, "_accepted_money_shown", "_teardown_gate_armed",
                      "payer_account", "settlement_id", "negotiation_id")
        rate_part = deal_driver.rate_terms.rate_part
        snapshot = _snapshot_of(payments_config, deal_state)
        funded = snapshot.get("fundedThrough")
        started = int(snapshot["parts"][rate_part]["started"])
        assert funded == started + FIRST_RESERVATION_PERIODS * PERIOD_SECONDS, (
            f"the transaction is funded through {funded}, not the part's first reservation "
            f"of {FIRST_RESERVATION_PERIODS} periods from its start at {started}: {snapshot}"
        )
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        (part,) = [part for part in read.authority.parts if part.part == str(rate_part)]
        assert (part.funded_through, read.authority.deadline) == (funded, funded), read.authority
        assert (read.delivery.progress, read.delivery.recorded_end) == ("active", None), (
            read.delivery)
        assert read.filings == [], read.filings
        deal_state.read_funded_through = int(funded)
        log.info("[uf06] The storefront read Agreement %s funded through %s",
                 deal_state.negotiation_id, funded)


class Unconfirmed07_PaymentAuthorityOutOfReach:
    def test_uf07_the_payments_double_answers_nothing(
        self, lane_time, lane_double_rules, deal_state: RateServicingState,
    ):
        """The payments double's unavailable rule, matching every call,
        abandons each one: no read the storefront makes can confirm or move the
        funded instant it saved."""
        require_state(deal_state, "read_funded_through")
        _require_lane_double(lane_time, "the payment authority out of reach")
        view = lane_double_rules.install("payments", Rule(
            rule_id=AUTHORITY_OUT_OF_REACH_RULE, match={}, unavailable=True,
        ))
        assert view.matched == 0, view
        deal_state._authority_out_of_reach = True
        log.info("[uf07] The payments double answers nothing for Agreement %s",
                 deal_state.negotiation_id)


class Unconfirmed08_EndedAtTheBound:
    def test_uf08_the_storefront_ends_delivery_at_the_funded_instant_plus_the_bound(
        self, provisioning_client, storefront_admin_client, lane_time, lane_double_rules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateServicingState,
    ):
        """With the authority out of reach past the funded instant, the
        storefront ends delivery at that instant plus its pool's 900 seconds.

        Lane time one second short of that instant and a servicing step end
        nothing: the bound has not passed. At the instant, one more step, whose
        read of the authority meets the unavailable rule, records the end there,
        cause ``funding_unconfirmed`` from the pool, with nothing filed, and
        carries it out at the site without waiting for a read to classify it
        (``begin_teardown``).
        """
        require_state(deal_state, "_authority_out_of_reach", "read_funded_through",
                      "negotiation_id", "deal_lease", "agreement_end", "_teardown_gate_armed")
        assert_lease_watchdog_held(provisioning_client)
        end_at = deal_state.read_funded_through + UNCONFIRMED_FUNDING_SECONDS
        assert end_at < deal_state.agreement_end.timestamp(), (end_at, deal_state.agreement_end)
        deal_state._deal_ending = True
        reach_lane_instant(lane_time, end_at - 1, fixed_by_agreement=False)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        assert (read.delivery.progress, read.delivery.recorded_end) == ("active", None), (
            read.delivery)

        reach_lane_instant(lane_time, end_at, fixed_by_agreement=False)
        refused = lane_double_rules.view("payments", AUTHORITY_OUT_OF_REACH_RULE).matched
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        assert lane_double_rules.view("payments", AUTHORITY_OUT_OF_REACH_RULE).matched > refused
        read = _recorded_end_with_no_filing(deal_driver, deal_state, cause="funding_unconfirmed",
                                            at=end_at)
        assert read.delivery.recorded_end.source == "pool", read.delivery
        fulfillment_id = begin_teardown(provisioning_client, storefront_admin_client,
                                        deal_driver, deal_state)
        deal_state.teardown_fulfillment_id = fulfillment_id
        deal_state.unconfirmed_end_at = end_at
        deal_state._deal_ended = True
        log.info("[uf08] Agreement %s ended at %s, %ss past its unconfirmed funded instant %s: "
                 "fulfillment %s tearing down", deal_state.negotiation_id, end_at,
                 UNCONFIRMED_FUNDING_SECONDS, deal_state.read_funded_through, fulfillment_id)


class Unconfirmed09_FundsHadRunOut:
    def test_uf09_the_authoritys_terms_stop_governs_and_nothing_is_filed(
        self, payments_config, storefront_admin_client, lane_double_rules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateServicingState,
    ):
        """The authority read again shows the deal stopped where its funds ran out.

        The further reservation added no period, the balance paying for the
        first reservation alone. With the unavailable rule removed, one servicing
        step reads the payments double's ``terms`` stop effective at the funded
        instant the storefront had read, settling the first reservation's
        periods (``producer_assertions.assert_funds_exhausted``): the storefront
        records it as the deal's end there, earlier than its own end, and files
        nothing. That the stop is classified exhaustion is what the buyer's read
        says (``Exhaustion08``); that the storefront's own end was pending rather
        than lawful at once is what the funded row's filing shows
        (``Unconfirmed09_SellerFailureFiled``).
        """
        require_state(deal_state, "_deal_ended", "unconfirmed_end_at", "read_funded_through",
                      "first_reserved_through", "reserved_through", "payer_account",
                      "settlement_id", "negotiation_id")
        assert deal_state.reserved_through == deal_state.first_reserved_through, (
            f"the further reservation reached {deal_state.reserved_through}, past the first "
            f"reservation's {deal_state.first_reserved_through}, which the balance alone paid for"
        )
        boundary = deal_state.read_funded_through
        lane_double_rules.delete("payments", AUTHORITY_OUT_OF_REACH_RULE)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)

        assert_funds_exhausted(_the_snapshot(payments_config, deal_state),
                               funded_boundary=boundary,
                               funded_periods=FIRST_RESERVATION_PERIODS,
                               period_price=PERIOD_GROSS)
        _recorded_end_with_no_filing(deal_driver, deal_state, cause="terms", at=boundary)
        deal_state.funded_boundary = boundary
        log.info("[uf09] Agreement %s: the terms stop at %s governs the end at %s, nothing filed",
                 deal_state.negotiation_id, boundary, deal_state.unconfirmed_end_at)


class Unconfirmed09_SellerFailureFiled:
    def test_uf09_the_pending_end_resolves_as_the_sellers_failure(
        self, payments_config, mediation_target, storefront_admin_client, lane_double_rules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateServicingState,
    ):
        """The authority read again shows the deal funded past the end the
        storefront recorded.

        The row reserved the part through the Agreement's end after the
        storefront's last read, so the funded instant it counted from was out
        of date. With the unavailable rule removed, one servicing step reads the
        part running, with no pending or final stop: the pending end resolves as
        the seller's failure, still the deal's end, and its
        ``delivery_end(cause=payee)`` filing is journaled and accepted. The
        dispute authority holds the case filed once by the seller, its claim the
        recorded end of a delivered deal
        (``producer_assertions.assert_seller_failure_filed``).
        """
        require_state(deal_state, "_deal_ended", "unconfirmed_end_at", "reserved_through",
                      "agreement", "payer_account", "settlement_id", "negotiation_id")
        end_at = deal_state.unconfirmed_end_at
        lane_double_rules.delete("payments", AUTHORITY_OUT_OF_REACH_RULE)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)

        part = _the_part(payments_config, deal_state)
        assert (part.get("pendingStop"), part.get("stop")) == (None, None), part
        reserved = int(part["rate"]["reservedThrough"])
        assert reserved == deal_state.reserved_through and reserved > end_at, (
            f"the part is reserved through {reserved}; the row reserved it through "
            f"{deal_state.reserved_through}, past the recorded end {end_at}: {part}"
        )
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        end = read.delivery.recorded_end
        assert end is not None and (end.cause, end.ended_at) == ("funding_unconfirmed", end_at), (
            read.delivery)
        assert [filing.outcome.status for filing in read.filings] == ["accepted"], read.filings
        seller = str(payment_setting("SELLER_ACCOUNT"))
        (case,) = lane_double_rules.controls["mediation"].cases(deal_state.settlement_id).cases
        assert case.filer == "payee", case
        record = read_record(mediation_target, negotiation_id=deal_state.negotiation_id,
                             transaction=deal_state.settlement_id, agreement=deal_state.agreement)
        assert_seller_failure_filed(record, case_ref=case.case_ref, payee=seller, ended_at=end_at)
        deal_state.case_ref = case.case_ref
        log.info("[uf09] Agreement %s funded through %s: the end at %s filed as the seller's "
                 "failure, case %s", deal_state.negotiation_id, reserved, end_at, case.case_ref)


class Unconfirmed08_NoneServesOn:
    def test_uf08_a_pool_stating_none_serves_on_past_the_funded_instant(
        self, provisioning_client, storefront_admin_client, lane_time, lane_double_rules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateServicingState,
    ):
        """A pool stating ``none`` ends nothing on an unconfirmed funded instant.

        Lane time is set past the instant a 900-second bound would have ended
        the deal at, still before the Agreement's end, and one servicing step
        runs with every read it sends meeting the unavailable rule: no end is
        recorded, nothing is filed, and the lease is still active at the site.
        """
        require_state(deal_state, "_authority_out_of_reach", "read_funded_through",
                      "negotiation_id", "deal_lease", "agreement_end")
        assert_lease_watchdog_held(provisioning_client)
        past = deal_state.read_funded_through + UNCONFIRMED_FUNDING_SECONDS + PAST_THE_BOUND_SECONDS
        assert past < deal_state.agreement_end.timestamp(), (past, deal_state.agreement_end)
        reach_lane_instant(lane_time, past, fixed_by_agreement=False)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        assert lane_double_rules.view("payments", AUTHORITY_OUT_OF_REACH_RULE).matched >= 1
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        assert (read.delivery.progress, read.delivery.recorded_end) == ("active", None), (
            read.delivery)
        assert read.filings == [], read.filings
        lease = deal_state.deal_lease.refresh()
        assert lease.get("status") == "active", lease
        log.info("[uf08] Agreement %s still delivered at %s, past its unconfirmed funded "
                 "instant %s", deal_state.negotiation_id, past, deal_state.read_funded_through)


class Unconfirmed09_ReadableAgain:
    def test_uf09_the_authority_read_again_ends_nothing(
        self, payments_config, storefront_admin_client, lane_double_rules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateServicingState,
    ):
        """With the unavailable rule removed, one servicing step reads the part
        reserved as far as the row reserved it, with no stop: the deal is still
        delivered with no end recorded, and runs on to its maximum term."""
        require_state(deal_state, "_authority_out_of_reach", "reserved_through",
                      "payer_account", "settlement_id", "negotiation_id")
        lane_double_rules.delete("payments", AUTHORITY_OUT_OF_REACH_RULE)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        part = _the_part(payments_config, deal_state)
        assert (part.get("pendingStop"), part.get("stop")) == (None, None), part
        assert int(part["rate"]["reservedThrough"]) == deal_state.reserved_through, part
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        assert (read.delivery.progress, read.delivery.recorded_end) == ("active", None), (
            read.delivery)
        assert read.filings == [], read.filings
        log.info("[uf09] Agreement %s read again: reserved through %s, still delivered",
                 deal_state.negotiation_id, deal_state.reserved_through)


# ===========================================================================
# A spot seller's preemption
# ===========================================================================

class Preemption07_SellerNoticeHeld:
    def test_p07_the_sellers_notice_is_held_as_a_pending_stop(
        self, payments_config, provisioning_client, storefront_admin_client, lane_time,
        deal_driver: RecurringPurchaseDriver, deal_state: RateServicingState,
    ):
        """The seller preempts the spot deal with notice, which the double holds.

        The storefront's administrator submits the seller's notice through the
        typed seller lifecycle client, the call ``deals preempt`` makes, with no
        instant asked: the payments authority enforces the Agreement's seller
        notice. The double accepts it as a pending ``payee`` stop effective that
        notice after the lane instant, and a servicing step before then records
        no end: the deal is still delivered. The stop takes effect inside the
        part's first reservation, so lane time reaches it with no further
        reservation; a notice running past that reservation would need the
        double's reservation control first (``Reservation06``).
        """
        require_state(deal_state, "_accepted_money_shown", "payer_account", "settlement_id",
                      "negotiation_id", "deal_lease", "_teardown_gate_armed")
        assert_lease_watchdog_held(provisioning_client)
        if lane_time is None or not lane_time.injected:
            pytest.skip("blocked: the seller's notice takes effect at an instant only "
                        "injected lane time reaches")
        notice_at = lane_time.now()
        deal_state._deal_ending = True
        submit_the_sellers_notice(storefront_admin_client, deal_state)
        effective = notice_at + SPOT_NOTICE_SECONDS

        snapshot = _the_snapshot(payments_config, deal_state)
        assert_payee_stop_pending(snapshot, payee=str(payment_setting("SELLER_ACCOUNT")),
                                  payee_notice_seconds=SPOT_NOTICE_SECONDS)
        part = snapshot["parts"][0]
        assert part["pendingStop"]["at"] == effective, (
            f"the seller's stop is due at {part['pendingStop']['at']}, not the notice's lane "
            f"instant {notice_at} plus {SPOT_NOTICE_SECONDS}s: {part}"
        )
        assert effective <= int(part["rate"]["reservedThrough"]), (
            f"the seller's stop takes effect at {effective}, past the part's first "
            f"reservation: {part}"
        )
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        assert read.delivery.recorded_end is None, read.delivery
        assert read.delivery.progress == "active", read.delivery
        deal_state.notice_at = notice_at
        deal_state.stop_effective_at = effective
        log.info("[p07] Seller's notice on Agreement %s at %s held until %s",
                 deal_state.negotiation_id, notice_at, effective)


class Preemption08_StopTakesEffect:
    def test_p08_the_sellers_stop_ends_the_deal_at_its_effective_time(
        self, payments_config, provisioning_client, storefront_admin_client, lane_time,
        deal_driver: RecurringPurchaseDriver, deal_state: RateServicingState,
    ):
        """At the request's time plus the seller notice the stop takes effect.

        Lane time is set to that instant and the storefront's servicing steps
        once: the double records the ``payee`` stop effective then, returning
        the period it falls in, and the storefront records the seller's stop as
        the deal's end at that instant, files nothing, and carries the end out
        at the site (``begin_teardown``).
        """
        require_state(deal_state, "stop_effective_at", "payer_account", "settlement_id",
                      "deal_lease")
        effective = deal_state.stop_effective_at
        reach_lane_instant(lane_time, effective, fixed_by_agreement=False)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)

        snapshot = _the_snapshot(payments_config, deal_state)
        assert_payee_stop(snapshot, payee=str(payment_setting("SELLER_ACCOUNT")),
                          payee_notice_seconds=SPOT_NOTICE_SECONDS, period_price=PERIOD_GROSS,
                          period_seconds=PERIOD_SECONDS)
        assert snapshot["parts"][0]["stop"]["effectiveAt"] == effective, snapshot["parts"]
        _recorded_end_with_no_filing(deal_driver, deal_state, cause="payee", at=effective)
        fulfillment_id = begin_teardown(provisioning_client, storefront_admin_client,
                                        deal_driver, deal_state)
        deal_state.teardown_fulfillment_id = fulfillment_id
        deal_state._deal_ended = True
        log.info("[p08] Seller's stop on Agreement %s took effect at %s: end recorded with no "
                 "filing, fulfillment %s tearing down", deal_state.negotiation_id, effective,
                 fulfillment_id)


class Preemption09_UnstartedPeriodReturned:
    def test_p09_the_payer_is_returned_what_the_deal_had_not_earned(
        self, payments_config, deal_state: RateServicingState,
    ):
        """The payer paid only what the deal earned before the seller's stop.

        The stop returns the period it falls in, and the periods reserved ahead
        were never entered, so the payer's available balance is what
        ``Purchase01`` read less what the part kept for the payee, its held and
        released amounts, while nothing else spends from the account.
        """
        require_state(deal_state, "_deal_ended", "payer_account", "payer_available_before",
                      "_teardown_job_completed")
        part = _the_part(payments_config, deal_state)
        kept = int(part["held"]) + int(part["released"])
        before = deal_state.payer_available_before
        after = payer_available(payments_config, deal_state.payer_account)
        assert after == {**before, ASSET: before.get(ASSET, 0) - kept}, (
            f"payer {deal_state.payer_account}'s available balance is {after}; it was "
            f"{before} before the purchase, and the part kept {kept} {ASSET}"
        )
        deal_state._payer_charged = True
        log.info("[p09] Payer %s available %s after the seller's stop; the part kept %s %s",
                 deal_state.payer_account, after, kept, ASSET)


# ===========================================================================
# The maximum term
# ===========================================================================

class MaximumTerm07_TermEnds:
    def test_m07_the_rate_part_ends_at_the_agreements_end(
        self, payments_config, provisioning_client, storefront_admin_client, lane_time,
        deal_driver: RecurringPurchaseDriver, deal_state: RateServicingState,
    ):
        """Lane time at the Agreement's end ends the rate part with ``returned``.

        The shared buyer's balance pays for the whole term, so the further
        reservation reserved the part through the Agreement's end itself, and
        lane time is set straight there. The storefront's servicing then steps
        once: the double records the part's ``terms`` stop at the Agreement's
        end, returning a final partial period, and the storefront records the
        term end at that instant, files nothing, and carries the end out at
        the site (``begin_teardown``).
        """
        require_state(deal_state, "_accepted_money_shown", "payer_account", "settlement_id",
                      "negotiation_id", "deal_lease", "agreement_end", "_teardown_gate_armed",
                      "reserved_through")
        assert_lease_watchdog_held(provisioning_client)
        end = math.ceil(deal_state.agreement_end.timestamp())
        assert deal_state.reserved_through == end, (
            f"the part is reserved through {deal_state.reserved_through}, short of the "
            f"Agreement's end at {end}"
        )
        deal_state._deal_ending = True
        reach_lane_instant(lane_time, end, fixed_by_agreement=True)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)

        assert_term_end(_the_snapshot(payments_config, deal_state), agreement_end=end,
                        period_price=PERIOD_GROSS, period_seconds=PERIOD_SECONDS)
        _recorded_end_with_no_filing(deal_driver, deal_state, cause="terms", at=end)
        fulfillment_id = begin_teardown(provisioning_client, storefront_admin_client,
                                        deal_driver, deal_state)
        deal_state.teardown_fulfillment_id = fulfillment_id
        deal_state._deal_ended = True
        log.info("[m07] Agreement %s reached its end at %s: terms stop recorded with no "
                 "filing, fulfillment %s tearing down", deal_state.negotiation_id, end,
                 fulfillment_id)


class MaximumTerm08_NotFundsRunningOut:
    def test_m08_the_buyers_read_does_not_call_the_term_end_funds_running_out(
        self, purchase_cli, deal_driver: RecurringPurchaseDriver,
        deal_state: RateServicingState,
    ):
        """The buyer's read classifies the stop at the Agreement's end as the
        term end, so it says nothing of funds running out."""
        require_state(deal_state, "_deal_ended", "purchase_run", "_teardown_job_completed")
        read = buyer_read(purchase_cli, deal_driver, deal_state)
        assert read.get("funding_stop") is None, read
        deal_state._payer_charged = True
        log.info("[m08] The buyer's read of Agreement %s names no funding stop",
                 deal_state.negotiation_id)


# ===========================================================================
# The maximum term after a late start
# ===========================================================================

class LateStart08_ActivationAfterTheStart:
    def test_l08_lane_time_passes_the_agreements_start_before_activation(
        self, lane_time, deal_state: RateServicingState,
    ):
        """Lane time moves past the Agreement's start before the site activates.

        The fulfillment has not converged yet, so the site's activation, and
        with it the rate part's start, falls at this later instant, inside the
        delivery deadline: the deal is delivered late, not undelivered.
        """
        require_state(deal_state, "agreement_start", "settlement_id")
        _require_lane_double(lane_time, "a late activation")
        start = int(deal_state.agreement_start.timestamp())
        reach_lane_instant(lane_time, start + LATE_START_SECONDS, fixed_by_agreement=False)
        log.info("[l08] Lane at %s, %ss past the Agreement's start, before activation",
                 start + LATE_START_SECONDS, LATE_START_SECONDS)


class LateStart09_TermEndedInsideAPeriod:
    def test_l09_the_agreements_end_fell_inside_a_period_of_the_late_part(
        self, payments_config, deal_state: RateServicingState,
    ):
        """The late part's periods run from its own start, so the Agreement's
        end falls inside one, which the term end returned: the part settled only
        the whole periods before it, as ``MaximumTerm07``'s assertion held."""
        require_state(deal_state, "_deal_ended", "agreement_start", "agreement_end",
                      "payer_account", "settlement_id")
        part = _the_part(payments_config, deal_state)
        started = int(part["started"])
        end = math.ceil(deal_state.agreement_end.timestamp())
        assert started == int(deal_state.agreement_start.timestamp()) + LATE_START_SECONDS, (
            f"the part started at {started}, not {LATE_START_SECONDS}s after the Agreement's "
            f"start {deal_state.agreement_start}: {part}"
        )
        into_period = (end - started) % PERIOD_SECONDS
        assert into_period, f"the Agreement's end {end} falls on a period boundary of {part}"
        assert int(part["stop"]["settled"]["gross"]) == (end - started) // PERIOD_SECONDS * (
            PERIOD_GROSS), part
        log.info("[l09] Agreement %s ended %ss into a period of its part started at %s",
                 deal_state.negotiation_id, into_period, started)


# ===========================================================================
# The buyer's stop during a spot notice
# ===========================================================================

class NoticeBuyerStop09_PayerStopStands:
    def test_n09_the_buyers_stop_stands_once_the_notice_falls_due(
        self, payments_config, storefront_admin_client, lane_time,
        deal_driver: RecurringPurchaseDriver, deal_state: RateServicingState,
    ):
        """The buyer's stop, before the seller's notice was due, is the part's.

        ``Recurring08`` stopped the part a minute into its first period, before
        the instant the seller's notice takes effect. Lane time is set past that
        instant and the storefront's servicing steps once: the part's stop is
        still the payer's, at the buyer's instant, charging its started period,
        and the storefront's recorded end is still the payer's, with nothing
        filed.
        """
        require_state(deal_state, "buyer_end", "stop_effective_at", "payer_account",
                      "settlement_id", "negotiation_id")
        part = _the_part(payments_config, deal_state)
        stopped_at = int(part["stop"]["effectiveAt"])
        assert stopped_at < deal_state.stop_effective_at, (
            f"the buyer's stop took effect at {stopped_at}, not before the seller's notice "
            f"due at {deal_state.stop_effective_at}: {part}"
        )
        reach_lane_instant(lane_time, deal_state.stop_effective_at + 1, fixed_by_agreement=False)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)

        snapshot = _the_snapshot(payments_config, deal_state)
        assert_payer_stop(snapshot, payer=str(deal_state.payer_account),
                          period_price=PERIOD_GROSS, period_seconds=PERIOD_SECONDS)
        assert int(snapshot["parts"][0]["stop"]["effectiveAt"]) == stopped_at, snapshot["parts"]
        _recorded_end_with_no_filing(deal_driver, deal_state, cause="payer", at=stopped_at)
        log.info("[n09] Agreement %s: the buyer's stop at %s stands past the seller's notice "
                 "due at %s", deal_state.negotiation_id, stopped_at, deal_state.stop_effective_at)


# ===========================================================================
# The on-demand notice refused
# ===========================================================================

class NoticeRefused07_OnDemandNoticeRefused:
    def test_n07_the_storefront_refuses_a_notice_no_seller_stop_entitles(
        self, payments_config, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateServicingState,
    ):
        """The seller's notice on an on-demand deal is refused, naming ``delivery_end``.

        The storefront's administrator submits it through the typed seller
        lifecycle client, the call ``deals preempt`` makes. The accepted option
        entitles no seller stop, so the storefront refuses it, saying that a
        seller's actual non-delivery is a ``delivery_end``: the payments double
        holds no event from the seller's account but the billing start, the
        part runs on with no pending or final stop, and a servicing step
        records no end.
        """
        require_state(deal_state, "_accepted_money_shown", "payer_account", "settlement_id",
                      "negotiation_id")
        answer = SyncSellerLifecycleClient(storefront_admin_client).notice(
            deal_state.negotiation_id, operation_key=f"preempt-{deal_state.negotiation_id}",
        )
        assert isinstance(answer.outcome, Rejected), answer
        assert "delivery_end" in answer.outcome.reason, answer
        snapshot = _the_snapshot(payments_config, deal_state)
        part = snapshot["parts"][0]
        assert (part.get("pendingStop"), part.get("stop")) == (None, None), part
        assert _seller_events(snapshot) == ["start"], snapshot["events"]
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        assert (read.delivery.progress, read.delivery.recorded_end) == ("active", None), (
            read.delivery)
        assert read.filings == [], read.filings
        log.info("[n07] The seller's notice on on-demand Agreement %s refused: %s",
                 deal_state.negotiation_id, answer.outcome.reason)


# ===========================================================================
# The baseline's setup variant
# ===========================================================================

class SetupBaseline11_SetupChargeKept:
    def test_sb11_the_buyers_stop_leaves_the_setup_charge_with_the_seller(
        self, payments_config, deal_driver: RecurringPurchaseDriver,
        deal_state: RateServicingState,
    ):
        """A payment stop alone does not reverse the setup charge.

        The deal was delivered, so nothing established non-delivery: the once
        part, owed from approval, is kept for the payee, nothing of it reversed
        or refunded, while the rate part's stop charged its started period
        (``Recurring08``).
        """
        require_state(deal_state, "buyer_end", "payer_account", "settlement_id")
        terms = deal_driver.rate_terms
        assert terms.setup_amount is not None, "a setup row prices a setup charge"
        snapshot = transaction_snapshot(payments_config, deal_state.payer_account,
                                        deal_state.settlement_id)
        assert len(snapshot["parts"]) == 2, snapshot["parts"]
        setup = snapshot["parts"][0]
        kept = int(setup["held"]) + int(setup["released"])
        assert (int(setup["gross"]), kept) == (terms.setup_amount, terms.setup_amount), setup
        assert (int(setup["reversed"]), int(setup["refunded"])) == (0, 0), setup
        log.info("[sb11] Agreement %s's setup charge of %s kept for the seller",
                 deal_state.negotiation_id, terms.setup_amount)


# ===========================================================================
# Non-delivery: a deal never delivered, and a deal activated and never available
# ===========================================================================

def premature_stop_penalty(agreement: Any) -> int:
    """The Agreement's premature-stop penalty, which a mechanical ruling of a
    payee's ``delivery_end`` takes from what the parts hold, capped: zero where
    the Agreement states none, as a spot option's, whose seller may stop with
    notice."""
    terms = decode_terms(agreement["settlement"]["lifecycle"])
    assert terms is not None and terms.early_termination is not None, terms
    return terms.early_termination.penalty


def _delivery_allowance(agreement: Any) -> int:
    """The delivery deadline the Agreement accepted, in seconds after the later
    of the commitment and its start."""
    terms = decode_terms(agreement["settlement"]["lifecycle"])
    assert terms is not None and terms.delivery_deadline_seconds is not None, terms
    return int(terms.delivery_deadline_seconds)


def _lease_unavailable(deal_driver: RecurringPurchaseDriver, deal_state: RateServicingState,
                       *, activated: bool) -> tuple[Any, dict[str, Any]]:
    """The deal's lease view and lease, its activation as ``activated`` says;
    and the storefront's read showing nothing delivered: no end, no filing,
    and the deal not available."""
    lease_view = deal_driver.lease_view(deal_state)
    lease = lease_view.refresh()
    assert lease.get(lease_view.deal_field) == lease_view.deal_value, lease
    assert bool(lease.get("activated_at_utc")) is activated, (
        f"the lease's activation is {lease.get('activated_at_utc')!r}; the row expects it "
        f"{'recorded' if activated else 'absent'}: {lease}"
    )
    read = deal_driver.lifecycle_read(deal_state.negotiation_id)
    assert read.delivery.recorded_end is None, read.delivery
    assert read.delivery.progress != "active", read.delivery
    assert read.filings == [], read.filings
    return lease_view, lease


class Undelivered05_NothingDeliveredAtTheStart:
    def test_u05_the_create_gate_holds_delivery_back_at_the_start(
        self, payments_config, provisioning_client, storefront_admin_client, lane_time,
        deal_driver: RecurringPurchaseDriver, deal_state: RateServicingState,
    ):
        """The create job stays at its gate, so nothing is delivered.

        ``Stage07a`` armed the create gate and no stage releases it before the
        deadline. Lane time is brought to the Agreement's start and the
        storefront's delivery re-drive steps once: the fulfillment is still
        dispatching, the site has activated nothing, the payments double
        records no rate start, and the storefront reads the deal undelivered.
        """
        require_state(deal_state, "fulfillment_id", "provisioning_gate_armed", "agreement_start",
                      "negotiation_id", "payer_account", "settlement_id")
        _require_lane_double(lane_time, "a deadline passing undelivered")
        reach_agreement_instant(lane_time, deal_state.agreement_start)
        advance_storefront(storefront_admin_client, DELIVERY_RECOVERY)
        status = provisioning_client.get_fulfillment_status(
            deal_state.fulfillment_id).model_dump(mode="json")
        assert status.get("state") == "dispatching", status
        lease_view, lease = _lease_unavailable(deal_driver, deal_state, activated=False)
        rate = _snapshot_of(payments_config, deal_state)["parts"][deal_driver.rate_terms.rate_part]
        assert rate.get("started") is None, rate
        deal_state.deal_lease = lease_view
        deal_state.lease_id = lease.get("id")
        deal_state.reserved_resource_id = deal_driver.reserved_resource_id
        log.info("[u05] Agreement %s at its start: fulfillment %s dispatching, nothing activated",
                 deal_state.negotiation_id, deal_state.fulfillment_id)


class Unstarted05_DeliveryHeldBeforeBillingStarts:
    def test_un05_a_faulted_authority_read_holds_the_billing_start(
        self, lane_time, lane_double_rules, deal_state: RateServicingState,
    ):
        """The storefront's reads of the deal's payment authority lose their
        answers, so delivery cannot be authorized to start billing.

        A payments double rule drops the answer to every read of the deal's
        transaction the seller's account makes, after the read: the storefront
        authorizes each delivery phase on such a read, and an unanswered read
        leaves the phase pending, never refused. Installed once the mandate is
        approved and before convergence lets the delivery reach the site, it
        holds the deal at the billing start: activated, with no start sent.
        """
        require_state(deal_state, "settlement_id", "receipt_gross")
        _require_lane_double(lane_time, "holding delivery back")
        lane_double_rules.install("payments", Rule(
            rule_id=DELIVERY_HELD_RULE,
            match={"route": "snapshot", "transaction": deal_state.settlement_id,
                   "account": str(payment_setting("SELLER_ACCOUNT"))},
            drop_response_after_commit=True,
        ))
        log.info("[un05] The seller's reads of transaction %s lose their answers",
                 deal_state.settlement_id)


class Unstarted06_ActivatedWithNoBillingStart:
    def test_un06_the_site_activated_the_deal_and_no_billing_start_was_sent(
        self, payments_config, lane_double_rules, deal_driver: RecurringPurchaseDriver,
        deal_state: RateServicingState,
    ):
        """The delivery re-drive at the start had the site activate the deal,
        then stopped at the billing start, whose authorization read went
        unanswered: the lease is activated, the payments double records no
        start, and the storefront reads the deal undelivered."""
        require_state(deal_state, "_delivery_recovered", "negotiation_id", "payer_account",
                      "settlement_id")
        assert lane_double_rules.view("payments", DELIVERY_HELD_RULE).matched >= 1
        lease_view, lease = _lease_unavailable(deal_driver, deal_state, activated=True)
        snapshot = _snapshot_of(payments_config, deal_state)
        assert snapshot["parts"][deal_driver.rate_terms.rate_part].get("started") is None, snapshot
        assert _seller_events(snapshot) == [], snapshot["events"]
        deal_state.deal_lease = lease_view
        deal_state.lease_id = lease.get("id")
        deal_state.reserved_resource_id = deal_driver.reserved_resource_id
        log.info("[un06] Agreement %s activated at the site with no billing start sent",
                 deal_state.negotiation_id)


class Unavailable05_BillingStartAnswerLost:
    def test_ua05_the_billing_starts_answer_is_lost_after_it_commits(
        self, lane_time, lane_double_rules, deal_state: RateServicingState,
    ):
        """The payments double takes the deal's billing start and loses its
        answer, so the storefront does not learn that billing started.

        A payments double rule drops the answer to the transaction's ``start``
        event once the double has recorded it: the storefront's billing start
        is of unknown outcome and the delivery stays pending, short of the
        disclosure that records the deal available. Installed once the mandate
        is approved, before convergence lets the delivery reach the site.
        """
        require_state(deal_state, "settlement_id", "receipt_gross")
        _require_lane_double(lane_time, "holding delivery back")
        lane_double_rules.install("payments", Rule(
            rule_id=DELIVERY_HELD_RULE,
            match={"route": "events", "event": "start", "transaction": deal_state.settlement_id},
            drop_response_after_commit=True,
        ))
        log.info("[ua05] The answer to transaction %s's billing start will be lost",
                 deal_state.settlement_id)


class Unavailable06_BillingStartedAndNotAvailable:
    def test_ua06_billing_started_before_the_deadline_and_the_deal_is_not_available(
        self, payments_config, lane_double_rules, deal_driver: RecurringPurchaseDriver,
        deal_state: RateServicingState,
    ):
        """The delivery re-drive at the start had the site activate the deal
        and sent the billing start, which the payments double accepted and
        whose answer it lost: the rate part started at the site's activation,
        before the delivery deadline, and the storefront reads the deal
        undelivered, never recorded available."""
        require_state(deal_state, "_delivery_recovered", "negotiation_id", "payer_account",
                      "settlement_id")
        assert lane_double_rules.view("payments", DELIVERY_HELD_RULE).matched >= 1
        lease_view, lease = _lease_unavailable(deal_driver, deal_state, activated=True)
        snapshot = _snapshot_of(payments_config, deal_state)
        rate = snapshot["parts"][deal_driver.rate_terms.rate_part]
        activated = int(utc_instant(lease["activated_at_utc"]).timestamp())
        assert rate.get("started") is not None and int(rate["started"]) >= activated, (rate, lease)
        assert _seller_events(snapshot) == ["start"], snapshot["events"]
        deal_state.deal_lease = lease_view
        deal_state.lease_id = lease.get("id")
        deal_state.reserved_resource_id = deal_driver.reserved_resource_id
        log.info("[ua06] Agreement %s activated and billing started at %s; not available",
                 deal_state.negotiation_id, rate["started"])


class NonDelivery07_RulingInstalled:
    def test_nd07_a_ruling_on_the_payees_non_delivery_filing_is_installed(
        self, lane_time, lane_double_rules, deal_driver: RecurringPurchaseDriver,
        deal_state: RateServicingState,
    ):
        """A rule on the deal's payee filing, ruling as the dispute authority
        rules a payee's ``delivery_end`` for a deal never delivered
        (``payee-filed-undelivered-capped-penalty`` in the mediation kit's
        published vectors): basis ``payee_filed``, a delivery end at the end
        the claim names, the setup charge reversed whole where the option
        prices one, a ``stop`` of the rate part at that end returning its
        period, and the Agreement's premature-stop penalty, closing the case.
        The claimed end is the never-delivered basis, the Agreement's start,
        already passed when the stop is applied, so it is a stop then, followed
        by the reversal of whatever the part earned since the start; the
        penalty takes what the parts still hold, which nothing then does. The
        ruling is held at its gate before any effect, so a row can read what
        the storefront does past the deadline while the authority has moved
        nothing; no servicing step runs while it waits.
        """
        require_state(deal_state, "agreement", "agreement_start", "settlement_id")
        _require_lane_double(lane_time, "a non-delivery row's ruling")
        terms = deal_driver.rate_terms
        penalty = premature_stop_penalty(deal_state.agreement)
        start = int(deal_state.agreement_start.timestamp())
        setup = ([{"kind": "reverse", "part": 0, "amount": str(terms.setup_amount)}]
                 if terms.setup_amount is not None else [])
        view = lane_double_rules.install("mediation", Rule(
            rule_id=NON_DELIVERY_RULE,
            match={"operation": "file", "transaction": deal_state.settlement_id,
                   "filer": "payee"},
            ruling=Ruling(basis="payee_filed", delivery_end=True, delivery_end_at=start,
                          close=True, effects=[
                *setup,
                {"kind": "stop", "part": terms.rate_part, "at": start,
                 "partialPeriod": "returned"},
                {"kind": "penalty", "amount": str(penalty)},
            ]),
            pause_before_effects=True,
        ))
        assert (view.matched, view.waiting) == (0, 0), view
        deal_state.penalty = penalty
        log.info("[nd07] Ruling %s installed for transaction %s's non-delivery: penalty %s, "
                 "setup %s", NON_DELIVERY_RULE, deal_state.settlement_id, penalty,
                 terms.setup_amount)


class NonDelivery08_DeadlinePasses:
    def test_nd08_past_the_deadline_the_storefront_files_the_deal_undelivered(
        self, payments_config, provisioning_client, storefront_admin_client, lane_time,
        lane_double_rules, deal_driver: RecurringPurchaseDriver,
        deal_state: RateServicingState,
    ):
        """Lane time passes the delivery deadline, and the storefront's
        servicing steps once.

        Lane time is set a minute into the Agreement's second period, past the
        deadline: the accepted allowance after the start, at which the deal
        committed. A rule the row installed to hold delivery back at the
        payments double is removed only then, so any payment read the step
        makes is answered and made after the deadline: for a rate deal
        non-delivery is established only once such a read had the chance to
        record an earlier end, which end service's own evidence shows; the
        lane arranges the read, and observes what follows from it. The step records the seller's non-delivery at
        the deadline and files ``delivery_end`` as the payee for the Agreement's
        start, the never-delivered basis; the mediation double accepts the
        filing, holding the parts, and its ruling waits at the gate. The
        storefront's read shows the end recorded at the deadline and its one
        filing accepted.
        """
        require_state(deal_state, "penalty", "agreement", "agreement_start", "negotiation_id",
                      "settlement_id", "deal_lease")
        assert_lease_watchdog_held(provisioning_client)
        start = int(deal_state.agreement_start.timestamp())
        deadline = start + _delivery_allowance(deal_state.agreement)
        past = start + PAST_THE_DEADLINE_SECONDS
        assert deadline < past, (deadline, past)
        deal_state._deal_ending = True
        reach_lane_instant(lane_time, past, fixed_by_agreement=False)
        if lane_double_rules.installed("payments", DELIVERY_HELD_RULE):
            lane_double_rules.delete("payments", DELIVERY_HELD_RULE)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)

        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        end = read.delivery.recorded_end
        assert end is not None, f"the storefront recorded no end: {read.delivery}"
        assert end.ended_at == deadline, (
            f"the storefront recorded the end at {end.ended_at}, not the delivery deadline "
            f"{deadline}: {end}"
        )
        assert [filing.outcome.status for filing in read.filings] == ["accepted"], read.filings
        view = lane_double_rules.view("mediation", NON_DELIVERY_RULE)
        assert (view.matched, view.waiting) == (1, 1), view
        (case,) = lane_double_rules.controls["mediation"].cases(deal_state.settlement_id).cases
        assert (case.state, case.filer) == ("applying", "payee"), case
        deal_state.delivery_deadline = deadline
        deal_state.case_ref = case.case_ref
        deal_state._non_delivery_filed = True
        log.info("[nd08] Agreement %s undelivered past its deadline %s: end %s recorded, case %s "
                 "filed, its ruling waiting", deal_state.negotiation_id, deadline, end.cause,
                 case.case_ref)


class Unstarted09_NoBillingStartPastTheDeadline:
    def test_un09_past_the_deadline_the_re_drive_sends_no_billing_start(
        self, payments_config, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateServicingState,
    ):
        """With the payment authority answering again and the ruling still at
        its gate, so the rate part is neither started nor stopped, the
        storefront's delivery re-drive steps once and sends no billing start:
        the payments double records none, and the storefront reads the deal
        undelivered. That admission refuses a billing start once non-delivery
        is established is end service's own evidence, below the lane."""
        require_state(deal_state, "_non_delivery_filed", "negotiation_id", "payer_account",
                      "settlement_id")
        report = advance_storefront(storefront_admin_client, DELIVERY_RECOVERY)
        snapshot = _snapshot_of(payments_config, deal_state)
        rate = snapshot["parts"][deal_driver.rate_terms.rate_part]
        assert (rate.get("started"), rate.get("stop")) == (None, None), rate
        assert _seller_events(snapshot) == [], snapshot["events"]
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        assert read.delivery.progress != "active", read.delivery
        log.info("[un09] Agreement %s past its deadline: re-drive %s sent no billing start",
                 deal_state.negotiation_id, report.get("redriven"))


class Unavailable09_StillNotAvailablePastTheDeadline:
    def test_ua09_past_the_deadline_the_re_drive_records_nothing_available(
        self, payments_config, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateServicingState,
    ):
        """With the billing start's answer readable again and the ruling still
        at its gate, the storefront's delivery re-drive steps once and the deal
        is still not available, the billing start the payments double accepted
        before the deadline the one start it holds."""
        require_state(deal_state, "_non_delivery_filed", "negotiation_id", "payer_account",
                      "settlement_id")
        report = advance_storefront(storefront_admin_client, DELIVERY_RECOVERY)
        snapshot = _snapshot_of(payments_config, deal_state)
        assert _seller_events(snapshot) == ["start"], snapshot["events"]
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        assert read.delivery.progress != "active", read.delivery
        log.info("[ua09] Agreement %s past its deadline: re-drive %s recorded nothing available",
                 deal_state.negotiation_id, report.get("redriven"))


class NonDelivery09_RulingApplied:
    def test_nd09_the_ruling_returned_the_setup_charge_and_the_rates_earnings(
        self, payments_config, mediation_target, lane_double_rules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateServicingState,
    ):
        """The ruling resumes, and the authorities apply it and close the case.

        The storefront's filing and its ruling, as the authorities recorded
        them, read as the buyer and the payer and asserted through
        ``assert_non_delivery_ruled``: the filing claimed ``delivery_end`` at the
        Agreement's start with ``delivered: false``; the ruling returned the
        setup charge, stopped the rate part with ``returned`` and reversed what
        it had earned since the start, and its penalty found nothing left to
        take; the case closed."""
        require_state(deal_state, "_non_delivery_filed", "case_ref", "penalty", "agreement",
                      "agreement_start", "negotiation_id", "payer_account", "settlement_id")
        view = lane_double_rules.resume(NON_DELIVERY_RULE)
        assert view.waiting == 0, view
        (case,) = lane_double_rules.controls["mediation"].cases(deal_state.settlement_id).cases
        assert (case.case_ref, case.state) == (deal_state.case_ref, "closed"), case
        record = read_record(mediation_target, negotiation_id=deal_state.negotiation_id,
                             transaction=deal_state.settlement_id, agreement=deal_state.agreement)
        snapshot = _snapshot_of(payments_config, deal_state)
        log.info("Producer output for Agreement %s, transaction %s, case %s: %s",
                 deal_state.negotiation_id, deal_state.settlement_id, deal_state.case_ref,
                 json.dumps({"record": record, "snapshot": snapshot}, sort_keys=True))
        terms = deal_driver.rate_terms
        assert_non_delivery_ruled(
            record, snapshot, case_ref=deal_state.case_ref,
            payee=str(payment_setting("SELLER_ACCOUNT")),
            agreement_start=int(deal_state.agreement_start.timestamp()),
            authority=mediation_target.account, penalty=deal_state.penalty,
            period_price=terms.period_gross, period_seconds=terms.period_seconds,
            rate_part=terms.rate_part, setup_amount=terms.setup_amount,
        )
        deal_state._ruling_applied = True
        log.info("[nd09] Case %s ruled: setup %s returned, rate part reversed %s",
                 deal_state.case_ref, terms.setup_amount,
                 snapshot["parts"][terms.rate_part]["reversed"])


class NonDelivery10_StorefrontRecordsTheRuling:
    def test_nd10_the_storefront_records_the_ruled_end_and_sends_no_payment_of_its_own(
        self, payments_config, provisioning_client, storefront_admin_client,
        deal_driver: RecurringPurchaseDriver, deal_state: RateServicingState,
    ):
        """One servicing step reads the ruling. Its delivery end, at the
        Agreement's start, is earlier than the non-delivery recorded at the
        deadline, so it is the deal's recorded end now, classified ``ruling``;
        the rate part's final stop is the authority's; the one filing is the
        non-delivery's own, accepted, with none for the ruling; and the
        storefront has sent the payments authority no stop or reverse of its
        own, a billing start it sent before the deadline standing as
        history."""
        require_state(deal_state, "_ruling_applied", "agreement_start", "negotiation_id",
                      "deal_lease", "payer_account", "settlement_id")
        assert_lease_watchdog_held(provisioning_client)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        end = read.delivery.recorded_end
        start = int(deal_state.agreement_start.timestamp())
        assert end is not None and (end.cause, end.ended_at) == ("ruling", start), (
            f"the storefront's recorded end is {end}, not the ruling's at the Agreement's "
            f"start {start}"
        )
        rate_part = str(deal_driver.rate_terms.rate_part)
        (rate,) = [part for part in read.authority.parts if part.part == rate_part]
        assert rate.final_stop is not None and rate.final_stop.cause == "authority", rate
        assert [filing.outcome.status for filing in read.filings] == ["accepted"], read.filings
        assert set(_seller_events(_snapshot_of(payments_config, deal_state))) <= {"start"}
        log.info("[nd10] Agreement %s records the ruled end at its start %s",
                 deal_state.negotiation_id, start)


class NonDelivery11_TeardownDispatched:
    def test_nd11_the_end_recorded_at_the_deadline_is_carried_out_at_the_site(
        self, provisioning_client, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateServicingState,
    ):
        """The end recorded at the deadline left the activated lease
        ``releasing``, and one convergence advance dispatches its teardown,
        held at its gate (``begin_teardown``)."""
        require_state(deal_state, "_ruling_applied", "deal_lease", "negotiation_id",
                      "reserved_resource_id", "_teardown_gate_armed")
        assert_lease_watchdog_held(provisioning_client)
        deal_state.teardown_fulfillment_id = begin_teardown(
            provisioning_client, storefront_admin_client, deal_driver, deal_state)
        deal_state._deal_ended = True
        log.info("[nd11] Agreement %s tearing down: fulfillment %s", deal_state.negotiation_id,
                 deal_state.teardown_fulfillment_id)


class Undelivered11_TeardownDispatched:
    def test_u11_the_create_finishes_and_the_released_lease_tears_it_down(
        self, provisioning_client, storefront_admin_client, deal_state: RateServicingState,
    ):
        """The end recorded past the deadline left the never-activated lease
        ``releasing`` while its create job was still at its gate.
        ``Stage08b2`` has released that job; one convergence advance then sees
        it finished and has the fulfillment ``active``, one lease cycle sees the
        lease releasing and queues the teardown, and one more advance
        dispatches it, held at its gate, with the capacity still held."""
        require_state(deal_state, "_ruling_applied", "_create_job_completed", "fulfillment_id",
                      "deal_lease", "reserved_resource_id", "_teardown_gate_armed")
        assert_lease_watchdog_held(provisioning_client)
        lease = deal_state.deal_lease.refresh()
        assert (lease.get("status"), lease.get("activated_at_utc")) == ("releasing", None), lease
        provisioning_client.advance_fulfillment_convergence_cycle()
        created = provisioning_client.get_fulfillment_status(
            deal_state.fulfillment_id).model_dump(mode="json")
        assert created.get("state") == "active", created
        provisioning_client.check_leases()
        pending = provisioning_client.get_fulfillment_status(
            deal_state.fulfillment_id).model_dump(mode="json")
        assert pending.get("state") == "teardown_dispatch_pending", pending
        provisioning_client.advance_fulfillment_convergence_cycle()
        dispatched = provisioning_client.get_fulfillment_status(
            deal_state.fulfillment_id).model_dump(mode="json")
        assert dispatched.get("state") == "tearing_down", dispatched
        assert deal_state.deal_lease.resource_consumed(
            storefront_admin_client, deal_state.reserved_resource_id)
        deal_state.teardown_fulfillment_id = deal_state.fulfillment_id
        deal_state._deal_ended = True
        log.info("[u11] Undelivered fulfillment %s created after its end, now tearing down",
                 deal_state.fulfillment_id)


class NonDelivery12_PayerReturnedEverything:
    def test_nd12_the_payer_was_returned_everything_it_paid(
        self, payments_config, deal_state: RateServicingState,
    ):
        """The payer's available balance is what ``Purchase01`` read: the ruling
        returned the setup charge and every period the rate part earned, the
        stop refunded the rest of what approval reserved, and the penalty found
        nothing held, while nothing else spends from the account."""
        require_state(deal_state, "_ruling_applied", "payer_account", "payer_available_before",
                      "_teardown_job_completed")
        before = deal_state.payer_available_before
        after = payer_available(payments_config, deal_state.payer_account)
        assert after == before, (
            f"payer {deal_state.payer_account}'s available balance is {after}; it was "
            f"{before} before the purchase, and the ruling returned everything"
        )
        deal_state._payer_charged = True
        log.info("[nd12] Payer %s available %s, as before the purchase", deal_state.payer_account,
                 after)


class NonDelivery13_DealEnded:
    def test_nd13_the_sellers_list_shows_the_deal_ended(
        self, storefront_admin_client, lane_double_rules, deal_driver: RecurringPurchaseDriver,
        deal_state: RateServicingState,
    ):
        """With the case closed and the release proven, one servicing step
        reads the deal's authorities, and the seller's list shows it ``ended``:
        no outstanding code, every part stopped, no open case and no open
        extension. The mediation double holds the row's one case on the
        transaction and no other."""
        require_state(deal_state, "negotiation_id", "case_ref", "_payer_charged",
                      "_teardown_job_completed")
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        deal = seller_deal(storefront_admin_client, deal_state.negotiation_id)
        assert (deal.state, deal.ending) == ("ended", []), (
            f"the seller's list shows {deal.negotiation_id} {deal.state} with "
            f"{deal.ending_reasons}: {deal}"
        )
        assert deal.parts and all(part.final_stop is not None for part in deal.parts), deal.parts
        assert (deal.open_cases, deal.has_open_extension) == ([], False), deal
        cases = lane_double_rules.controls["mediation"].cases(deal_state.settlement_id).cases
        assert [case.case_ref for case in cases] == [deal_state.case_ref], cases
        log.info("[nd13] The seller's list shows Agreement %s ended, case %s closed",
                 deal.negotiation_id, deal_state.case_ref)
