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
before the rate part. The undelivered deal's create job stays at its gate past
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
(``LiveDispute07``), or, for the setup modules, until the instant their
filing is made at, and files as its lane twin does, through the same client
code (``rate_dispute_stages.py``'s functions, or for the undelivered deal one
servicing step, as ``rate_servicing_stages.NonDelivery08`` files): the
storefront's own filing as the payee, or the buyer's filing and the
storefront's contest. It then polls the hosted dispute authority's signed
record, read as the buyer through the mediation kit's public client, until the
case is closed, bounded (``live_verification.await_case_closed``), and asserts
on the record and the payments snapshot through the lane twin's shared dispute
assertion. The ruling is the authority's own: a mechanical ruling of the
payee's filing, which it documents, or, for the contested case, a person's
decision, which reaches the scenario only through a ruling policy the topology
applies. No stage calls an operator endpoint, and a topology applying no policy
leaves the contested case's ruling unproven, naming the requirement; a
storefront holding no dispute credential, which its refusal of the seller's
filing or its lifecycle read before the contest or after the undelivered deal's
servicing step shows, leaves what needs it unproven the same way.

The revision module extends the seller's filing on a spot deal, as its lane
twin, ``e2e_vm_rate_dispute``'s earlier evidence after a filed end, does.
Before its holds and purchase, its ``mechanical_revisions`` fixture reads the
advertisement of the dispute authority the buyer's registry recommends through
the mediation kit's public client: an authority whose
``automatic_rulings.delivery_end`` names no ``revisions``, or whose description
the vendored contract's schema refuses, is the topology's unmet requirement, a
blocked skip naming it (``revision_requirement_unmet``), so the revision is
unproven. Once the
first period's earnings are held, with event delivery and the storefront's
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
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

import injected_time
import pytest
from jsonschema.exceptions import ValidationError as SchemaValidationError
from market_arkhai_mediation.client import MediationProtocolError
from market_arkhai_payments import ArkhaiPaymentsConfig
from market_deal_lifecycle_contracts.models import LifecycleRead

