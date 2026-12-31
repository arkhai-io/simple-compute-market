"""Stages of a dispute on a running rate deal, which each compute lane's rate-dispute rows subclass.

Each row is one module on a deal of its own, bought through its domain's buy
command (``market buy``, ``market bare-metal buy``) by a default buyer under a
shipped preset — on-demand, but for the spot seller's filing and the earlier
evidence after a filed end — against the
lane's ``[charged, returned]`` declaration, and delivered: the recurring
purchase's stages through ``Recurring07``, with the teardown gate armed
(``Stage09c2``). The stages reach the domain only through the row's purchase
driver (``RecurringPurchaseDriver``) and the shared stages' helpers, so the
VM lane and the bare-metal lane subclass the same stages. The penalty's cap
rows list the lane's setup-priced option, whose mandate holds the setup's once
part before the rate part, which the stages read by its index
(``RateTerms.rate_part``). Most rows then set lane
time a minute into the second period, so the rate part's first period's
earnings are held (``RateDispute07``), and a case is filed and ruled:

- **the seller's filing** — the lane's payments double first reserves the part
  through the Agreement's end (``Reservation06``), since the ruling falls past
  the part's first reservation. A rule is installed for the storefront's filing,
  held at its gate, ruling as the dispute authority documents a mechanical
  ruling: basis ``payee_filed``, a delivery end, a ``stop`` at that end
  returning its period, whose application reverses the earnings since the end,
  and a ``penalty`` of the Agreement's premature-stop penalty, closing the case
  (``SellerFiling08``).
  The storefront's administrator ends delivery as a failure, which records the
  end and files ``delivery_end`` as the payee (``SellerFiling09``). With the
  ruling still at its gate, lane time moves past the second period's end, so the
  part earns that period after the delivery end; the ruling then resumes and
  applies every effect at that instant (``SellerFiling10``), and a servicing
  step records the authority's stop with no further filing (``SellerFiling11``).
  The on-demand preset's penalty, 24 periods' price, exceeds the one period the
  part then holds, which it takes whole: the cap binding on the rate part;
- **a spot seller's emergency filing** — the seller's filing on a spot deal,
  through the same stages. A spot option states no premature-stop penalty, its
  seller being entitled to stop with notice, so the ruling carries none, as the
  producer rules a filing under none: the stop and its reversal alone, the
  first period's earnings left held for the seller (``SpotFiling10b``);
- **the penalty above every holding** — the seller's filing on the
  setup-priced option: once the stop's reversal returned the period earned
  after the end, the penalty exceeds what both parts hold, the setup charge and
  the first period, and takes both (``PenaltyCap10b``); the ruling programs no
  reverse of the setup charge, which the producer's ruling of a delivered
  deal's filing keeps;
- **the setup charge alone held** — the seller's filing on the setup-priced
  option a minute into the first period, before any period is earned
  (``PenaltyCap07``), its ruling applied at once: the stop returns the period it
  falls in, and the penalty takes the setup charge, all the parts then hold
  (``PenaltyCap10``);
- **the buyer's contested case** — the buyer files through the mediation kit's
  dispute adapter in the harness (``ContestedCase08``), a servicing step answers
  the case as respondent, which contests it (``ContestedCase09``), the
  ``contested-payer-end`` adjudicator's ruling, programmed, gives a delivery
  end, a ``stop`` returning its period and a ``reverse`` of the held first
  period, closing the case (``ContestedCase10``), and a servicing step records
  the ruled end with no filing (``ContestedCase11``).
- **a lost filing answer** — a rule drops the mediation double's answer to the
  storefront's filing once the double has committed it, so the
  administrator's end leaves the filing's outcome unknown and the seller's
  list names it ``filing_unanswered`` (``LostAnswer08``, ``LostAnswer09``);
  with the rule removed, a servicing step dispatches the filing again and the
  dispute adapter, reading the authority's record, adopts the case the double
  committed for the same claim, sending no filing
  (``LostAnswer10``). A programmed decision then rules the case
  as the seller's filing is ruled, at the delivery end (``LostAnswer11``), and
  ``SellerFiling11`` follows;
- **a held ruling's resend** — the seller's filing and its gated ruling as
  above, but a payments rule drops the answer to the authority's stop once
  payments has committed it, so the ruling stops after its stop
  (``HeldRuling10``); a servicing step shows the case still open
  (``HeldRuling11``); with the rule removed, resuming the ruling completes it,
  payments holding the one stop from the authority, the reversal and the
  penalty applied and the case closed (``HeldRuling12``), and
  ``SellerFiling11`` follows;
- **a seller that never files** — no stage steps the storefront from the
  rate part's start until the remedy is shown: the buyer's own ``end`` stops
  the part at the payments double, charging the second period, and the held
  storefront, which still answers its routes,
  records the payer's end on the stop's hint (``NeverFiles08``); the buyer
  files as in the contested case (``ContestedCase08``), nobody answers, and an
  operator decision rules a delivery end and a ``reverse`` of the period the
  stop charged (``NeverFiles10``); the payer is returned all but the first
  period, and neither double holds anything from the storefront after its
  billing start (``NeverFiles11``). Only then does the storefront return: a
  servicing step records the ruling's end, at the payer's, and files nothing,
  the end carried out at the site (``NeverFiles12``), and the teardown and
  ``RateDispute13`` follow.

The buyer's end while the payment authority is unreachable rules a case inside
the first period. A rule is installed for the buyer's filing, held at its gate,
ruling as the dispute authority documents a mechanical ruling of a payee-signed
claim, a minute into the first period: a delivery end and a ``stop`` at the
claimed end under the payer's own ``charged`` treatment (``Unreachable07``).
With the payments double unavailable (``Unreachable08``), the buyer's
``end --end-now-regardless`` finds its stop unreachable, has the storefront
acknowledge the surrender in a signed receipt carrying its concurrence, and
files ``delivery_end(cause=payer)`` from that receipt, which the mediation
double cannot protect while payments is down, so it waits
(``Unreachable09``). With payments back, lane time moves a period on and the
part goes on earning (``Unreachable10``). The buyer runs the same command again
while a payments rule drops the answer to its stop once payments has committed
it: the stop lands, charging the period it falls in, the buyer holds it unknown,
and the case is filed once (``Unreachable11``); run a third time, the command
holds the stop accepted, payments holding the one stop (``Unreachable12``). The
ruling resumes, its stop answered with the payer's and the period the payer was
charged past the surrender reversed by the double's stop rule
(``Unreachable13``), and a servicing step keeps the surrender's end
(``Unreachable14``).

Two rows revise an earlier case from the site's end of a lease the storefront
has not heard of. With event delivery and the storefront's loops held, the
site's operator terminates the deal's lease at the instant ``RateDispute07``
left lane time, and its report waits (``Revision07``). Then the earlier case:

- **earlier evidence after a filed end** — on the spot option, lane time moves
  a period on (``Revision08``), the seller's filing is installed and filed as
  above (``SellerFiling08``, ``SellerFiling09``), and its ruling applied a
  period later still and closed (``Revision10``);
- **the site's end before the buyer's case** — on the on-demand option, a
  minute after the site's end the buyer's ``end --end-now-regardless`` is
  acknowledged by the storefront, which has not heard of the site's end, its
  own stop charging the second period, and its case ruled at once as a
  payee-signed claim, the ruling's stop answered with the payer's
  (``Revision08b``, ``Revision09b``).

A gated ruling of the payee's revision is installed as the dispute authority's
revision traces rule one (``Revision11``). One event-delivery step and one
servicing step file the payee's ``delivery_end`` for the site's earlier end, a
case of its own (``Revision12``), which a second servicing step lists open
(``Revision13``). The ruling resumes: its stop is answered with the stop the
part holds, what that stop settled beyond what a stop at the site's end keeps
is reversed net of what the earlier ruling returned — the period earned between
the two ends after the seller's filing, the period the payer's ``charged`` stop
took after the buyer's case — and the Agreement's penalty is taken only where the
earlier ruling took none (``Revision14``, ``assert_payee_revision_ruled``); a
servicing step records the revised end, classified ``ruling``, and the site's
own end has left the lease releasing (``Revision15``); after the teardown
and ``RateDispute12``, the seller's list reads the deal ``ended`` with both
cases closed (``Revision16``). The producer's traces
rule a revision after a stop the authority made; after the buyer's case the
part was stopped by the payer first, which no trace covers, so that row's
reversal is the double's stop rule over the payments engine, qualified against
the dispute authority by the live verification of the site's unheard end.

The administrator's end and the buyer's surrender are carried out at the site
as the storefront records them, in both lanes; the payer's end it records on a
stop's hint is carried out at once by the bare-metal storefront, and by the
next servicing step in VM. A stage reads the teardown after a servicing step,
so it reads it the same way in both lanes (``begin_teardown``).

Each then runs the canonical teardown, ``Stage11a2`` and ``Stage11b``, reads
the payer's returns (``RateDispute12``; the seller that never files reads them
before its storefront returns) and, the case closed, the seller's list reading
the deal ``ended`` with no open extension (``RateDispute13``).

A case over a rate part already paid out ends its deal by the buyer's own stop
a minute into the first period, as the recurring purchase does
(``Recurring08``, the teardown, ``Recurring09``). The part's hold runs from its
stop for the Agreement's dispute window, so lane time is set past the release
instant its snapshot states, and the part pays out the started period
(``PaidOut10``). The buyer then files through the mediation kit's dispute
adapter in the harness: payments will not extend a stopped part holding
nothing, so the double accepts the filing with the part ``not_held``,
``paid_out``, dismisses the case with nothing held, and no money moves
(``PaidOut11``); the seller's list reads the deal ``ended`` (``RateDispute13``).
Lane time only moves forward, so the modules after it start where it left it.

A contested case carrying both parties' evidence runs its buyer in the
harness's process, its buy command's ``--watchdog`` watching the deal from available
and into the first period (``Watchdog01``, ``Watchdog02``). The deal's access
then stops answering: the watchdog's probes fail twice, a minute apart, and it
keeps its observation and sends its one payer stop and hint, which the held
storefront records as the payer's end (``ContestedEvidence08``). The buyer
files at its first failed probe carrying that observation and the payments
double's signed snapshot of its stop (``ContestedEvidence09``), and a servicing
step contests the claim, whose end is earlier than the payer's end the
storefront recorded and later than its record of the deal available
(``ContestedEvidence10``); the case's record holds the buyer's
``buyer_observation`` and the storefront's ``seller_assertion``
(``ContestedEvidence11``). The ``contested-payer-end`` adjudicator's ruling,
programmed, gives a delivery end at the first failed probe and a ``reverse`` of
the period the stop charged (``ContestedEvidence12``), and a servicing step
records that earlier end,
classified ``ruling``, with no filing (``ContestedEvidence13``); the canonical
teardown and ``RateDispute12`` and ``RateDispute13`` follow.

What the authorities emit — the dispute authority's signed record of the case,
read as the buyer through the mediation kit's public client, and the payments
snapshot its effects moved — is asserted through the row's assertion in
``producer_assertions.py``, apart from the read. No storefront route reads how
the storefront classified the authority's stop, so a row observes what follows
from its classification: the end recorded with no filing for it.

The rules, the decision and the reservation are the lane doubles' controls, so
these stages run only against a Compose lane's doubles on injected lane time,
and are a blocked skip anywhere else. Each row is lane-double evidence. The
inputs a row gives the dispute authority through this repository's own client
code — the administrator's end and the storefront's filing
(``end_delivery_as_a_failure``, held to its filing by ``filed_as_payee``), the
buyer's filing (``file_the_buyers_claim``, held to its case by
``the_held_case``) and the evidence it carries
(``observation_and_stop_evidence``), the storefront's contest
(``contest_as_respondent``), the site's end the storefront has not heard of and
the storefront's revision filed for it (``terminate_the_lease_unheard``,
``file_the_revision``) — are functions apart from the stages, which the live
verification modules give a hosted authority the same way (``live_stages.py``);
so is the buyer's surrender through its own command
(``surrender_by_the_buyers_end``). These stages are not named ``Test*``: a
module collects each by subclassing it with an empty body, in its run order.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import pytest
from compute_provisioning_contracts import LeaseTermination
from lane_double_controls import Refusal, Rule, Ruling
from market_deal_lifecycle_buyer import EndDeliveryProgress, FileEvidenceStore
from market_deal_lifecycle_contracts.models import (
    EvidenceItem, LifecycleOutcome, LifecycleRead,
)

from tests.e2e.roles.helpers.compute_deal import (
    advance_storefront,
    assert_event_delivery_held,
    assert_lease_watchdog_held,
    assert_storefront_loops_held,
    deliver_site_events,
)
from tests.e2e.roles.helpers.domain_deal import assert_market_run_succeeded, require_state
from tests.e2e.roles.helpers.lane_doubles import LaneDoubleRules
from tests.e2e.roles.helpers.lane_time import LaneTime
from tests.e2e.roles.helpers.mediation import (
    CONTESTED_PAYER_END,
    MediationTarget,
    adjudicator_of,
    agreement_rule_system,
    file_as_buyer,
    kept_evidence,
    read_record,
    signed_snapshot_json,
    snapshot_evidence,
)
from tests.e2e.roles.helpers.payments import payment_setting
from tests.e2e.roles.helpers.producer_assertions import (
    assert_contested_case_ruled,
    assert_contested_evidence,
    assert_paid_out_case_dismissed,
    assert_payee_filing_ruled,
    assert_payee_revision_ruled,
    assert_payer_stop,
    assert_payer_stopped_case_ruled,
    assert_payer_surrender_ruled,
)
from tests.e2e.roles.helpers.rate_servicing_stages import (
    RateServicingState,
    premature_stop_penalty,
)
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    LANE_RATE_TERMS,
    PERIOD_GROSS,
    PERIOD_SECONDS,
    STOP_INTO_PERIOD_SECONDS,
    RateTerms,
    RecurringPurchaseDriver,
    begin_teardown,
    end_by_the_buyers_stop,
    lane_double_run,
    payer_available,
    reach_lane_instant,
    seller_deal,
    transaction_snapshot,
    verified_snapshot,
)
from tests.helpers.provisioning import stated

log = logging.getLogger(__name__)

#: How far into the second period a row files: past the first period's end, so
#: its earnings are held, and before the second's.
INTO_SECOND_PERIOD_SECONDS = PERIOD_SECONDS + 60
#: The mediation double's rule for the seller's filing.
SELLER_FILING_RULE = "rate-dispute-seller-filing"
#: The administrator's reason for ending the seller's delivery.
SELLER_FAILURE_REASON = "the seller's delivery failed"
#: The mediation double's rule dropping its answer to the storefront's filing.
LOST_ANSWER_RULE = "rate-dispute-lost-filing-answer"
#: The payments double's rule dropping its answer to the authority's stop.
LOST_STOP_ANSWER_RULE = "rate-dispute-lost-stop-answer"
#: The mediation double's rule for the buyer's surrender filing.
SURRENDER_RULE = "rate-dispute-buyer-surrender"
#: The payments double's outage while the buyer first ends the deal.
PAYMENTS_OUTAGE_RULE = "rate-dispute-payments-unreachable"
#: The payments double's rule dropping its answer to the payer's stop.
LOST_PAYER_STOP_ANSWER_RULE = "rate-dispute-lost-payer-stop-answer"
#: The mediation double's rule refusing any filing the adopting step would send.
NO_SECOND_FILING_RULE = "rate-dispute-no-second-filing"
#: The mediation double's rule for the buyer's surrender the site's end preceded.
UNHEARD_SURRENDER_RULE = "rate-dispute-unheard-surrender"
#: The mediation double's rule for the payee's revision.
REVISION_RULE = "rate-dispute-payee-revision"
#: The site operator's reason for terminating the deal's lease.
SITE_TERMINATION_REASON = "the site withdrew the host"
#: How long after the site's end the buyer ends the deal it has not heard of.
SURRENDER_AFTER_SITE_END_SECONDS = 60


@dataclass
class RateDisputeState(RateServicingState):
    """What a rate-dispute row's stages hand each other, beside a rate row's."""

    #: The instant the case's delivery end falls at, lane time's in a lane and
    #: the wall clock's in a live run: the seller's recorded end, or the
    #: buyer's claimed one.
    delivery_end_at: Optional[int] = None
    #: The instant the buyer's stop landed at payments, lane time's in a lane
    #: and the payments authority's in a live run: the retried stop's in the
    #: unreachable-payments case, the watchdog's in the contested-evidence
    #: case.
    stop_landed_at: Optional[int] = None
    #: The buyer's first end, made while the payment authority was unreachable,
    #: kept its signed receipt and left its stop and filing to a retry.
    _surrendered_unreachable: bool = False
    #: A servicing step ran while the case's ruling was stopped part-way.
    _ruling_held_seen: bool = False
    #: Lane time passed the stopped rate part's release, and it paid out.
    _part_paid_out: bool = False
    #: The seller's filing's ruling is installed, its penalty, which is zero
    #: under a spot option, recorded in ``penalty``.
    _ruling_installed: bool = False
    #: The evidence item the buyer's watchdog kept when it stopped, as JSON.
    buyer_observation: Optional[dict[str, Any]] = None
    #: The payments service's signed snapshot of the buyer's stop, as the buyer
    #: filed it: the signed object as JSON, its proof included.
    stop_snapshot: Optional[dict[str, Any]] = None
    #: The instant the site terminated the deal's lease, unheard by the
    #: storefront, which a revision claims as the delivery end.
    site_ended_at: Optional[int] = None
    #: The case a revision revises, ruled and closed before it was filed.
    earlier_case_ref: Optional[str] = None
    #: The penalty the revision's ruling takes, which the stage ruling the
    #: earlier case sets: the Agreement's where that ruling took none, else
    #: none.
    revision_penalty: Optional[int] = None
    #: The earlier case is ruled and closed.
    _earlier_ruled: bool = False
    #: The revision's ruling is installed at its gate.
    _revision_installed: bool = False
    #: The storefront filed the revision, its ruling waiting at the gate.
    _revision_filed: bool = False


def _require_lane_doubles(lane_time: LaneTime | None) -> None:
    """A blocked skip unless the run is a Compose lane's, whose doubles' controls
    a rate-dispute row programs."""
    if not lane_double_run(lane_time):
        pytest.skip("blocked: a rate-dispute row programs the lane doubles' rules, decisions "
                    "and reservation, which only a Compose lane's injected run with its own "
                    "payments target reaches (PAYMENTS.LANE_OWNED)")


def _the_part(payments_config: Any, deal_state: RateDisputeState,
              terms: RateTerms = LANE_RATE_TERMS) -> dict[str, Any]:
    """The deal's rate part, the snapshot holding no other part but the setup's
    once part before it where ``terms`` prices one."""
    snapshot = transaction_snapshot(payments_config, deal_state.payer_account,
                                    deal_state.settlement_id)
    assert len(snapshot["parts"]) == terms.rate_part + 1, snapshot["parts"]
    part: dict[str, Any] = snapshot["parts"][terms.rate_part]
    return part


def _the_case(rules: LaneDoubleRules, transaction: str) -> Any:
    (case,) = rules.controls["mediation"].cases(transaction).cases
    return case


def _producer_output(payments_config: Any, mediation_target: MediationTarget,
                     deal_state: RateDisputeState) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The dispute authority's record of the deal, read as the buyer, and the
    payments snapshot, read by the payer; both logged, with the identifiers
    they are read by."""
    record = read_record(mediation_target, negotiation_id=deal_state.negotiation_id,
                         transaction=deal_state.settlement_id, agreement=deal_state.agreement)
    snapshot = transaction_snapshot(payments_config, deal_state.payer_account,
                                    deal_state.settlement_id)
    log.info("Producer output for Agreement %s, transaction %s, case %s: %s",
             deal_state.negotiation_id, deal_state.settlement_id, deal_state.case_ref,
             json.dumps({"record": record, "snapshot": snapshot}, sort_keys=True))
    return record, snapshot


