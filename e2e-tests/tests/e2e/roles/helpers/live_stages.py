"""The live verification scenarios' own stages and prerequisites, shared across
the compute domains: each live module subclasses the stages, and each domain's
live conftest re-exports the prerequisite fixtures beside its own purchase
driver and listing wiring.

A live module runs its lane twin's shared stages against the run's external
payments target, on wall time, until the input its lane twin gave the payments
double; it then gives the live payments authority the same input, through the
same client code (``end_by_the_buyers_stop``, ``submit_the_sellers_notice``),
reads the authority's signed transaction snapshot until the output appears,
bounded (``lane_time.poll_until``), and asserts on it through the lane twin's
shared assertion (``producer_assertions.py``). No stage runs after that
assertion: the storefront's handling of the output is the lane twin's
evidence.

A stage identifies the deal's parts as the lanes' shared stages do, by the
deal's ``RateTerms`` (``live_rate_part``): the rate part at its ``rate_part``,
after a setup ``once`` part where the option prices one, and a snapshot holding
exactly ``rate_part + 1`` parts, the rate part carrying ``rate`` and a setup
part grossing the option's setup amount. A missing, extra or wrong-kind part
fails the stage's assertion, so the same stages serve one-part and two-part
deals.

Where the lane twin moves lane time or calls a double's control, the live
stage takes the input as the producer sees it: the instant a stop or a funded
boundary falls at is read from the authority's own record and reached by
waiting for it, bounded (``LaneTime.reach``, ``recorded_by_authority``); the
buyer's stop waits, as its twin's lane time moves, until a minute after the
Agreement's start, an instant the scenario's own data fixes; the
part is reserved ahead by the authority's own scheduler; the payer's balance is
the one the topology funded, which funds running out reads and, when it
differs from its requirement, is a blocked skip naming it.

The setup modules buy the setup-priced on-demand option their rows price
(``live_rate_terms``), whose mandate holds the setup charge as a once part
before the rate part. A buyer's stop on that option is followed by a read of
the setup part, kept for the seller as the setup baseline's lane row holds it
(``LiveSetupBaseline``). The undelivered deal's create job stays at its gate past
the delivery deadline, which the module waits out before one servicing step
files the storefront's ``delivery_end`` as the payee, never delivered
(``LiveUndelivered08``); the setup charge alone is held a minute into the first
period, when the storefront files as the payee as the seller's filing does
(``LiveSetupAlone08``).

The buyer's stop during a spot notice sends the buyer's stop while the
seller's notice is pending (``LiveNoticeBuyerStop08``) and reads the snapshot
once the notice's recorded instant has been reached (``LiveNoticeBuyerStop09``).
The late start, its fulfillment's convergence held as every module's is, waits
past the Agreement's start before the convergence stage lets the activation
through (``LiveLateStart08``), by the least lateness that leaves the
Agreement's end inside a period of the late part (``late_start_offset``).

A dispute module runs its lane twin's shared stages the same way, waits on wall
time until the payments authority holds the part's first period's earnings
(``LiveDispute07``), or, for the setup modules, until the instant their filing
is made at, and files as its lane twin does, through the same client code
(``rate_dispute_stages.py``'s functions, or for the undelivered deal one
servicing step, as ``rate_servicing_stages.NonDelivery08`` files): the
storefront's own filing as the payee, or the buyer's filing and the
storefront's contest. Whether the end a filing claims has come is the hosted
authority's to judge, on its own clock, so a stage that files an end just
passed sends the same filing again while its outcome is pending
(``sent_until_answered``), and needs no order between any two clocks. It then
polls the hosted dispute authority's signed
record, read as the buyer through the mediation kit's public client, until the
case is closed, bounded (``live_verification.await_case_closed``), and asserts
on the record and the payments snapshot through the lane twin's shared dispute
assertion. The ruling is the authority's own, under the rule system the deal
names: a mechanical ruling of the payee's filing, which it documents, or, for a
contested case, its ``contested-payer-end`` adjudicator's. No stage calls an
operator endpoint; a contested case left unruled leaves its ruling unproven,
naming the requirement, and one ruled on another basis or by another
adjudicator fails; a storefront holding no dispute credential, which its
refusal of the seller's filing or its lifecycle read before the contest or
after the undelivered deal's servicing step shows, leaves what needs it
unproven the same way.

Each dispute module declares, as ``RULE_SYSTEM_NEED``, what it needs of the
rule system its deal names. Before its holds and purchase, its ``rule_system``
fixture reads the one the buyer's registry recommends for the run's dispute
authority, and that authority's description through the mediation kit's public
client: a registry naming none, a name the authority does not hold, a rule
system without what the module needs, or a description the vendored contract's
schema refuses is the topology's unmet requirement, a blocked skip naming it
(``rule_system_unmet``), so the module's observations are unproven. Once the
deal is bought and before anything is filed, an Agreement naming another rule
system, or none, fails them (``_require_the_recommended_adjudication``).

The revision module extends the seller's filing on a spot deal, as its lane
twin, ``e2e_vm_rate_dispute``'s earlier evidence after a filed end, does. Once
the first period's earnings are held, with event delivery and the storefront's
loops held, the site's operator terminates the lease and its report waits
(``LiveRevision07``); once the payments authority holds the second period's
earnings (``LiveRevision08``) the storefront files as the payee
(``LiveRevision09``), the authority rules that filing mechanically and it is
asserted as the seller's filing is (``LiveRevision10``). One event-delivery
step and one servicing step then record the site's earlier end and file the
payee's revision of the closed case (``LiveRevision11``), and the authority's
ruling of it is held to the lane twin's revision assertion
(``producer_assertions.assert_payee_revision_ruled``, ``LiveRevision12``). The
site's end is the storefront's record of it, read after that step, which falls
inside the part's second period, so the revision returns the period earned
between the two ends.

The site's end before the buyer's case runs the same revision after the buyer's
surrender rather than the seller's filing, on an on-demand deal. Once the first
period's earnings are held, the site terminates the lease unheard and its
signed report, verified against the site's pinned identity, states the instant
(``LiveSiteEnd08``); a minute after that instant, reached by waiting for it,
the buyer's ``market end --end-now-regardless`` surrenders, the storefront
acknowledging it inside the second period and before the Agreement's end
(``LiveSiteEnd09``), and the authority's mechanical ruling of the
payee-signed claim is held to ``assert_payer_surrender_ruled``
(``LiveSiteEnd10``). The site's report and a servicing step then file the
payee's revision at the site's end (``LiveSiteEnd11``), whose ruling, taking the
Agreement's premature-stop penalty, is held to ``assert_payee_revision_ruled``
(``LiveSiteEnd12``).

The contested case carrying both parties' evidence runs the buyer in the
harness's process, its watchdog's probe and waits programmed
(``in_process_buyer.py``): released from available, its read ``monitored`` on a
probe made meanwhile (``LiveWatchdog01``), again a minute into the first period
(``LiveWatchdog02``); then the probe stops answering, twice: first as the stage
releases the watchdog, then no earlier than the Agreement's start plus two
minutes, at most a minute after the first; and the watchdog's payer stop lands
inside the first period (``LiveContestedEvidence08``). The buyer files at its
first failed probe carrying the observation and the payments authority's signed
snapshot of its stop (``LiveContestedEvidence09``), the storefront contests
with its record of the deal's availability (``LiveContestedEvidence10``), the
record is held to both evidence classes (``LiveContestedEvidence11``), and the
adjudicator's ruling of the payer-stopped part, a delivery end and a reverse
with no stop, to ``assert_payer_stopped_case_ruled``
(``LiveContestedEvidence12``), unproven naming the requirement where the case
is left unruled.

The case over a paid-out part waits after the buyer's stop for the part's
release, the instant the payments authority's snapshot states, and polls until
the part has paid out (``LivePaidOut08``); the buyer's filing over it is
dismissed with nothing held (``LivePaidOut09``). A stopped part is released
the Agreement's dispute window after its stop, a window at least the
authority's advertised minimum filing window plus the delivery deadline, so
before its
holds the module reads that advertisement (``short_filing_window``): one a run
cannot wait out within its term is the topology's unmet requirement, a blocked
skip naming it (``filing_window_requirement_unmet``).
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence, TypeVar

import injected_time
import pytest
from compute_provisioning_contracts import LeaseEndedEvent, SignedLeaseEndedReport
from jsonschema.exceptions import ValidationError as SchemaValidationError
from market_arkhai_mediation.client import MediationProtocolError
from market_arkhai_mediation.rule_systems import RuleSystem, rule_system_taken
from market_arkhai_payments import ArkhaiPaymentsConfig
from market_deal_lifecycle.terms import DisputeAuthority
from market_deal_lifecycle_buyer import FileEvidenceStore
from market_deal_lifecycle_contracts.models import LifecycleOutcome, LifecycleRead

from tests.e2e.roles.helpers import live_verification
from tests.e2e.roles.helpers.compute_deal import advance_storefront, assert_storefront_loops_held
from tests.e2e.roles.helpers.domain_deal import require_state
from tests.e2e.roles.helpers.lane_time import poll_until
from tests.e2e.roles.helpers.live_verification import (
    POLL_INTERVAL,
    LiveSettings,
    Provenance,
    await_case_closed,
)
from tests.e2e.roles.helpers.mediation import (
    CONTESTED_PAYER_END,
    MediationTarget,
    RecommendedAuthority,
    adjudicator_of,
    describe_authority,
    file_as_buyer,
    live_mediation,
    named_rule_system,
    pinned_authority_difference,
    read_record,
    recommended_authority,
)
from tests.e2e.roles.helpers.payments import dispute_window_seconds, live_payments, payment_setting
from tests.e2e.roles.helpers.producer_assertions import (
    assert_contested_case_ruled,
    assert_contested_evidence,
    assert_funds_exhausted,
    assert_non_delivery_ruled,
    assert_paid_out_case_dismissed,
    assert_payee_filing_ruled,
    assert_payee_revision_ruled,
    assert_payee_stop,
    assert_payee_stop_pending,
    assert_payer_stop,
    assert_payer_stopped_case_ruled,
    assert_payer_surrender_ruled,
    assert_setup_charge_kept,
    assert_term_end,
    contest_count,
    contested_available_at,
)
from tests.e2e.roles.helpers.rate_dispute_stages import (
    SECOND_PROBE_AFTER_SECONDS,
    SURRENDER_AFTER_SITE_END_SECONDS,
    RateDisputeState,
    contest_as_respondent,
    contest_over_the_payers_end,
    end_delivery_as_a_failure,
    file_the_revision,
    filed_as_payee,
    kept_observation,
    observation_and_stop_evidence,
    surrender_by_the_buyers_end,
    terminate_the_lease_unheard,
    the_held_case,
)
from tests.e2e.roles.helpers.rate_servicing_stages import (
    FUNDED_PERIODS,
    delivery_allowance,
    lease_unavailable,
    premature_stop_penalty,
    submit_the_sellers_notice,
)
from tests.e2e.roles.helpers.rate_watchdog_stages import (
    enter_the_watchdog_from_available,
    watchdog_view,
)
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    ASSET,
    DELIVERY_RECOVERY,
    STOP_INTO_PERIOD_SECONDS,
    RateTerms,
    RecurringPurchaseDriver,
    end_by_the_buyers_stop,
    payer_available,
    reach_lane_instant,
    transaction_snapshot,
)
from tests.helpers.provisioning import lease_view, service_status

log = logging.getLogger(__name__)

T = TypeVar("T")


#: The observations the live dispute modules make: the seller's filing, ruled
#: as the dispute authority documents a mechanical ruling; and the buyer's
#: contested case in three, its filing, the storefront's contest of it, and its
#: adjudicator's ruling, which stays unproven alone when none is made.
SELLERS_FILING = "the seller's filing"
BUYERS_FILING = "the buyer's filing"
STOREFRONTS_CONTEST = "the storefront's contest"
ADJUDICATORS_RULING = "the adjudicator's ruling"
#: The repair reason the storefront's seller lifecycle refuses a filing with
#: when it holds no dispute credential for the Agreement's authority, and
#: reports as the deal's authority outcome on every lifecycle read of it.
MISSING_CREDENTIAL_REPAIR = "repair required: Agreement authority credential is missing"
#: What a topology lacks when the storefront holds no dispute credential.
CREDENTIAL_REQUIREMENT = (
    "the storefront holds no dispute credential for the Agreement's dispute authority, which "
    "the topology provides (e2e-tests/README.md, \"Live verification\")"
)
#: What a topology lacks when no ruling of a contested case appears.
ADJUDICATION_REQUIREMENT = (
    f"its adjudicator {CONTESTED_PAYER_END} left it unruled: a buyer's contested case needs that "
    "adjudicator to rule it once the storefront has answered, as it does in the authority's test "
    "and mock modes (e2e-tests/README.md, \"Live verification\")"
)
#: The observation the revision module makes: the payee's revision of a closed
#: case, ruled mechanically and netted against it.
REVISION = "the payee's revision"
#: The observations the contested evidence module makes: both parties'
#: evidence on the case's record, and its adjudicator's ruling of a part its
#: payer stopped, which stays unproven alone when none is made.
CONTESTED_EVIDENCE = "both parties' evidence in a contested case"
PAYER_STOPPED_RULING = "the adjudicator's ruling on a payer-stopped part"
#: What a topology lacks when the rule system the buyer's registry recommends
#: is none its dispute authority holds.
RULE_SYSTEM_REQUIREMENT = (
    "the buyer's registry does not recommend the run's dispute authority with a rule system "
    "that authority holds (e2e-tests/README.md, \"Live verification\")"
)
#: What a topology lacks when a stopped part's release falls past what a run
#: waits for.
FILING_WINDOW_REQUIREMENT = (
    "the dispute authority's advertised minimum filing window, beside the delivery deadline, "
    "puts a stopped part's release past the run's term: the paid-out case needs an authority "
    "advertising a short one (e2e-tests/README.md, \"Live verification\")"
)

#: A site's lease-ended report verified for a reservation, as each domain's
#: live conftest supplies it (``verify_site_report``): the report's signature
#: by the site's pinned identity and its binding to the reservation and the
#: domain's site checked, and its event returned; a report failing either
#: raises.
SiteReportVerifier = Callable[[SignedLeaseEndedReport, str], LeaseEndedEvent]


@dataclass
class LiveRateState(RateDisputeState):
    """What a live module's stages hand each other, beside a rate row's and,
    for a module filing a case, a rate-dispute row's."""

    #: The run's live-evidence label and provenance are logged.
    _live_labelled: bool = False
    #: The payments authority holds the part's first period's earnings.
    _first_period_held: bool = False
    #: The end of the rate part's first period, the start the payments
    #: authority recorded plus one period.
    first_period_end: Optional[int] = None
    #: The storefront contested the buyer's case on the record.
    _case_contested: bool = False
    #: The end of the rate part's second period, the start the payments
    #: authority recorded plus two periods, before which the site ends the
    #: lease.
    second_period_end: Optional[int] = None
    #: The payments authority holds the part's second period's earnings.
    _second_period_held: bool = False
    #: Where the buyer's stop during a seller's notice took effect.
    buyer_stopped_at: Optional[int] = None
    #: The instant past the Agreement's start the late-start module waits for
    #: before it lets the activation through, the lateness counted from it.
    late_start_at: Optional[int] = None
    #: The term end's stop is held to its assertion.
    _term_ended: bool = False
    #: The deal reached the state its lane twin files in: the first
    #: period's earnings held, or the setup charge alone held.
    _ready_to_file: bool = False
    #: Nothing was delivered at the Agreement's start.
    _undelivered_at_start: bool = False


def _advertisement(describe: Callable[[], Mapping[str, Any]],
                   requirement: str) -> tuple[Mapping[str, Any] | None, str | None]:
    """The dispute authority's description, which ``describe`` reads, or why
    it leaves ``requirement`` unmet: a description the vendored contract's
    schema refuses, which the client raises as its protocol error from the
    schema's own. Any other failure of the read is the authority's, and
    raised: a body that is no JSON, a description naming another authority
    than the one asked or a default rule system it does not list, an error
    answer, or none."""
    try:
        return describe(), None
    except MediationProtocolError as refused:
        if not isinstance(refused.__cause__, SchemaValidationError):
            raise
        return None, (f"{requirement}; the vendored contract refuses its description: "
                      f"{refused.__cause__.message}")


@dataclass(frozen=True)
class RuleSystemNeed:
    """What a module that files needs of the rule system its deal names:
    ``met`` says whether one meets it, and ``requirement`` what a topology
    lacks when it does not, as a blocked skip names it."""

    requirement: str
    met: Callable[[RuleSystem], bool]