from tests.e2e.roles.helpers import live_verification
from tests.e2e.roles.helpers.compute_deal import advance_storefront
from tests.e2e.roles.helpers.domain_deal import require_state
from tests.e2e.roles.helpers.lane_time import poll_until
from tests.e2e.roles.helpers.live_verification import (
    POLL_INTERVAL,
    LiveSettings,
    Provenance,
    await_case_closed,
)
from tests.e2e.roles.helpers.mediation import (
    MediationTarget,
    describe_authority,
    live_mediation,
    pinned_authority_difference,
    read_record,
    recommended_authority,
)
from tests.e2e.roles.helpers.payments import live_payments, payment_setting
from tests.e2e.roles.helpers.producer_assertions import (
    assert_contested_case_ruled,
    assert_funds_exhausted,
    assert_non_delivery_ruled,
    assert_payee_filing_ruled,
    assert_payee_revision_ruled,
    assert_payee_stop,
    assert_payee_stop_pending,
    assert_payer_stop,
    assert_term_end,
)
from tests.e2e.roles.helpers.rate_dispute_stages import (
    RateDisputeState,
    contest_as_respondent,
    end_delivery_as_a_failure,
    file_the_buyers_claim,
    file_the_revision,
    filed_as_payee,
    terminate_the_lease_unheard,
)
from tests.e2e.roles.helpers.rate_servicing_stages import (
    FUNDED_PERIODS,
    delivery_allowance,
    lease_unavailable,
    premature_stop_penalty,
    submit_the_sellers_notice,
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

log = logging.getLogger(__name__)


#: The observations the live dispute modules make: the seller's filing, ruled
#: as the dispute authority documents a mechanical ruling; and the buyer's
#: contested case in three, its filing, the storefront's contest of it, and the
#: ruling a policy the topology applies makes, which a topology applying none
#: leaves unproven while the other two stand.
SELLERS_FILING = "the seller's filing"
BUYERS_FILING = "the buyer's filing"
STOREFRONTS_CONTEST = "the storefront's contest"
POLICY_RULING = "the policy's ruling"
#: The repair reason the storefront's seller lifecycle refuses a filing with
#: when it holds no dispute credential for the Agreement's authority, and
#: reports as the deal's authority outcome on every lifecycle read of it.
MISSING_CREDENTIAL_REPAIR = "repair required: Agreement authority credential is missing"
#: What a topology lacks when the storefront holds no dispute credential.
CREDENTIAL_REQUIREMENT = (
    "the storefront holds no dispute credential for the Agreement's dispute authority, which "
    "the topology provides (e2e-tests/README.md, \"Live verification\")"
)
#: What a topology lacks when no ruling of the buyer's contested case appears.
RULING_POLICY_REQUIREMENT = (
    "the topology applied no ruling policy to it: the buyer's contested case needs a policy "
    "that rules a contested delivery_end with a stop returning its period and a reverse "
    "(e2e-tests/README.md, \"Live verification\")"
)
#: The observation the revision module makes: the payee's revision of a closed
#: case, ruled mechanically and netted against it.
REVISION = "the payee's revision"
#: What a topology lacks when its dispute authority does not rule a payee's
#: revision mechanically.
REVISION_REQUIREMENT = (
    "the dispute authority does not advertise mechanical revisions: the revision scenario "
    "needs one whose description's automatic_rulings.delivery_end names its revisions "
    "(e2e-tests/README.md, \"Live verification\")"
)


@dataclass
class LiveRateState(RateDisputeState):
    """What a live module's stages hand each other, beside a rate row's and,
    for a module filing a case, a rate-dispute row's."""

    #: The run's live-evidence label and provenance are logged.
    _live_labelled: bool = False
    #: The payments authority holds the part's first period's earnings.
    _first_period_held: bool = False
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


def revision_requirement_unmet(describe: Callable[[], Mapping[str, Any]]) -> str | None:
    """Why the dispute authority's advertisement, which ``describe`` reads,
    leaves a payee's revision unproven, or None when it advertises
    mechanical revisions: its ``automatic_rulings.delivery_end`` names its
    ``revisions``, as the vendored contract's ``Description`` states them. A
    description that contract's schema refuses, which the client raises as
    its protocol error from the schema's own, is as much the topology's unmet
    requirement as one naming no revisions. Any other failure of the read is
    the authority's, and raised: a body that is no JSON, a description naming
    another authority than the one asked, an error answer, or none."""
    try:
        description = describe()
    except MediationProtocolError as refused:
        if not isinstance(refused.__cause__, SchemaValidationError):
            raise
        return (f"{REVISION_REQUIREMENT}; the vendored contract refuses its description: "
                f"{refused.__cause__.message}")
    delivery_end = description["automatic_rulings"].get("delivery_end") or {}
    return None if "revisions" in delivery_end else REVISION_REQUIREMENT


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
# A module takes its prerequisites first among its fixtures — ``payments_config``,
# for a module filing a case ``mediation_target``, for the revision
# ``mechanical_revisions``, ``live_provenance``, ``mock_provisioning``, and the
# payer its deal pays from, ``funded_buyer`` or, for funds running out,
# ``funded_rate_payer`` — so a topology that does not meet a requirement is a
# blocked skip naming it, and a run missing a setting it owes fails naming the
# setting, before the module's holds and anything it buys.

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


@pytest.fixture(scope="module")
def mechanical_revisions(mediation_target: MediationTarget, registry_client) -> None:
    """The revision's dispute authority advertises mechanical revisions, or a
    blocked skip naming the requirement, before the module's holds and
    anything it buys.

    The authority is the one the buyer's registry recommends with the run's
    target's identity, read whole from the registry's descriptor, so the
    mediation kit's client, which needs it whole, reads its advertisement
    (``describe_authority``) as the bought Agreement will pin it. A registry
    recommending no such authority is the topology's unmet requirement too;
    ``revision_requirement_unmet`` names it where the advertisement names no
    revisions or the vendored contract's schema refuses it, and raises any
    other failure of the read."""
    recommendations = registry_client.get_registry_descriptor().recommended_dispute_authorities
    authority = recommended_authority(mediation_target, recommendations or [])
    if authority is None:
        pytest.skip(f"blocked: the buyer's registry recommends no dispute authority with the "
                    f"run's target's identity, {mediation_target.service_url} "
                    f"{mediation_target.account} (e2e-tests/README.md, \"Live verification\")")
    unmet = revision_requirement_unmet(lambda: describe_authority(mediation_target, authority))
    if unmet is not None:
        pytest.skip(f"blocked: {unmet}")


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
    if not provisioning_client.get_system_status().execution.mocked:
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
        mocked = provisioning_client.get_system_status().execution.mocked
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


def _require_the_runs_authority(mediation_target: MediationTarget,
                                deal_state: LiveRateState) -> None:
    """The Agreement pins the run's dispute authority, the one the buyer's
    registry recommends; an Agreement pinning another is the topology's unmet
    requirement, a blocked skip naming both, since the harness reads no record
    of another authority."""
    difference = pinned_authority_difference(mediation_target, deal_state.agreement)
    if difference is not None:
        pytest.skip(f"blocked: {difference}; the buyer's registry recommends the run's "
                    "dispute authority (e2e-tests/README.md, \"Live verification\")")


class LiveDispute07_FirstPeriodHeld:
    def test_ld07_the_payments_authority_holds_the_first_periods_earnings(
        self, payments_config, mediation_target, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The Agreement pins the run's dispute authority
        (``_require_the_runs_authority``).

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
        _require_the_runs_authority(mediation_target, deal_state)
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
        deal_state._first_period_held = True
        deal_state._ready_to_file = True
        log.info("[ld07] Transaction %s after %s: %s periods earned, %s held",
                 deal_state.settlement_id, first_period_end, _periods_earned(snapshot, terms),
                 part["held"])


# ===========================================================================
# The seller's filing
# ===========================================================================

def _the_storefront_files_as_payee(storefront_admin_client: Any,
                                   deal_state: LiveRateState) -> tuple[int, str]:
    """The storefront's administrator ends the delivery as a failure, and the
    storefront files ``delivery_end`` as the payee with the hosted dispute
    authority, which accepts it (``end_delivery_as_a_failure``,
    ``filed_as_payee``); the end the storefront recorded, which its filing
    claims, and the case. A storefront holding no dispute credential for the
    Agreement's authority refuses the filing, naming its repair: the
    topology's unmet requirement, a blocked skip naming it."""
    ended = end_delivery_as_a_failure(storefront_admin_client, deal_state)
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
        self, storefront_admin_client, deal_state: LiveRateState,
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
            storefront_admin_client, deal_state)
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

class LiveContestedCase08_BuyerFiles:
    def test_lc08_the_buyers_filing_is_accepted_and_the_part_held(
        self, mediation_target, buyer_evidence: Path, deal_state: LiveRateState,
    ):
        """The buyer files ``delivery_end`` through the mediation kit's dispute
        adapter, as the lane twin's does, claiming the end now; the hosted
        dispute authority accepts the filing and holds the part
        (``rate_dispute_stages.file_the_buyers_claim``)."""
        require_state(deal_state, "_first_period_held", "negotiation_id", "settlement_id",
                      "agreement")
        deal_state.delivery_end_at = injected_time.now()
        deal_state.case_ref = file_the_buyers_claim(mediation_target, buyer_evidence, deal_state)
        log.info("[lc08] The buyer filed case %s on Agreement %s, claiming the end at %s",
                 deal_state.case_ref, deal_state.negotiation_id, deal_state.delivery_end_at)


class LiveContestedCase09_StorefrontContests:
    #: The buyer's filing stands without the contest.
    observations = (STOREFRONTS_CONTEST, POLICY_RULING)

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


class LiveContestedCase10_PolicyRuling:
    #: A topology applying no ruling policy leaves this observation alone
    #: unproven.
    observations = (POLICY_RULING,)

    def test_lc10_the_policys_ruling_matches_the_lane_twins(
        self, payments_config, mediation_target, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """A contested case is a person's decision, which reaches the scenario
        only through the ruling policy the topology applies; the scenario
        calls no operator endpoint. The record is polled until the case is
        closed: with no ruling of it by the run's polling bound, the stage is a
        blocked skip naming the policy requirement, so this observation is
        unproven while the filing and the contest stand. A ruling is held to
        the lane twin's assertion
        (``producer_assertions.assert_contested_case_ruled``): the filing and
        its protection, the contest before the ruling, the ruling's effects
        each applied, the authority's stop returning its period with its
        reversal of any earnings since the ruled end, payments reversing the
        reverse effect's amount, the extension lifted, and the case closed;
        the ruling's delivery end and reverse amount are the policy's, so not
        compared. No stage runs after it."""
        require_state(deal_state, "_case_contested", "case_ref", "delivery_end_at", "agreement",
                      "negotiation_id", "settlement_id", "payer_account")
        terms = deal_driver.rate_terms
        record, snapshot = _ruled_output(payments_config, mediation_target, live_settings, terms,
                                         deal_state, ruling_requirement=RULING_POLICY_REQUIREMENT)
        # A stopped part is the authority's to end; any other is left to the
        # module's cleanup, which ends it by the buyer's own stop.
        deal_state._deal_ending = _stopped(snapshot, terms)
        assert_contested_case_ruled(
            record, snapshot, case_ref=str(deal_state.case_ref),
            payer=str(deal_state.payer_account), payee=str(payment_setting("SELLER_ACCOUNT")),
            claimed_end=deal_state.delivery_end_at, authority=mediation_target.account,
            period_price=terms.period_gross, period_seconds=terms.period_seconds,
            part=terms.rate_part,
        )
        deal_state._ruling_applied = True
        log.info("[lc10] The policy ruled case %s: stopped, reversed %s, case closed",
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
        self, storefront_admin_client, deal_state: LiveRateState,
    ):
        """The storefront's administrator ends the delivery as a failure and
        the storefront, which has not heard of the site's end, files
        ``delivery_end`` as the payee at its own later end, as the seller's
        filing does (``_the_storefront_files_as_payee``)."""
        require_state(deal_state, "_second_period_held", "negotiation_id", "settlement_id")
        deal_state._deal_ending = True
        deal_state.delivery_end_at, deal_state.case_ref = _the_storefront_files_as_payee(
            storefront_admin_client, deal_state)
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


class LiveRevision11_StorefrontFilesTheRevision:
    def test_lv11_the_site_report_and_a_servicing_step_file_the_revision(
        self, provisioning_client, storefront_admin_client,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """One event-delivery step and one servicing step record the site's
        end as the deal's end, cause ``termination``, and the storefront files
        the payee's ``delivery_end`` for it at once, a case of its own the
        hosted authority accepts (``rate_dispute_stages.file_the_revision``).
        The site's end is the one the storefront recorded: earlier than the
        seller's, and inside the part's second period."""
        require_state(deal_state, "_earlier_ruled", "earlier_case_ref", "delivery_end_at",
                      "second_period_end", "negotiation_id")
        read, revision = file_the_revision(provisioning_client, storefront_admin_client,
                                           deal_driver, deal_state)
        ended_at = read.delivery.recorded_end.ended_at
        assert ended_at < deal_state.delivery_end_at, (
            f"the site's end {ended_at} is not earlier than the seller's "
            f"{deal_state.delivery_end_at}")
        second_period_start = deal_state.second_period_end - deal_driver.rate_terms.period_seconds
        assert second_period_start <= ended_at < deal_state.second_period_end, (
            f"the site's end {ended_at} is outside the part's second period, "
            f"{second_period_start} to {deal_state.second_period_end}")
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
        are held to the lane twin's assertion
        (``producer_assertions.assert_payee_revision_ruled``): the revision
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
        terms = deal_driver.rate_terms
        record, snapshot = _ruled_output(payments_config, mediation_target, live_settings, terms,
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
        deal_state._ruling_applied = True
        part = snapshot["parts"][terms.rate_part]
        log.info("[lv12] Revision %s ruled: reversed %s, held %s, case closed",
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
        lane_time, live_settings: LiveSettings, deal_driver: RecurringPurchaseDriver,
        deal_state: LiveRateState,
    ):
        """The Agreement pins the run's dispute authority, or the module is a
        blocked skip naming both, as ``LiveDispute07`` checks it. The create job
        stays at the gate ``Stage07a`` armed, which no stage releases and the
        module's cleanup opens; the Agreement's start, an instant it fixes, is reached by
        waiting for it and the storefront's delivery re-drive steps once: the
        fulfillment is still dispatching, the site has activated nothing, the
        payments authority records no rate start, and the storefront reads the
        deal undelivered, as the lane twin's ``Undelivered05`` reads them
        (``rate_servicing_stages.lease_unavailable``)."""
        require_state(deal_state, "_live_labelled", "fulfillment_id", "provisioning_gate_armed",
                      "agreement", "agreement_start", "negotiation_id", "payer_account",
                      "settlement_id")
        _require_the_runs_authority(mediation_target, deal_state)
        reach_lane_instant(lane_time, math.ceil(deal_state.agreement_start.timestamp()),
                           fixed_by_agreement=True, bound=live_settings.reach_bound)
        advance_storefront(storefront_admin_client, DELIVERY_RECOVERY)
        status = provisioning_client.get_fulfillment_status(
            deal_state.fulfillment_id).model_dump(mode="json")
        assert status.get("state") == "dispatching", status
        lease_view, lease = lease_unavailable(deal_driver, deal_state, activated=False)
        terms = deal_driver.rate_terms
        rate = live_rate_part(_the_snapshot(payments_config, deal_state, terms), terms)
        assert rate.get("started") is None, rate
        deal_state.deal_lease = lease_view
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
        self, payments_config, mediation_target, lane_time, live_settings: LiveSettings,
        deal_driver: RecurringPurchaseDriver, deal_state: LiveRateState,
    ):
        """The Agreement pins the run's dispute authority, as ``LiveDispute07``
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
        _require_the_runs_authority(mediation_target, deal_state)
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