def end_delivery_as_a_failure(storefront_admin_client: Any,
                              deal_state: RateDisputeState) -> dict[str, Any]:
    """The storefront's administrator ends the deal's delivery as a failure,
    through the storefront client's interruption; the storefront's answer,
    which ``filed_as_payee`` holds to its filing."""
    ended: dict[str, Any] = storefront_admin_client.interrupt_deal_sync(
        deal_state.negotiation_id, {"reason": SELLER_FAILURE_REASON, "interruption_kind": "failure"},
    ).to_dict()
    return ended


def filed_as_payee(ended: dict[str, Any]) -> tuple[int, str]:
    """The administrator's end recorded the operator's end, filed
    ``delivery_end`` as the payee, which the dispute authority accepted, and
    began the teardown. The instant the storefront recorded the end at, which
    its filing claims, and the case the authority filed."""
    assert ended["settlement_action"] == "delivery_end_filing", ended
    outcome = ended["lifecycle_outcome"]
    assert outcome["status"] == "accepted" and outcome.get("filing"), ended
    recorded = ended["delivery"]["recorded_end"]
    assert recorded["cause"] == "operator_end", ended
    assert ended["delivery"]["progress"] == "tearing_down", ended
    return int(recorded["ended_at"]), str(outcome["filing"]["case_ref"])


def file_the_buyers_claim(mediation_target: MediationTarget, buyer_evidence: Path,
                          deal_state: RateDisputeState,
                          items: Sequence[Mapping[str, Any]] = ()) -> str:
    """The buyer files ``delivery_end`` at ``delivery_end_at`` through the
    mediation kit's dispute adapter, as its lifecycle would, carrying
    ``items``, evidence each in its contract envelope; the authority accepts
    the filing and holds the one part by an extension. The case it filed."""
    return the_held_case(file_as_buyer(
        mediation_target, negotiation_id=deal_state.negotiation_id,
        transaction=deal_state.settlement_id, agreement=deal_state.agreement,
        store=buyer_evidence, ended_at=deal_state.delivery_end_at, items=items))


def the_held_case(outcome: LifecycleOutcome) -> str:
    """The case of a buyer's filing the authority accepted, holding the one
    part by an extension."""
    assert outcome.status == "accepted" and outcome.filing is not None, outcome
    assert [(part.part, part.status) for part in outcome.filing.parts] == [("0", "held")], outcome
    return str(outcome.filing.case_ref)