def _takes_delivery_end(taken: RuleSystem) -> bool:
    """A claim of a type its rule system does not accept goes to the
    authority's default, whatever the chain holds."""
    return "delivery_end" in taken.accepted_dispute_types


def _delivery_end_rules(taken: RuleSystem) -> Mapping[str, Any] | None:
    """The rule system's mechanical rules for a ``delivery_end``, or None where
    it rules none mechanically."""
    if not _takes_delivery_end(taken):
        return None
    rules: Mapping[str, Any] | None = (taken.mechanical_rules or {}).get("delivery_end")
    return rules


#: The authority dismisses the case before any chain sees it, so the module
#: needs only that the rule system is held.
RULE_SYSTEM_HELD = RuleSystemNeed(
    "the dispute authority does not show that it holds the recommended rule system "
    "(e2e-tests/README.md, \"Live verification\")",
    lambda taken: True)
MECHANICAL_RULES = RuleSystemNeed(
    "the recommended rule system does not rule a payee's delivery_end mechanically "
    "(e2e-tests/README.md, \"Live verification\")",
    lambda taken: _delivery_end_rules(taken) is not None)
MECHANICAL_REVISIONS = RuleSystemNeed(
    "the recommended rule system does not rule a payee's revisions mechanically: its "
    "delivery_end rules name no revisions (e2e-tests/README.md, \"Live verification\")",
    lambda taken: "revisions" in (_delivery_end_rules(taken) or {}))
CONTESTED_RULINGS = RuleSystemNeed(
    f"the recommended rule system has no adjudicator {CONTESTED_PAYER_END} to rule a buyer's "
    "contested delivery_end (e2e-tests/README.md, \"Live verification\")",
    lambda taken: _takes_delivery_end(taken)
    and adjudicator_of(taken, CONTESTED_PAYER_END) is not None)


def rule_system_unmet(name: str | None, describe: Callable[[], Mapping[str, Any]],
                      need: RuleSystemNeed) -> str | None:
    """Why the rule system ``name``, which the buyer's registry recommends, of
    the dispute authority ``describe`` reads leaves ``need`` unmet, or None when
    the authority holds it with what the module needs.

    A registry naming none, a name the authority does not hold, whose cases
    would take its default, and a description the vendored contract's schema
    refuses are each the topology's unmet requirement; any other failure of
    the read is raised (``_advertisement``)."""
    if name is None:
        return f"{RULE_SYSTEM_REQUIREMENT}; it names none"
    description, refused = _advertisement(describe, need.requirement)
    if description is None:
        return refused
    taken = rule_system_taken(description, name)
    if taken.id != name:
        held = ", ".join(entry["id"] for entry in description["rule_systems"])
        return f"{RULE_SYSTEM_REQUIREMENT}; it names {name}, and the authority holds {held}"
    return None if need.met(taken) else f"{need.requirement}; it is {name}"


def filing_window_requirement_unmet(describe: Callable[[], Mapping[str, Any]], *,
                                    delivery_deadline_seconds: int,
                                    term_seconds: int) -> str | None:
    """Why the dispute authority's advertisement, which ``describe`` reads,
    leaves the case over a paid-out part unproven, or None when a run can
    wait for a stopped part to pay out.

    A part pays out at its ``releaseAt``, its stop plus the Agreement's
    dispute window, which the market holds to at least the advertised
    ``minimum_dispute_window_seconds`` plus the option's delivery deadline;
    a run waits for an instant of the deal at most its term
    (``LiveSettings.reach_bound``), so a shortest window longer than
    ``term_seconds`` is the topology's unmet requirement. A description the
    vendored contract's schema refuses is too; any other failure of the read
    is raised (``_advertisement``)."""
    description, refused = _advertisement(describe, FILING_WINDOW_REQUIREMENT)
    if description is None:
        return refused
    minimum = int(description["minimum_dispute_window_seconds"])
    shortest = minimum + delivery_deadline_seconds
    if shortest <= term_seconds:
        return None
    return (f"{FILING_WINDOW_REQUIREMENT}; it advertises {minimum} seconds, which with the "
            f"{delivery_deadline_seconds}-second delivery deadline is {shortest}, longer than the "
            f"{term_seconds}-second term")


def dispute_window_past_the_term(window_seconds: int, term_seconds: int) -> str | None:
    """Why a run's own dispute window, ``PAYMENTS.DISPUTE_WINDOW_SECONDS``,
    fails the paid-out case, or None when it does not: the Agreement takes
    that window, so a stopped part pays out that long after its stop, and a
    window longer than the run's term, ``LIVE.MAXIMUM_TERM_SECONDS``, is
    past what the run waits for an instant of the deal. It is checked once
    ``filing_window_requirement_unmet`` finds the authority's advertised
    minimum, beside the delivery deadline, inside the term, so the authority
    admits a window that fits and the failure is the run's setting, not the
    topology's requirement; the message names both settings."""
    if window_seconds <= term_seconds:
        return None
    return (f"PAYMENTS.DISPUTE_WINDOW_SECONDS is {window_seconds}, longer than "
            f"LIVE.MAXIMUM_TERM_SECONDS, {term_seconds}, within which the paid-out case waits "
            "for the stopped part's release; the authority's advertised minimum filing window "
            "admits a shorter one")


def storefront_credential_missing(read: LifecycleRead) -> bool:
    """Whether the storefront's lifecycle read of a deal reports that it holds
    no dispute credential for the Agreement's authority: the deal's authority
    outcome refused with ``MISSING_CREDENTIAL_REPAIR``, which the storefront's
    seller lifecycle reports on every read of such a deal, before anything is
    filed."""
    outcome = read.authority.outcome
    return outcome.status == "rejected" and outcome.reason == MISSING_CREDENTIAL_REPAIR


def parts_differ(snapshot: Mapping[str, Any], terms: RateTerms) -> str | None:
    """How the snapshot's parts differ from the deal's, or None when they are
    the deal's: ``terms.rate_part + 1`` of them, the rate part at
    ``terms.rate_part`` carrying ``rate``, and, where ``terms`` prices a setup
    charge, the setup ``once`` part before it, carrying no ``rate`` and grossing
    that charge."""
    parts = snapshot["parts"]
    if len(parts) != terms.rate_part + 1:
        return f"the snapshot holds {len(parts)} parts, and the deal {terms.rate_part + 1}: {parts}"
    part = parts[terms.rate_part]
    if "rate" not in part:
        return f"part {terms.rate_part} is no rate part: {part}"
    if terms.setup_amount is not None:
        setup = parts[0]
        if "rate" in setup or int(setup["gross"]) != terms.setup_amount:
            return f"part 0 is no setup part grossing {terms.setup_amount}: {setup}"
    return None


def live_rate_part(snapshot: Mapping[str, Any], terms: RateTerms) -> Mapping[str, Any]:
    """The snapshot's rate part, once its parts are checked to be the deal's
    (``parts_differ``); a missing, extra or wrong-kind part fails the
    assertion."""
    difference = parts_differ(snapshot, terms)
    assert difference is None, difference
    return snapshot["parts"][terms.rate_part]


def until_or_other_parts(terms: RateTerms,
                         until: Callable[[Mapping[str, Any]], bool],
                         ) -> Callable[[Mapping[str, Any]], bool]:
    """A poll's condition: ``until`` holds of a read, or the read's parts
    differ from the deal's, which ends the poll at once so ``live_rate_part``
    fails it rather than ``until`` reading a part that is not there."""
    return lambda read: parts_differ(read, terms) is not None or until(read)


def _stopped(snapshot: Mapping[str, Any], terms: RateTerms) -> bool:
    return "stop" in snapshot["parts"][terms.rate_part]


def _periods_earned(snapshot: Mapping[str, Any], terms: RateTerms) -> int:
    return int(snapshot["parts"][terms.rate_part].get("rate", {}).get("periodsEarned", 0))


def _held(snapshot: Mapping[str, Any], terms: RateTerms) -> int:
    return int(snapshot["parts"][terms.rate_part]["held"])


def _funded_through(snapshot: Mapping[str, Any], terms: RateTerms) -> int:
    """The transaction's funded boundary: its rate part's ``reservedThrough``.
    The snapshot's ``fundedThrough`` is the earliest boundary of its parts
    still running, so equal to it while the part runs and absent once it has
    stopped; the part's own reservation is reported either way."""
    through = snapshot["parts"][terms.rate_part].get("rate", {}).get("reservedThrough")
    assert through is not None, f"the rate part reports no reservation: {snapshot['parts']}"
    return int(through)


def _the_snapshot(payments_config: Any, deal_state: LiveRateState,
                  terms: RateTerms) -> dict[str, Any]:
    """The transaction's snapshot, read once with the payer's token, its parts
    checked to be the deal's (``live_rate_part``)."""
    snapshot = transaction_snapshot(payments_config, deal_state.payer_account,
                                    deal_state.settlement_id)
    live_rate_part(snapshot, terms)
    return snapshot


def _poll_snapshot(payments_config: Any, deal_state: LiveRateState, settings: LiveSettings,
                   terms: RateTerms, until: Any, what: str, *,
                   bound: timedelta | None = None) -> dict[str, Any]:
    """The transaction's snapshot, read with the payer's token until ``until``
    holds of it, within ``bound``, the run's polling bound unless given; its
    parts checked to be the deal's on every read (``until_or_other_parts``,
    ``live_rate_part``)."""
    snapshot: dict[str, Any] = poll_until(
        lambda: transaction_snapshot(payments_config, deal_state.payer_account,
                                     deal_state.settlement_id),
        until_or_other_parts(terms, until),
        bound=settings.poll_bound if bound is None else bound, interval=POLL_INTERVAL,
        what=f"{what} of transaction {deal_state.settlement_id}",
    )
    live_rate_part(snapshot, terms)
    return snapshot


# ===========================================================================
# The prerequisites, which each domain's live conftest re-exports
# ===========================================================================
#
# A module takes its prerequisites first among its fixtures —
# ``payments_config``, for a module filing a case ``mediation_target`` and
# ``rule_system``, for the paid-out case ``short_filing_window``,
# ``live_provenance``, ``mock_provisioning``, and the payer its deal pays from,
# ``funded_buyer`` or, for funds running out, ``funded_rate_payer`` — so a
# topology that does not meet a requirement is a blocked skip naming it, and a
# run missing a setting it owes fails naming the setting, before the module's
# holds and anything it buys.

@pytest.fixture(scope="module")
def payments_config() -> ArkhaiPaymentsConfig:
    """The run's external payments target in test mode, or a blocked skip
    naming why there is none to give live evidence: none, a lane's own
    double, or a target the run states is in live mode, which the topology
    requirements exclude."""
    config = live_payments()
    if config.livemode:
        pytest.skip("blocked: a live verification scenario runs against Arkhai payments in "
                    "test mode, and the run states PAYMENTS.LIVEMODE true")
    assert payment_setting("SELLER_ACCOUNT"), (
        "PAYMENTS.SELLER_ACCOUNT is required for the seller's option")
    return config


@pytest.fixture(scope="module")
def mediation_target() -> MediationTarget:
    """The run's hosted dispute authority, for a module that files a case: a
    blocked skip when the run names none, an unready one, or a lane's own
    double; a failure naming a setting the run owes."""
    return live_mediation()


def _recommendation(mediation_target: MediationTarget,
                    registry_client: Any) -> RecommendedAuthority:
    """The buyer's registry's recommendation of the dispute authority with the
    run's target's identity, as the bought Agreement will pin it. A registry
    recommending no such authority is the topology's unmet requirement, a
    blocked skip naming it."""
    recommendations = registry_client.read_descriptor_sync().recommended_dispute_authorities
    recommended = recommended_authority(mediation_target, recommendations or [])
    if recommended is None:
        pytest.skip(f"blocked: the buyer's registry recommends no dispute authority with the "
                    f"run's target's identity, {mediation_target.service_url} "
                    f"{mediation_target.account} (e2e-tests/README.md, \"Live verification\")")
    return recommended


def recommended_rule_system(
    mediation_target: MediationTarget, registry_client: Any, need: RuleSystemNeed, *,
    describe: Callable[[MediationTarget, DisputeAuthority], Mapping[str, Any]] = describe_authority,
) -> str:
    """The rule system the buyer's registry recommends for the run's dispute
    authority, which ``describe`` shows the authority holds with ``need``, or a
    blocked skip naming what is missing (``rule_system_unmet``)."""
    recommended = _recommendation(mediation_target, registry_client)
    unmet = rule_system_unmet(recommended.rule_system,
                              lambda: describe(mediation_target, recommended.authority), need)
    if unmet is not None:
        pytest.skip(f"blocked: {unmet}")
    assert recommended.rule_system is not None
    return recommended.rule_system


@pytest.fixture(scope="module")
def rule_system(request, mediation_target: MediationTarget, registry_client) -> str:
    """The recommended rule system (``recommended_rule_system``), which the
    module's deal is held to name (``_require_the_recommended_adjudication``).
    The authority holds it with what the module declares it needs, its
    ``RULE_SYSTEM_NEED``, or the module is a blocked skip before its holds and
    anything it buys."""
    return recommended_rule_system(mediation_target, registry_client,
                                   request.module.RULE_SYSTEM_NEED)


@pytest.fixture(scope="module")
def short_filing_window(mediation_target: MediationTarget, registry_client,
                        live_settings: LiveSettings, live_delivery_deadline_seconds: int) -> None:
    """The paid-out case's stopped part can pay out within the run's term, or a
    blocked skip naming the requirement, before the module's holds and
    anything it buys.

    The authority is the one the buyer's registry recommends
    (``_recommendation``); ``filing_window_requirement_unmet`` names the
    requirement where its advertised minimum filing window, beside the delivery
    deadline the domain's option states (``live_delivery_deadline_seconds``,
    each domain's live conftest's), is longer than the term, or the vendored
    contract's schema refuses its description. The run's own dispute window
    (``PAYMENTS.DISPUTE_WINDOW_SECONDS``) is the Agreement's, so one longer
    than the term fails naming both settings
    (``dispute_window_past_the_term``): the authority admits a shorter one."""
    authority = _recommendation(mediation_target, registry_client).authority
    unmet = filing_window_requirement_unmet(
        lambda: describe_authority(mediation_target, authority),
        delivery_deadline_seconds=live_delivery_deadline_seconds,
        term_seconds=live_settings.maximum_term_seconds)
    if unmet is not None:
        pytest.skip(f"blocked: {unmet}")
    past = dispute_window_past_the_term(
        dispute_window_seconds(delivery_deadline_seconds=live_delivery_deadline_seconds),
        live_settings.maximum_term_seconds)
    if past is not None:
        pytest.fail(past)


@pytest.fixture(scope="module")
def buyer_evidence(tmp_path_factory) -> Path:
    """The directory of the buyer's evidence store, which the harness's filing
    keeps its operation keys in, as the buyer's lifecycle does."""
    return tmp_path_factory.mktemp("live_dispute_buyer_evidence")


@pytest.fixture(scope="module")
def mock_provisioning(provisioning_client) -> None:
    """Provisioning in its mock mode, as the topology requirements state: these
    scenarios prove the payments authority, not delivery. Real provisioning is
    the topology's unmet requirement, a blocked skip naming it before the
    module's holds; ``Stage00e`` then asserts the same mode as a lane does."""
    if not service_status(provisioning_client).execution.mocked:
        pytest.skip("blocked: a live verification scenario runs with provisioning in its mock "
                    "mode, and the provisioning service reports real execution")


@pytest.fixture(scope="module")
def live_settings() -> LiveSettings:
    return live_verification.live_settings()


@pytest.fixture(scope="module")
def live_rate_terms(live_settings: LiveSettings, rate_row) -> RateTerms:
    """The option's terms at the run's period, with the setup charge the
    module's row prices, if any, as its lane twin's row prices it."""
    return RateTerms(live_settings.period_seconds, setup_amount=rate_row.setup_amount)


@pytest.fixture(scope="module")
def live_provenance() -> Provenance:
    """The provenance the run's evidence is labelled with, or a blocked skip
    naming what it lacks. A module takes it among its first fixtures, so a run
    that could not label its evidence buys nothing at the live target."""
    return live_verification.live_provenance()


@pytest.fixture(scope="module")
def funded_buyer(payments_config, live_settings: LiveSettings,
                 live_rate_terms: RateTerms) -> str:
    """The run's buyer account, holding at least one term's price at the
    run's period and the option's setup charge, if any, which a deal bought
    for the whole term may take; the scenario funds nothing. Less is the
    topology's unmet requirement, a blocked skip naming it before anything is
    bought, so a funding stop cannot stand in for the stop the module
    observes."""
    buyer = str(payment_setting("BUYER_ACCOUNT"))
    terms = live_rate_terms
    required = (math.ceil(live_settings.maximum_term_seconds / terms.period_seconds)
                * terms.period_gross + terms.setup_once)
    held = payer_available(payments_config, buyer).get(ASSET, 0)
    if held < required:
        pytest.skip(f"blocked: the buyer {buyer} holds {held} {ASSET}, less than the "
                    f"{required} a term at the run's period and the option's setup charge "
                    "cost")
    return buyer


@pytest.fixture(scope="module")
def funded_rate_payer(payments_config, live_settings: LiveSettings) -> str:
    """The rate payer funds running out pays from, holding exactly
    ``FUNDED_PERIODS`` periods' price at the run's period, as the lane row's
    funding control gives it; the scenario funds nothing.

    The account and its key are configuration the run owes, so a missing one
    fails naming it. A balance other than the requirement is the topology's
    unmet requirement, a blocked skip naming it, taken before the module's
    holds and purchase so no deal is bought from a payer that cannot show the
    observation.
    """
    payer = str(payment_setting("RATE_PAYER_ACCOUNT"))
    missing = [f"PAYMENTS.{name}" for name in ("RATE_PAYER_ACCOUNT", "RATE_PAYER_API_KEY")
               if not payment_setting(name)]
    if missing:
        pytest.fail(f"funds running out pays from a rate payer, and the run states no "
                    f"{', '.join(missing)}")
    # A term of at most the funded periods ends by its terms at the
    # Agreement's end first, which the same assertion would take for funds
    # running out.
    funded_seconds = FUNDED_PERIODS * live_settings.period_seconds
    if live_settings.maximum_term_seconds <= funded_seconds:
        pytest.fail(f"LIVE.MAXIMUM_TERM_SECONDS is {live_settings.maximum_term_seconds}; funds "
                    f"running out needs a term longer than its {FUNDED_PERIODS} periods, "
                    f"{funded_seconds} seconds")
    required = FUNDED_PERIODS * live_settings.rate_terms.period_gross
    held = payer_available(payments_config, payer).get(ASSET, 0)
    if held != required:
        pytest.skip(f"blocked: funds running out needs the rate payer {payer} funded with "
                    f"exactly {required} {ASSET}, {FUNDED_PERIODS} periods at the run's "
                    f"period, and it holds {held}")
    return payer


# ===========================================================================
# The run's label
# ===========================================================================

class Live00_LabelledLiveEvidence:
    def test_l00_the_run_is_labelled_live_evidence_with_its_provenance(
        self, provisioning_client, live_settings: LiveSettings, live_provenance: Provenance,
        deal_state: LiveRateState,
    ):
        """The run's log carries the live-evidence label and its public-safe
        provenance: the source revision the topology runs, the deployment's
        alias for the topology, the payments authority's revision identifier,
        for a module filing a case the mediation authority's, and the
        provisioning mode the provisioning service reports, beside the terms
        the deal is offered on. A run stating no provenance is a blocked
        skip naming the setting at the ``live_provenance`` fixture, which the
        module takes before any stage, so its observation is unproven."""
        provenance = live_provenance
        mocked = service_status(provisioning_client).execution.mocked
        mediation = ("" if provenance.mediation_revision is None
                     else f", mediation authority revision {provenance.mediation_revision}")
        log.info("[l00] Live evidence: source revision %s, target %s, payments authority "
                 "revision %s%s, provisioning %s; period %ss, seller notice %ss, term %ss",
                 provenance.source_revision, provenance.target_alias,
                 provenance.payments_revision, mediation, "mock" if mocked else "real",
                 live_settings.period_seconds, live_settings.payee_notice_seconds,
                 live_settings.maximum_term_seconds)
        deal_state._live_labelled = True


# ===========================================================================
# The buyer's stop
# ===========================================================================