def observation_and_stop_evidence(
    payments_config: Any, deal_state: RateDisputeState,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """What the buyer files beside its claim over its own watchdog's stop, each
    in its contract envelope: the observation the watchdog kept, and the
    payments service's signed snapshot of the transaction, read now as the
    payer reads it and verified (``verified_snapshot``), which holds that stop.
    Also that signed snapshot as JSON, which the case's record is held to."""
    signed = verified_snapshot(payments_config, deal_state)
    stop_snapshot = signed_snapshot_json(signed)
    kinds = [entry["event"]["kind"] for entry in stop_snapshot["snapshot"]["events"]]
    assert "stop" in kinds, stop_snapshot
    observation = EvidenceItem.model_validate(deal_state.buyer_observation)
    return [kept_evidence(observation, deal_state.agreement["buyer"]),
            snapshot_evidence(signed)], stop_snapshot


def contested_payer_end_ruling(adjudicator: Mapping[str, str], *, claimed_end: int,
                               reverse_amount: int, stops: bool) -> Ruling:
    """The ruling the ``contested-payer-end`` adjudicator gives a payer's
    contested case, as its dispute authority documents it, for the double to
    record and apply: a delivery end at the claimed end; with ``stops``, on a
    part still running, a ``stop`` at that end returning its period; then a
    ``reverse`` of what the part holds after them, which the scenario states as
    ``reverse_amount``. A part its payer stopped takes no ``stop``."""
    stop = {"kind": "stop", "part": 0, "at": claimed_end, "partialPeriod": "returned"}
    reverse = {"kind": "reverse", "part": 0, "amount": str(reverse_amount)}
    return Ruling(basis="adjudicator", adjudicator=dict(adjudicator), delivery_end=True,
                  delivery_end_at=claimed_end, close=True,
                  effects=[stop, reverse] if stops else [reverse])


def _contested_payer_end(mediation_target: MediationTarget,
                         deal_state: RateDisputeState) -> dict[str, str]:
    """The adjudicator that rules the deal's contested case: the
    ``contested-payer-end`` link of the rule system its Agreement names, as the
    dispute authority describes it."""
    taken = agreement_rule_system(mediation_target, deal_state.agreement)
    adjudicator = adjudicator_of(taken, CONTESTED_PAYER_END)
    assert adjudicator is not None, f"the deal's rule system {taken} holds no such adjudicator"
    return adjudicator


def expected_end(read: LifecycleRead, *, case_ref: str,
                 standing: tuple[str, int] | None) -> tuple[str, int] | None:
    """The cause and instant of the end the storefront records for a deal whose
    end was ``standing``, or None, before the authority ruled ``case_ref``: the
    earlier of it and the delivery end of the case's ruling, where the
    authority's record in this same read holds one. An authority that rules on
    its own schedule may do so before the read that follows the contest."""
    ruled = [effect.at for event in read.authority.disputes if event.case_ref == case_ref
             for effect in event.outcome if effect.kind == "delivery_end"]
    ends = [("ruling", min(ruled))] if ruled else []
    if standing is not None:
        ends.append(standing)
    return min(ends, key=lambda end: end[1]) if ends else None


def _contested(storefront_admin_client: Any, deal_driver: RecurringPurchaseDriver,
               deal_state: RateDisputeState, *, standing: tuple[str, int] | None) -> LifecycleRead:
    """One servicing step, after which the case holds one answer, the seller's
    account's, and the storefront the end ``expected_end`` gives; its read."""
    advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
    read = deal_driver.lifecycle_read(deal_state.negotiation_id)
    answers = [event.actor for event in read.authority.disputes
               if event.kind == "appended" and event.case_ref == deal_state.case_ref]
    assert answers == [str(payment_setting("SELLER_ACCOUNT"))], read.authority.disputes
    end = read.delivery.recorded_end
    assert (None if end is None else (end.cause, end.ended_at)) == expected_end(
        read, case_ref=str(deal_state.case_ref), standing=standing), read.delivery
    return read


def contest_as_respondent(storefront_admin_client: Any, deal_driver: RecurringPurchaseDriver,
                          deal_state: RateDisputeState) -> None:
    """One servicing step: the storefront's respondent discovery finds the
    buyer's case on the authority's respondent listing and answers it on the
    record, one append by the seller's account, which contests the claim;
    delivery stays active, no end recorded, until the case is ruled
    (``expected_end``)."""
    read = _contested(storefront_admin_client, deal_driver, deal_state, standing=None)
    assert read.delivery.recorded_end is not None or read.delivery.progress == "active", (
        read.delivery)


def surrender_by_the_buyers_end(purchase_cli: Any, deal_driver: RecurringPurchaseDriver,
                                deal_state: RateDisputeState) -> EndDeliveryProgress:
    """The buyer's own ``end`` of its run's deal with ``--end-now-regardless``:
    the surrender, its stop and its filing, each journaled by the buyer and
    resumed under its own key when the same command runs again. Succeeds once
    the storefront acknowledged the surrender, whatever the authorities
    answered; the progress the command printed."""
    arguments = [*deal_driver.teardown_arguments(deal_state.purchase_run.run_id),
                 "--end-now-regardless"]
    run = purchase_cli.run(arguments)
    assert_market_run_succeeded(run, command=f"{deal_driver.teardown_command} --end-now-regardless")
    ended = json.loads(run.stdout().strip().splitlines()[-1])
    progress = EndDeliveryProgress.model_validate(ended["progress"])
    assert progress.mode == "immediate_surrender", progress
    return progress


def _ruling_recorded(deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState, *,
                     filings: list[str]) -> Any:
    """The storefront's read once a servicing step read the ruling: the end
    recorded as the ruling's at the case's delivery end, the rate part's final
    stop the authority's, and no filing beyond ``filings``' outcomes."""
    read = deal_driver.lifecycle_read(deal_state.negotiation_id)
    end = read.delivery.recorded_end
    assert end is not None, f"the storefront recorded no end: {read.delivery}"
    assert (end.cause, end.ended_at) == ("ruling", deal_state.delivery_end_at), (
        f"the storefront recorded the end {end.cause!r} at {end.ended_at}, not the ruling's "
        f"at {deal_state.delivery_end_at}: {end}"
    )
    rate_part = str(deal_driver.rate_terms.rate_part)
    (part,) = [part for part in read.authority.parts if part.part == rate_part]
    assert part.final_stop is not None and part.final_stop.cause == "authority", part
    assert [filing.outcome.status for filing in read.filings] == filings, read.filings
    return read


def _assert_sellers_filing_ruled(record: list[dict[str, Any]], snapshot: dict[str, Any],
                                 mediation_target: MediationTarget, terms: RateTerms,
                                 deal_state: RateDisputeState) -> None:
    """The seller's filing ruled as a mechanical ruling of a payee's
    ``delivery_end``, on the rate part and any setup charge the option prices
    (``assert_payee_filing_ruled``)."""
    assert_payee_filing_ruled(
        record, snapshot, case_ref=deal_state.case_ref,
        payee=str(payment_setting("SELLER_ACCOUNT")), claimed_end=deal_state.delivery_end_at,
        authority=mediation_target.account, penalty=deal_state.penalty,
        period_price=PERIOD_GROSS, period_seconds=PERIOD_SECONDS, part=terms.rate_part,
        setup_part=None if terms.setup_amount is None else 0,
    )


# ===========================================================================
# Shared by the rows
# ===========================================================================

class RateDispute07_FirstPeriodHeld:
    def test_d07_the_first_periods_earnings_are_held(
        self, payments_config, lane_time, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """Lane time a minute into the second period: the payments double has
        earned the rate part's first period and holds it, and the part runs on.

        That instant is the case's delivery end, the seller's recorded end or
        the buyer's claimed one, since lane time holds it until a stage moves it.
        """
        require_state(deal_state, "_accepted_money_shown", "_teardown_gate_armed",
                      "payer_account", "settlement_id")
        _require_lane_doubles(lane_time)
        terms = deal_driver.rate_terms
        started = int(_the_part(payments_config, deal_state, terms)["started"])
        instant = started + INTO_SECOND_PERIOD_SECONDS
        reach_lane_instant(lane_time, instant, fixed_by_agreement=False)
        part = _the_part(payments_config, deal_state, terms)
        assert (part["rate"]["periodsEarned"], int(part["held"])) == ("1", PERIOD_GROSS), part
        assert part.get("stop") is None, part
        deal_state.delivery_end_at = instant
        log.info("[d07] Transaction %s at %s: the first period's %s held",
                 deal_state.settlement_id, instant, PERIOD_GROSS)


def _payer_paid_what_the_parts_kept(payments_config: Any,
                                    deal_state: RateDisputeState) -> list[dict[str, Any]]:
    """The payer's available balance is what ``Purchase01`` read less what the
    parts kept for the payee, their held and released amounts, while nothing
    else spends from the account; the parts."""
    parts: list[dict[str, Any]] = transaction_snapshot(
        payments_config, deal_state.payer_account, deal_state.settlement_id)["parts"]
    (asset,) = {part["asset"] for part in parts}
    kept = sum(int(part["held"]) + int(part["released"]) for part in parts)
    before = deal_state.payer_available_before
    after = payer_available(payments_config, deal_state.payer_account)
    assert after == {**before, asset: before.get(asset, 0) - kept}, (
        f"payer {deal_state.payer_account}'s available balance is {after}; it was {before} "
        f"before the purchase, and the parts kept {kept} {asset}"
    )
    return parts


class RateDispute12_PayerReturned:
    def test_d12_the_payer_paid_only_what_the_ruling_left_the_payee(
        self, payments_config, deal_state: RateDisputeState,
    ):
        """The payer's available balance is what ``Purchase01`` read less what
        the parts kept for the payee — the rate part's and any setup charge's —
        so the unstarted remainder and every reversed amount came back."""
        require_state(deal_state, "_deal_ended", "payer_account", "payer_available_before",
                      "_teardown_job_completed")
        parts = _payer_paid_what_the_parts_kept(payments_config, deal_state)
        deal_state._payer_charged = True
        log.info("[d12] Payer %s: the parts kept %s, reversed %s", deal_state.payer_account,
                 [int(part["held"]) + int(part["released"]) for part in parts],
                 [part["reversed"] for part in parts])


def _deal_listed_ended(storefront_admin_client: Any, lane_double_rules: LaneDoubleRules,
                       deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState,
                       cases: list[str]) -> Any:
    """One servicing step reads the deal's authorities, and the seller's list,
    read as the storefront's administrator through the typed seller client,
    shows it ``ended``: no outstanding code, its part stopped, no open case and
    no open extension; the mediation double holds ``cases`` on the transaction
    and no other. The deal as listed."""
    advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
    deal = seller_deal(storefront_admin_client, deal_state.negotiation_id)
    assert (deal.state, deal.ending) == ("ended", []), (
        f"the seller's list shows {deal.negotiation_id} {deal.state} with "
        f"{deal.ending_reasons}: {deal}"
    )
    assert deal.parts and all(part.final_stop is not None for part in deal.parts), deal.parts
    assert (deal.open_cases, deal.has_open_extension) == ([], False), deal
    held = lane_double_rules.controls["mediation"].cases(deal_state.settlement_id).cases
    assert [case.case_ref for case in held] == cases, held
    return deal


class RateDispute13_DealEnded:
    def test_d13_the_sellers_list_shows_the_deal_ended(
        self, storefront_admin_client, lane_double_rules: LaneDoubleRules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState,
    ):
        """With the case closed and the release proven, one servicing step
        reads the deal's authorities, and the seller's list shows it ``ended``
        with no open case or extension; the mediation double holds the row's
        one case on the transaction and no other (``_deal_listed_ended``)."""
        require_state(deal_state, "negotiation_id", "case_ref", "_payer_charged",
                      "_teardown_job_completed")
        deal = _deal_listed_ended(storefront_admin_client, lane_double_rules, deal_driver,
                                  deal_state, [deal_state.case_ref])
        log.info("[d13] The seller's list shows Agreement %s ended, case %s closed",
                 deal.negotiation_id, deal_state.case_ref)


# ===========================================================================
# The seller's filing
# ===========================================================================

class SellerFiling08_MechanicalRulingInstalled:
    def test_s08_a_gated_mechanical_ruling_on_the_sellers_filing_is_installed(
        self, lane_double_rules: LaneDoubleRules, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """A rule on the deal's filing, held at its gate before any effect,
        ruling as the dispute authority documents a mechanical ruling of a
        payee's ``delivery_end``: basis ``payee_filed``, a delivery end, a stop
        of the rate part at that end returning its period, and the Agreement's
        premature-stop penalty, closing the case. A spot option states no
        penalty, and the producer's ruling of a filing under none carries no
        penalty effect; nor does its ruling of a delivered deal's filing
        reverse the setup's once part, which it keeps
        (``payee-filed-delivered-keeps-setup``, under a zero penalty). No
        published trace rules a setup part under a penalty: the penalty is the
        effect the producer's ``payee-filed-undelivered-capped-penalty`` trace
        states, which takes, there, what a once part still holds as well as the
        rate part's, and the double applies it to what each part then holds.
        The ruling carries no reverse of its own: the stop,
        applied once its time has passed, reverses what the part earned since
        the end, the period ``SellerFiling10`` lets it earn before the ruling
        applies.
        """
        require_state(deal_state, "delivery_end_at", "agreement", "settlement_id")
        penalty = premature_stop_penalty(deal_state.agreement)
        effects: list[dict[str, Any]] = [
            {"kind": "stop", "part": deal_driver.rate_terms.rate_part,
             "at": deal_state.delivery_end_at, "partialPeriod": "returned"},
        ]
        if penalty:
            effects.append({"kind": "penalty", "amount": str(penalty)})
        view = lane_double_rules.install("mediation", Rule(
            rule_id=SELLER_FILING_RULE,
            match={"operation": "file", "transaction": deal_state.settlement_id,
                   "filer": "payee"},
            ruling=Ruling(basis="payee_filed", delivery_end=True, close=True, effects=effects),
            pause_before_effects=True,
        ))
        assert (view.matched, view.waiting) == (0, 0), view
        deal_state.penalty = penalty
        deal_state._ruling_installed = True
        log.info("[s08] Gated mechanical ruling %s installed for transaction %s: penalty %s",
                 SELLER_FILING_RULE, deal_state.settlement_id, penalty)


class SellerFiling09_StorefrontFilesAsPayee:
    def test_s09_the_administrators_end_records_the_end_and_files_as_the_payee(
        self, storefront_admin_client, payments_config, lane_double_rules: LaneDoubleRules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState,
    ):
        """The storefront's administrator ends the delivery as a failure: the
        storefront records the operator's end at the lane instant, files
        ``delivery_end`` as the payee and begins the teardown, held at its gate.
        The mediation double accepts the filing, holding each part, the rate
        part and any setup charge, by an extension, and its ruling waits at the
        gate; payments has stopped nothing."""
        require_state(deal_state, "_ruling_installed", "delivery_end_at", "negotiation_id",
                      "settlement_id")
        deal_state._deal_ending = True
        ended_at, case_ref = filed_as_payee(
            end_delivery_as_a_failure(storefront_admin_client, deal_state))
        assert ended_at == deal_state.delivery_end_at, (ended_at, deal_state.delivery_end_at)
        case = _the_case(lane_double_rules, deal_state.settlement_id)
        assert (case.case_ref, case.state, case.filer) == (case_ref, "applying", "payee"), case
        view = lane_double_rules.view("mediation", SELLER_FILING_RULE)
        assert (view.matched, view.waiting) == (1, 1), view
        assert _the_part(payments_config, deal_state, deal_driver.rate_terms).get("stop") is None
        parts = transaction_snapshot(payments_config, deal_state.payer_account,
                                     deal_state.settlement_id)["parts"]
        assert [len(part["extensions"]) for part in parts] == [1] * len(parts), parts
        deal_state.case_ref = case.case_ref
        log.info("[s09] Operator end of Agreement %s at %s filed as case %s; its ruling waits",
                 deal_state.negotiation_id, deal_state.delivery_end_at, case.case_ref)


class SellerFiling10_RulingApplied:
    def test_s10_the_mechanical_ruling_applies_after_the_part_earned_past_the_end(
        self, payments_config, mediation_target, lane_time, lane_double_rules: LaneDoubleRules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState,
    ):
        """Lane time moves a period on, past the second period's end, which the
        rate part earns after the delivery end; then the ruling resumes. The
        double applies every effect at that instant — the stop, whose time has
        passed, is a stop now followed by the reversal of that period, and any
        penalty reverses what the parts then hold — lifts the case's extensions
        and closes the case. The authority's record and the payments snapshot
        are read and asserted through ``assert_payee_filing_ruled``. No
        servicing step runs while the ruling waits."""
        require_state(deal_state, "case_ref", "delivery_end_at", "reserved_through",
                      "_ruling_installed", "agreement", "negotiation_id")
        terms = deal_driver.rate_terms
        ruled_at = deal_state.delivery_end_at + PERIOD_SECONDS
        assert ruled_at < deal_state.reserved_through, (ruled_at, deal_state.reserved_through)
        reach_lane_instant(lane_time, ruled_at, fixed_by_agreement=False)
        part = _the_part(payments_config, deal_state, terms)
        assert (part["rate"]["periodsEarned"], part.get("stop")) == ("2", None), part
        view = lane_double_rules.resume(SELLER_FILING_RULE)
        assert view.waiting == 0, view
        assert _the_case(lane_double_rules, deal_state.settlement_id).state == "closed"
        record, snapshot = _producer_output(payments_config, mediation_target, deal_state)
        _assert_sellers_filing_ruled(record, snapshot, mediation_target, terms, deal_state)
        deal_state._ruling_applied = True
        log.info("[s10] Case %s ruled at %s: stopped, reversed %s, case closed",
                 deal_state.case_ref, ruled_at,
                 [item["reversed"] for item in snapshot["parts"]])


class SellerFiling11_StorefrontRecordsTheRuling:
    def test_s11_the_storefront_records_the_authoritys_stop_with_no_further_filing(
        self, provisioning_client, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """One servicing step reads the ruling: the ruled delivery end, at the
        operator's end, is the recorded end, the authority's stop is the part's
        final stop, and the one filing is the operator end's own, accepted, with
        none for the authority's stop. The operator's end began the teardown at
        the site, which one convergence advance dispatches (``begin_teardown``)."""
        require_state(deal_state, "_ruling_applied", "delivery_end_at", "negotiation_id",
                      "deal_lease", "reserved_resource_id")
        assert_lease_watchdog_held(provisioning_client)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        _ruling_recorded(deal_driver, deal_state, filings=["accepted"])
        deal_state.teardown_fulfillment_id = begin_teardown(
            provisioning_client, storefront_admin_client, deal_driver, deal_state)
        deal_state._deal_ended = True
        log.info("[s11] Agreement %s's ruled end recorded; fulfillment %s tearing down",
                 deal_state.negotiation_id, deal_state.teardown_fulfillment_id)


# ===========================================================================
# The buyer's contested case
# ===========================================================================

class ContestedCase08_BuyerFiles:
    def test_c08_the_buyers_filing_is_held_and_unruled(
        self, payments_config, mediation_target, lane_double_rules: LaneDoubleRules,
        buyer_evidence: Path, deal_state: RateDisputeState,
    ):
        """The buyer files ``delivery_end`` through the mediation kit's dispute
        adapter, as its lifecycle would, claiming the end at the lane instant.
        With no rule installed the double accepts the filing, holds the part by
        an extension and rules nothing; the case stays open."""
        require_state(deal_state, "delivery_end_at", "negotiation_id", "settlement_id",
                      "agreement")
        case_ref = file_the_buyers_claim(mediation_target, buyer_evidence, deal_state)
        case = _the_case(lane_double_rules, deal_state.settlement_id)
        assert (case.case_ref, case.state, case.filer) == (case_ref, "open", "payer"), case
        deal_state.case_ref = case.case_ref
        log.info("[c08] The buyer filed case %s on Agreement %s", case.case_ref,
                 deal_state.negotiation_id)


class ContestedCase09_StorefrontContests:
    def test_c09_a_servicing_step_contests_the_case_as_respondent(
        self, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """The storefront's respondent discovery answers the buyer's case on
        the record, one append by the seller's account, which contests the
        claim; delivery stays active, no end recorded."""
        require_state(deal_state, "case_ref", "negotiation_id")
        contest_as_respondent(storefront_admin_client, deal_driver, deal_state)
        log.info("[c09] The storefront contested case %s", deal_state.case_ref)


class ContestedCase10_AdjudicatorRules:
    def test_c10_the_adjudicators_stop_and_reverse_close_the_case(
        self, payments_config, mediation_target, lane_double_rules: LaneDoubleRules,
        deal_state: RateDisputeState,
    ):
        """The ``contested-payer-end`` adjudicator's ruling, programmed through
        the typed control client (``contested_payer_end_ruling``), rules the
        case: a delivery end and a stop at the claimed end returning its period,
        and a reverse of the held first period, closing the case. The claimed
        end is the lane instant no stage has moved since, so the stop's time has
        not passed and it reverses nothing of its own; the reverse is the
        ruling's own. The double applies both at once and lifts the case's
        extension. The authority's record and the payments snapshot are read and
        asserted through ``assert_contested_case_ruled``."""
        require_state(deal_state, "case_ref", "delivery_end_at", "agreement", "negotiation_id")
        ruling = contested_payer_end_ruling(
            _contested_payer_end(mediation_target, deal_state),
            claimed_end=deal_state.delivery_end_at, reverse_amount=PERIOD_GROSS, stops=True)
        # Set once nothing before the ruling is left to fail: the module's cleanup
        # sends no stop of the buyer's own for a deal already ending.
        deal_state._deal_ending = True
        case = lane_double_rules.controls["mediation"].decide(deal_state.case_ref, ruling)
        assert case.state == "closed", case
        record, snapshot = _producer_output(payments_config, mediation_target, deal_state)
        assert_contested_case_ruled(
            record, snapshot, case_ref=deal_state.case_ref, payer=str(deal_state.payer_account),
            payee=str(payment_setting("SELLER_ACCOUNT")), claimed_end=deal_state.delivery_end_at,
            authority=mediation_target.account, period_price=PERIOD_GROSS,
            period_seconds=PERIOD_SECONDS, basis="adjudicator",
            adjudicator=CONTESTED_PAYER_END, ruled_end=deal_state.delivery_end_at,
            reverse_amount=PERIOD_GROSS,
        )
        deal_state._ruling_applied = True
        log.info("[c10] The adjudicator ruled case %s: stopped, reversed %s, case closed",
                 deal_state.case_ref, PERIOD_GROSS)


class ContestedCase11_StorefrontRecordsTheRuling:
    def test_c11_the_storefront_records_the_ruled_end_with_no_filing(
        self, provisioning_client, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """One servicing step reads the ruling: the ruled delivery end is the
        recorded end, the authority's stop is the part's final stop, and nothing
        is filed for either; the end is carried out at the site, and one
        convergence advance dispatches the teardown (``begin_teardown``)."""
        require_state(deal_state, "_ruling_applied", "delivery_end_at", "negotiation_id",
                      "deal_lease", "reserved_resource_id")
        assert_lease_watchdog_held(provisioning_client)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        _ruling_recorded(deal_driver, deal_state, filings=[])
        deal_state.teardown_fulfillment_id = begin_teardown(
            provisioning_client, storefront_admin_client, deal_driver, deal_state)
        deal_state._deal_ended = True
        log.info("[c11] Agreement %s's ruled end recorded; fulfillment %s tearing down",
                 deal_state.negotiation_id, deal_state.teardown_fulfillment_id)


# ===========================================================================
# A lost filing answer
# ===========================================================================

class LostAnswer08_FilingAnswerDropped:
    def test_l08_a_rule_drops_the_answer_to_the_storefronts_filing(
        self, lane_double_rules: LaneDoubleRules, deal_state: RateDisputeState,
    ):
        """A rule on the mediation double drops its answer to the payee's
        filing on the deal's transaction once the double has committed it."""
        require_state(deal_state, "delivery_end_at", "settlement_id")
        view = lane_double_rules.install("mediation", Rule(
            rule_id=LOST_ANSWER_RULE, drop_response_after_commit=True,
            match={"operation": "file", "transaction": deal_state.settlement_id,
                   "filer": "payee"},
        ))
        assert view.matched == 0, view
        log.info("[l08] Rule %s drops the answer to transaction %s's filing",
                 LOST_ANSWER_RULE, deal_state.settlement_id)


class LostAnswer09_OperatorEndLosesItsAnswer:
    def test_l09_the_administrators_end_leaves_its_filing_unanswered(
        self, storefront_admin_client, lane_double_rules: LaneDoubleRules,
        deal_state: RateDisputeState,
    ):
        """The administrator's end records the operator's end at the lane
        instant and begins the teardown; the double commits the filing, its
        one case holding the part, but its answer is lost, so the storefront
        holds the filing's outcome unknown, and the seller's list, read as the
        administrator through the typed seller client, names the deal's
        unanswered filing."""
        require_state(deal_state, "delivery_end_at", "negotiation_id", "settlement_id")
        deal_state._deal_ending = True
        ended = end_delivery_as_a_failure(storefront_admin_client, deal_state)
        assert ended["settlement_action"] == "delivery_end_filing", ended
        assert ended["lifecycle_outcome"]["status"] == "unknown", ended
        recorded = ended["delivery"]["recorded_end"]
        assert (recorded["cause"], int(recorded["ended_at"])) == (
            "operator_end", deal_state.delivery_end_at), ended
        assert ended["delivery"]["progress"] == "tearing_down", ended
        assert lane_double_rules.view("mediation", LOST_ANSWER_RULE).matched == 1
        case = _the_case(lane_double_rules, deal_state.settlement_id)
        assert (case.state, case.filer) == ("open", "payee"), case
        deal = seller_deal(storefront_admin_client, deal_state.negotiation_id)
        assert deal.state == "ending" and "filing_unanswered" in deal.ending, deal
        deal_state.case_ref = case.case_ref
        log.info("[l09] Operator end of Agreement %s filed as case %s, its answer lost; listed %s",
                 deal_state.negotiation_id, case.case_ref, deal.ending)


class LostAnswer10_ServicingAdoptsTheCase:
    def test_l10_a_servicing_step_resolves_the_filing_by_adopting_the_one_case(
        self, storefront_admin_client, lane_double_rules: LaneDoubleRules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState,
    ):
        """With the drop rule removed, one servicing step dispatches the
        unanswered filing again: the dispute adapter reads the authority's
        record, finds the case the double committed for the same claim and
        adopts it, sending no filing — a refusal rule installed for any filing
        on the transaction matches none. The filing is accepted naming that
        case, the end stays as recorded, and the seller's list holds the deal
        on its open case instead of an unanswered filing."""
        require_state(deal_state, "case_ref", "negotiation_id", "delivery_end_at")
        lane_double_rules.delete("mediation", LOST_ANSWER_RULE)
        watch = lane_double_rules.install("mediation", Rule(
            rule_id=NO_SECOND_FILING_RULE,
            match={"operation": "file", "transaction": deal_state.settlement_id},
            refusal=Refusal(status=503, code="temporarily_unavailable"),
        ))
        assert watch.matched == 0, watch
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        assert lane_double_rules.view("mediation", NO_SECOND_FILING_RULE).matched == 0
        lane_double_rules.delete("mediation", NO_SECOND_FILING_RULE)
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        (filing,) = read.filings
        assert filing.outcome.status == "accepted" and filing.outcome.filing is not None, read
        assert filing.outcome.filing.case_ref == deal_state.case_ref, filing
        end = read.delivery.recorded_end
        assert end is not None and (end.cause, end.ended_at) == (
            "operator_end", deal_state.delivery_end_at), read.delivery
        cases = lane_double_rules.controls["mediation"].cases(deal_state.settlement_id).cases
        assert [case.case_ref for case in cases] == [deal_state.case_ref], cases
        deal = seller_deal(storefront_admin_client, deal_state.negotiation_id)
        assert "filing_unanswered" not in deal.ending and "case_open" in deal.ending, deal
        log.info("[l10] The servicing retry adopted case %s; listed %s", deal_state.case_ref,
                 deal.ending)


class LostAnswer11_RulingDecided:
    def test_l11_the_adopted_case_is_ruled_as_a_payees_filing(
        self, payments_config, mediation_target, lane_double_rules: LaneDoubleRules,
        deal_state: RateDisputeState,
    ):
        """A decision programmed through the typed control client rules the
        adopted case as the dispute authority documents a mechanical ruling of
        a payee's ``delivery_end``: basis ``payee_filed``, the delivery end at
        the claimed end, a stop there returning its period and the Agreement's
        premature-stop penalty, closing the case. Lane time has not moved since
        the end, so the stop falls now and reverses nothing; the penalty takes
        from the held first period. The authority's record and the payments
        snapshot are asserted through ``assert_payee_filing_ruled``."""
        require_state(deal_state, "case_ref", "delivery_end_at", "agreement", "negotiation_id")
        penalty = premature_stop_penalty(deal_state.agreement)
        case = lane_double_rules.controls["mediation"].decide(deal_state.case_ref, Ruling(
            basis="payee_filed", delivery_end=True, delivery_end_at=deal_state.delivery_end_at,
            close=True, effects=[
                {"kind": "stop", "part": 0, "at": deal_state.delivery_end_at,
                 "partialPeriod": "returned"},
                {"kind": "penalty", "amount": str(penalty)},
            ],
        ))
        assert case.state == "closed", case
        record, snapshot = _producer_output(payments_config, mediation_target, deal_state)
        assert_payee_filing_ruled(
            record, snapshot, case_ref=deal_state.case_ref,
            payee=str(payment_setting("SELLER_ACCOUNT")), claimed_end=deal_state.delivery_end_at,
            authority=mediation_target.account, penalty=penalty,
            period_price=PERIOD_GROSS, period_seconds=PERIOD_SECONDS,
        )
        deal_state.penalty = penalty
        deal_state._ruling_applied = True
        log.info("[l11] Case %s ruled: stopped, penalty %s, case closed", deal_state.case_ref,
                 penalty)


# ===========================================================================
# A held ruling's resend
# ===========================================================================

class HeldRuling10_StopAnswerLost:
    def test_h10_the_ruling_stops_after_payments_commits_its_stop(
        self, payments_config, mediation_target, lane_time, lane_double_rules: LaneDoubleRules,
        deal_state: RateDisputeState,
    ):
        """A payments rule drops the answer to the authority's stop on the
        deal's transaction once payments has committed it. Lane time moves a
        period on, past the second period's end, as the seller's filing row
        moves it; then the ruling resumes. Payments takes the stop, now, but
        its answer is lost, so the ruling stops there: the case stays applying
        and waits on its rule again, the part stopped by the authority with
        nothing reversed and the case's extension still open."""
        require_state(deal_state, "case_ref", "delivery_end_at", "reserved_through",
                      "settlement_id")
        view = lane_double_rules.install("payments", Rule(
            rule_id=LOST_STOP_ANSWER_RULE, drop_response_after_commit=True, match={
                "route": "events", "account": mediation_target.account, "event": "stop",
                "transaction": deal_state.settlement_id,
            },
        ))
        assert view.matched == 0, view
        ruled_at = deal_state.delivery_end_at + PERIOD_SECONDS
        assert ruled_at < deal_state.reserved_through, (ruled_at, deal_state.reserved_through)
        reach_lane_instant(lane_time, ruled_at, fixed_by_agreement=False)
        view = lane_double_rules.resume(SELLER_FILING_RULE)
        assert view.waiting == 1, view
        assert lane_double_rules.view("payments", LOST_STOP_ANSWER_RULE).matched == 1
        assert _the_case(lane_double_rules, deal_state.settlement_id).state == "applying"
        part = _the_part(payments_config, deal_state)
        assert part.get("stop", {}).get("cause") == "authority", part
        assert (int(part["reversed"]), len(part["extensions"])) == (0, 1), part
        log.info("[h10] Case %s's stop committed at %s, its answer lost; the ruling waits",
                 deal_state.case_ref, ruled_at)


class HeldRuling11_StorefrontSeesTheCaseOpen:
    def test_h11_a_servicing_step_shows_the_case_open_and_the_part_stopped(
        self, storefront_admin_client, payments_config, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """One servicing step while the ruling is stopped part-way: the
        storefront reads the part stopped by the authority, files nothing
        further, its one filing the operator end's, accepted, sends payments no
        event beyond its billing start, and the seller's list holds the deal
        ``ending`` on its open case."""
        require_state(deal_state, "case_ref", "negotiation_id", "payer_account",
                      "settlement_id")
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        snapshot = transaction_snapshot(payments_config, deal_state.payer_account,
                                        deal_state.settlement_id)
        seller = str(payment_setting("SELLER_ACCOUNT"))
        sent = [entry["event"]["kind"] for entry in snapshot["events"]
                if entry.get("account") == seller]
        assert sent == ["start"], snapshot["events"]
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        (part,) = read.authority.parts
        assert part.final_stop is not None and part.final_stop.cause == "authority", part
        assert [filing.outcome.status for filing in read.filings] == ["accepted"], read.filings
        deal = seller_deal(storefront_admin_client, deal_state.negotiation_id)
        assert deal.state == "ending" and "case_open" in deal.ending, deal
        deal_state._ruling_held_seen = True
        log.info("[h11] Agreement %s listed %s while case %s's ruling is held",
                 deal_state.negotiation_id, deal.ending, deal_state.case_ref)


class HeldRuling12_RulingResent:
    def test_h12_the_resumed_ruling_resends_its_stop_and_completes(
        self, payments_config, mediation_target, lane_double_rules: LaneDoubleRules,
        deal_state: RateDisputeState,
    ):
        """With the rule removed, the ruling resumes and completes: the
        reversal of the period earned since the delivery end and the penalty
        are applied, the extension lifted and the case closed, payments holding
        one stop from the authority; the authority's record and the payments
        snapshot are asserted through ``assert_payee_filing_ruled``. A stopped
        part answers any later stop with the stop it holds, so this shows the
        ruling completing with no second stop, not the request identity of its
        stop's resend, which the double's application integration shows
        (``test_rulings.py``)."""
        require_state(deal_state, "_ruling_held_seen", "case_ref", "delivery_end_at", "penalty",
                      "agreement", "negotiation_id")
        lane_double_rules.delete("payments", LOST_STOP_ANSWER_RULE)
        view = lane_double_rules.resume(SELLER_FILING_RULE)
        assert view.waiting == 0, view
        assert _the_case(lane_double_rules, deal_state.settlement_id).state == "closed"
        record, snapshot = _producer_output(payments_config, mediation_target, deal_state)
        stops = [entry for entry in snapshot["events"]
                 if entry.get("account") == mediation_target.account
                 and entry["event"]["kind"] == "stop"]
        assert len(stops) == 1, stops
        assert_payee_filing_ruled(
            record, snapshot, case_ref=deal_state.case_ref,
            payee=str(payment_setting("SELLER_ACCOUNT")), claimed_end=deal_state.delivery_end_at,
            authority=mediation_target.account, penalty=deal_state.penalty,
            period_price=PERIOD_GROSS, period_seconds=PERIOD_SECONDS,
        )
        deal_state._ruling_applied = True
        log.info("[h12] Case %s's ruling completed, one authority stop; reversed %s, case closed",
                 deal_state.case_ref, snapshot["parts"][0]["reversed"])


# ===========================================================================
# The buyer's end while the payment authority is unreachable
# ===========================================================================

class Unreachable07_SurrenderRulingInstalled:
    def test_u07_a_gated_ruling_of_the_buyers_surrender_is_installed(
        self, payments_config, lane_time, lane_double_rules: LaneDoubleRules,
        deal_state: RateDisputeState,
    ):
        """Lane time a minute into the first period, the surrender's instant,
        then a rule on the buyer's filing, held at its gate, ruling as the
        dispute authority documents a mechanical ruling of a payer's claim the
        payee concurs in: basis ``payee_signed``, the delivery end at the
        claimed end, and a ``stop`` there under the payer's own ``charged``
        treatment with the payer's notice of none, closing the case."""
        require_state(deal_state, "_accepted_money_shown", "_teardown_gate_armed",
                      "payer_account", "settlement_id")
        _require_lane_doubles(lane_time)
        started = int(_the_part(payments_config, deal_state)["started"])
        instant = reach_lane_instant(lane_time, started + STOP_INTO_PERIOD_SECONDS,
                                     fixed_by_agreement=False)
        view = lane_double_rules.install("mediation", Rule(
            rule_id=SURRENDER_RULE,
            match={"operation": "file", "transaction": deal_state.settlement_id,
                   "filer": "payer"},
            ruling=Ruling(basis="payee_signed", delivery_end=True, delivery_end_at=instant,
                          close=True, effects=[
                              {"kind": "stop", "part": 0, "at": instant,
                               "partialPeriod": "charged"},
                          ]),
            pause_before_effects=True,
        ))
        assert (view.matched, view.waiting) == (0, 0), view
        deal_state.delivery_end_at = instant
        log.info("[u07] Gated ruling %s of the buyer's surrender at %s installed",
                 SURRENDER_RULE, instant)


class Unreachable08_PaymentsUnreachable:
    def test_u08_the_payments_double_answers_nothing(
        self, lane_double_rules: LaneDoubleRules, deal_state: RateDisputeState,
    ):
        """The payments double abandons every API response while its outage
        rule is installed."""
        require_state(deal_state, "delivery_end_at")
        view = lane_double_rules.install("payments", Rule(
            rule_id=PAYMENTS_OUTAGE_RULE, match={}, unavailable=True,
        ))
        assert view.matched == 0, view


class Unreachable09_BuyerSurrendersUnreachable:
    def test_u09_the_buyers_end_keeps_its_receipt_and_leaves_its_stop_and_filing_waiting(
        self, purchase_cli, lane_double_rules: LaneDoubleRules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState,
    ):
        """The buyer's ``end --end-now-regardless`` with the payment authority
        unreachable. Its stop finds payments unreachable and stays unknown. The
        storefront acknowledges the surrender at the lane instant in a signed
        receipt carrying its concurrence in the payer's claim, which the buyer
        keeps, and records the buyer's surrender as the deal's end. The buyer files
        ``delivery_end(cause=payer)`` from that receipt; the mediation double
        cannot read payments to protect the part, so it opens no case and the
        filing waits."""
        require_state(deal_state, "delivery_end_at", "purchase_run", "negotiation_id",
                      "settlement_id")
        assert lane_double_rules.installed("payments", PAYMENTS_OUTAGE_RULE)
        deal_state._deal_ending = True
        progress = surrender_by_the_buyers_end(purchase_cli, deal_driver, deal_state)
        assert progress.payment.status == "unknown", progress
        assert progress.delivery.status == "accepted", progress
        acknowledgement = progress.acknowledgement
        assert acknowledgement is not None, progress
        assert acknowledgement.receipt_at == deal_state.delivery_end_at, acknowledgement
        assert acknowledgement.selected_end.cause == "buyer_surrender", acknowledgement
        assert acknowledgement.signed_delivery_end_claim is not None, acknowledgement
        assert progress.case.status == "pending", progress
        assert "protection_incomplete" in progress.case.reason, progress
        assert lane_double_rules.view("payments", PAYMENTS_OUTAGE_RULE).matched >= 1
        assert lane_double_rules.controls["mediation"].cases(deal_state.settlement_id).cases == []
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        end = read.delivery.recorded_end
        assert end is not None and (end.cause, end.ended_at) == (
            "buyer_surrender", deal_state.delivery_end_at), read.delivery
        assert read.filings == [], read.filings
        deal_state._surrendered_unreachable = True
        log.info("[u09] Buyer surrendered Agreement %s at %s: stop %s, case %s",
                 deal_state.negotiation_id, acknowledgement.receipt_at,
                 progress.payment.reason, progress.case.reason)


class Unreachable10_BillingRuns:
    def test_u10_the_part_goes_on_earning_until_a_stop_lands(
        self, payments_config, lane_time, lane_double_rules: LaneDoubleRules,
        deal_state: RateDisputeState,
    ):
        """With the outage removed, lane time moves a period on, into the
        second period: no stop has reached payments, so the part has earned
        the first period whole, holds it, and runs on into the second, which it
        holds reserved."""
        require_state(deal_state, "_surrendered_unreachable", "delivery_end_at")
        lane_double_rules.delete("payments", PAYMENTS_OUTAGE_RULE)
        instant = reach_lane_instant(lane_time, deal_state.delivery_end_at + PERIOD_SECONDS,
                                     fixed_by_agreement=False)
        part = _the_part(payments_config, deal_state)
        assert (part["rate"]["periodsEarned"], int(part["held"])) == ("1", PERIOD_GROSS), part
        assert int(part["rate"]["reservedThrough"]) > instant, part
        assert part.get("stop") is None and part.get("pendingStop") is None, part
        log.info("[u10] Transaction %s still earning: %s periods held",
                 deal_state.settlement_id, part["rate"]["periodsEarned"])


class Unreachable11_StopAnswerLost:
    def test_u11_the_retried_stop_lands_unanswered_and_the_case_is_filed_once(
        self, purchase_cli, payments_config, lane_double_rules: LaneDoubleRules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState,
    ):
        """A payments rule drops the answer to the payer's stop on the deal's
        transaction once payments has committed it, and the buyer runs the same
        command again. Its stop lands now, the started second period charged
        (``assert_payer_stop``), but its answer is lost, so the buyer holds it
        unknown; the mediation double files the case, the one on the
        transaction, holding the part, its ruling waiting at the gate."""
        require_state(deal_state, "_surrendered_unreachable", "delivery_end_at",
                      "payer_account", "settlement_id")
        view = lane_double_rules.install("payments", Rule(
            rule_id=LOST_PAYER_STOP_ANSWER_RULE, drop_response_after_commit=True, match={
                "route": "events", "account": str(deal_state.payer_account), "event": "stop",
                "transaction": deal_state.settlement_id,
            },
        ))
        assert view.matched == 0, view
        progress = surrender_by_the_buyers_end(purchase_cli, deal_driver, deal_state)
        assert (progress.payment.status, progress.delivery.status, progress.case.status) == (
            "unknown", "accepted", "accepted"), progress
        assert progress.acknowledgement is not None
        assert progress.acknowledgement.receipt_at == deal_state.delivery_end_at, progress
        assert lane_double_rules.view("payments", LOST_PAYER_STOP_ANSWER_RULE).matched == 1
        snapshot = transaction_snapshot(payments_config, deal_state.payer_account,
                                        deal_state.settlement_id)
        assert_payer_stop(snapshot, payer=str(deal_state.payer_account),
                          period_price=PERIOD_GROSS, period_seconds=PERIOD_SECONDS)
        case = _the_case(lane_double_rules, deal_state.settlement_id)
        assert (case.state, case.filer) == ("applying", "payer"), case
        view = lane_double_rules.view("mediation", SURRENDER_RULE)
        assert (view.matched, view.waiting) == (1, 1), view
        deal_state.case_ref = case.case_ref
        deal_state.stop_landed_at = int(snapshot["parts"][0]["stop"]["effectiveAt"])
        log.info("[u11] The buyer's stop landed at %s, its answer lost; case %s filed",
                 deal_state.stop_landed_at, case.case_ref)


class Unreachable12_StopAnsweredOnce:
    def test_u12_the_third_run_recovers_the_lost_answer_with_no_second_stop(
        self, purchase_cli, payments_config, lane_double_rules: LaneDoubleRules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState,
    ):
        """With the rule removed, the buyer runs the same command a third time
        and holds its stop accepted; payments holds the one stop, the payer's,
        at the instant the second run landed it. A stopped part answers any
        later stop with the stop it holds, so this shows the lost answer
        recovered with no second stop, not the request identity of the resend:
        the buyer kit resubmits the same journaled stop command on either end
        path, which its library integration shows on the normal stop's
        (``test_end_recovery.py``)."""
        require_state(deal_state, "case_ref", "stop_landed_at", "payer_account",
                      "settlement_id")
        lane_double_rules.delete("payments", LOST_PAYER_STOP_ANSWER_RULE)
        progress = surrender_by_the_buyers_end(purchase_cli, deal_driver, deal_state)
        assert (progress.payment.status, progress.delivery.status, progress.case.status) == (
            "accepted", "accepted", "accepted"), progress
        snapshot = transaction_snapshot(payments_config, deal_state.payer_account,
                                        deal_state.settlement_id)
        stops = [entry for entry in snapshot["events"] if entry["event"]["kind"] == "stop"]
        assert [entry.get("account") for entry in stops] == [str(deal_state.payer_account)], stops
        assert int(snapshot["parts"][0]["stop"]["effectiveAt"]) == deal_state.stop_landed_at, (
            snapshot["parts"][0])
        deal_state.buyer_end = progress.model_dump(mode="json")
        log.info("[u12] The buyer's stop answered once, at %s", deal_state.stop_landed_at)


class Unreachable13_SurrenderRuled:
    def test_u13_the_ruling_reverses_what_the_payer_was_charged_past_the_surrender(
        self, payments_config, mediation_target, lane_double_rules: LaneDoubleRules,
        deal_state: RateDisputeState,
    ):
        """The ruling resumes. Its stop, at the surrender, is answered with the
        payer's stop the part already holds, so payments records none of the
        authority's; the period that stop charged beyond the surrender's is
        reversed to the payer; the extension is lifted and the case closed.
        The authority's record and the payments snapshot are asserted through
        ``assert_payer_surrender_ruled``. No servicing step ran while the
        ruling waited."""
        require_state(deal_state, "buyer_end", "case_ref", "delivery_end_at", "stop_landed_at",
                      "negotiation_id", "agreement")
        view = lane_double_rules.resume(SURRENDER_RULE)
        assert view.waiting == 0, view
        assert _the_case(lane_double_rules, deal_state.settlement_id).state == "closed"
        record, snapshot = _producer_output(payments_config, mediation_target, deal_state)
        assert_payer_surrender_ruled(
            record, snapshot, case_ref=deal_state.case_ref, payer=str(deal_state.payer_account),
            seller=deal_state.agreement["seller"], claimed_end=deal_state.delivery_end_at,
            authority=mediation_target.account,
            period_price=PERIOD_GROSS, period_seconds=PERIOD_SECONDS,
        )
        deal_state._ruling_applied = True
        log.info("[u13] Case %s ruled: reversed %s of what the payer's stop at %s charged",
                 deal_state.case_ref, snapshot["parts"][0]["reversed"], deal_state.stop_landed_at)


class Unreachable14_StorefrontRecordsTheEnd:
    def test_u14_the_storefront_keeps_the_surrenders_end_and_files_nothing(
        self, provisioning_client, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """One servicing step reads the ruling: the deal's end stays the
        buyer's surrender, at the instant the ruling's delivery end names, the
        part's final stop the payer's, and nothing is filed. The storefront's
        end-delivery route carried the surrender out at the site as it recorded
        it, and one convergence advance dispatches the teardown
        (``begin_teardown``)."""
        require_state(deal_state, "_ruling_applied", "delivery_end_at", "negotiation_id",
                      "deal_lease", "reserved_resource_id")
        assert_lease_watchdog_held(provisioning_client)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        end = read.delivery.recorded_end
        assert end is not None and (end.cause, end.ended_at) == (
            "buyer_surrender", deal_state.delivery_end_at), read.delivery
        (part,) = read.authority.parts
        assert part.final_stop is not None and part.final_stop.cause == "payer", part
        assert read.filings == [], read.filings
        deal_state.teardown_fulfillment_id = begin_teardown(
            provisioning_client, storefront_admin_client, deal_driver, deal_state)
        deal_state._deal_ended = True
        log.info("[u14] Agreement %s's end recorded %s at %s; fulfillment %s tearing down",
                 deal_state.negotiation_id, end.cause, end.ended_at,
                 deal_state.teardown_fulfillment_id)


# ===========================================================================
# A spot seller's emergency filing
# ===========================================================================

class SpotFiling10b_FirstPeriodKept:
    def test_sf10b_with_no_penalty_the_first_periods_earnings_stay_held(
        self, payments_config, deal_state: RateDisputeState,
    ):
        """The spot option states no penalty, so the ruling took nothing beyond
        the stop's reversal of the period earned after the end: the part still
        holds the first period's earnings for the seller, and has reversed only
        the second's."""
        require_state(deal_state, "_ruling_applied")
        assert deal_state.penalty == 0, deal_state.penalty
        part = _the_part(payments_config, deal_state)
        assert (int(part["held"]), int(part["reversed"])) == (PERIOD_GROSS, PERIOD_GROSS), part
        log.info("[sf10b] Transaction %s holds the first period's %s for the seller",
                 deal_state.settlement_id, part["held"])


# ===========================================================================
# The ends of the premature-stop penalty's cap, on the setup-priced option
# ===========================================================================

def _setup_and_rate_parts(payments_config: Any, deal_driver: RecurringPurchaseDriver,
                          deal_state: RateDisputeState) -> tuple[dict[str, Any], dict[str, Any]]:
    """The setup's once part and the rate part, the setup-priced option's two."""
    assert deal_driver.rate_terms.setup_amount is not None, (
        "the row lists the lane's setup-priced option")
    setup, rate = transaction_snapshot(payments_config, deal_state.payer_account,
                                       deal_state.settlement_id)["parts"]
    return setup, rate


class PenaltyCap07_SetupAloneHeld:
    def test_pc07_inside_the_first_period_only_the_setup_charge_is_held(
        self, payments_config, lane_time, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """Lane time a minute into the first period, the case's delivery end:
        the setup's once part holds the setup charge whole, and the rate part,
        running, has earned no period and holds nothing."""
        require_state(deal_state, "_accepted_money_shown", "_teardown_gate_armed",
                      "payer_account", "settlement_id")
        _require_lane_doubles(lane_time)
        terms = deal_driver.rate_terms
        started = int(_the_part(payments_config, deal_state, terms)["started"])
        instant = reach_lane_instant(lane_time, started + STOP_INTO_PERIOD_SECONDS,
                                     fixed_by_agreement=False)
        setup, rate = _setup_and_rate_parts(payments_config, deal_driver, deal_state)
        assert (int(setup["held"]), int(setup["released"])) == (terms.setup_amount, 0), setup
        assert (rate["rate"]["periodsEarned"], int(rate["held"])) == ("0", 0), rate
        assert rate.get("stop") is None, rate
        deal_state.delivery_end_at = instant
        log.info("[pc07] Transaction %s at %s: the setup charge of %s held alone",
                 deal_state.settlement_id, instant, terms.setup_amount)


class PenaltyCap10_SetupChargeAloneTaken:
    def test_pc10_the_ruling_applied_at_once_takes_the_setup_charge_alone(
        self, payments_config, mediation_target, lane_double_rules: LaneDoubleRules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState,
    ):
        """With lane time still at the delivery end, the ruling resumes and the
        double applies every effect at once: the stop, at the end, is a stop
        now returning the period it falls in, so the rate part earned nothing
        and refunds all it was paid; the Agreement's penalty, above every
        holding, reads what the parts then hold — the setup charge alone — and
        reverses it whole to the payer. The authority's record and the
        payments snapshot are asserted through ``assert_payee_filing_ruled``.
        No servicing step runs while the ruling waits."""
        require_state(deal_state, "case_ref", "delivery_end_at", "_ruling_installed",
                      "agreement", "negotiation_id")
        terms = deal_driver.rate_terms
        view = lane_double_rules.resume(SELLER_FILING_RULE)
        assert view.waiting == 0, view
        assert _the_case(lane_double_rules, deal_state.settlement_id).state == "closed"
        record, snapshot = _producer_output(payments_config, mediation_target, deal_state)
        _assert_sellers_filing_ruled(record, snapshot, mediation_target, terms, deal_state)
        setup, rate = snapshot["parts"]
        assert terms.setup_amount is not None and deal_state.penalty > terms.setup_amount, (
            deal_state.penalty, terms.setup_amount)
        assert (int(setup["held"]), int(setup["reversed"])) == (0, terms.setup_amount), setup
        assert (int(rate["held"]), int(rate["released"]), int(rate["reversed"])) == (0, 0, 0), rate
        deal_state._ruling_applied = True
        log.info("[pc10] Case %s ruled at %s: the penalty of %s took the setup charge of %s alone",
                 deal_state.case_ref, deal_state.delivery_end_at, deal_state.penalty,
                 terms.setup_amount)


class PenaltyCap10b_EveryHoldingTaken:
    def test_pc10b_the_penalty_above_every_holding_took_them_all(
        self, payments_config, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """The Agreement's penalty exceeds what the parts held once the stop's
        reversal returned the period earned after the end — the setup charge
        and the rate part's first period — so it took both: the setup charge
        reversed whole, and the rate part holding nothing, both its periods
        reversed. The amounts show what the penalty took, not the order the
        double took it in, since it took everything."""
        require_state(deal_state, "_ruling_applied", "penalty")
        terms = deal_driver.rate_terms
        setup, rate = _setup_and_rate_parts(payments_config, deal_driver, deal_state)
        assert terms.setup_amount is not None
        assert deal_state.penalty > terms.setup_amount + PERIOD_GROSS, deal_state.penalty
        assert (int(setup["held"]), int(setup["released"]), int(setup["reversed"])) == (
            0, 0, terms.setup_amount), setup
        assert (int(rate["held"]), int(rate["released"]), int(rate["reversed"])) == (
            0, 0, 2 * PERIOD_GROSS), rate
        log.info("[pc10b] The penalty of %s took the setup charge of %s and the period held",
                 deal_state.penalty, terms.setup_amount)


# ===========================================================================
# A case over a rate part already paid out
# ===========================================================================

class PaidOut10_PartPaidOut:
    def test_po10_lane_time_passes_the_parts_release_and_it_pays_out(
        self, payments_config, lane_time, deal_state: RateDisputeState,
    ):
        """The buyer's stop ended the part, whose hold runs from its stop for
        the Agreement's dispute window: lane time is set past the release
        instant the signed snapshot states, and the part has paid out what its
        stop settled, the started period, holding nothing."""
        require_state(deal_state, "buyer_end", "_teardown_job_completed", "_payer_charged",
                      "payer_account", "settlement_id")
        _require_lane_doubles(lane_time)
        part = _the_part(payments_config, deal_state)
        assert part.get("releaseAt") and int(part["released"]) == 0, part
        release = int(datetime.fromisoformat(part["releaseAt"].replace("Z", "+00:00")).timestamp())
        reach_lane_instant(lane_time, release + 1, fixed_by_agreement=False)
        part = _the_part(payments_config, deal_state)
        assert (int(part["held"]), int(part["released"])) == (0, PERIOD_GROSS), part
        assert int(part["stop"]["settled"]["gross"]) == PERIOD_GROSS, part
        deal_state.delivery_end_at = int(part["stop"]["effectiveAt"])
        deal_state._part_paid_out = True
        log.info("[po10] Lane time set past %s: transaction %s paid out %s",
                 release, deal_state.settlement_id, part["released"])


class PaidOut11_BuyerFilesOverThePaidOutPart:
    def test_po11_the_buyers_filing_is_accepted_with_nothing_held_and_moves_no_money(
        self, payments_config, mediation_target, lane_double_rules: LaneDoubleRules,
        buyer_evidence: Path, deal_state: RateDisputeState,
    ):
        """The buyer files ``delivery_end`` at its stop's instant through the
        mediation kit's dispute adapter, as its lifecycle would. Payments will
        not extend a stopped part holding nothing, so the double accepts the
        filing with the part ``not_held`` because it ``paid_out`` and dismisses
        the case with nothing held. The authority's record and the payments
        snapshot, beside the one read before the filing, are asserted through
        ``assert_paid_out_case_dismissed``, and the payer's available balance
        is what it was before the filing."""
        require_state(deal_state, "_part_paid_out", "delivery_end_at", "negotiation_id",
                      "settlement_id", "agreement", "payer_account")
        before = transaction_snapshot(payments_config, deal_state.payer_account,
                                      deal_state.settlement_id)
        available = payer_available(payments_config, deal_state.payer_account)
        outcome = file_as_buyer(mediation_target, negotiation_id=deal_state.negotiation_id,
                                transaction=deal_state.settlement_id,
                                agreement=deal_state.agreement, store=buyer_evidence,
                                ended_at=deal_state.delivery_end_at)
        assert outcome.status == "accepted" and outcome.filing is not None, outcome
        assert [(part.part, part.status, part.reason) for part in outcome.filing.parts] == [
            ("0", "not_held", "paid_out")], outcome
        deal_state.case_ref = str(outcome.filing.case_ref)
        case = _the_case(lane_double_rules, deal_state.settlement_id)
        assert (case.case_ref, case.state, case.filer) == (
            deal_state.case_ref, "closed", "payer"), case
        record, snapshot = _producer_output(payments_config, mediation_target, deal_state)
        assert_paid_out_case_dismissed(
            record, before, snapshot, case_ref=deal_state.case_ref,
            payer=str(deal_state.payer_account), claimed_end=deal_state.delivery_end_at,
            authority=mediation_target.account,
        )
        assert payer_available(payments_config, deal_state.payer_account) == available
        log.info("[po11] Case %s over paid-out transaction %s dismissed with nothing held",
                 deal_state.case_ref, deal_state.settlement_id)


# ===========================================================================
# A case over the payer's own stop
# ===========================================================================

def _ruled_over_the_payers_stop(
    payments_config: Any, mediation_target: MediationTarget, lane_double_rules: LaneDoubleRules,
    deal_state: RateDisputeState, ruling: Ruling, *, answers: list[str],
) -> dict[str, Any]:
    """The typed control client decides the buyer's case with ``ruling``: a
    delivery end at the claimed end and a reverse of one period's price,
    closing the case. The payer's own stop already ended the part, so the
    ruling carries no stop. The authority's record and the payments snapshot
    are asserted through ``assert_payer_stopped_case_ruled``, the ruler being
    ``ruling``'s and the answers on the record before it ``answers``; the
    snapshot."""
    case = lane_double_rules.controls["mediation"].decide(deal_state.case_ref, ruling)
    assert case.state == "closed", case
    record, snapshot = _producer_output(payments_config, mediation_target, deal_state)
    assert_payer_stopped_case_ruled(
        record, snapshot, case_ref=deal_state.case_ref, payer=str(deal_state.payer_account),
        claimed_end=deal_state.delivery_end_at, authority=mediation_target.account,
        answers=answers, basis=ruling.basis,
        adjudicator=ruling.adjudicator["id"] if ruling.adjudicator else None,
        ruled_end=deal_state.delivery_end_at, reverse_amount=PERIOD_GROSS,
    )
    return snapshot


# ===========================================================================
# A seller that never files
# ===========================================================================

class NeverFiles08_BuyerStops:
    def test_nf08_the_buyers_end_stops_the_part_at_payments(
        self, purchase_cli, payments_config, storefront_admin_client,
        deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState,
    ):
        """The storefront's loops are held, and no stage steps them until the
        remedy is shown (``NeverFiles12``). At the case's delivery end the
        buyer's own ``end`` stops the part at the payments double, accepted at
        once, charging the started second period (``assert_payer_stop``). A
        storefront whose loops are held still answers its routes, so the stop's
        courtesy hint reaches it, and it records the payer's end with no
        filing; that sends neither authority anything."""
        require_state(deal_state, "delivery_end_at", "purchase_run", "payer_account",
                      "settlement_id", "negotiation_id")
        assert_storefront_loops_held(storefront_admin_client)
        deal_state.buyer_end = end_by_the_buyers_stop(purchase_cli, deal_driver, deal_state)
        snapshot = transaction_snapshot(payments_config, deal_state.payer_account,
                                        deal_state.settlement_id)
        assert_payer_stop(snapshot, payer=str(deal_state.payer_account),
                          period_price=PERIOD_GROSS, period_seconds=PERIOD_SECONDS)
        stop = snapshot["parts"][0]["stop"]
        assert int(stop["effectiveAt"]) == deal_state.delivery_end_at, stop
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        end = read.delivery.recorded_end
        assert end is not None and end.cause == "payer", read.delivery
        assert read.filings == [], read.filings
        log.info("[nf08] The buyer stopped transaction %s at %s; the storefront, held, filed "
                 "nothing", deal_state.settlement_id, stop["effectiveAt"])


class NeverFiles10_OperatorRules:
    def test_nf10_an_operator_rules_the_unanswered_case(
        self, payments_config, mediation_target, lane_double_rules: LaneDoubleRules,
        deal_state: RateDisputeState,
    ):
        """No answer reaches the buyer's case: the seller's storefront, its
        loops held and not stepped, does not read it. An operator decision
        rules it, with a
        delivery end at the claimed end and a reverse of the second period,
        which the payer's stop charged past it, closing the case; asserted with
        no answer on the record (``_ruled_over_the_payers_stop``).
        The part keeps the first period for the seller."""
        require_state(deal_state, "case_ref", "delivery_end_at", "buyer_end", "agreement",
                      "negotiation_id", "payer_account")
        snapshot = _ruled_over_the_payers_stop(
            payments_config, mediation_target, lane_double_rules, deal_state, Ruling(
                basis="operator", delivery_end=True, close=True,
                delivery_end_at=deal_state.delivery_end_at,
                effects=[{"kind": "reverse", "part": 0, "amount": str(PERIOD_GROSS)}]),
            answers=[])
        part = snapshot["parts"][0]
        assert int(part["held"]) + int(part["released"]) == PERIOD_GROSS, part
        deal_state._ruling_applied = True
        log.info("[nf10] The operator ruled case %s: reversed %s, case closed",
                 deal_state.case_ref, snapshot["parts"][0]["reversed"])


class NeverFiles11_RemedyWithoutTheSeller:
    def test_nf11_the_payer_is_returned_with_nothing_from_the_storefront(
        self, payments_config, mediation_target, storefront_admin_client,
        lane_double_rules: LaneDoubleRules, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """The buyer's stop and its case were the whole remedy: the payer's
        available balance is what ``Purchase01`` read less what the part kept,
        the period the ruling left the payee. With no stage stepping its loops
        since the rate part's start (``Recurring06``), the storefront sent
        neither authority anything: the payments double holds no event from the seller's account
        but its billing start, the dispute authority's record no entry by it,
        and the mediation double the buyer's one case, filed by the payer. The
        storefront's read shows no filing of its own."""
        require_state(deal_state, "_ruling_applied", "case_ref", "payer_account",
                      "payer_available_before", "settlement_id", "negotiation_id", "agreement")
        assert_storefront_loops_held(storefront_admin_client)
        parts = _payer_paid_what_the_parts_kept(payments_config, deal_state)
        deal_state._payer_charged = True
        seller = str(payment_setting("SELLER_ACCOUNT"))
        snapshot = transaction_snapshot(payments_config, deal_state.payer_account,
                                        deal_state.settlement_id)
        sent = [entry["event"]["kind"] for entry in snapshot["events"]
                if entry.get("account") == seller]
        assert sent == ["start"], snapshot["events"]
        record = read_record(mediation_target, negotiation_id=deal_state.negotiation_id,
                             transaction=deal_state.settlement_id, agreement=deal_state.agreement)
        assert [entry["actor"] for entry in record if entry["actor"] == seller] == [], record
        cases = lane_double_rules.controls["mediation"].cases(deal_state.settlement_id).cases
        assert [(case.case_ref, case.filer) for case in cases] == [
            (deal_state.case_ref, "payer")], cases
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        assert read.filings == [], read.filings
        log.info("[nf11] Payer %s returned all but %s with no event from the storefront",
                 deal_state.payer_account, [int(part["held"]) for part in parts])


class NeverFiles12_StorefrontReturns:
    def test_nf12_the_returning_storefront_files_nothing_and_ends_the_lease(
        self, provisioning_client, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """Once the remedy is shown, the seller's storefront returns: one
        servicing step reads the payer's stop and the closed case. The ruling's
        delivery end, at the instant of the payer's end, becomes the recorded
        end, classified ``ruling``; the part's final stop stays the payer's,
        and the storefront files nothing, then or now. The end is carried out
        at the site — by this step in VM; bare metal's storefront carried it out
        on the payer's hint, held loops notwithstanding — and one convergence
        advance dispatches the teardown (``begin_teardown``), so the deal ends
        within the module, as every row's does."""
        require_state(deal_state, "_payer_charged", "delivery_end_at", "negotiation_id",
                      "deal_lease", "reserved_resource_id")
        assert_lease_watchdog_held(provisioning_client)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        end = read.delivery.recorded_end
        assert end is not None and (end.cause, end.ended_at) == (
            "ruling", deal_state.delivery_end_at), read.delivery
        (part,) = read.authority.parts
        assert part.final_stop is not None and part.final_stop.cause == "payer", part
        assert read.filings == [], read.filings
        deal_state.teardown_fulfillment_id = begin_teardown(
            provisioning_client, storefront_admin_client, deal_driver, deal_state)
        deal_state._deal_ended = True
        log.info("[nf12] The returning storefront filed nothing; fulfillment %s tearing down",
                 deal_state.teardown_fulfillment_id)


# ===========================================================================
# A contested case carrying both parties' evidence
# ===========================================================================

#: How far apart the watchdog's first failed probe and its second, the
#: threshold's, are placed: within the first period, so its stop charges that
#: period alone. On lane time it is how far lane time moves after the first
#: failure; on wall time, where the first fails whenever the stage releases
#: the watchdog, the second waits for the Agreement's start plus it and
#: ``STOP_INTO_PERIOD_SECONDS``, an instant the scenario's own data fixes, so
#: the two are at most this far apart.
SECOND_PROBE_AFTER_SECONDS = 60


def kept_observation(store: FileEvidenceStore, negotiation_id: str) -> EvidenceItem:
    """The one observation the buyer's watchdog kept for the deal in its store."""
    record = asyncio.run(store.read(negotiation_id))
    (item,) = [item for item in record.items if item.kind == "watchdog_probe_failures"]
    return item


def contest_over_the_payers_end(storefront_admin_client: Any,
                                deal_driver: RecurringPurchaseDriver,
                                deal_state: RateDisputeState) -> None:
    """One servicing step: the buyer claims an end other than the payer's
    end the storefront recorded at ``stop_landed_at``, so respondent discovery
    contests the case, one append by the seller's account carrying the
    storefront's contest beside the evidence it kept; the recorded end stays
    the payer's until the case is ruled (``expected_end``)."""
    _contested(storefront_admin_client, deal_driver, deal_state,
               standing=("payer", deal_state.stop_landed_at))


class ContestedEvidence08_WatchdogStops:
    def test_ce08_the_watchdog_observes_lost_access_and_stops_the_part(
        self, purchase_cli, payments_config, storefront_admin_client, lane_time,
        buyer_evidence_store: FileEvidenceStore, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """The deal's access stops answering the buyer's watchdog. ``Watchdog02``
        left lane time a minute into the first period: one interval released,
        the probe's first failure is stamped there; lane time moves a minute on
        and a second interval brings the threshold's failure, and the watchdog
        keeps its observation — both failed probes — and sends its one payer
        stop and hint. The stop charges the first period
        (``assert_payer_stop``), effective at the second failure, the payments
        double's events for the transaction being the storefront's ``start``
        and that ``stop``, and the command ends, its watchdog exiting
        ``stopped``. The storefront, its loops held, records the
        payer's end on the hint, with no filing.

        The buyer's evidence store keeps the observation as a
        ``buyer_observation`` whose probes are the two failures; the first is
        when the buyer says delivery ended, the end its case claims."""
        require_state(deal_state, "_into_first_period", "_teardown_gate_armed", "payer_account",
                      "settlement_id", "negotiation_id")
        assert_storefront_loops_held(storefront_admin_client)
        probe = purchase_cli.probe
        probe.reachable = False
        # The watchdog's stop ends the deal, so cleanup sends no stop of its own.
        deal_state._deal_ending = True
        first = lane_time.now()
        purchase_cli.release()
        second = lane_time.reach(first + SECOND_PROBE_AFTER_SECONDS, fixed_by_agreement=False)
        purchase_cli.release()
        run = purchase_cli.wait_ended()
        assert run.returncode == 0, f"the buy exited {run.returncode}: {run.stderr()[-1500:]}"
        assert probe.answered[-2:] == [False, False], probe
        (exited,) = [event for event in run.read_events()
                     if event.get("event") == "watchdog_exited"]
        assert exited.get("reason") == "stopped", exited
        snapshot = transaction_snapshot(payments_config, deal_state.payer_account,
                                        deal_state.settlement_id)
        assert_payer_stop(snapshot, payer=str(deal_state.payer_account),
                          period_price=PERIOD_GROSS, period_seconds=PERIOD_SECONDS)
        assert int(snapshot["parts"][0]["stop"]["effectiveAt"]) == second, snapshot["parts"]
        kinds = [entry["event"]["kind"] for entry in snapshot["events"]]
        assert kinds == ["start", "stop"], snapshot["events"]
        observation = kept_observation(buyer_evidence_store, deal_state.negotiation_id)
        assert observation.classification == "buyer_observation", observation
        kept = json.loads(observation.body)
        assert [failed["at"] for failed in kept["probes"]] == [first, second], kept
        assert kept["decided_at"] == second, kept
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        end = read.delivery.recorded_end
        assert end is not None and (end.cause, end.ended_at) == ("payer", second), read.delivery
        assert read.filings == [], read.filings
        deal_state.delivery_end_at = first
        deal_state.stop_landed_at = second
        deal_state.buyer_observation = observation.model_dump(mode="json")
        log.info("[ce08] The watchdog's probes failed at %s and %s; its stop landed at %s",
                 first, second, second)


class ContestedEvidence09_BuyerFilesItsObservation:
    def test_ce09_the_buyers_case_carries_its_observation_and_its_stops_snapshot(
        self, payments_config, mediation_target, lane_double_rules: LaneDoubleRules,
        buyer_evidence: Path, deal_state: RateDisputeState,
    ):
        """The buyer files ``delivery_end`` at its watchdog's first failed
        probe through the mediation kit's dispute adapter, carrying the
        observation its watchdog kept and the payments double's signed snapshot
        of the stop it made (``observation_and_stop_evidence``). With no rule
        installed the double accepts the filing, holds the part by an extension
        and rules nothing."""
        require_state(deal_state, "buyer_observation", "delivery_end_at", "negotiation_id",
                      "settlement_id", "agreement", "payment_settlement", "payer_account")
        items, deal_state.stop_snapshot = observation_and_stop_evidence(payments_config,
                                                                        deal_state)
        case_ref = file_the_buyers_claim(mediation_target, buyer_evidence, deal_state,
                                         items=items)
        case = _the_case(lane_double_rules, deal_state.settlement_id)
        assert (case.case_ref, case.state, case.filer) == (case_ref, "open", "payer"), case
        deal_state.case_ref = case.case_ref
        log.info("[ce09] The buyer filed case %s at %s with its watchdog's observation and "
                 "its stop's signed snapshot",
                 case.case_ref, deal_state.delivery_end_at)


class ContestedEvidence10_StorefrontContests:
    def test_ce10_a_servicing_step_contests_the_case_with_the_available_record(
        self, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """One servicing step. The buyer claims an end other than the payer's
        end the storefront recorded, so respondent discovery contests the
        case: one append by the seller's account, carrying the storefront's
        contest beside the evidence it kept, which ``ContestedEvidence11``
        reads. The recorded end stays the payer's."""
        require_state(deal_state, "case_ref", "stop_landed_at", "negotiation_id")
        contest_over_the_payers_end(storefront_admin_client, deal_driver, deal_state)
        log.info("[ce10] The storefront contested case %s", deal_state.case_ref)


class ContestedEvidence11_BothClassesRecorded:
    def test_ce11_the_case_record_holds_both_parties_evidence_classes(
        self, payments_config, mediation_target, deal_state: RateDisputeState,
    ):
        """The dispute authority's record of the case, read as the buyer, holds
        both evidence classes (``assert_contested_evidence``): the buyer's
        filing carries its watchdog's observation, a ``buyer_observation``, as
        the buyer kept it, and the signed snapshot of its stop; the storefront's
        answer carries its contest, a ``seller_assertion`` stating the deal
        available from the instant it was delivered, before the claimed end.
        Lane time held one instant from the Agreement's start through the
        deal's activation, availability and rate start, so that instant is the
        rate part's start, which the payments snapshot states."""
        require_state(deal_state, "case_ref", "buyer_observation", "stop_snapshot",
                      "delivery_end_at", "negotiation_id", "settlement_id", "agreement",
                      "payer_account")
        delivered_at = int(_the_part(payments_config, deal_state)["started"])
        record = read_record(mediation_target, negotiation_id=deal_state.negotiation_id,
                             transaction=deal_state.settlement_id, agreement=deal_state.agreement)
        assert_contested_evidence(
            record, case_ref=deal_state.case_ref, payee=str(payment_setting("SELLER_ACCOUNT")),
            buyer=deal_state.agreement["buyer"], seller=deal_state.agreement["seller"],
            observation=deal_state.buyer_observation, stop_snapshot=deal_state.stop_snapshot,
            delivered_at=delivered_at, authority=mediation_target.account,
        )
        log.info("[ce11] Case %s holds the buyer's observation and the seller's contest",
                 deal_state.case_ref)


class ContestedEvidence12_AdjudicatorRules:
    def test_ce12_the_adjudicator_rules_the_contested_case_for_the_buyer(
        self, payments_config, mediation_target, lane_double_rules: LaneDoubleRules,
        deal_state: RateDisputeState,
    ):
        """The ``contested-payer-end`` adjudicator's ruling, programmed
        (``contested_payer_end_ruling``), rules the case for its payer: a
        delivery end at the first failed probe and a reverse of the first
        period, which the payer's stop charged and is all the part holds,
        closing the case; asserted with the storefront's contest the one answer
        on the record (``_ruled_over_the_payers_stop``). The part keeps nothing
        for the seller."""
        require_state(deal_state, "case_ref", "delivery_end_at", "agreement", "negotiation_id",
                      "payer_account")
        deal_state._deal_ending = True
        snapshot = _ruled_over_the_payers_stop(
            payments_config, mediation_target, lane_double_rules, deal_state,
            contested_payer_end_ruling(
                _contested_payer_end(mediation_target, deal_state),
                claimed_end=deal_state.delivery_end_at, reverse_amount=PERIOD_GROSS,
                stops=False),
            answers=[str(payment_setting("SELLER_ACCOUNT"))])
        part = snapshot["parts"][0]
        assert int(part["held"]) + int(part["released"]) == 0, part
        deal_state._ruling_applied = True
        log.info("[ce12] The adjudicator ruled case %s: reversed %s, case closed",
                 deal_state.case_ref, snapshot["parts"][0]["reversed"])


class ContestedEvidence13_StorefrontRecordsTheRuling:
    def test_ce13_the_storefront_records_the_ruled_end_before_the_payers(
        self, provisioning_client, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """One servicing step reads the ruling: its delivery end, at the first
        failed probe, is earlier than the payer's end the storefront recorded,
        so it becomes the deal's recorded end, classified ``ruling``; the
        part's final stop stays the payer's, and nothing is filed. The payer's
        end began the teardown at the site, which one convergence advance
        dispatches (``begin_teardown``)."""
        require_state(deal_state, "_ruling_applied", "delivery_end_at", "negotiation_id",
                      "deal_lease", "reserved_resource_id")
        assert_lease_watchdog_held(provisioning_client)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        end = read.delivery.recorded_end
        assert end is not None and (end.cause, end.ended_at) == (
            "ruling", deal_state.delivery_end_at), read.delivery
        (part,) = read.authority.parts
        assert part.final_stop is not None and part.final_stop.cause == "payer", part
        assert read.filings == [], read.filings
        deal_state.teardown_fulfillment_id = begin_teardown(
            provisioning_client, storefront_admin_client, deal_driver, deal_state)
        deal_state._deal_ended = True
        log.info("[ce13] Agreement %s's ruled end recorded at %s; fulfillment %s tearing down",
                 deal_state.negotiation_id, end.ended_at, deal_state.teardown_fulfillment_id)


# ===========================================================================
# A payee's revision of an earlier case, from the site's end the storefront
# had not heard of
# ===========================================================================

def terminate_the_lease_unheard(provisioning_client: Any, storefront_admin_client: Any,
                                deal_driver: RecurringPurchaseDriver,
                                deal_state: RateDisputeState) -> None:
    """The site's operator terminates the deal's lease through the
    provisioning service's administrator API: the site records the lease's
    end, a withdrawal no storefront command asked for, and the lease is
    releasing. Event delivery is held, so its report waits, and the
    storefront's loops are held, so it reads no lease: it has heard nothing,
    its delivery still active with no end recorded."""
    assert_event_delivery_held(provisioning_client)
    assert_storefront_loops_held(storefront_admin_client)
    lease = provisioning_client.terminate_lease_sync(
        deal_state.deal_lease.lease_id, stated(LeaseTermination(reason=SITE_TERMINATION_REASON)))
    assert lease.status == "releasing", lease
    read = deal_driver.lifecycle_read(deal_state.negotiation_id)
    assert (read.delivery.progress, read.delivery.recorded_end) == ("active", None), (
        read.delivery)


def file_the_revision(provisioning_client: Any, storefront_admin_client: Any,
                      deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState,
                      ) -> tuple[Any, str]:
    """One event-delivery step sends the site's waiting report, then one
    servicing step, which reads the deal's lease at the site in any case: the
    site's end, a withdrawal no storefront command asked for, becomes the
    deal's recorded end, with cause ``termination``, and the storefront files
    the payee's ``delivery_end`` for it at once, its last filing, every one
    accepted, a case other than the earlier one. The storefront's read, and
    the revision's case."""
    assert_event_delivery_held(provisioning_client)
    deliver_site_events(provisioning_client)
    advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
    read = deal_driver.lifecycle_read(deal_state.negotiation_id)
    end = read.delivery.recorded_end
    assert end is not None and end.cause == "termination", read.delivery
    assert all(filing.outcome.status == "accepted" for filing in read.filings), read.filings
    last = read.filings[-1].outcome.filing if read.filings else None
    assert last is not None and last.case_ref != deal_state.earlier_case_ref, read.filings
    return read, str(last.case_ref)


class Revision07_SiteEndsTheLeaseUnheard:
    def test_v07_the_site_terminates_the_lease_and_its_report_waits(
        self, provisioning_client, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """At the instant ``RateDispute07`` left lane time, the site's operator
        terminates the deal's lease, its report held and the storefront
        hearing nothing (``terminate_the_lease_unheard``)."""
        require_state(deal_state, "delivery_end_at", "deal_lease", "negotiation_id",
                      "_teardown_gate_armed")
        terminate_the_lease_unheard(provisioning_client, storefront_admin_client, deal_driver,
                                    deal_state)
        deal_state.site_ended_at = deal_state.delivery_end_at
        log.info("[v07] The site terminated lease %s at %s, unheard by the storefront",
                 deal_state.deal_lease.lease_id, deal_state.site_ended_at)


class Revision08_SellerFailsLater:
    def test_v08_a_period_on_the_part_has_earned_two_periods(
        self, payments_config, lane_time, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """Lane time a period on, a minute into the third period, the instant
        of the seller's own end of the delivery, which has not heard of the
        site's: the payments double has earned two periods and holds them, the
        part running on, reserved through the Agreement's end."""
        require_state(deal_state, "site_ended_at", "reserved_through")
        instant = reach_lane_instant(lane_time, deal_state.site_ended_at + PERIOD_SECONDS,
                                     fixed_by_agreement=False)
        part = _the_part(payments_config, deal_state, deal_driver.rate_terms)
        assert (part["rate"]["periodsEarned"], int(part["held"])) == ("2", 2 * PERIOD_GROSS), part
        assert part.get("stop") is None, part
        deal_state.delivery_end_at = instant
        log.info("[v08] Transaction %s at %s: two periods held", deal_state.settlement_id, instant)


class Revision10_EarlierRulingApplied:
    def test_v10_the_sellers_filing_is_ruled_and_closed_a_period_on(
        self, payments_config, mediation_target, lane_time, lane_double_rules: LaneDoubleRules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState,
    ):
        """Lane time moves a period on, into the fourth period, which the part
        earns after the seller's end; then the seller's filing's ruling resumes
        and the double applies it at that instant — its stop, whose time has
        passed, a stop now followed by the reversal of that period — and closes
        the case, asserted through ``assert_payee_filing_ruled``. No servicing
        step runs while the ruling waits."""
        require_state(deal_state, "case_ref", "delivery_end_at", "reserved_through",
                      "_ruling_installed", "agreement", "negotiation_id")
        terms = deal_driver.rate_terms
        ruled_at = deal_state.delivery_end_at + PERIOD_SECONDS
        assert ruled_at < deal_state.reserved_through, (ruled_at, deal_state.reserved_through)
        reach_lane_instant(lane_time, ruled_at, fixed_by_agreement=False)
        part = _the_part(payments_config, deal_state, terms)
        assert (part["rate"]["periodsEarned"], part.get("stop")) == ("3", None), part
        view = lane_double_rules.resume(SELLER_FILING_RULE)
        assert view.waiting == 0, view
        assert _the_case(lane_double_rules, deal_state.settlement_id).state == "closed"
        record, snapshot = _producer_output(payments_config, mediation_target, deal_state)
        _assert_sellers_filing_ruled(record, snapshot, mediation_target, terms, deal_state)
        deal_state.earlier_case_ref = deal_state.case_ref
        # A penalty is taken at most once per Agreement.
        deal_state.revision_penalty = (0 if deal_state.penalty
                                       else premature_stop_penalty(deal_state.agreement))
        deal_state._earlier_ruled = True
        log.info("[v10] Case %s ruled at %s and closed: reversed %s", deal_state.case_ref,
                 ruled_at, [item["reversed"] for item in snapshot["parts"]])


class Revision08b_SurrenderRulingInstalled:
    def test_v08b_a_ruling_of_the_buyers_surrender_is_installed(
        self, lane_time, lane_double_rules: LaneDoubleRules, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """Lane time a minute after the site's end, the instant the buyer ends
        the deal, then a rule on the buyer's filing ruling it as the dispute
        authority documents a mechanical ruling of a payer's claim the payee
        concurs in: basis ``payee_signed``, the delivery end at the claimed
        end, and a ``stop`` there under the payer's own ``charged`` treatment
        with the payer's notice of none, closing the case. Nothing is stepped
        while it applies, so it is not gated."""
        require_state(deal_state, "site_ended_at", "settlement_id")
        instant = reach_lane_instant(
            lane_time, deal_state.site_ended_at + SURRENDER_AFTER_SITE_END_SECONDS,
            fixed_by_agreement=False)
        view = lane_double_rules.install("mediation", Rule(
            rule_id=UNHEARD_SURRENDER_RULE,
            match={"operation": "file", "transaction": deal_state.settlement_id,
                   "filer": "payer"},
            ruling=Ruling(basis="payee_signed", delivery_end=True, delivery_end_at=instant,
                          close=True, effects=[
                              {"kind": "stop", "part": deal_driver.rate_terms.rate_part,
                               "at": instant, "partialPeriod": "charged"},
                          ]),
        ))
        assert view.matched == 0, view
        deal_state.delivery_end_at = instant
        log.info("[v08b] Ruling %s of the buyer's surrender at %s installed",
                 UNHEARD_SURRENDER_RULE, instant)


class Revision09b_BuyerEndsUnheard:
    def test_v09b_the_buyers_end_is_acknowledged_and_its_case_ruled(
        self, purchase_cli, payments_config, mediation_target,
        lane_double_rules: LaneDoubleRules, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """The buyer's ``end --end-now-regardless``. Its stop lands at once,
        charging the started second period (``assert_payer_stop``). The
        storefront, which has not heard of the site's end, acknowledges the
        surrender at the lane instant in a signed receipt carrying its
        concurrence and records the buyer's surrender as the deal's end; the
        buyer files ``delivery_end(cause=payer)`` from that receipt, and the
        double rules the case at once: its stop, at the surrender, is answered
        with the payer's, so nothing is reversed, and the case closes
        (``assert_payer_surrender_ruled``)."""
        require_state(deal_state, "delivery_end_at", "site_ended_at", "purchase_run",
                      "negotiation_id", "settlement_id", "payer_account", "agreement")
        deal_state._deal_ending = True
        progress = surrender_by_the_buyers_end(purchase_cli, deal_driver, deal_state)
        assert (progress.payment.status, progress.delivery.status, progress.case.status) == (
            "accepted", "accepted", "accepted"), progress
        acknowledgement = progress.acknowledgement
        assert acknowledgement is not None, progress
        assert acknowledgement.receipt_at == deal_state.delivery_end_at, acknowledgement
        assert acknowledgement.selected_end.cause == "buyer_surrender", acknowledgement
        assert acknowledgement.signed_delivery_end_claim is not None, acknowledgement
        case = _the_case(lane_double_rules, deal_state.settlement_id)
        assert (case.state, case.filer) == ("closed", "payer"), case
        deal_state.case_ref = case.case_ref
        record, snapshot = _producer_output(payments_config, mediation_target, deal_state)
        assert_payer_stop(snapshot, payer=str(deal_state.payer_account),
                          period_price=PERIOD_GROSS, period_seconds=PERIOD_SECONDS)
        assert_payer_surrender_ruled(
            record, snapshot, case_ref=case.case_ref, payer=str(deal_state.payer_account),
            seller=deal_state.agreement["seller"], claimed_end=deal_state.delivery_end_at,
            authority=mediation_target.account,
            period_price=PERIOD_GROSS, period_seconds=PERIOD_SECONDS,
        )
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        end = read.delivery.recorded_end
        assert end is not None and (end.cause, end.ended_at) == (
            "buyer_surrender", deal_state.delivery_end_at), read.delivery
        assert read.filings == [], read.filings
        deal_state.buyer_end = progress.model_dump(mode="json")
        deal_state.earlier_case_ref = case.case_ref
        # The payee-signed ruling of the payer's claim took no penalty.
        deal_state.revision_penalty = premature_stop_penalty(deal_state.agreement)
        deal_state._earlier_ruled = True
        log.info("[v09b] The buyer surrendered Agreement %s at %s; case %s ruled and closed",
                 deal_state.negotiation_id, deal_state.delivery_end_at, case.case_ref)


class Revision11_RevisionRulingInstalled:
    def test_v11_a_gated_ruling_of_the_payees_revision_is_installed(
        self, lane_double_rules: LaneDoubleRules, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """The earlier case's rule removed, a rule on the payee's next filing,
        held at its gate, ruling it as the dispute authority's revision traces
        rule a payee's revision: basis ``payee_filed``, the delivery end at the
        site's end, which the revision will claim, a ``stop`` of the rate part
        there returning its period, and the Agreement's premature-stop penalty
        only where the earlier ruling took none — a seller's filing on the
        spot option took none, being under none, and a payee-signed ruling of
        the buyer's surrender takes none — closing the case
        (``payee-revision-after-payee-ruling``,
        ``payee-revision-after-payee-signed-ruling``). The ruling carries no
        reverse of its own: its stop, on a part an earlier stop ended, brings
        the reversal of what that stop settled beyond what a stop at the site's
        end keeps, net of the earlier ruling's."""
        require_state(deal_state, "_earlier_ruled", "site_ended_at", "agreement",
                      "settlement_id")
        if lane_double_rules.installed("mediation", SELLER_FILING_RULE):
            lane_double_rules.delete("mediation", SELLER_FILING_RULE)
        owed = deal_state.revision_penalty or 0
        effects: list[dict[str, Any]] = [
            {"kind": "stop", "part": deal_driver.rate_terms.rate_part,
             "at": deal_state.site_ended_at, "partialPeriod": "returned"},
        ]
        if owed:
            effects.append({"kind": "penalty", "amount": str(owed)})
        view = lane_double_rules.install("mediation", Rule(
            rule_id=REVISION_RULE,
            match={"operation": "file", "transaction": deal_state.settlement_id,
                   "filer": "payee"},
            ruling=Ruling(basis="payee_filed", delivery_end=True,
                          delivery_end_at=deal_state.site_ended_at, close=True, effects=effects),
            pause_before_effects=True,
        ))
        assert (view.matched, view.waiting) == (0, 0), view
        deal_state._revision_installed = True
        log.info("[v11] Gated ruling %s of the payee's revision at %s installed: penalty %s",
                 REVISION_RULE, deal_state.site_ended_at, owed)


class Revision12_StorefrontFilesTheRevision:
    def test_v12_the_site_report_and_a_servicing_step_file_the_revision(
        self, provisioning_client, storefront_admin_client, payments_config,
        lane_double_rules: LaneDoubleRules, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """The site's report and a servicing step file the payee's
        ``delivery_end`` for the site's end, at an instant earlier than the end
        the storefront recorded, as a case of its own (``file_the_revision``);
        ``Revision14`` holds its claim to name no earlier case and its
        extension to be its own. The mediation double accepts it, the rate part
        held by one open extension, and its ruling waits at the gate; the
        earlier case stays closed. The storefront sent payments nothing."""
        require_state(deal_state, "_revision_installed", "site_ended_at", "earlier_case_ref",
                      "negotiation_id", "settlement_id", "payer_account")
        read, filed = file_the_revision(provisioning_client, storefront_admin_client, deal_driver,
                                        deal_state)
        end = read.delivery.recorded_end
        assert end.ended_at == deal_state.site_ended_at, read.delivery
        cases = lane_double_rules.controls["mediation"].cases(deal_state.settlement_id).cases
        assert [(case.case_ref, case.state) for case in cases][:1] == [
            (deal_state.earlier_case_ref, "closed")], cases
        assert len(cases) == 2 and (cases[1].state, cases[1].filer) == (
            "applying", "payee"), cases
        revision = cases[1].case_ref
        view = lane_double_rules.view("mediation", REVISION_RULE)
        assert (view.matched, view.waiting) == (1, 1), view
        assert filed == revision, read.filings
        snapshot = transaction_snapshot(payments_config, deal_state.payer_account,
                                        deal_state.settlement_id)
        part = snapshot["parts"][deal_driver.rate_terms.rate_part]
        assert len(part["extensions"]) == 1, part
        seller = str(payment_setting("SELLER_ACCOUNT"))
        sent = [entry["event"]["kind"] for entry in snapshot["events"]
                if entry.get("account") == seller]
        assert sent == ["start"], snapshot["events"]
        deal_state.case_ref = revision
        deal_state._revision_filed = True
        log.info("[v12] Recorded end %s at %s; revision %s filed, its ruling waits",
                 end.cause, end.ended_at, revision)


class Revision13_RevisionListedOpen:
    def test_v13_while_the_revision_waits_the_deal_is_listed_on_its_open_case(
        self, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """One more servicing step while the ruling waits: the storefront's
        saved read of the authority now holds the revision open, and the
        seller's list, read as the administrator through the typed seller
        client, shows the deal ``ending`` on that open case, never repair
        required nor an unanswered filing; nothing more is filed."""
        require_state(deal_state, "_revision_filed", "case_ref", "negotiation_id")
        filings = len(deal_driver.lifecycle_read(deal_state.negotiation_id).filings)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        deal = seller_deal(storefront_admin_client, deal_state.negotiation_id)
        assert deal.state == "ending" and "case_open" in deal.ending, deal
        assert "filing_unanswered" not in deal.ending, deal
        assert deal.open_cases == [deal_state.case_ref], deal
        assert len(deal_driver.lifecycle_read(deal_state.negotiation_id).filings) == filings
        log.info("[v13] Agreement %s listed %s while revision %s waits",
                 deal_state.negotiation_id, deal.ending, deal_state.case_ref)


class Revision14_RevisionRuled:
    def test_v14_the_revision_is_ruled_net_of_the_earlier_ruling(
        self, payments_config, mediation_target, lane_double_rules: LaneDoubleRules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState,
    ):
        """The revision's ruling resumes. Its stop, at the site's end, is
        answered with the stop the part already holds, so payments records none
        of the revision's own; what that stop settled beyond what a stop at the
        site's end keeps, net of what the earlier ruling returned, is reversed
        to the payer; any penalty owed takes what the part then holds; the
        revision's extension is lifted and the case closed. The authority's
        record and the payments snapshot are asserted through
        ``assert_payee_revision_ruled``. No servicing step runs
        while the ruling waits."""
        require_state(deal_state, "_revision_filed", "case_ref", "earlier_case_ref",
                      "site_ended_at", "agreement", "negotiation_id")
        view = lane_double_rules.resume(REVISION_RULE)
        assert view.waiting == 0, view
        cases = lane_double_rules.controls["mediation"].cases(deal_state.settlement_id).cases
        assert [case.state for case in cases] == ["closed", "closed"], cases
        record, snapshot = _producer_output(payments_config, mediation_target, deal_state)
        assert_payee_revision_ruled(
            record, snapshot, case_ref=deal_state.case_ref,
            earlier_case_ref=deal_state.earlier_case_ref,
            payee=str(payment_setting("SELLER_ACCOUNT")), claimed_end=deal_state.site_ended_at,
            authority=mediation_target.account,
            penalty=premature_stop_penalty(deal_state.agreement),
            period_price=PERIOD_GROSS, period_seconds=PERIOD_SECONDS,
            part=deal_driver.rate_terms.rate_part,
        )
        deal_state.delivery_end_at = deal_state.site_ended_at
        deal_state._ruling_applied = True
        log.info("[v14] Revision %s ruled: reversed %s, held %s, case closed",
                 deal_state.case_ref, [item["reversed"] for item in snapshot["parts"]],
                 [item["held"] for item in snapshot["parts"]])


class Revision15_StorefrontRecordsTheRevision:
    def test_v15_the_storefront_records_the_revisions_end_with_no_further_filing(
        self, provisioning_client, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: RateDisputeState,
    ):
        """One servicing step reads the revision's ruling: the deal's recorded
        end is at the site's end, classified as the ruling's, and nothing more
        is filed, the earlier filing's and the revision's both accepted, or the
        revision's alone where the buyer filed the earlier case. The site's own
        end left the lease releasing, which one convergence advance dispatches
        (``begin_teardown``); the teardown proves the release apart from the
        case."""
        require_state(deal_state, "_ruling_applied", "site_ended_at", "negotiation_id",
                      "deal_lease", "reserved_resource_id")
        assert_lease_watchdog_held(provisioning_client)
        before = len(deal_driver.lifecycle_read(deal_state.negotiation_id).filings)
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        end = read.delivery.recorded_end
        assert end is not None and (end.cause, end.ended_at) == (
            "ruling", deal_state.site_ended_at), read.delivery
        assert len(read.filings) == before, read.filings
        assert all(filing.outcome.status == "accepted" for filing in read.filings), read.filings
        deal_state.teardown_fulfillment_id = begin_teardown(
            provisioning_client, storefront_admin_client, deal_driver, deal_state)
        deal_state._deal_ended = True
        log.info("[v15] Agreement %s's revised end recorded at %s; fulfillment %s tearing down",
                 deal_state.negotiation_id, end.ended_at, deal_state.teardown_fulfillment_id)


class Revision16_DealEnded:
    def test_v16_the_sellers_list_shows_the_deal_ended_with_both_cases_closed(
        self, storefront_admin_client, lane_double_rules: LaneDoubleRules,
        deal_driver: RecurringPurchaseDriver, deal_state: RateDisputeState,
    ):
        """With both cases closed and the release proven, the seller's list
        shows the deal ``ended`` with no open case or extension; the mediation
        double holds the earlier case and the revision on the transaction, in
        that order, and no other (``_deal_listed_ended``)."""
        require_state(deal_state, "negotiation_id", "case_ref", "earlier_case_ref",
                      "_payer_charged", "_teardown_job_completed")
        deal = _deal_listed_ended(storefront_admin_client, lane_double_rules, deal_driver,
                                  deal_state, [deal_state.earlier_case_ref, deal_state.case_ref])
        log.info("[v16] The seller's list shows Agreement %s ended, cases %s and %s closed",
                 deal.negotiation_id, deal_state.earlier_case_ref, deal_state.case_ref)