class LiveBuyerStop_PayerStopCharged:
    def test_lb_the_payer_stop_charges_the_started_period(
        self, purchase_cli, payments_config, lane_time, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The buyer's own ``end``, the payer's stop, as the lane's buyer end
        sends it; the payments authority records the part stopped by its payer,
        charging the started period (``producer_assertions.assert_payer_stop``).

        As its lane twin does, the stop is sent no earlier than
        ``STOP_INTO_PERIOD_SECONDS`` after the Agreement's start, an instant
        the scenario's own data fixes, reached by waiting for it, or at once
        when the earlier stages took longer, so a fast run's stop does not
        fall in the second the part started. A stop that still does — a part
        started that late — has no started period to charge, and the
        assertion fails it rather than passing on nothing settled. The instant
        must fall before the Agreement's end, or the term end stops the part
        first.
        The stop takes effect with no payer notice, so the snapshot is polled
        only until it carries the stop."""
        require_state(deal_state, "_live_labelled", "_accepted_money_shown", "purchase_run",
                      "payer_account", "settlement_id", "agreement_start", "agreement_end")
        into_period = int(deal_state.agreement_start.timestamp()) + STOP_INTO_PERIOD_SECONDS
        assert into_period < int(deal_state.agreement_end.timestamp()), (
            f"the buyer's stop is sent {STOP_INTO_PERIOD_SECONDS} seconds into the term, at or "
            "past the Agreement's end: LIVE.MAXIMUM_TERM_SECONDS must be longer")
        reach_lane_instant(lane_time, into_period, fixed_by_agreement=True,
                           bound=live_settings.reach_bound)
        deal_state._buyer_teardown_requested = True
        deal_state.buyer_end = end_by_the_buyers_stop(purchase_cli, deal_driver, deal_state)
        terms = deal_driver.rate_terms
        snapshot = _poll_snapshot(payments_config, deal_state, live_settings, terms,
                                  lambda read: _stopped(read, terms), "the payer's stop")
        assert_payer_stop(snapshot, payer=str(deal_state.payer_account),
                          period_price=terms.period_gross, period_seconds=terms.period_seconds,
                          part=terms.rate_part)
        stop = snapshot["parts"][terms.rate_part]["stop"]
        log.info("[lb] Transaction %s: the payer's stop effective at %s, %s settled",
                 deal_state.settlement_id, stop.get("effectiveAt"),
                 stop.get("settled", {}).get("gross"))


class LiveSetupBaseline_SetupChargeKept:
    def test_lsb_the_buyers_stop_leaves_the_setup_charge_with_the_seller(
        self, payments_config, deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """On the setup-priced option, the setup part once the payer's stop of
        the rate part is recorded, held as the setup baseline's lane row holds
        it (``producer_assertions.assert_setup_charge_kept``): the deal was
        delivered and nothing established non-delivery, so the once part,
        owed from approval, is kept for the payee, nothing of it reversed or
        refunded. The snapshot is read once, its parts checked to be the
        deal's."""
        require_state(deal_state, "buyer_end", "payer_account", "settlement_id")
        terms = deal_driver.rate_terms
        assert terms.setup_amount is not None, "the setup baseline's option prices a setup charge"
        snapshot = _the_snapshot(payments_config, deal_state, terms)
        assert_setup_charge_kept(snapshot, setup_amount=terms.setup_amount)
        log.info("[lsb] Transaction %s: the setup charge of %s kept for the seller",
                 deal_state.settlement_id, terms.setup_amount)


# ===========================================================================
# Funds running out
# ===========================================================================

class LiveExhaustion00_RatePayerHoldsTheFundedPeriods:
    def test_le00_the_rate_payer_holds_exactly_the_funded_periods(
        self, funded_rate_payer: str, deal_driver: RecurringPurchaseDriver,
        deal_state: LiveRateState,
    ):
        """The topology funded the rate payer (``PAYMENTS.RATE_PAYER_ACCOUNT``)
        with exactly ``FUNDED_PERIODS`` periods' price at the run's period, as
        the lane row's funding control does, and the purchase pays from it;
        the scenario funds nothing. The ``funded_rate_payer`` fixture, which
        the module takes before any stage, read the balance: any other is a
        blocked skip naming the requirement before anything is bought."""
        require_state(deal_state, "_live_labelled")
        deal_state.payer_account = funded_rate_payer
        log.info("[le00] Rate payer %s holds %s %s, %s periods", funded_rate_payer,
                 FUNDED_PERIODS * deal_driver.rate_terms.period_gross, ASSET, FUNDED_PERIODS)


class LiveExhaustion07_FundsRunOut:
    def test_le07_the_part_stops_at_its_funded_boundary(
        self, payments_config, lane_time, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The authority's scheduler reserves the part ahead as far as the
        payer's balance pays, and stops it by its terms at the funded boundary.

        The funded boundary is read from the snapshot (``_funded_through``)
        and reached by waiting for it, then the snapshot is polled until the
        part is stopped or the boundary has moved on, the scheduler having
        reserved a further period; a moved boundary is reached in turn. The
        boundary read last before the stop, or a later one the stopping read
        reports, is the one ``producer_assertions.assert_funds_exhausted``
        compares the stop's instant with, settling ``FUNDED_PERIODS`` periods;
        it lies before the Agreement's end, or the stop is a term end's."""
        require_state(deal_state, "_live_labelled", "_accepted_money_shown", "payer_account",
                      "settlement_id", "agreement_end")
        deal_state._deal_ending = True
        terms = deal_driver.rate_terms
        snapshot = _the_snapshot(payments_config, deal_state, terms)
        boundary = _funded_through(snapshot, terms)
        while not _stopped(snapshot, terms):
            boundary = _funded_through(snapshot, terms)
            reach_lane_instant(lane_time, boundary, fixed_by_agreement=False,
                               recorded_by_authority=True, bound=live_settings.reach_bound)
            snapshot = _poll_snapshot(
                payments_config, deal_state, live_settings, terms,
                lambda read, reached=boundary: (
                    _stopped(read, terms) or _funded_through(read, terms) > reached),
                f"a stop at, or a reservation past, the funded boundary {boundary}",
            )
        # The read that shows the stop may also show a reservation the
        # scheduler made since the boundary last reached, and then the stop
        # falls at that one; a reservation reported shorter than the boundary
        # reached is not taken, so a stop before it differs from the expectation.
        boundary = max(boundary, _funded_through(snapshot, terms))
        end = math.ceil(deal_state.agreement_end.timestamp())
        assert boundary < end, (
            f"the part was funded through {boundary}, the Agreement's end {end} or past it: "
            "its stop is the term end's, not funds running out")
        assert_funds_exhausted(snapshot, funded_boundary=boundary, funded_periods=FUNDED_PERIODS,
                               period_price=terms.period_gross, part=terms.rate_part)
        deal_state.funded_boundary = boundary
        log.info("[le07] Transaction %s ran out of funds at %s", deal_state.settlement_id,
                 boundary)


# ===========================================================================
# A spot seller's preemption
# ===========================================================================

class LivePreemption07_SellerNoticeHeld:
    def test_lp07_the_sellers_notice_is_held_as_a_pending_stop(
        self, payments_config, storefront_admin_client, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The seller's notice, as the lane's preemption row sends it; the
        payments authority holds it as a pending ``payee`` stop due the
        Agreement's seller notice after its receipt
        (``producer_assertions.assert_payee_stop_pending``). A notice that
        would fall due at or past the Agreement's end meets the term end
        first, so the run's notice is held to the term left before it is
        sent: one too long fails naming the setting the run owes."""
        require_state(deal_state, "_live_labelled", "_accepted_money_shown", "payer_account",
                      "settlement_id", "negotiation_id", "agreement_end")
        left = int(deal_state.agreement_end.timestamp()) - injected_time.now()
        assert live_settings.payee_notice_seconds < left, (
            f"LIVE.PAYEE_NOTICE_SECONDS is {live_settings.payee_notice_seconds}, and only {left} "
            "seconds of the term are left once the deal is delivered: the notice would meet "
            "the term end")
        deal_state._deal_ending = True
        submit_the_sellers_notice(storefront_admin_client, deal_state)
        terms = deal_driver.rate_terms
        snapshot = _poll_snapshot(
            payments_config, deal_state, live_settings, terms,
            lambda read: ("pendingStop" in read["parts"][terms.rate_part]
                          or _stopped(read, terms)),
            "the seller's pending stop",
        )
        assert_payee_stop_pending(snapshot, payee=str(payment_setting("SELLER_ACCOUNT")),
                                  payee_notice_seconds=live_settings.payee_notice_seconds,
                                  part=terms.rate_part)
        deal_state.stop_effective_at = int(
            snapshot["parts"][terms.rate_part]["pendingStop"]["at"])
        log.info("[lp07] Transaction %s: the seller's stop is pending until %s",
                 deal_state.settlement_id, deal_state.stop_effective_at)


class LivePreemption08_StopTakesEffect:
    def test_lp08_the_sellers_stop_takes_effect_returning_its_period(
        self, payments_config, lane_time, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The pending stop's instant, which the authority recorded, is reached
        by waiting for it, and the snapshot polled until the stop is final:
        the ``payee`` stop at the notice's receipt plus the seller notice,
        returning the period it falls in
        (``producer_assertions.assert_payee_stop``)."""
        require_state(deal_state, "stop_effective_at", "payer_account", "settlement_id")
        reach_lane_instant(lane_time, deal_state.stop_effective_at, fixed_by_agreement=False,
                           recorded_by_authority=True, bound=live_settings.reach_bound)
        terms = deal_driver.rate_terms
        snapshot = _poll_snapshot(payments_config, deal_state, live_settings, terms,
                                  lambda read: _stopped(read, terms), "the seller's stop")
        assert_payee_stop(snapshot, payee=str(payment_setting("SELLER_ACCOUNT")),
                          payee_notice_seconds=live_settings.payee_notice_seconds,
                          period_price=terms.period_gross, period_seconds=terms.period_seconds,
                          part=terms.rate_part)
        log.info("[lp08] Transaction %s: the seller's stop took effect at %s",
                 deal_state.settlement_id,
                 snapshot["parts"][terms.rate_part]["stop"].get("effectiveAt"))


# ===========================================================================
# The term end
# ===========================================================================

class LiveTermEnd07_PartEndsAtTheAgreementsEnd:
    def test_lt07_the_part_ends_at_the_agreements_end(
        self, payments_config, lane_time, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The Agreement's end, an instant the Agreement fixes, rounded up to
        the whole second the mandate ends the part at, is reached by waiting
        for it, and the snapshot polled until the part is stopped: by its terms
        at that end, returning the final partial period
        (``producer_assertions.assert_term_end``). The authority's scheduler
        has kept the part reserved through the term, which the shared buyer's
        balance pays for."""
        require_state(deal_state, "_live_labelled", "_accepted_money_shown", "payer_account",
                      "settlement_id", "agreement_end")
        end = math.ceil(deal_state.agreement_end.timestamp())
        deal_state._deal_ending = True
        reach_lane_instant(lane_time, end, fixed_by_agreement=True,
                           bound=live_settings.reach_bound)
        terms = deal_driver.rate_terms
        snapshot = _poll_snapshot(payments_config, deal_state, live_settings, terms,
                                  lambda read: _stopped(read, terms), "the term end's stop")
        assert_term_end(snapshot, agreement_end=end, period_price=terms.period_gross,
                        period_seconds=terms.period_seconds, part=terms.rate_part)
        deal_state._term_ended = True
        log.info("[lt07] Transaction %s ended at the Agreement's end %s",
                 deal_state.settlement_id, end)


# ===========================================================================
# The buyer's stop during a spot seller's notice
# ===========================================================================

class LiveNoticeBuyerStop08_BuyerStopsBeforeTheNotice:
    def test_ln08_the_buyers_stop_falls_before_the_sellers_notice_is_due(
        self, purchase_cli, payments_config, lane_time, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The buyer's own ``end`` while the seller's notice is pending, as the
        lane twin's buyer end sends it: no earlier than
        ``STOP_INTO_PERIOD_SECONDS`` after the Agreement's start, reached by
        waiting as the buyer's stop module does. The payer's stop takes effect
        with no notice, so the snapshot is polled until the part carries it:
        the payer's, before the instant the seller's notice is due, which
        ``LivePreemption07`` read from the authority's record. A run whose
        seller notice falls due first fails naming the setting the run owes."""
        require_state(deal_state, "_live_labelled", "purchase_run", "payer_account",
                      "settlement_id", "agreement_start", "stop_effective_at")
        into_period = int(deal_state.agreement_start.timestamp()) + STOP_INTO_PERIOD_SECONDS
        assert into_period < deal_state.stop_effective_at, (
            f"the seller's notice is due at {deal_state.stop_effective_at}, before the buyer's "
            f"stop {STOP_INTO_PERIOD_SECONDS} seconds into the term: LIVE.PAYEE_NOTICE_SECONDS "
            "must be longer")
        reach_lane_instant(lane_time, into_period, fixed_by_agreement=True,
                           bound=live_settings.reach_bound)
        deal_state._buyer_teardown_requested = True
        deal_state.buyer_end = end_by_the_buyers_stop(purchase_cli, deal_driver, deal_state)
        terms = deal_driver.rate_terms
        snapshot = _poll_snapshot(payments_config, deal_state, live_settings, terms,
                                  lambda read: _stopped(read, terms), "the payer's stop")
        stop = snapshot["parts"][terms.rate_part]["stop"]
        stopped_at = int(stop["effectiveAt"])
        assert stop.get("cause") == "payer" and stopped_at < deal_state.stop_effective_at, (
            f"the part's stop is not the payer's before the seller's notice due at "
            f"{deal_state.stop_effective_at}: {stop}; LIVE.PAYEE_NOTICE_SECONDS must outlast "
            "the time from the notice to the buyer's stop")
        deal_state.buyer_stopped_at = stopped_at
        log.info("[ln08] Transaction %s: the payer's stop effective at %s, the seller's "
                 "notice due at %s", deal_state.settlement_id, stopped_at,
                 deal_state.stop_effective_at)


class LiveNoticeBuyerStop09_PayerStopStands:
    def test_ln09_the_buyers_stop_stands_once_the_notice_falls_due(
        self, payments_config, lane_time, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The instant the seller's notice was due, which the authority
        recorded, is reached by waiting for it, and the snapshot polled until
        one the authority assembled past that instant; it is held to the lane
        twin's assertion: the part's stop still the payer's, at the buyer's
        instant, charging its started period
        (``producer_assertions.assert_payer_stop``), no seller's stop having
        replaced it by then. No stage runs after it."""
        require_state(deal_state, "buyer_stopped_at", "stop_effective_at", "payer_account",
                      "settlement_id")
        due = deal_state.stop_effective_at
        reach_lane_instant(lane_time, due + 1, fixed_by_agreement=False,
                           recorded_by_authority=True, bound=live_settings.reach_bound)
        terms = deal_driver.rate_terms
        snapshot = _poll_snapshot(payments_config, deal_state, live_settings, terms,
                                  lambda read: int(read["observedAt"]) > due,
                                  f"a snapshot observed past the notice's instant {due}")
        assert_payer_stop(snapshot, payer=str(deal_state.payer_account),
                          period_price=terms.period_gross, period_seconds=terms.period_seconds,
                          part=terms.rate_part)
        part = snapshot["parts"][terms.rate_part]
        assert int(part["stop"]["effectiveAt"]) == deal_state.buyer_stopped_at, part
        log.info("[ln09] Transaction %s: the payer's stop at %s stands past the seller's "
                 "notice due at %s", deal_state.settlement_id, deal_state.buyer_stopped_at,
                 deal_state.stop_effective_at)


# ===========================================================================
# The term end after a late start
# ===========================================================================

#: How long after the late-start module lets the activation through the
#: late part's start may fall: the convergence, delivery and rate-start stages
#: that follow, each one step of a held loop.
LATE_START_LATENCY_SECONDS = 30


def late_start_offset(*, term_seconds: int, period_seconds: int, deadline_seconds: int,
                      earliest: int) -> int | None:
    """How long after the Agreement's start the late-start module lets the
    deal activate: the least lateness, no earlier than ``earliest``, after
    which a part starting up to ``LATE_START_LATENCY_SECONDS`` later still
    leaves the Agreement's end inside one of its periods, and starts inside the
    delivery deadline and the term; None where the period, the term, the
    deadline and ``earliest`` leave none.

    The late part's periods run from its own start, so a lateness that leaves
    the end more than ``LATE_START_LATENCY_SECONDS`` past a period boundary
    counted from the lateness itself leaves it inside a period whatever the
    latency within that bound."""
    last = min(deadline_seconds, term_seconds) - LATE_START_LATENCY_SECONDS
    for lateness in range(max(1, earliest), last):
        if (term_seconds - lateness) % period_seconds > LATE_START_LATENCY_SECONDS:
            return lateness
    return None


class LiveLateStart08_ActivationAfterTheStart:
    def test_ll08_the_activation_waits_past_the_agreements_start(
        self, lane_time, live_settings: LiveSettings, deal_driver: RecurringPurchaseDriver,
        deal_state: LiveRateState,
    ):
        """The fulfillment has not converged, so the site's activation, and
        with it the rate part's start, waits until this stage has reached an
        instant past the Agreement's start, inside its delivery deadline, as
        its lane twin's lane time passes the start: the deal is delivered late,
        not undelivered. The lateness is the least one leaving the
        Agreement's end inside a period of the late part (``late_start_offset``),
        an instant the Agreement and the scenario's own data fix, reached by
        waiting for it. A run whose period, term and the Agreement's delivery
        deadline leave none fails naming the settings."""
        require_state(deal_state, "_live_labelled", "agreement", "agreement_start",
                      "agreement_end", "settlement_id")
        start = int(deal_state.agreement_start.timestamp())
        term = math.ceil(deal_state.agreement_end.timestamp()) - start
        deadline = delivery_allowance(deal_state.agreement)
        period = deal_driver.rate_terms.period_seconds
        earliest = injected_time.now() - start
        lateness = late_start_offset(term_seconds=term, period_seconds=period,
                                     deadline_seconds=deadline, earliest=earliest)
        assert lateness is not None, (
            f"LIVE.PERIOD_SECONDS ({period}) and LIVE.MAXIMUM_TERM_SECONDS ({term}) leave no "
            f"late start from {earliest} seconds after the Agreement's start, where the stages "
            f"before this one left it, inside its {deadline}-second delivery deadline that "
            f"ends the term inside a period of a part starting up to "
            f"{LATE_START_LATENCY_SECONDS} seconds later")
        reach_lane_instant(lane_time, start + lateness, fixed_by_agreement=True,
                           bound=live_settings.reach_bound)
        deal_state.late_start_at = start + lateness
        log.info("[ll08] %ss past the Agreement's start %s, before activation", lateness, start)


class LiveLateStart09_TermEndedInsideAPeriod:
    def test_ll09_the_agreements_end_fell_inside_a_period_of_the_late_part(
        self, payments_config, deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The part started late, after ``LiveLateStart08``'s instant and
        inside the delivery deadline, and its periods run from that start, so
        the Agreement's end fell inside one, which the term end returned: the
        part settled only the whole periods before it, as
        ``LiveTermEnd07``'s assertion held. No stage runs after it."""
        require_state(deal_state, "_term_ended", "late_start_at", "agreement", "agreement_start",
                      "agreement_end", "payer_account", "settlement_id")
        terms = deal_driver.rate_terms
        part = live_rate_part(_the_snapshot(payments_config, deal_state, terms), terms)
        started = int(part["started"])
        start = int(deal_state.agreement_start.timestamp())
        deadline = delivery_allowance(deal_state.agreement)
        assert deal_state.late_start_at <= started < start + deadline, (
            f"the part started at {started}, not after the late instant "
            f"{deal_state.late_start_at} and inside the {deadline}-second delivery deadline "
            f"after the Agreement's start {start}: {part}")
        assert started <= deal_state.late_start_at + LATE_START_LATENCY_SECONDS, (
            f"the part started at {started}, more than {LATE_START_LATENCY_SECONDS} seconds "
            f"after the activation was let through at {deal_state.late_start_at}, so its "
            f"lateness did not fix where the Agreement's end falls in its periods: {part}")
        end = math.ceil(deal_state.agreement_end.timestamp())
        into_period = (end - started) % terms.period_seconds
        assert into_period, (
            f"the Agreement's end {end} falls on a period boundary of the part started at "
            f"{started}: {part}")
        log.info("[ll09] Transaction %s ended %ss into a period of its part started at %s",
                 deal_state.settlement_id, into_period, started)


# ===========================================================================
# The dispute modules: both
# ===========================================================================

def _ruled_output(payments_config: Any, mediation_target: MediationTarget,
                  settings: LiveSettings, terms: RateTerms, deal_state: LiveRateState, *,
                  ruling_requirement: str | None = None,
                  ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The dispute authority's record of the deal, read as the buyer through
    the mediation kit's public client until the case is closed, within the
    run's polling bound (``await_case_closed``), then the payments snapshot
    the ruling's effects moved, read by the payer: a closed case's effects
    were each applied at payments, as its closed entry records. Both are
    logged, with the identifiers they are read by."""
    record = await_case_closed(
        lambda: read_record(mediation_target, negotiation_id=deal_state.negotiation_id,
                            transaction=deal_state.settlement_id, agreement=deal_state.agreement),
        case_ref=str(deal_state.case_ref), bound=settings.poll_bound,
        ruling_requirement=ruling_requirement,
    )
    snapshot = _the_snapshot(payments_config, deal_state, terms)
    log.info("Producer output for Agreement %s, transaction %s, case %s: %s",
             deal_state.negotiation_id, deal_state.settlement_id, deal_state.case_ref,
             json.dumps({"record": record, "snapshot": snapshot}, sort_keys=True))
    return record, snapshot


def assert_adjudicator_ruled_running_part(
    record: Sequence[Mapping[str, Any]], snapshot: Mapping[str, Any], *, authority: str,
    payee: str, terms: RateTerms, deal_state: LiveRateState,
) -> None:
    """A contested case over a part still running, held to the lane twin's
    assertion with ``contested-payer-end`` as the one who rules it; its delivery
    end and reverse amount are the adjudicator's, so not compared."""
    assert_contested_case_ruled(
        record, snapshot, case_ref=str(deal_state.case_ref),
        payer=str(deal_state.payer_account), payee=payee,
        claimed_end=deal_state.delivery_end_at, authority=authority,
        period_price=terms.period_gross, period_seconds=terms.period_seconds,
        basis="adjudicator", adjudicator=CONTESTED_PAYER_END, part=terms.rate_part,
    )


def assert_adjudicator_ruled_stopped_part(
    record: Sequence[Mapping[str, Any]], snapshot: Mapping[str, Any], *, authority: str,
    payee: str, terms: RateTerms, deal_state: LiveRateState,
) -> None:
    """As ``assert_adjudicator_ruled_running_part``, over a part its payer
    stopped."""
    assert_payer_stopped_case_ruled(
        record, snapshot, case_ref=str(deal_state.case_ref),
        payer=str(deal_state.payer_account), claimed_end=deal_state.delivery_end_at,
        authority=authority, basis="adjudicator", adjudicator=CONTESTED_PAYER_END,
        answers=[payee], part=terms.rate_part,
    )


def _require_the_recommended_adjudication(mediation_target: MediationTarget, rule_system: str,
                                          deal_state: LiveRateState) -> None:
    """The Agreement pins the run's dispute authority, the one the buyer's
    registry recommends, and names ``rule_system``, the one that registry
    recommends of it. An Agreement pinning another authority is the topology's
    unmet requirement, a blocked skip naming both, since the harness reads no
    record of another authority. One naming another rule system, or none, fails
    before anything is filed: its case would be ruled under a rule system the
    module did not read, the authority's default among them."""
    difference = pinned_authority_difference(mediation_target, deal_state.agreement)
    if difference is not None:
        pytest.skip(f"blocked: {difference}; the buyer's registry recommends the run's "
                    "dispute authority (e2e-tests/README.md, \"Live verification\")")
    named = named_rule_system(deal_state.agreement)
    assert named == rule_system, (
        f"the Agreement names the rule system {named}, not {rule_system}, which the buyer's "
        "registry recommends")


class LiveDispute07_FirstPeriodHeld:
    def test_ld07_the_payments_authority_holds_the_first_periods_earnings(
        self, payments_config, mediation_target, rule_system: str, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The Agreement pins the run's dispute authority and names the rule
        system the buyer's registry recommends
        (``_require_the_recommended_adjudication``).

        The payments authority earns the part's first period on its own
        schedule, an output of the rate the scenario's purchase started, so
        the snapshot is polled until it shows the period earned and its
        earnings held, or the part stopped. The bound is the time left until
        the first period ends — the start the authority recorded plus the
        Agreement's period, which bounds the wait and is not reached as an
        instant — and the run's polling bound after it. The part must still
        run: a case filed after it has earnings for a ruling to reverse and
        penalise, as the lane twin's has a minute into the second period."""
        require_state(deal_state, "_live_labelled", "_accepted_money_shown",
                      "_teardown_gate_armed", "payer_account", "settlement_id", "agreement")
        _require_the_recommended_adjudication(mediation_target, rule_system, deal_state)
        terms = deal_driver.rate_terms
        snapshot = _the_snapshot(payments_config, deal_state, terms)
        first_period_end = (int(snapshot["parts"][terms.rate_part]["started"])
                            + terms.period_seconds)
        left = timedelta(seconds=max(0, first_period_end - injected_time.now()))
        snapshot = _poll_snapshot(
            payments_config, deal_state, live_settings, terms,
            lambda read: _stopped(read, terms) or (_periods_earned(read, terms) >= 1
                                                   and _held(read, terms) > 0),
            "the first period's earnings held", bound=left + live_settings.poll_bound,
        )
        part = snapshot["parts"][terms.rate_part]
        assert part.get("stop") is None, part
        deal_state.first_period_end = first_period_end
        deal_state._first_period_held = True
        deal_state._ready_to_file = True
        log.info("[ld07] Transaction %s after %s: %s periods earned, %s held",
                 deal_state.settlement_id, first_period_end, _periods_earned(snapshot, terms),
                 part["held"])


def sent_until_answered(send: Callable[[], T], status: Callable[[T], str | None], *,
                        bound: timedelta, what: str,
                        interval: timedelta = POLL_INTERVAL) -> T:
    """``send``'s first answer whose filing's ``status`` is not pending,
    ``send`` repeated until then, within ``bound``.

    The authority refuses a claim whose end its own clock has not reached, and
    the filer's dispute adapter reports that filing pending. ``send`` is a
    request its receiver recognises when it is repeated, so each repeat sends
    the one filing again under its own key."""
    return poll_until(send, lambda answer: status(answer) != "pending", bound=bound,
                      interval=interval, what=f"the dispute authority's answer to {what}")


def _the_buyer_files(mediation_target: MediationTarget, buyer_evidence: Path,
                     deal_state: LiveRateState, settings: LiveSettings,
                     items: Sequence[Mapping[str, Any]] = ()) -> LifecycleOutcome:
    """The hosted dispute authority's answer to the buyer's ``delivery_end`` at
    ``delivery_end_at``, filed through the mediation kit's dispute adapter as
    its lifecycle would, carrying ``items`` (``sent_until_answered``)."""
    return sent_until_answered(
        lambda: file_as_buyer(mediation_target, negotiation_id=deal_state.negotiation_id,
                              transaction=deal_state.settlement_id,
                              agreement=deal_state.agreement, store=buyer_evidence,
                              ended_at=deal_state.delivery_end_at, items=items),
        lambda outcome: outcome.status, bound=settings.poll_bound, what="the buyer's filing",
    )


# ===========================================================================
# The seller's filing
# ===========================================================================

def _the_storefront_files_as_payee(storefront_admin_client: Any, deal_state: LiveRateState,
                                   settings: LiveSettings) -> tuple[int, str]:
    """The storefront's administrator ends the delivery as a failure, and the
    storefront files ``delivery_end`` as the payee with the hosted dispute
    authority, which accepts it (``end_delivery_as_a_failure``,
    ``filed_as_payee``); the end the storefront recorded, which its filing
    claims, and the case. While the filing is pending the administrator's same
    interruption is sent again (``sent_until_answered``), which the storefront
    answers from the end it recorded and its one filing. A storefront holding
    no dispute credential for the Agreement's authority refuses the filing,
    naming its repair: the topology's unmet requirement, a blocked skip naming
    it."""
    ended = sent_until_answered(
        lambda: end_delivery_as_a_failure(storefront_admin_client, deal_state),
        lambda answer: (answer.get("lifecycle_outcome") or {}).get("status"),
        bound=settings.poll_bound, what="the storefront's filing",
    )
    if (ended.get("lifecycle_outcome") or {}).get("reason") == MISSING_CREDENTIAL_REPAIR:
        pytest.skip(f"blocked: {CREDENTIAL_REQUIREMENT}")
    return filed_as_payee(ended)


def _the_sellers_filing_ruled(payments_config: Any, mediation_target: MediationTarget,
                              settings: LiveSettings, deal_driver: RecurringPurchaseDriver,
                              deal_state: LiveRateState) -> dict[str, Any]:
    """The authority's record polled until the seller's filing's case is
    closed, then the record and the payments snapshot held to the lane twin's
    assertion of a mechanical ruling of a payee's ``delivery_end``
    (``assert_payee_filing_ruled``), the penalty the Agreement's; the
    snapshot."""
    terms = deal_driver.rate_terms
    record, snapshot = _ruled_output(payments_config, mediation_target, settings, terms,
                                     deal_state)
    assert_payee_filing_ruled(
        record, snapshot, case_ref=str(deal_state.case_ref),
        payee=str(payment_setting("SELLER_ACCOUNT")), claimed_end=deal_state.delivery_end_at,
        authority=mediation_target.account,
        penalty=premature_stop_penalty(deal_state.agreement),
        period_price=terms.period_gross, period_seconds=terms.period_seconds,
        part=terms.rate_part, setup_part=None if terms.setup_amount is None else 0,
    )
    return snapshot


class LiveSellerFiling09_StorefrontFilesAsPayee:
    def test_ls09_the_administrators_end_files_as_the_payee(
        self, storefront_admin_client, live_settings: LiveSettings, deal_state: LiveRateState,
    ):
        """The storefront's administrator ends the delivery as a failure, as
        the lane twin's does: the storefront records the operator's end, files
        ``delivery_end`` as the payee with the hosted dispute authority, which
        accepts the filing, and begins the teardown, held at its gate
        (``rate_dispute_stages.end_delivery_as_a_failure``,
        ``filed_as_payee``). The end the storefront recorded is the one its
        filing claims. A storefront holding no dispute credential for the
        Agreement's authority refuses the filing, naming its repair; that is
        the topology's unmet requirement, a blocked skip naming it."""
        require_state(deal_state, "_ready_to_file", "negotiation_id", "settlement_id")
        deal_state._deal_ending = True
        deal_state.delivery_end_at, deal_state.case_ref = _the_storefront_files_as_payee(
            storefront_admin_client, deal_state, live_settings)
        log.info("[ls09] Operator end of Agreement %s at %s filed as case %s",
                 deal_state.negotiation_id, deal_state.delivery_end_at, deal_state.case_ref)


class LiveSellerFiling10_MechanicalRulingRead:
    def test_ls10_the_authoritys_mechanical_ruling_matches_the_lane_twins(
        self, payments_config, mediation_target, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The hosted dispute authority rules the payee's filing mechanically,
        on its own schedule, as it documents; the scenario calls no operator
        endpoint. Its record is polled until the case is closed, and the record
        and snapshot are held to the lane twin's assertion
        (``producer_assertions.assert_payee_filing_ruled``): the filing and its
        protection of the part, the ruling's basis, delivery end and effects
        each applied, the authority's stop returning its period with its
        reversal of any earnings since the end, the Agreement's penalty capped
        at what the part then held, the extension lifted, and the case closed.
        The claimed end is the one the storefront recorded, the period the
        run's. No stage runs after it."""
        require_state(deal_state, "case_ref", "delivery_end_at", "agreement", "negotiation_id",
                      "settlement_id", "payer_account")
        snapshot = _the_sellers_filing_ruled(payments_config, mediation_target, live_settings,
                                             deal_driver, deal_state)
        deal_state._ruling_applied = True
        part = snapshot["parts"][deal_driver.rate_terms.rate_part]
        log.info("[ls10] Case %s ruled: stopped at %s, reversed %s, case closed",
                 deal_state.case_ref, part["stop"].get("effectiveAt"), part["reversed"])


# ===========================================================================
# The buyer's contested case
# ===========================================================================

def contested_claim_end(now: int, first_period_end: int) -> int:
    """The end the contested case's buyer claims at ``now``, the runner's clock:
    now, but never inside the part's first period, whose end the payments
    authority recorded and that clock may still trail. A stop at an end inside
    that period would return it, leaving nothing for the ruling to reverse,
    which the adjudicator declines."""
    return max(now, first_period_end)


class LiveContestedCase08_BuyerFiles:
    def test_lc08_the_buyers_filing_is_accepted_and_the_part_held(
        self, mediation_target, live_settings: LiveSettings, buyer_evidence: Path,
        deal_state: LiveRateState,
    ):
        """The buyer files ``delivery_end`` through the mediation kit's dispute
        adapter, as the lane twin's does, claiming the end now, no earlier than
        the part's first period's end (``contested_claim_end``); the hosted
        dispute authority accepts the filing, once its own clock has reached
        that end, and holds the part (``_the_buyer_files``,
        ``rate_dispute_stages.the_held_case``)."""
        require_state(deal_state, "_first_period_held", "first_period_end", "negotiation_id",
                      "settlement_id", "agreement")
        deal_state.delivery_end_at = contested_claim_end(injected_time.now(),
                                                         deal_state.first_period_end)
        deal_state.case_ref = the_held_case(
            _the_buyer_files(mediation_target, buyer_evidence, deal_state, live_settings))
        log.info("[lc08] The buyer filed case %s on Agreement %s, claiming the end at %s",
                 deal_state.case_ref, deal_state.negotiation_id, deal_state.delivery_end_at)


class LiveContestedCase09_StorefrontContests:
    #: The buyer's filing stands without the contest.
    observations = (STOREFRONTS_CONTEST, ADJUDICATORS_RULING)

    def test_lc09_a_servicing_step_contests_the_case_as_respondent(
        self, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: LiveRateState,
    ):
        """One servicing step: the storefront's respondent discovery finds the
        case on the hosted authority's respondent listing and contests it on
        the record, as the lane twin's does
        (``rate_dispute_stages.contest_as_respondent``).

        The storefront's lifecycle read of the deal comes first: a storefront
        holding no dispute credential for the Agreement's authority cannot
        contest, and its read says so (``storefront_credential_missing``);
        that is the topology's unmet requirement, a blocked skip naming it, so
        the contest and the ruling are unproven while the buyer's filing
        stands."""
        require_state(deal_state, "case_ref", "negotiation_id")
        if storefront_credential_missing(deal_driver.lifecycle_read(deal_state.negotiation_id)):
            pytest.skip(f"blocked: {CREDENTIAL_REQUIREMENT}")
        contest_as_respondent(storefront_admin_client, deal_driver, deal_state)
        deal_state._case_contested = True
        log.info("[lc09] The storefront contested case %s", deal_state.case_ref)


class LiveContestedCase10_AdjudicatorRuling:
    #: A case left unruled leaves this observation alone unproven.
    observations = (ADJUDICATORS_RULING,)

    def test_lc10_the_adjudicators_ruling_matches_the_lane_twins(
        self, payments_config, mediation_target, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The ``contested-payer-end`` adjudicator of the deal's rule system
        rules the case on its own schedule once the storefront has answered it;
        the scenario calls no operator endpoint. The record is polled until the
        case is closed: with no ruling of it by the run's polling bound, the
        stage is a blocked skip naming ``ADJUDICATION_REQUIREMENT``, so this
        observation is unproven while the filing and the contest stand. A
        ruling is held to the lane twin's assertion
        (``producer_assertions.assert_contested_case_ruled``): the filing and
        its protection, the contest before the ruling, basis ``adjudicator``
        and that adjudicator, so a ruling of an operator's or another's fails,
        the ruling's effects each applied, the authority's stop returning its
        period with its reversal of any earnings since the ruled end, payments
        reversing the reverse effect's amount, the extension lifted, and the
        case closed; the ruling's delivery end and reverse amount are the
        adjudicator's, so not compared. No stage runs after it."""
        require_state(deal_state, "_case_contested", "case_ref", "delivery_end_at", "agreement",
                      "negotiation_id", "settlement_id", "payer_account")
        terms = deal_driver.rate_terms
        record, snapshot = _ruled_output(payments_config, mediation_target, live_settings, terms,
                                         deal_state, ruling_requirement=ADJUDICATION_REQUIREMENT)
        # A stopped part is the authority's to end; any other is left to the
        # module's cleanup, which ends it by the buyer's own stop.
        deal_state._deal_ending = _stopped(snapshot, terms)
        assert_adjudicator_ruled_running_part(
            record, snapshot, authority=mediation_target.account,
            payee=str(payment_setting("SELLER_ACCOUNT")), terms=terms, deal_state=deal_state)
        deal_state._ruling_applied = True
        log.info("[lc10] The adjudicator ruled case %s: stopped, reversed %s, case closed",
                 deal_state.case_ref, snapshot["parts"][terms.rate_part]["reversed"])


# ===========================================================================
# A contested case carrying both parties' evidence
# ===========================================================================

def _monitored_between(purchase_cli: Any, deal_driver: RecurringPurchaseDriver,
                       deal_state: LiveRateState, earliest: int, latest: int) -> int:
    """The buyer's read shows ``monitored``, resting on a probe the watchdog
    stamped from ``earliest`` to ``latest``, the instants either side of the
    intervals the stage released; that probe's instant. On wall time the
    watchdog stamps a probe with the runner's clock as it makes it, where the
    lane twin's stamps the lane's one instant."""
    status, last_probe_at = watchdog_view(purchase_cli, deal_driver, deal_state)
    assert status == "monitored" and last_probe_at is not None and (
        earliest <= last_probe_at <= latest), (
        f"the buyer's read shows the watchdog {status} with its last probe at {last_probe_at}, "
        f"not monitored on a probe from {earliest} to {latest}")
    return int(last_probe_at)


class LiveWatchdog01_MonitoredFromAvailable:
    def test_lw01_the_waiting_buy_enters_its_watchdog_from_available(
        self, purchase_cli, deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The fresh ``buy``, run in the harness's process and parked at its
        gate while it waited for its deal, is released: it reads the deal
        available and enters its watchdog, its probe built for the endpoint
        the storefront disclosed, and one interval released with the probe
        reachable, as the lane twin's ``Watchdog01`` releases it
        (``rate_watchdog_stages.enter_the_watchdog_from_available``); the
        buyer's read shows ``monitored`` on a probe made meanwhile
        (``_monitored_between``)."""
        require_state(deal_state, "_live_labelled", "purchase_run", "negotiation_id",
                      "_rate_started")
        earliest = injected_time.now()
        disclosed = enter_the_watchdog_from_available(purchase_cli, deal_driver, deal_state)
        latest = injected_time.now()
        deal_state.last_probe_at = _monitored_between(purchase_cli, deal_driver, deal_state,
                                                      earliest, latest)
        deal_state.disclosed_endpoint = disclosed
        deal_state._watchdog_monitored = True
        log.info("[lw01] Run %s watched Agreement %s from available, probing %s:%s; read "
                 "monitored at %s", deal_state.purchase_run.run_id, deal_state.negotiation_id,
                 *disclosed, deal_state.last_probe_at)


class LiveWatchdog02_IntoTheFirstPeriod:
    def test_lw02_a_minute_into_the_first_period_the_watchdog_keeps_probing(
        self, purchase_cli, lane_time, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """``STOP_INTO_PERIOD_SECONDS`` after the Agreement's start, an instant
        the scenario's own data fixes, is reached by waiting for it, as the
        lane twin's ``Watchdog02`` sets lane time there, so the watchdog's
        later stop charges the started period. One interval released with the
        probe reachable, the read shows ``monitored`` on a probe made then
        (``_monitored_between``). The instant must fall before the Agreement's
        end."""
        require_state(deal_state, "_watchdog_monitored", "agreement_start", "agreement_end")
        instant = int(deal_state.agreement_start.timestamp()) + STOP_INTO_PERIOD_SECONDS
        assert instant < int(deal_state.agreement_end.timestamp()), (
            f"the watchdog is probed {STOP_INTO_PERIOD_SECONDS} seconds into the term, at or past "
            "the Agreement's end: LIVE.MAXIMUM_TERM_SECONDS must be longer")
        reach_lane_instant(lane_time, instant, fixed_by_agreement=True,
                           bound=live_settings.reach_bound)
        earliest = injected_time.now()
        purchase_cli.release()
        latest = injected_time.now()
        deal_state.last_probe_at = _monitored_between(purchase_cli, deal_driver, deal_state,
                                                      earliest, latest)
        deal_state._into_first_period = True
        log.info("[lw02] %s, a minute into the first period; read monitored at %s", instant,
                 deal_state.last_probe_at)


#: How long before the second failed probe's instant the contested-evidence
#: module must release the first. The first is the end the buyer's case
#: claims, the second sends the stop whose instant the storefront records as
#: the payer's end, and respondent discovery contests a claim of any other end
#: and concurs in one of that same second. The lead keeps the two apart where
#: the runner's and the payments authority's clocks agree; where they differ,
#: either may read the later, and the case is contested all the same.
FIRST_PROBE_LEAD_SECONDS = 10


def first_probe_too_late(now: int, *, second_at: int, agreement_start: int) -> str | None:
    """Why the contested-evidence module cannot release the watchdog's first
    failed probe at ``now``, the runner's clock, or None when it can: the
    first must fall at least ``FIRST_PROBE_LEAD_SECONDS`` before
    ``second_at``, the second's instant, so the end the buyer claims is not
    the payer's end. The stages before it, the deal's delivery among them,
    wait on the producers within ``LIVE.POLL_BOUND_SECONDS`` each, so a run
    reaching it later than that lead allows fails naming the setting and how
    long after ``agreement_start`` the stage must be reached."""
    if now + FIRST_PROBE_LEAD_SECONDS <= second_at:
        return None
    return (f"the runner's clock is at {now}, less than {FIRST_PROBE_LEAD_SECONDS} seconds before "
            f"the watchdog's second probe at {second_at}, so the end the buyer claims, its first "
            "failed probe, may be the payer's end itself, which the storefront does not contest: "
            "the stages before it, each poll of them bounded by LIVE.POLL_BOUND_SECONDS, must "
            f"reach it within {second_at - FIRST_PROBE_LEAD_SECONDS - agreement_start} seconds of "
            "the Agreement's start")


class LiveContestedEvidence08_WatchdogStops:
    def test_lce08_the_watchdog_observes_lost_access_and_stops_the_part(
        self, purchase_cli, payments_config, storefront_admin_client, mediation_target,
        rule_system: str, lane_time, live_settings: LiveSettings,
        buyer_evidence_store: FileEvidenceStore, deal_driver: RecurringPurchaseDriver,
        deal_state: LiveRateState,
    ):
        """The Agreement names the recommended adjudication, as ``LiveDispute07``
        checks it. Then the deal's access stops answering the buyer's watchdog,
        as in the lane twin's ``ContestedEvidence08``: one interval released,
        the probe's first failure, at or after the instant ``LiveWatchdog02``
        reached; then the Agreement's start plus ``STOP_INTO_PERIOD_SECONDS``
        and ``SECOND_PROBE_AFTER_SECONDS``, an instant the scenario's own data
        fixes, reached by waiting for it, so at most
        ``SECOND_PROBE_AFTER_SECONDS`` after the first; a second interval
        brings the threshold's failure, and the watchdog keeps its observation
        — both failed probes — and sends its one payer stop and hint; the
        command ends, its watchdog exiting ``stopped``. That second instant
        must fall inside the part's first period and before the Agreement's
        end, and the runner's clock must be at least
        ``FIRST_PROBE_LEAD_SECONDS`` before it when the first probe is
        released, so the end the buyer claims is not the payer's end: a run
        where any does not fails before the probe stops answering, naming the
        setting or the stages that ran late.

        The payments authority's snapshot, polled until it carries the stop,
        is held to the payer's stop charging the started period
        (``producer_assertions.assert_payer_stop``), its events the
        storefront's ``start`` and that ``stop``, as the lane twin's are, no
        case having been filed; the stop, stamped by the authority's clock,
        takes effect at an instant other than the end the buyer claims, the
        first failed probe, and inside the first period, so it charges that
        period alone. The
        storefront, its loops held, records the payer's end at the stop's
        instant on the hint, with no filing. The buyer's evidence store keeps
        the observation as a ``buyer_observation`` whose probes are the two
        failures, the first stamped as the stage released it, the second no
        earlier than the instant waited for; that first is when the buyer says
        delivery ended, the end its case claims."""
        require_state(deal_state, "_into_first_period", "_teardown_gate_armed", "payer_account",
                      "settlement_id", "negotiation_id", "agreement", "agreement_start",
                      "agreement_end")
        _require_the_recommended_adjudication(mediation_target, rule_system, deal_state)
        assert_storefront_loops_held(storefront_admin_client)
        terms = deal_driver.rate_terms
        started = int(live_rate_part(_the_snapshot(payments_config, deal_state, terms),
                                     terms)["started"])
        first_period_end = started + terms.period_seconds
        second_at = (int(deal_state.agreement_start.timestamp()) + STOP_INTO_PERIOD_SECONDS
                     + SECOND_PROBE_AFTER_SECONDS)
        assert second_at < first_period_end, (
            f"the watchdog's second probe at {second_at} falls at or past the part's first "
            f"period's end {first_period_end}: LIVE.PERIOD_SECONDS ({terms.period_seconds}) must "
            "be longer")
        assert second_at < int(deal_state.agreement_end.timestamp()), (
            f"the watchdog's second probe at {second_at} falls at or past the Agreement's end: "
            "LIVE.MAXIMUM_TERM_SECONDS must be longer")
        late = first_probe_too_late(injected_time.now(), second_at=second_at,
                                    agreement_start=int(deal_state.agreement_start.timestamp()))
        assert late is None, late
        probe = purchase_cli.probe
        probe.reachable = False
        # The watchdog's stop ends the deal, so cleanup sends no stop of its own.
        deal_state._deal_ending = True
        earliest = injected_time.now()
        purchase_cli.release()
        latest = injected_time.now()
        reach_lane_instant(lane_time, second_at, fixed_by_agreement=True,
                           bound=live_settings.reach_bound)
        purchase_cli.release()
        run = purchase_cli.wait_ended()
        assert run.returncode == 0, f"the buy exited {run.returncode}: {run.stderr()[-1500:]}"
        assert probe.answered[-2:] == [False, False], probe
        (exited,) = [event for event in run.read_events()
                     if event.get("event") == "watchdog_exited"]
        assert exited.get("reason") == "stopped", exited
        observation = kept_observation(buyer_evidence_store, deal_state.negotiation_id)
        assert observation.classification == "buyer_observation", observation
        kept = json.loads(observation.body)
        probes = [int(failed["at"]) for failed in kept["probes"]]
        assert len(probes) == 2 and earliest <= probes[0] <= latest and second_at <= probes[1], (
            f"the kept probes {probes} are not the first failure, from {earliest} to {latest}, "
            f"and the second, from {second_at}: {kept}")
        # The watchdog decides after its second probe answered, a later read of its clock.
        assert probes[1] <= kept["decided_at"], kept
        snapshot = _poll_snapshot(payments_config, deal_state, live_settings, terms,
                                  lambda read: _stopped(read, terms), "the watchdog's payer stop")
        assert_payer_stop(snapshot, payer=str(deal_state.payer_account),
                          period_price=terms.period_gross, period_seconds=terms.period_seconds,
                          part=terms.rate_part)
        kinds = [entry["event"]["kind"] for entry in snapshot["events"]]
        assert kinds == ["start", "stop"], snapshot["events"]
        stopped_at = int(snapshot["parts"][terms.rate_part]["stop"]["effectiveAt"])
        assert probes[0] != stopped_at, (
            f"the watchdog's stop took effect at {stopped_at}, on the payments authority's clock, "
            "the instant of its first failed probe on the runner's: the end the buyer claims is "
            "the payer's end, which the storefront does not contest")
        assert stopped_at < first_period_end, (
            f"the watchdog's stop took effect at {stopped_at}, past the part's first period's end "
            f"{first_period_end}: LIVE.PERIOD_SECONDS ({terms.period_seconds}) must be longer")
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        end = read.delivery.recorded_end
        assert end is not None and (end.cause, end.ended_at) == ("payer", stopped_at), (
            read.delivery)
        assert read.filings == [], read.filings
        deal_state.delivery_end_at = probes[0]
        deal_state.stop_landed_at = stopped_at
        deal_state.buyer_observation = observation.model_dump(mode="json")
        log.info("[lce08] The watchdog's probes failed at %s and %s; its stop landed at %s",
                 probes[0], probes[1], stopped_at)


class LiveContestedEvidence09_BuyerFilesItsObservation:
    def test_lce09_the_buyers_case_carries_its_observation_and_its_stops_snapshot(
        self, payments_config, mediation_target, live_settings: LiveSettings,
        buyer_evidence: Path, deal_state: LiveRateState,
    ):
        """The buyer files ``delivery_end`` at its watchdog's first failed
        probe through the mediation kit's dispute adapter, carrying the
        observation its watchdog kept and the payments authority's signed
        snapshot of the stop it made, as the lane twin's does
        (``rate_dispute_stages.observation_and_stop_evidence``); the hosted
        dispute authority accepts the filing and holds the part
        (``_the_buyer_files``, ``rate_dispute_stages.the_held_case``)."""
        require_state(deal_state, "buyer_observation", "delivery_end_at", "negotiation_id",
                      "settlement_id", "agreement", "payment_settlement", "payer_account")
        items, deal_state.stop_snapshot = observation_and_stop_evidence(payments_config,
                                                                        deal_state)
        deal_state.case_ref = the_held_case(
            _the_buyer_files(mediation_target, buyer_evidence, deal_state, live_settings,
                             items=items))
        log.info("[lce09] The buyer filed case %s at %s with its watchdog's observation and "
                 "its stop's signed snapshot",
                 deal_state.case_ref, deal_state.delivery_end_at)


class LiveContestedEvidence10_StorefrontContests:
    def test_lce10_a_servicing_step_contests_the_case_with_the_available_record(
        self, storefront_admin_client, deal_driver: RecurringPurchaseDriver,
        deal_state: LiveRateState,
    ):
        """The storefront's lifecycle read of the deal comes first, as
        ``LiveContestedCase09`` reads it: a storefront holding no dispute
        credential for the Agreement's authority cannot contest, the topology's
        unmet requirement, a blocked skip naming it. Then one servicing step:
        the buyer claims an end other than the payer's end the storefront
        recorded, so respondent discovery contests the case on the hosted
        authority's record, one append by the seller's account carrying the
        storefront's contest beside the evidence it kept, as the lane twin's
        does (``rate_dispute_stages.contest_over_the_payers_end``); the
        recorded end stays the payer's until the case is ruled."""
        require_state(deal_state, "case_ref", "stop_landed_at", "negotiation_id")
        if storefront_credential_missing(deal_driver.lifecycle_read(deal_state.negotiation_id)):
            pytest.skip(f"blocked: {CREDENTIAL_REQUIREMENT}")
        contest_over_the_payers_end(storefront_admin_client, deal_driver, deal_state)
        deal_state._case_contested = True
        log.info("[lce10] The storefront contested case %s", deal_state.case_ref)


class LiveContestedEvidence11_BothClassesRecorded:
    #: The ruling stands or falls apart from the evidence.
    observations = (CONTESTED_EVIDENCE,)

    def test_lce11_the_case_record_holds_both_parties_evidence_classes(
        self, mediation_target, live_settings: LiveSettings, deal_state: LiveRateState,
    ):
        """The hosted dispute authority's record of the case, read as the
        buyer until it holds the storefront's contest, within the run's
        polling bound, is held to the lane twin's assertion
        (``producer_assertions.assert_contested_evidence``): the buyer's filing
        carries its watchdog's observation, a ``buyer_observation``, as the
        buyer kept it, and the signed snapshot of its stop; the storefront's
        answer carries its contest, a ``seller_assertion`` stating the deal
        available.

        The instant the contest states is the one the storefront's clock gave
        the deal's availability, which no other output states on wall time,
        where its lane twin's lane time held one instant from the rate start
        through availability; so, once the record holds the contest
        (``contest_count``), the instant is read from it
        (``contested_available_at``), a contest stating none failing naming
        ``available_at``, held to fall no earlier than the
        Agreement's start, before which the storefront delivers nothing, and
        compared as the instant the deal became available."""
        require_state(deal_state, "_case_contested", "case_ref", "buyer_observation",
                      "stop_snapshot", "delivery_end_at", "negotiation_id", "settlement_id",
                      "agreement", "agreement_start")
        payee = str(payment_setting("SELLER_ACCOUNT"))
        case_ref = str(deal_state.case_ref)
        record = poll_until(
            lambda: read_record(mediation_target, negotiation_id=deal_state.negotiation_id,
                                transaction=deal_state.settlement_id,
                                agreement=deal_state.agreement),
            lambda read: contest_count(read, case_ref=case_ref, payee=payee) > 0,
            bound=live_settings.poll_bound, interval=POLL_INTERVAL,
            what=f"the storefront's contest of case {case_ref}",
        )
        available = contested_available_at(record, case_ref=case_ref, payee=payee)
        assert available is not None, (
            f"case {case_ref}: the payee's answers carry "
            f"{contest_count(record, case_ref=case_ref, payee=payee)} contests, not one stating "
            f"the deal's available_at: {record}")
        start = math.floor(deal_state.agreement_start.timestamp())
        assert start <= available, (
            f"the storefront's contest states the deal available at {available}, before the "
            f"Agreement's start {start}")
        assert_contested_evidence(
            record, case_ref=case_ref, payee=payee, buyer=deal_state.agreement["buyer"],
            seller=deal_state.agreement["seller"], observation=deal_state.buyer_observation,
            stop_snapshot=deal_state.stop_snapshot, delivered_at=available,
            authority=mediation_target.account,
        )
        log.info("[lce11] Case %s holds the buyer's observation and the seller's contest, "
                 "available from %s", case_ref, available)


class LiveContestedEvidence12_AdjudicatorRuling:
    #: A case left unruled leaves this observation alone unproven.
    observations = (PAYER_STOPPED_RULING,)

    def test_lce12_the_adjudicators_ruling_over_the_payers_stop_matches_the_lane_twins(
        self, payments_config, mediation_target, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The ``contested-payer-end`` adjudicator of the deal's rule system
        rules the case on its own schedule once the storefront has answered it;
        the scenario calls no operator endpoint. The record is polled until the
        case is closed: with no ruling of it by the run's polling bound, the
        stage is a blocked skip naming ``ADJUDICATION_REQUIREMENT``, so this
        observation is unproven while the evidence stands. A ruling is held to
        the lane twin's assertion
        (``producer_assertions.assert_payer_stopped_case_ruled``): the filing
        and its protection of the part its payer stopped, the storefront's
        contest the one answer before the ruling, basis ``adjudicator`` and
        that adjudicator, so a ruling of an operator's or another's fails, a
        delivery end and a ``reverse``, every one applied, no stop of the
        authority's, the part's stop still the payer's, the reverse effect's
        amount reversed and no other, the extension lifted and the case closed;
        the ruling's delivery end and reverse amount are the adjudicator's, so
        not compared. No stage runs after it."""
        require_state(deal_state, "_case_contested", "case_ref", "delivery_end_at", "agreement",
                      "negotiation_id", "settlement_id", "payer_account")
        terms = deal_driver.rate_terms
        record, snapshot = _ruled_output(payments_config, mediation_target, live_settings, terms,
                                         deal_state, ruling_requirement=ADJUDICATION_REQUIREMENT)
        assert_adjudicator_ruled_stopped_part(
            record, snapshot, authority=mediation_target.account,
            payee=str(payment_setting("SELLER_ACCOUNT")), terms=terms, deal_state=deal_state)
        deal_state._ruling_applied = True
        log.info("[lce12] The adjudicator ruled case %s: reversed %s, case closed",
                 deal_state.case_ref, snapshot["parts"][terms.rate_part]["reversed"])


# ===========================================================================
# The payee's revision
# ===========================================================================

class LiveRevision07_SiteEndsTheLeaseUnheard:
    def test_lv07_the_site_terminates_the_lease_and_its_report_waits(
        self, payments_config, provisioning_client, storefront_admin_client,
        live_settings: LiveSettings, deal_driver: RecurringPurchaseDriver,
        deal_state: LiveRateState,
    ):
        """Once the payments authority holds the first period's earnings, the
        site's operator terminates the deal's lease, its report held by the
        module's event-delivery hold and the storefront, its loops held,
        hearing nothing (``rate_dispute_stages.terminate_the_lease_unheard``),
        as the lane twin's site does. The termination falls inside the rate
        part's second period, which ends at the start the payments authority
        recorded plus two periods, and the seller's end after that period's
        end: a run that reached this stage past it fails here, since the
        revision would have no earnings between the two ends to return. So
        does a term that would end before the seller files, at most the run's
        polling bound after the second period's end, naming the settings."""
        require_state(deal_state, "_first_period_held", "deal_lease",
                      "negotiation_id", "settlement_id", "payer_account", "agreement_end",
                      "_teardown_gate_armed")
        terms = deal_driver.rate_terms
        snapshot = _the_snapshot(payments_config, deal_state, terms)
        period = terms.period_seconds
        second_period_end = int(snapshot["parts"][terms.rate_part]["started"]) + 2 * period
        agreement_end = math.ceil(deal_state.agreement_end.timestamp())
        filed_by = second_period_end + live_settings.poll_bound_seconds
        assert filed_by < agreement_end, (
            f"the seller files by {filed_by}, the part's second period's end plus "
            f"LIVE.POLL_BOUND_SECONDS, at or past the Agreement's end {agreement_end}: "
            "LIVE.MAXIMUM_TERM_SECONDS must outlast two periods of LIVE.PERIOD_SECONDS "
            f"({period}) and the polling bound once the deal is delivered")
        assert injected_time.now() < second_period_end, (
            f"the part's second period ended at {second_period_end}, before the site's end: "
            "the first period's earnings were held too late for the site's end to fall inside "
            "it, so LIVE.POLL_BOUND_SECONDS must be shorter than LIVE.PERIOD_SECONDS "
            f"({period})")
        terminate_the_lease_unheard(provisioning_client, storefront_admin_client, deal_driver,
                                    deal_state)
        deal_state.second_period_end = second_period_end
        log.info("[lv07] The site terminated lease %s, unheard by the storefront; the part's "
                 "second period ends at %s", deal_state.deal_lease.lease_id, second_period_end)


class LiveRevision08_SecondPeriodHeld:
    def test_lv08_the_payments_authority_holds_the_second_periods_earnings(
        self, payments_config, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The payments authority earns the part's second period on its own
        schedule, so the snapshot is polled until it shows two periods earned
        and held, or the part stopped, bounded by the time left in the second
        period and the run's polling bound after it, as ``LiveDispute07``
        waits for the first; the part must still run, so the seller's end that
        follows falls after the second period's end."""
        require_state(deal_state, "second_period_end", "payer_account", "settlement_id")
        terms = deal_driver.rate_terms
        left = timedelta(seconds=max(0, deal_state.second_period_end - injected_time.now()))
        snapshot = _poll_snapshot(
            payments_config, deal_state, live_settings, terms,
            lambda read: _stopped(read, terms) or (_periods_earned(read, terms) >= 2
                                                   and _held(read, terms) > 0),
            "the second period's earnings held", bound=left + live_settings.poll_bound,
        )
        part = snapshot["parts"][terms.rate_part]
        assert part.get("stop") is None, (
            f"the part stopped before its second period's earnings were held: {part}")
        deal_state._second_period_held = True
        log.info("[lv08] Transaction %s after %s: %s periods earned, %s held",
                 deal_state.settlement_id, deal_state.second_period_end,
                 _periods_earned(snapshot, terms), part["held"])


class LiveRevision09_StorefrontFilesAsPayee:
    def test_lv09_the_administrators_end_files_as_the_payee(
        self, storefront_admin_client, live_settings: LiveSettings, deal_state: LiveRateState,
    ):
        """The storefront's administrator ends the delivery as a failure and
        the storefront, which has not heard of the site's end, files
        ``delivery_end`` as the payee at its own later end, as the seller's
        filing does (``_the_storefront_files_as_payee``)."""
        require_state(deal_state, "_second_period_held", "negotiation_id", "settlement_id")
        deal_state._deal_ending = True
        deal_state.delivery_end_at, deal_state.case_ref = _the_storefront_files_as_payee(
            storefront_admin_client, deal_state, live_settings)
        log.info("[lv09] Operator end of Agreement %s at %s filed as case %s",
                 deal_state.negotiation_id, deal_state.delivery_end_at, deal_state.case_ref)


class LiveRevision10_EarlierRulingRead:
    def test_lv10_the_sellers_filing_is_ruled_and_closed(
        self, payments_config, mediation_target, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The hosted dispute authority rules the payee's filing mechanically
        and closes it, held to the lane twin's assertion as the seller's filing
        is (``_the_sellers_filing_ruled``); a spot option states no
        premature-stop penalty, so the ruling carries none. That case is the
        one the revision revises."""
        require_state(deal_state, "_second_period_held", "case_ref", "delivery_end_at",
                      "agreement", "negotiation_id", "settlement_id", "payer_account")
        snapshot = _the_sellers_filing_ruled(payments_config, mediation_target, live_settings,
                                             deal_driver, deal_state)
        deal_state.earlier_case_ref = deal_state.case_ref
        deal_state._earlier_ruled = True
        part = snapshot["parts"][deal_driver.rate_terms.rate_part]
        log.info("[lv10] Case %s ruled and closed: stopped at %s, reversed %s",
                 deal_state.case_ref, part["stop"].get("effectiveAt"), part["reversed"])


def _the_storefront_files_the_revision(provisioning_client: Any, storefront_admin_client: Any,
                                      deal_driver: RecurringPurchaseDriver,
                                      deal_state: LiveRateState) -> tuple[int, str]:
    """One event-delivery step and one servicing step record the site's end
    as the deal's end, cause ``termination``, and the storefront files the
    payee's ``delivery_end`` for it at once, a case of its own the hosted
    authority accepts (``rate_dispute_stages.file_the_revision``). The site's
    end the storefront recorded, earlier than the end recorded before it at
    ``delivery_end_at`` and inside the part's second period, and the
    revision's case."""
    read, revision = file_the_revision(provisioning_client, storefront_admin_client,
                                       deal_driver, deal_state)
    ended_at = read.delivery.recorded_end.ended_at
    assert ended_at < deal_state.delivery_end_at, (
        f"the site's end {ended_at} is not earlier than the end recorded before it, "
        f"{deal_state.delivery_end_at}")
    second_period_start = deal_state.second_period_end - deal_driver.rate_terms.period_seconds
    assert second_period_start <= ended_at < deal_state.second_period_end, (
        f"the site's end {ended_at} is outside the part's second period, "
        f"{second_period_start} to {deal_state.second_period_end}")
    return ended_at, revision


def _the_revision_ruled(payments_config: Any, mediation_target: MediationTarget,
                        settings: LiveSettings, deal_driver: RecurringPurchaseDriver,
                        deal_state: LiveRateState) -> dict[str, Any]:
    """The authority's record polled until the revision's case is closed,
    then the record and the payments snapshot held to the lane twin's
    revision assertion (``assert_payee_revision_ruled``) with the Agreement's
    premature-stop penalty, whichever case it revises: the assertion reads the
    earlier case's ruling from the record and expects the penalty only where
    that ruling took none, so the revision module's spot deal and the site-end
    module's deal pass the same term; the snapshot."""
    terms = deal_driver.rate_terms
    record, snapshot = _ruled_output(payments_config, mediation_target, settings, terms,
                                     deal_state)
    assert_payee_revision_ruled(
        record, snapshot, case_ref=str(deal_state.case_ref),
        earlier_case_ref=str(deal_state.earlier_case_ref),
        payee=str(payment_setting("SELLER_ACCOUNT")), claimed_end=deal_state.site_ended_at,
        authority=mediation_target.account,
        penalty=premature_stop_penalty(deal_state.agreement),
        period_price=terms.period_gross, period_seconds=terms.period_seconds,
        part=terms.rate_part,
    )
    return snapshot


class LiveRevision11_StorefrontFilesTheRevision:
    def test_lv11_the_site_report_and_a_servicing_step_file_the_revision(
        self, provisioning_client, storefront_admin_client,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """One event-delivery step and one servicing step record the site's
        end as the deal's end, cause ``termination``, and the storefront files
        the payee's ``delivery_end`` for it at once, a case of its own the
        hosted authority accepts (``_the_storefront_files_the_revision``).
        The site's end is the one the storefront recorded: earlier than the
        seller's, and inside the part's second period."""
        require_state(deal_state, "_earlier_ruled", "earlier_case_ref", "delivery_end_at",
                      "second_period_end", "negotiation_id")
        ended_at, revision = _the_storefront_files_the_revision(
            provisioning_client, storefront_admin_client, deal_driver, deal_state)
        deal_state.site_ended_at = ended_at
        deal_state.case_ref = revision
        deal_state._revision_filed = True
        log.info("[lv11] Recorded end termination at %s; revision %s filed", ended_at, revision)


class LiveRevision12_RevisionRulingRead:
    def test_lv12_the_authoritys_ruling_of_the_revision_matches_the_lane_twins(
        self, payments_config, mediation_target, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The hosted dispute authority recognises the filing as a revision of
        the closed case from its own record and rules it mechanically, on its
        own schedule; the scenario calls no operator endpoint. Its record is
        polled until the revision's case is closed, and the record and snapshot
        are held to the lane twin's assertion (``_the_revision_ruled``,
        ``producer_assertions.assert_payee_revision_ruled``): the revision
        filed once by the payee after the earlier case closed, claiming the
        site's end and naming no earlier case, protected by its own extension;
        basis ``payee_filed``, the delivery end at the site's end, a stop there
        returning its period whose reversal is what the part's stop settled
        beyond what a stop at the site's end keeps, net of the earlier ruling's
        reversals; no penalty, the earlier ruling under a spot option having
        taken none and the Agreement stating none; the extension lifted and the
        case closed. No stage runs after it."""
        require_state(deal_state, "_revision_filed", "case_ref", "earlier_case_ref",
                      "site_ended_at", "agreement", "negotiation_id", "settlement_id",
                      "payer_account")
        snapshot = _the_revision_ruled(payments_config, mediation_target, live_settings,
                                       deal_driver, deal_state)
        deal_state._ruling_applied = True
        part = snapshot["parts"][deal_driver.rate_terms.rate_part]
        log.info("[lv12] Revision %s ruled: reversed %s, held %s, case closed",
                 deal_state.case_ref, part["reversed"], part["held"])


# ===========================================================================
# The site's end before the buyer's case
# ===========================================================================

class LiveSiteEnd08_SiteEndsTheLeaseUnheard:
    def test_lse08_the_site_terminates_the_lease_and_its_report_waits(
        self, payments_config, provisioning_client, storefront_admin_client,
        live_settings: LiveSettings, verify_site_report: SiteReportVerifier,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """Once the payments authority holds the first period's earnings, the
        site's operator terminates the deal's lease, its report held by the
        module's event-delivery hold and the storefront, its loops held,
        hearing nothing (``rate_dispute_stages.terminate_the_lease_unheard``),
        as the lane twin's site does. The site's end is the instant the site
        recorded in its one lease-ended report, read from the lease, its
        signature verified against the site's pinned identity and its binding
        to the deal's reservation (``verify_site_report``, the domain's live
        conftest's), its cause ``termination``.

        The buyer surrenders ``SURRENDER_AFTER_SITE_END_SECONDS`` after it,
        inside the rate part's second period, which ends at the start the
        payments authority recorded plus two periods, so the revision has the
        earnings between the site's end and the surrender to return. Before the
        termination, the earliest the surrender can fall, the runner's clock
        now plus that offset, is held inside the second period and before the
        Agreement's end, so a run that reached this stage too late, or whose
        term would end first, fails here naming the settings rather than after
        ending the lease; ``LiveSiteEnd09`` holds the surrender's own receipt
        to both."""
        require_state(deal_state, "_first_period_held", "deal_lease", "negotiation_id",
                      "settlement_id", "payer_account", "agreement_end", "_teardown_gate_armed")
        terms = deal_driver.rate_terms
        snapshot = _the_snapshot(payments_config, deal_state, terms)
        period = terms.period_seconds
        second_period_end = int(snapshot["parts"][terms.rate_part]["started"]) + 2 * period
        surrender_by = injected_time.now() + SURRENDER_AFTER_SITE_END_SECONDS
        assert surrender_by < second_period_end, (
            f"the buyer surrenders at {surrender_by}, {SURRENDER_AFTER_SITE_END_SECONDS} seconds "
            f"after the site's end, at or past the part's second period's end {second_period_end}: "
            "the first period's earnings were held too late, so LIVE.PERIOD_SECONDS "
            f"({period}) must outlast LIVE.POLL_BOUND_SECONDS by more than "
            f"{SURRENDER_AFTER_SITE_END_SECONDS} seconds")
        agreement_end = math.ceil(deal_state.agreement_end.timestamp())
        assert surrender_by < agreement_end, (
            f"the buyer surrenders at {surrender_by}, at or past the Agreement's end "
            f"{agreement_end}: LIVE.MAXIMUM_TERM_SECONDS must outlast the first period and "
            f"{SURRENDER_AFTER_SITE_END_SECONDS} seconds once the deal is delivered")
        terminate_the_lease_unheard(provisioning_client, storefront_admin_client, deal_driver,
                                    deal_state)
        reservation = deal_state.deal_lease.lease_id
        lease = lease_view(provisioning_client, reservation)
        ends = [verify_site_report(report, reservation) for report in lease.end_reports]
        assert [end.cause for end in ends] == ["termination"], ends
        deal_state.site_ended_at = ends[0].effective_at
        deal_state.second_period_end = second_period_end
        log.info("[lse08] The site terminated lease %s at %s, unheard by the storefront; the "
                 "part's second period ends at %s", deal_state.deal_lease.lease_id,
                 deal_state.site_ended_at, second_period_end)


def surrendered_end(*, receipt: int, stopped_at: int) -> tuple[str, int]:
    """The cause and instant of the end a storefront records for a deal its buyer
    surrendered: the earlier of the surrender, at the ``receipt`` its own clock
    gave, and the payer's stop, at ``stopped_at`` on the payments authority's,
    and the surrender where the two are one instant. The buyer sends the stop
    first, and neither party's clock is ahead of the other's by any rule, so a
    run meets either."""
    return ("payer", stopped_at) if stopped_at < receipt else ("buyer_surrender", receipt)


class LiveSiteEnd09_BuyerSurrendersUnheard:
    def test_lse09_the_buyers_surrender_is_acknowledged_by_the_unhearing_storefront(
        self, purchase_cli, payments_config, lane_time, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """``SURRENDER_AFTER_SITE_END_SECONDS`` after the site's end, which the
        site recorded, reached by waiting for it, the buyer's ``market end
        --end-now-regardless``, as the lane twin's buyer ends the deal
        (``rate_dispute_stages.surrender_by_the_buyers_end``): its surrender,
        its stop and its filing each accepted. The storefront, which has not
        heard of the site's end, acknowledges the surrender in a signed receipt
        carrying its concurrence, at an instant inside the part's second
        period, and records as the deal's end the earlier of that surrender and
        the payer's stop the payments authority recorded (``surrendered_end``),
        which is later than the site's end, the evidence the revision brings,
        with no filing of its own; the buyer files ``delivery_end(cause=payer)``
        from that receipt, the case the authority rules next, the same command
        run again while that filing is pending (``sent_until_answered``), which
        resumes each request under its own key. The receipt
        falls before the Agreement's end, or the term end stops the part
        first: a run where it does not fails naming the setting."""
        require_state(deal_state, "site_ended_at", "second_period_end", "purchase_run",
                      "negotiation_id", "settlement_id", "payer_account", "agreement",
                      "agreement_end")
        reach_lane_instant(lane_time, deal_state.site_ended_at + SURRENDER_AFTER_SITE_END_SECONDS,
                           fixed_by_agreement=False, recorded_by_authority=True,
                           bound=live_settings.reach_bound)
        deal_state._deal_ending = True
        progress = sent_until_answered(
            lambda: surrender_by_the_buyers_end(purchase_cli, deal_driver, deal_state),
            lambda ended: ended.case.status, bound=live_settings.poll_bound,
            what="the buyer's filing of its surrender",
        )
        assert (progress.payment.status, progress.delivery.status, progress.case.status) == (
            "accepted", "accepted", "accepted"), progress
        acknowledgement = progress.acknowledgement
        assert acknowledgement is not None, progress
        assert acknowledgement.selected_end.cause == "buyer_surrender", acknowledgement
        assert acknowledgement.signed_delivery_end_claim is not None, acknowledgement
        receipt = int(acknowledgement.receipt_at)
        assert deal_state.site_ended_at < receipt < deal_state.second_period_end, (
            f"the surrender's receipt at {receipt} is not after the site's end "
            f"{deal_state.site_ended_at} and inside the part's second period, which ends at "
            f"{deal_state.second_period_end}")
        agreement_end = math.ceil(deal_state.agreement_end.timestamp())
        assert receipt < agreement_end, (
            f"the surrender's receipt at {receipt} falls at or past the Agreement's end "
            f"{agreement_end}: LIVE.MAXIMUM_TERM_SECONDS must outlast the first period and "
            f"{SURRENDER_AFTER_SITE_END_SECONDS} seconds once the deal is delivered")
        terms = deal_driver.rate_terms
        part = live_rate_part(_the_snapshot(payments_config, deal_state, terms), terms)
        cause, ended_at = surrendered_end(receipt=receipt,
                                          stopped_at=int(part["stop"]["effectiveAt"]))
        assert deal_state.site_ended_at < ended_at, (
            f"the deal's end at {ended_at}, cause {cause}, is not after the site's end "
            f"{deal_state.site_ended_at}, so the site's report is no earlier evidence for the "
            "storefront to revise its end by")
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        end = read.delivery.recorded_end
        assert end is not None and (end.cause, end.ended_at) == (cause, ended_at), read.delivery
        assert read.filings == [], read.filings
        filing = progress.case.filing
        assert filing is not None, progress
        deal_state.case_ref = str(filing.case_ref)
        deal_state.delivery_end_at = receipt
        deal_state.buyer_end = progress.model_dump(mode="json")
        log.info("[lse09] The buyer surrendered Agreement %s at %s; case %s filed",
                 deal_state.negotiation_id, receipt, deal_state.case_ref)


class LiveSiteEnd10_SurrenderRulingRead:
    def test_lse10_the_authoritys_ruling_of_the_surrender_matches_the_lane_twins(
        self, payments_config, mediation_target, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The hosted dispute authority rules the buyer's claim the payee
        concurs in mechanically, on its own schedule, as it documents; the
        scenario calls no operator endpoint. Its record is polled until the
        case is closed, and the snapshot is held to the payer's stop, charging
        the started second period (``producer_assertions.assert_payer_stop``),
        and the record and snapshot to the lane twin's assertion
        (``producer_assertions.assert_payer_surrender_ruled``): basis
        ``payee_signed``, the delivery end at the surrender's receipt, a
        ``stop`` there under the payer's ``charged`` treatment answered by the
        payer's own stop, the reversal of any period that stop charged beyond
        one at the delivery end, the extension lifted and the case closed. That
        case is the one the revision revises."""
        require_state(deal_state, "case_ref", "delivery_end_at", "site_ended_at", "agreement",
                      "negotiation_id", "settlement_id", "payer_account")
        terms = deal_driver.rate_terms
        record, snapshot = _ruled_output(payments_config, mediation_target, live_settings, terms,
                                         deal_state)
        payer = str(deal_state.payer_account)
        assert_payer_stop(snapshot, payer=payer, period_price=terms.period_gross,
                          period_seconds=terms.period_seconds, part=terms.rate_part)
        assert_payer_surrender_ruled(
            record, snapshot, case_ref=str(deal_state.case_ref), payer=payer,
            seller=deal_state.agreement["seller"], claimed_end=deal_state.delivery_end_at,
            authority=mediation_target.account, period_price=terms.period_gross,
            period_seconds=terms.period_seconds, part=terms.rate_part,
        )
        deal_state.earlier_case_ref = deal_state.case_ref
        deal_state._earlier_ruled = True
        part = snapshot["parts"][terms.rate_part]
        log.info("[lse10] Case %s ruled and closed: the payer's stop at %s, reversed %s",
                 deal_state.case_ref, part["stop"].get("effectiveAt"), part["reversed"])


class LiveSiteEnd11_StorefrontFilesTheRevision:
    def test_lse11_the_site_report_and_a_servicing_step_file_the_revision(
        self, provisioning_client, storefront_admin_client,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """One event-delivery step and one servicing step record the site's
        end as the deal's end, cause ``termination``, at the instant the site's
        report states, earlier than the surrender's and inside the part's
        second period, and the storefront files the payee's ``delivery_end``
        for it at once, its first filing, a case of its own the hosted
        authority accepts (``_the_storefront_files_the_revision``), as the lane
        twin's ``Revision12`` does."""
        require_state(deal_state, "_earlier_ruled", "earlier_case_ref", "delivery_end_at",
                      "site_ended_at", "second_period_end", "negotiation_id")
        ended_at, revision = _the_storefront_files_the_revision(
            provisioning_client, storefront_admin_client, deal_driver, deal_state)
        assert ended_at == deal_state.site_ended_at, (
            f"the storefront recorded the site's end at {ended_at}, and the site's report states "
            f"{deal_state.site_ended_at}")
        deal_state.case_ref = revision
        deal_state._revision_filed = True
        log.info("[lse11] Recorded end termination at %s; revision %s filed", ended_at, revision)


class LiveSiteEnd12_RevisionRulingRead:
    def test_lse12_the_authoritys_ruling_of_the_revision_matches_the_lane_twins(
        self, payments_config, mediation_target, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The hosted dispute authority recognises the payee's filing as a
        revision of the buyer's closed case from its own record and rules it
        mechanically, on its own schedule; the scenario calls no operator
        endpoint. Its record is polled until the revision's case is closed, and
        the record and snapshot are held to the lane twin's assertion
        (``_the_revision_ruled``,
        ``producer_assertions.assert_payee_revision_ruled``): basis
        ``payee_filed``, the delivery end at the site's end, a stop there on
        the part the payer stopped, whose reversal is what the payer's stop
        settled beyond what a stop at the site's end keeps, and the Agreement's
        premature-stop penalty, the first the deal takes, the payee-signed
        ruling of the surrender having taken none; the extension lifted and the
        case closed. No stage runs after it."""
        require_state(deal_state, "_revision_filed", "case_ref", "earlier_case_ref",
                      "site_ended_at", "agreement", "negotiation_id", "settlement_id",
                      "payer_account")
        snapshot = _the_revision_ruled(payments_config, mediation_target, live_settings,
                                       deal_driver, deal_state)
        deal_state._ruling_applied = True
        part = snapshot["parts"][deal_driver.rate_terms.rate_part]
        log.info("[lse12] Revision %s ruled: reversed %s, held %s, case closed",
                 deal_state.case_ref, part["reversed"], part["held"])


# ===========================================================================
# A never-delivered deal's setup charge returned
# ===========================================================================

#: How long past the delivery deadline the undelivered module steps the
#: storefront's servicing: the storefront records non-delivery only once its
#: own clock is past the deadline, and its clock and the runner's differ.
DEADLINE_MARGIN_SECONDS = 10


def live_delivery_deadline(snapshot: Mapping[str, Any], *, start: int, allowance: int) -> int:
    """The Agreement's delivery deadline as the storefront counts it: the
    accepted ``allowance`` after the later of the Agreement's ``start`` and the
    approval the snapshot's signed receipt records. On wall time the buyer
    approves after it accepts, so the approval is the later instant."""
    return max(start, int(snapshot["receipt"]["receipt"]["approvedAt"])) + allowance


class LiveUndelivered05_NothingDeliveredAtTheStart:
    def test_lu05_the_create_gate_holds_delivery_back_at_the_start(
        self, payments_config, provisioning_client, storefront_admin_client, mediation_target,
        rule_system: str, lane_time, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The Agreement names the recommended adjudication, as
        ``LiveDispute07`` checks it. The create job stays at the gate
        ``Stage07a`` armed, which no stage releases and the module's cleanup
        opens; the Agreement's start, an instant it fixes, is reached by
        waiting for it and the storefront's delivery re-drive steps once: the
        fulfillment is still dispatching, the site has activated nothing, the
        payments authority records no rate start, and the storefront reads the
        deal undelivered, as the lane twin's ``Undelivered05`` reads them
        (``rate_servicing_stages.lease_unavailable``)."""
        require_state(deal_state, "_live_labelled", "fulfillment_id", "provisioning_gate_armed",
                      "agreement", "agreement_start", "negotiation_id", "payer_account",
                      "settlement_id")
        _require_the_recommended_adjudication(mediation_target, rule_system, deal_state)
        reach_lane_instant(lane_time, math.ceil(deal_state.agreement_start.timestamp()),
                           fixed_by_agreement=True, bound=live_settings.reach_bound)
        advance_storefront(storefront_admin_client, DELIVERY_RECOVERY)
        status = provisioning_client.get_fulfillment_status_sync(
            deal_state.fulfillment_id).to_dict()
        assert status.get("state") == "dispatching", status
        held, lease = lease_unavailable(deal_driver, deal_state, activated=False)
        terms = deal_driver.rate_terms
        rate = live_rate_part(_the_snapshot(payments_config, deal_state, terms), terms)
        assert rate.get("started") is None, rate
        deal_state.deal_lease = held
        deal_state.lease_id = lease.get("id")
        deal_state.reserved_resource_id = deal_driver.reserved_resource_id
        deal_state._undelivered_at_start = True
        log.info("[lu05] Agreement %s at its start: fulfillment %s dispatching, no rate start",
                 deal_state.negotiation_id, deal_state.fulfillment_id)


class LiveUndelivered08_StorefrontFilesUndelivered:
    def test_lu08_past_the_deadline_the_storefront_files_the_deal_undelivered(
        self, payments_config, storefront_admin_client, lane_time, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The Agreement's delivery deadline, its accepted allowance after the
        later of its start and the approval the payments authority's receipt
        records (``live_delivery_deadline``), is passed by waiting
        ``DEADLINE_MARGIN_SECONDS`` beyond it, and the storefront's servicing
        steps once, as the lane twin's does: it records
        the seller's non-delivery at the deadline and files ``delivery_end`` as
        the payee with ``delivered: false`` for the Agreement's start, which the
        hosted dispute authority accepts; its read shows that one filing
        accepted. A storefront holding no dispute credential for the
        Agreement's authority reports it on the read, the topology's unmet
        requirement, a blocked skip naming it."""
        require_state(deal_state, "_undelivered_at_start", "agreement", "agreement_start",
                      "negotiation_id", "settlement_id", "payer_account")
        terms = deal_driver.rate_terms
        deadline = live_delivery_deadline(
            _the_snapshot(payments_config, deal_state, terms),
            start=int(deal_state.agreement_start.timestamp()),
            allowance=delivery_allowance(deal_state.agreement))
        reach_lane_instant(lane_time, deadline + DEADLINE_MARGIN_SECONDS,
                           fixed_by_agreement=True, recorded_by_authority=True,
                           bound=live_settings.reach_bound)
        deal_state._deal_ending = True
        advance_storefront(storefront_admin_client, deal_driver.servicing_loop)
        read = deal_driver.lifecycle_read(deal_state.negotiation_id)
        if storefront_credential_missing(read):
            pytest.skip(f"blocked: {CREDENTIAL_REQUIREMENT}")
        end = read.delivery.recorded_end
        assert end is not None and end.ended_at == deadline, (
            f"the storefront recorded no end at the delivery deadline {deadline}: {read.delivery}")
        assert [filing.outcome.status for filing in read.filings] == ["accepted"], read.filings
        filing = read.filings[0].outcome.filing
        assert filing is not None, read.filings
        deal_state.case_ref = str(filing.case_ref)
        log.info("[lu08] Agreement %s undelivered past its deadline %s: case %s filed",
                 deal_state.negotiation_id, deadline, deal_state.case_ref)


class LiveUndelivered09_SetupChargeReturned:
    def test_lu09_the_authoritys_ruling_returns_the_setup_charge_and_everything_paid(
        self, payments_config, mediation_target, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The hosted dispute authority rules the payee's filing for a deal
        never delivered mechanically, on its own schedule; the scenario calls
        no operator endpoint. Its record is polled until the case is closed,
        and the record and snapshot are held to the lane twin's assertion
        (``producer_assertions.assert_non_delivery_ruled``): the filing
        claiming ``delivery_end`` at the Agreement's start with
        ``delivered: false``; the setup charge reversed whole, the rate part
        stopped returning everything it reserved, and the Agreement's penalty
        finding nothing left to take, so the payer has back everything it paid;
        the case closed. No stage runs after it."""
        require_state(deal_state, "case_ref", "agreement", "agreement_start", "negotiation_id",
                      "payer_account", "settlement_id")
        terms = deal_driver.rate_terms
        record, snapshot = _ruled_output(payments_config, mediation_target, live_settings, terms,
                                         deal_state)
        assert_non_delivery_ruled(
            record, snapshot, case_ref=str(deal_state.case_ref),
            payee=str(payment_setting("SELLER_ACCOUNT")),
            agreement_start=int(deal_state.agreement_start.timestamp()),
            authority=mediation_target.account,
            penalty=premature_stop_penalty(deal_state.agreement),
            period_price=terms.period_gross, period_seconds=terms.period_seconds,
            rate_part=terms.rate_part, setup_amount=terms.setup_amount,
        )
        deal_state._ruling_applied = True
        log.info("[lu09] Case %s ruled: the setup charge of %s returned, the rate part reversed %s",
                 deal_state.case_ref, terms.setup_amount,
                 snapshot["parts"][terms.rate_part]["reversed"])


# ===========================================================================
# The setup charge alone held
# ===========================================================================

class LiveSetupAlone08_SetupChargeAloneHeld:
    def test_la08_a_minute_into_the_first_period_only_the_setup_charge_is_held(
        self, payments_config, mediation_target, rule_system: str, lane_time,
        live_settings: LiveSettings, deal_driver: RecurringPurchaseDriver,
        deal_state: LiveRateState,
    ):
        """The Agreement names the recommended adjudication, as ``LiveDispute07``
        checks it, and states a premature-stop penalty above the setup charge,
        so a penalty capped at what the parts hold takes the setup charge
        alone; a lower one is the topology's unmet requirement, a blocked skip
        naming it. A minute into the first period, the rate part's start the
        authority recorded plus ``STOP_INTO_PERIOD_SECONDS``, reached by
        waiting for it, the setup's once part holds the setup charge whole and
        the rate part, running, has earned no period and holds nothing, as the
        lane twin's ``PenaltyCap07`` reads them; a stage reached past the first
        period fails naming the period."""
        require_state(deal_state, "_live_labelled", "_accepted_money_shown",
                      "_teardown_gate_armed", "payer_account", "settlement_id", "agreement")
        _require_the_recommended_adjudication(mediation_target, rule_system, deal_state)
        terms = deal_driver.rate_terms
        assert terms.setup_amount is not None, "the setup charge alone needs a setup-priced option"
        penalty = premature_stop_penalty(deal_state.agreement)
        if penalty <= terms.setup_amount:
            pytest.skip(f"blocked: the Agreement's premature-stop penalty {penalty} is not above "
                        f"its setup charge {terms.setup_amount}, which the topology's storefront "
                        "states (e2e-tests/README.md, \"Live verification\")")
        started = int(live_rate_part(_the_snapshot(payments_config, deal_state, terms),
                                     terms)["started"])
        reach_lane_instant(lane_time, started + STOP_INTO_PERIOD_SECONDS, fixed_by_agreement=False,
                           recorded_by_authority=True, bound=live_settings.reach_bound)
        assert injected_time.now() < started + terms.period_seconds, (
            f"the part's first period ended at {started + terms.period_seconds} before the "
            "setup charge was read held alone: LIVE.PERIOD_SECONDS must be longer")
        snapshot = _the_snapshot(payments_config, deal_state, terms)
        setup, rate = snapshot["parts"][0], snapshot["parts"][terms.rate_part]
        assert (int(setup["held"]), int(setup["released"])) == (terms.setup_amount, 0), setup
        assert (_periods_earned(snapshot, terms), int(rate["held"])) == (0, 0), rate
        assert rate.get("stop") is None, rate
        deal_state._ready_to_file = True
        log.info("[la08] Transaction %s: the setup charge of %s held alone",
                 deal_state.settlement_id, terms.setup_amount)


class LiveSetupAlone10_SetupChargeAloneTaken:
    def test_la10_the_authoritys_ruling_takes_the_setup_charge_alone(
        self, payments_config, mediation_target, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The hosted dispute authority rules the payee's filing mechanically,
        held to the lane twin's assertion as the seller's filing is
        (``_the_sellers_filing_ruled``, its setup part the option's once part):
        the authority's stop returns the period it falls in, so the rate part
        earns nothing, and the Agreement's penalty, above every holding, takes
        what the parts then hold, the setup charge alone, reversed whole to the
        payer, as the lane twin's ``PenaltyCap10`` holds it. An authority stop
        past the first period, whose earnings it reverses, fails naming the
        settings that leave the ruling time inside it. No stage runs after it."""
        require_state(deal_state, "case_ref", "delivery_end_at", "agreement", "negotiation_id",
                      "settlement_id", "payer_account")
        terms = deal_driver.rate_terms
        snapshot = _the_sellers_filing_ruled(payments_config, mediation_target, live_settings,
                                             deal_driver, deal_state)
        setup, rate = snapshot["parts"][0], snapshot["parts"][terms.rate_part]
        first_period_end = int(rate["started"]) + terms.period_seconds
        assert int(rate["stop"]["effectiveAt"]) < first_period_end, (
            f"the authority's stop at {rate['stop']['effectiveAt']} fell past the part's first "
            f"period, ended at {first_period_end}, so the rate part earned a period: "
            "LIVE.PERIOD_SECONDS must outlast the filing and the authority's ruling, which "
            "LIVE.POLL_BOUND_SECONDS bounds")
        assert (int(setup["held"]), int(setup["reversed"])) == (0, terms.setup_amount), setup
        assert (int(rate["held"]), int(rate["released"]), int(rate["reversed"])) == (0, 0, 0), rate
        deal_state._ruling_applied = True
        log.info("[la10] Case %s ruled: the penalty took the setup charge of %s alone",
                 deal_state.case_ref, terms.setup_amount)


# ===========================================================================
# A case over a rate part already paid out
# ===========================================================================

def _release_at(part: Mapping[str, Any]) -> int:
    """The instant the stopped part's hold releases, as the snapshot states it."""
    return int(datetime.fromisoformat(str(part["releaseAt"]).replace("Z", "+00:00")).timestamp())


class LivePaidOut08_PartPaidOut:
    def test_lpo08_the_stopped_part_pays_out_at_its_release(
        self, payments_config, mediation_target, rule_system: str, lane_time,
        live_settings: LiveSettings, deal_driver: RecurringPurchaseDriver,
        deal_state: LiveRateState,
    ):
        """The Agreement names the recommended adjudication, as ``LiveDispute07``
        checks it. The buyer's stop ended the part, whose hold runs from its
        stop for the Agreement's dispute window: the release instant the
        authority's signed snapshot states is reached by waiting for it, and
        the snapshot polled until the part has paid out what its stop settled,
        the started period, holding nothing, as the lane twin's ``PaidOut10``
        reads it. The ``short_filing_window`` fixture, which the module takes
        before any stage, held that window inside the run's term."""
        require_state(deal_state, "buyer_end", "payer_account", "settlement_id", "agreement")
        _require_the_recommended_adjudication(mediation_target, rule_system, deal_state)
        terms = deal_driver.rate_terms
        part = live_rate_part(_the_snapshot(payments_config, deal_state, terms), terms)
        assert part.get("stop") and part.get("releaseAt") and int(part["released"]) == 0, part
        release = _release_at(part)
        reach_lane_instant(lane_time, release + 1, fixed_by_agreement=False,
                           recorded_by_authority=True, bound=live_settings.reach_bound)
        snapshot = _poll_snapshot(
            payments_config, deal_state, live_settings, terms,
            lambda read: int(read["parts"][terms.rate_part]["released"]) > 0,
            f"the stopped part paid out at its release {release}",
        )
        part = snapshot["parts"][terms.rate_part]
        assert (int(part["held"]), int(part["released"])) == (0, terms.period_gross), part
        assert int(part["stop"]["settled"]["gross"]) == terms.period_gross, part
        deal_state.delivery_end_at = int(part["stop"]["effectiveAt"])
        deal_state._part_paid_out = True
        log.info("[lpo08] Transaction %s paid out %s at its release %s",
                 deal_state.settlement_id, part["released"], release)


class LivePaidOut09_BuyerFilesOverThePaidOutPart:
    def test_lpo09_the_buyers_filing_is_dismissed_with_nothing_held(
        self, payments_config, mediation_target, live_settings: LiveSettings,
        buyer_evidence: Path, deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The buyer files ``delivery_end`` at its stop's instant through the
        mediation kit's dispute adapter, as the lane twin's does. Payments will
        not extend a stopped part holding nothing, so the hosted dispute
        authority accepts the filing with the part ``not_held`` because it
        ``paid_out``, and dismisses the case on its own schedule; its record
        is polled until the case is closed, and the record, the snapshot read
        before the filing and the one after are held to the lane twin's
        assertion (``producer_assertions.assert_paid_out_case_dismissed``):
        dismissed ``nothing_held``, no ruling, no payment event from the
        authority, and the part as it was. No stage runs after it."""
        require_state(deal_state, "_part_paid_out", "delivery_end_at", "negotiation_id",
                      "settlement_id", "agreement", "payer_account")
        terms = deal_driver.rate_terms
        before = _the_snapshot(payments_config, deal_state, terms)
        outcome = _the_buyer_files(mediation_target, buyer_evidence, deal_state, live_settings)
        assert outcome.status == "accepted" and outcome.filing is not None, outcome
        assert [(part.part, part.status, part.reason) for part in outcome.filing.parts] == [
            (str(terms.rate_part), "not_held", "paid_out")], outcome
        deal_state.case_ref = str(outcome.filing.case_ref)
        record, snapshot = _ruled_output(payments_config, mediation_target, live_settings, terms,
                                         deal_state)
        assert_paid_out_case_dismissed(
            record, before, snapshot, case_ref=str(deal_state.case_ref),
            payer=str(deal_state.payer_account), claimed_end=deal_state.delivery_end_at,
            authority=mediation_target.account, part=terms.rate_part,
        )
        log.info("[lpo09] Case %s over paid-out transaction %s dismissed with nothing held",
                 deal_state.case_ref, deal_state.settlement_id)
