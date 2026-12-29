"""A live verification run's settings, provenance and per-period terms.

The ``LIVE`` settings parse and default to the lanes' values, refuse a value
that is no number of seconds and the terms the harness itself checks (a term
past the listing's hour, a period past the term, a notice not inside it), and a
run stating no provenance is a blocked skip naming the setting, the mediation
authority's revision among them for a scenario filing a case. The dispute
authority's record is polled until a case is closed, failing at the bound, or,
where an adjudicator rules it, skipping naming that requirement when nothing
ruled it. A filing its authority's clock has not reached is sent again until it is
answered. Each contested module then leaves only its ruling unproven; an
adjudicator's ruling makes it, and an operator's or another adjudicator's fails
it. A storefront's lifecycle read naming a missing dispute credential makes the
contest a blocked skip naming that requirement, leaving the contest and ruling
unproven and the filing made. A module that files buys only where the authority
holds the rule system the buyer's registry recommends with what the module
declares it needs, and otherwise is unproven naming the requirement, while any
other failure to read the authority's description fails; a deal naming another
rule system, or none, fails it before anything is filed. An authority whose
advertised minimum filing window, beside the delivery deadline, a run cannot
wait out within its term leaves the case over a paid-out part unproven the same
way. The contested evidence module leaves both its observations unproven where
the storefront holds no credential. A recurring option's terms at a run's
period are what the lanes' are at theirs, and a live purchase in either domain
asks for the run's term. A bare-metal purchase names a fresh Ed25519 SSH public
key; a bare-metal live module whose storefront's publication preview refuses
its option as undeclared rate servicing is a blocked skip naming the
requirement; and its cleanup withdraws the machine it declared from
publication, once provisioning has drained and before its pool override is
removed. Every value below is a development fixture, never used on any network.
"""

from __future__ import annotations

import base64
import dataclasses
import inspect
import json
from collections.abc import Sequence
from datetime import timedelta
from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest
from compute_provisioning_client import ComputeProvisioningError, SyncComputeProvisioningClient
from market_arkhai_mediation.client import MediationError
from market_arkhai_mediation.contract import vectors
from market_arkhai_mediation.fixtures.authority import MediationContractFake
from market_deal_lifecycle.terms import DisputeAuthority
from market_deal_lifecycle_contracts.models import LifecycleRead
from registry_client import SyncRegistryClient
from storefront_client import StorefrontClientError, SyncStorefrontClient

from e2e_harness.provisioning_test_client import ProvisioningTestClient
from tests.e2e.roles.helpers.compute_deal_stages import DURATION_HOURS
from tests.e2e.roles.helpers.lane_time import PollBoundPassed
from tests.e2e.roles.helpers.live_stages import (
    ADJUDICATION_REQUIREMENT,
    ADJUDICATORS_RULING,
    BUYERS_FILING,
    CONTESTED_EVIDENCE,
    CONTESTED_RULINGS,
    CREDENTIAL_REQUIREMENT,
    FILING_WINDOW_REQUIREMENT,
    FIRST_PROBE_LEAD_SECONDS,
    LATE_START_LATENCY_SECONDS,
    MECHANICAL_REVISIONS,
    MECHANICAL_RULES,
    MISSING_CREDENTIAL_REPAIR,
    PAYER_STOPPED_RULING,
    REVISION,
    RULE_SYSTEM_HELD,
    RULE_SYSTEM_REQUIREMENT,
    STOREFRONTS_CONTEST,
    LiveContestedCase09_StorefrontContests,
    LiveContestedCase10_AdjudicatorRuling,
    LiveContestedEvidence08_WatchdogStops,
    LiveContestedEvidence10_StorefrontContests,
    LiveDispute07_FirstPeriodHeld,
    LivePaidOut08_PartPaidOut,
    LiveRateState,
    LiveSellerFiling09_StorefrontFilesAsPayee,
    LiveSetupAlone08_SetupChargeAloneHeld,
    LiveUndelivered05_NothingDeliveredAtTheStart,
    RuleSystemNeed,
    assert_adjudicator_ruled_running_part,
    assert_adjudicator_ruled_stopped_part,
    contested_claim_end,
    dispute_window_past_the_term,
    filing_window_requirement_unmet,
    first_probe_too_late,
    late_start_offset,
    live_delivery_deadline,
    live_rate_part,
    recommended_rule_system,
    rule_system_unmet,
    sent_until_answered,
    storefront_credential_missing,
    surrendered_end,
    until_or_other_parts,
)
from tests.e2e.roles.helpers.live_verification import (
    LiveSettings,
    await_case_closed,
    live_provenance,
    live_settings,
)
from tests.e2e.roles.helpers.mediation import (
    CONTESTED_PAYER_END,
    MediationTarget,
    describe_authority,
)
from tests.e2e.roles.helpers.qualification import (
    StageResult,
    declared_stages,
    observation_outcomes,
    stage_observations,
)
from tests.e2e.roles.helpers.rate_dispute_stages import RateDisputeState, expected_end
from tests.e2e.roles.helpers.rate_servicing_stages import SPOT_NOTICE_SECONDS
from tests.e2e.roles.helpers.recurring_purchase_stages import (
    LANE_RATE_TERMS,
    PERIOD,
    PERIOD_GROSS,
    PERIOD_SECONDS,
    RESERVE_AHEAD_SECONDS,
    RateTerms,
    recurring_settlement,
)
from tests.e2e.roles.scenarios.bare_metal.purchase_driver import BareMetalLiveRatePurchaseDriver
from tests.e2e.roles.scenarios.bare_metal.purchase_fixtures import (
    buyer_ssh_config,
    purchase_cleanup_steps,
)
from tests.e2e.roles.scenarios.vms.live import test_buyer_contested_case as contested_case
from tests.e2e.roles.scenarios.vms.live import test_contested_evidence as contested_evidence
from tests.e2e.roles.scenarios.vms.live import test_earlier_evidence as earlier_evidence
from tests.e2e.roles.scenarios.vms.live import test_paid_out_case as paid_out_case
from tests.e2e.roles.scenarios.vms.live import test_seller_filing as seller_filing
from tests.e2e.roles.scenarios.vms.live import test_setup_alone_held as setup_alone_held
from tests.e2e.roles.scenarios.vms.live import test_site_end_unheard as site_end_unheard
from tests.e2e.roles.scenarios.vms.live import test_undelivered as undelivered
from tests.e2e.roles.scenarios.vms.purchase_driver import VmLiveRatePurchaseDriver
from tests.unit.payments_engine import AUTHORITY, PAYEE, PAYER, PRICE, Engine
from tests.unit.payments_engine import PERIOD_SECONDS as ENGINE_PERIOD_SECONDS
from tests.unit.test_producer_dispute_assertions import (
    ADJUDICATED,
    ADJUDICATOR,
    CASE,
    DELIVERY_END,
    OPERATED,
    contested_case_output,
    payer_stopped_output,
)

Failed = pytest.fail.Exception
Skipped = pytest.skip.Exception


def _reader(**values: Any):
    def read(path: str) -> Any:
        section, _, name = path.partition(".")
        assert section == "LIVE", path
        return values.get(name)
    return read


def test_the_settings_default_to_the_lanes_terms() -> None:
    read = live_settings(setting=_reader())

    assert read == LiveSettings(period_seconds=PERIOD_SECONDS,
                                payee_notice_seconds=SPOT_NOTICE_SECONDS,
                                maximum_term_seconds=DURATION_HOURS * 3600,
                                poll_bound_seconds=120)
    assert read.rate_terms == LANE_RATE_TERMS
    assert read.reach_bound == timedelta(hours=DURATION_HOURS)


def test_the_settings_read_a_runs_short_terms_given_as_numbers_or_text() -> None:
    read = live_settings(setting=_reader(PERIOD_SECONDS=60, PAYEE_NOTICE_SECONDS="30",
                                         MAXIMUM_TERM_SECONDS=" 600 ", POLL_BOUND_SECONDS=45))

    assert read == LiveSettings(60, 30, 600, 45)
    assert read.poll_bound == timedelta(seconds=45)


@pytest.mark.parametrize("value", [0, -60, "1.5", "a minute", True])
def test_a_value_that_is_no_positive_whole_number_of_seconds_fails_naming_it(value) -> None:
    with pytest.raises(Failed, match="LIVE.PERIOD_SECONDS must be a positive whole number"):
        live_settings(setting=_reader(PERIOD_SECONDS=value))


@pytest.mark.parametrize(("values", "named"), [
    ({"MAXIMUM_TERM_SECONDS": DURATION_HOURS * 3600 + 1}, "LIVE.MAXIMUM_TERM_SECONDS"),
    ({"PERIOD_SECONDS": 601, "MAXIMUM_TERM_SECONDS": 600}, "LIVE.PERIOD_SECONDS"),
    ({"PERIOD_SECONDS": 60, "PAYEE_NOTICE_SECONDS": 600, "MAXIMUM_TERM_SECONDS": 600},
     "LIVE.PAYEE_NOTICE_SECONDS"),
])
def test_a_term_past_the_listing_a_period_past_the_term_or_a_notice_outside_it_fails(
        values, named) -> None:
    with pytest.raises(Failed, match=named):
        live_settings(setting=_reader(**values))


def test_the_provenance_is_read_whole() -> None:
    provenance = live_provenance(setting=_reader(
        SOURCE_REVISION="0123abc", TARGET_ALIAS="staging-a", PAYMENTS_REVISION="payments-7"))

    assert (provenance.source_revision, provenance.target_alias,
            provenance.payments_revision) == ("0123abc", "staging-a", "payments-7")


def test_a_run_stating_no_provenance_is_a_blocked_skip_naming_each_missing_setting() -> None:
    with pytest.raises(Skipped, match="states no LIVE.SOURCE_REVISION, LIVE.PAYMENTS_REVISION"):
        live_provenance(setting=_reader(TARGET_ALIAS="staging-a"))


def test_a_scenario_filing_a_case_labels_its_evidence_with_the_mediation_revision() -> None:
    provenance = live_provenance(mediation=True, setting=_reader(
        SOURCE_REVISION="0123abc", TARGET_ALIAS="staging-a", PAYMENTS_REVISION="payments-7",
        MEDIATION_REVISION="mediation-3"))

    assert provenance.mediation_revision == "mediation-3"
    assert live_provenance(setting=_reader(
        SOURCE_REVISION="0123abc", TARGET_ALIAS="staging-a", PAYMENTS_REVISION="payments-7",
        MEDIATION_REVISION="mediation-3")).mediation_revision is None


def test_a_scenario_filing_a_case_with_no_mediation_revision_is_a_blocked_skip() -> None:
    with pytest.raises(Skipped, match="states no LIVE.MEDIATION_REVISION"):
        live_provenance(mediation=True, setting=_reader(
            SOURCE_REVISION="0123abc", TARGET_ALIAS="staging-a", PAYMENTS_REVISION="payments-7"))


# ---------------------------------------------------------------------------
# Polling the dispute authority's record until the case is closed
# ---------------------------------------------------------------------------

class _Clock:
    """A monotonic clock a fake sleep moves."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def _entry(kind: str, case_ref: str = "case-1") -> dict[str, Any]:
    return {"case_ref": case_ref, "kind": kind}


def _reads(*records: list[dict[str, Any]]):
    """A read returning each record in turn, then the last one for good."""
    remaining = list(records)

    def read() -> list[dict[str, Any]]:
        return remaining.pop(0) if len(remaining) > 1 else remaining[0]
    return read


def _await(read, *, ruling_requirement: str | None = None) -> list[dict[str, Any]]:
    clock = _Clock()
    return await_case_closed(read, case_ref="case-1", bound=timedelta(seconds=10),
                             ruling_requirement=ruling_requirement,
                             interval=timedelta(seconds=2), clock=clock, sleep=clock.sleep)


def test_the_record_is_polled_until_the_case_is_closed() -> None:
    filed = [_entry("filed")]
    closed = [*filed, _entry("ruled"), _entry("closed")]

    assert _await(_reads(filed, filed, closed)) == closed


def test_a_case_the_authority_never_closes_fails_at_the_bound_naming_it() -> None:
    raised = _raised(_reads([_entry("filed")]))

    assert isinstance(raised, AssertionError)
    assert "case case-1 closed did not appear within 0:00:10" in str(raised)


def test_a_contested_case_left_unruled_is_a_blocked_skip_naming_the_requirement() -> None:
    record = [_entry("filed"), _entry("appended"), _entry("ruled", "case-2")]

    with pytest.raises(Skipped, match=(
            "blocked: case case-1 was not ruled within 0:00:10, and its adjudicator "
            "left it unruled")):
        _await(_reads(record), ruling_requirement="its adjudicator left it unruled")


def _raised(read, *, ruling_requirement: str | None = None) -> BaseException:
    """What ``await_case_closed`` raises, caught whether it fails or skips, so
    that a wrong skip fails this test instead of being reported as a skipped
    test."""
    try:
        _await(read, ruling_requirement=ruling_requirement)
    except (AssertionError, Skipped) as raised:
        return raised
    raise AssertionError("await_case_closed neither failed nor skipped")


def test_a_case_ruled_and_still_open_at_the_bound_fails_though_an_adjudicator_rules_it() -> None:
    raised = _raised(_reads([_entry("filed"), _entry("ruled")]),
                     ruling_requirement="its adjudicator left it unruled")

    assert isinstance(raised, AssertionError)
    assert "case case-1 closed did not appear" in str(raised)


def test_a_read_failing_before_the_bound_fails_though_an_adjudicator_rules_it() -> None:
    """Only the bound passing is the adjudication requirement's: a failure of the
    read itself, such as a record entry refused, fails the stage."""
    def refused() -> list[dict[str, Any]]:
        raise AssertionError("the accepted Agreement names no dispute authority")

    raised = _raised(refused, ruling_requirement="its adjudicator left it unruled")

    assert isinstance(raised, AssertionError)
    assert "names no dispute authority" in str(raised)


# ---------------------------------------------------------------------------
# The buyer's contested case's observations
# ---------------------------------------------------------------------------

def _module_outcomes(module: Any, outcome_of) -> dict[str, Any]:
    """The observations' outcomes of a live module, each stage it declares
    given the outcome and reason ``outcome_of`` names for it."""
    results = [StageResult(cls.__name__, frozenset(stage_observations(module, cls)),
                           *outcome_of(cls.__name__))
               for cls, _ in declared_stages(module)]
    return {outcome.observation: outcome
            for outcome in observation_outcomes(module.OBSERVATIONS, results)}


def test_a_contested_case_left_unruled_leaves_only_its_ruling_unproven() -> None:
    """The skip the record poll raises for a contested case nothing ruled,
    as the ruling stage polls it, is the reason the module's ruling is
    unproven by, its filing and contest made."""
    skipped = _raised(_reads([_entry("filed"), _entry("appended")]),
                      ruling_requirement=ADJUDICATION_REQUIREMENT)
    assert isinstance(skipped, Skipped)
    reason = str(skipped)

    outcomes = _module_outcomes(contested_case, lambda stage: (
        ("skipped", reason) if stage == "TestLiveContestedCase10_AdjudicatorRuling"
        else ("passed", "")))

    assert contested_case.OBSERVATIONS == (BUYERS_FILING, STOREFRONTS_CONTEST, ADJUDICATORS_RULING)
    assert {name: outcome.outcome for name, outcome in outcomes.items()} == {
        BUYERS_FILING: "made", STOREFRONTS_CONTEST: "made", ADJUDICATORS_RULING: "unproven"}
    assert outcomes[ADJUDICATORS_RULING].reasons == (reason,)
    assert reason == (f"blocked: case case-1 was not ruled within 0:00:10, and "
                      f"{ADJUDICATION_REQUIREMENT}")


#: Each contested module with the stage that reads its ruling, that stage's
#: comparison, the ruling's observation, and the output of a ruling by a given ruler.
_RULING_STAGES = {
    "contested case": (
        contested_case, "TestLiveContestedCase10_AdjudicatorRuling",
        assert_adjudicator_ruled_running_part, ADJUDICATORS_RULING, contested_case_output),
    "contested evidence": (
        contested_evidence, "TestLiveContestedEvidence12_AdjudicatorRuling",
        assert_adjudicator_ruled_stopped_part, PAYER_STOPPED_RULING,
        lambda ruler: payer_stopped_output(contested=True, ruler=ruler)),
}


@pytest.mark.parametrize("contested", _RULING_STAGES)
@pytest.mark.parametrize(("ruler", "outcome"), [
    pytest.param(ADJUDICATED, "made", id="the adjudicator"),
    pytest.param(OPERATED, "failed", id="an operator"),
    pytest.param({"basis": "adjudicator",
                  "adjudicator": {**ADJUDICATOR, "id": "another-adjudicator"}}, "failed",
                 id="another adjudicator"),
])
def test_only_the_adjudicators_ruling_makes_the_rulings_observation(
        contested, ruler, outcome) -> None:
    """The ruling's effects are the same whoever rules, so only who ruled
    fails the observation; the module's others stand."""
    module, ruling_stage, compare, observation, output = _RULING_STAGES[contested]
    state = LiveRateState(domain_identity="vms.compute")
    state.case_ref, state.payer_account, state.delivery_end_at = CASE, PAYER, DELIVERY_END
    terms = RateTerms(ENGINE_PERIOD_SECONDS)
    assert terms.period_gross == PRICE
    record, snapshot = output(ruler)
    ruled = "passed"
    try:
        compare(record, snapshot, authority=AUTHORITY, payee=PAYEE, terms=terms, deal_state=state)
    except AssertionError as failure:
        assert ("the ruled entry's basis" in str(failure)
                or "the ruled entry's adjudicator" in str(failure)), failure
        ruled = "failed"

    outcomes = _module_outcomes(module, lambda stage: (
        (ruled, "") if stage == ruling_stage else ("passed", "")))

    assert {name: found.outcome for name, found in outcomes.items()} == {
        **dict.fromkeys(module.OBSERVATIONS, "made"), observation: outcome}


def test_a_failed_contest_fails_the_contest_and_the_ruling_and_the_filing_stands() -> None:
    outcomes = _module_outcomes(contested_case, lambda stage: (
        ("failed", "") if stage == "TestLiveContestedCase09_StorefrontContests"
        else ("passed", "")))

    assert {name: outcome.outcome for name, outcome in outcomes.items()} == {
        BUYERS_FILING: "made", STOREFRONTS_CONTEST: "failed", ADJUDICATORS_RULING: "failed"}


def _lifecycle_read(outcome: dict[str, Any]) -> LifecycleRead:
    return LifecycleRead.model_validate({
        "negotiation_id": "negotiation-1", "authority": {"outcome": outcome},
        "delivery": {"progress": "active"},
    })


@pytest.mark.parametrize(("outcome", "missing"), [
    ({"status": "rejected", "reason": MISSING_CREDENTIAL_REPAIR}, True),
    ({"status": "rejected", "reason": "repair required: respondent case: refused"}, False),
    ({"status": "pending", "reason": MISSING_CREDENTIAL_REPAIR}, False),
    ({"status": "accepted"}, False),
])
def test_the_storefronts_read_shows_a_missing_dispute_credential(outcome, missing) -> None:
    """Only the deal's authority outcome refused for want of the credential,
    as the storefront's seller lifecycle reports it, reads as missing."""
    assert storefront_credential_missing(_lifecycle_read(outcome)) is missing


class _ReadOnlyDriver:
    """A deal driver answering only the storefront's lifecycle read."""

    def __init__(self, read: LifecycleRead) -> None:
        self.read = read

    def lifecycle_read(self, negotiation_id: str) -> LifecycleRead:
        assert negotiation_id == "negotiation-1", negotiation_id
        return self.read


def test_a_storefront_without_a_credential_leaves_the_contest_and_ruling_unproven() -> None:
    """The contest stage reads the storefront's lifecycle read before its
    servicing step: a read naming the missing credential is a blocked skip
    naming the requirement, before the storefront is asked to contest, and
    with that skip the contest and the ruling are unproven by it while the
    buyer's filing is made."""
    state = LiveRateState(domain_identity="vms.compute")
    state.case_ref, state.negotiation_id = "case-1", "negotiation-1"
    driver = _ReadOnlyDriver(_lifecycle_read(
        {"status": "rejected", "reason": MISSING_CREDENTIAL_REPAIR}))
    stage = LiveContestedCase09_StorefrontContests()
    with pytest.raises(Skipped) as skipped:
        stage.test_lc09_a_servicing_step_contests_the_case_as_respondent(
            storefront_admin_client=None, deal_driver=driver, deal_state=state)
    reason = str(skipped.value)
    assert reason == f"blocked: {CREDENTIAL_REQUIREMENT}"
    assert not state._case_contested

    # The ruling stage then skips at its prerequisite, the contest not made.
    with pytest.raises(Skipped) as unmet:
        LiveContestedCase10_AdjudicatorRuling(
        ).test_lc10_the_adjudicators_ruling_matches_the_lane_twins(
            payments_config=None, mediation_target=None, live_settings=None, deal_driver=driver,
            deal_state=state)
    prerequisite = str(unmet.value)
    assert "_case_contested" in prerequisite, prerequisite

    outcomes = _module_outcomes(contested_case, lambda stage: {
        "TestLiveContestedCase09_StorefrontContests": ("skipped", reason),
        "TestLiveContestedCase10_AdjudicatorRuling": ("skipped", prerequisite),
    }.get(stage, ("passed", "")))

    assert {name: outcome.outcome for name, outcome in outcomes.items()} == {
        BUYERS_FILING: "made", STOREFRONTS_CONTEST: "unproven", ADJUDICATORS_RULING: "unproven"}
    assert outcomes[STOREFRONTS_CONTEST].reasons == (reason,)
    assert outcomes[ADJUDICATORS_RULING].reasons == (reason, prerequisite)


# ---------------------------------------------------------------------------
# The rule system each module that files needs
# ---------------------------------------------------------------------------

def _served(description: Any, *, status: int = 200):
    """The pinned authority's advertisement read through the harness's helper
    and the mediation kit's client, the authority serving ``description`` at
    its root; a body that is not a dict is sent as text."""
    peer = MediationContractFake()
    target = MediationTarget(
        service_url=peer.authority["origin"], account=peer.authority["account"],
        record_key=peer.authority["record_key"], api_key_env="MEDIATION_BUYER_API_KEY",
        lane_owned=True, buyer_api_key="fixture-payer",
    )

    def answer(request: httpx.Request) -> httpx.Response:
        if isinstance(description, dict):
            return httpx.Response(status, json=description)
        return httpx.Response(status, text=description)

    authority = DisputeAuthority.model_validate(peer.authority)
    return lambda: describe_authority(target, authority, transport=httpx.MockTransport(answer))


#: The rule system a run's registry recommends, in every description below.
RECOMMENDED = "live"
_ADJUDICATOR = {"id": CONTESTED_PAYER_END, "key": "ed25519:" + "A" * 43}


def _mechanical_link() -> dict[str, Any]:
    """The vendored description's mechanical link, whose rules name revisions."""
    return next(link for entry in vectors()["description"]["rule_systems"]
                for link in entry["chain"] if link["id"] == "mechanical")


def _describing(*chain: dict[str, Any], accepts: Sequence[str] = ("delivery_end", "effects"),
                ) -> dict[str, Any]:
    """The vendored description, whose default rule system rules revisions
    mechanically, listing the recommended rule system beside it."""
    description = vectors()["description"]
    description["rule_systems"].append(
        {"id": RECOMMENDED, "accepted_dispute_types": list(accepts), "chain": list(chain)})
    return description


def _without_revisions() -> dict[str, Any]:
    link = _mechanical_link()
    del link["rules"]["delivery_end"]["revisions"]
    return link


#: The filing modules with what each declares it needs.
FILING_MODULES = {
    seller_filing: MECHANICAL_RULES,
    undelivered: MECHANICAL_RULES,
    setup_alone_held: MECHANICAL_RULES,
    earlier_evidence: MECHANICAL_REVISIONS,
    site_end_unheard: MECHANICAL_REVISIONS,
    contested_case: CONTESTED_RULINGS,
    contested_evidence: CONTESTED_RULINGS,
    paid_out_case: RULE_SYSTEM_HELD,
}


def _module_name(module: Any) -> str:
    return str(module.__name__).rsplit(".", 1)[-1]


@pytest.mark.parametrize("module", FILING_MODULES, ids=_module_name)
def test_each_filing_module_declares_what_its_case_needs(module) -> None:
    assert module.RULE_SYSTEM_NEED is FILING_MODULES[module]


_NEEDS = {"held": RULE_SYSTEM_HELD, "mechanical rules": MECHANICAL_RULES,
          "revisions": MECHANICAL_REVISIONS, "the adjudicator": CONTESTED_RULINGS}


@pytest.mark.parametrize("need", _NEEDS.values(), ids=_NEEDS)
def test_one_rule_system_meets_every_modules_need(need: RuleSystemNeed) -> None:
    """The one a topology provides: the mechanical rules with revisions, then
    the adjudicator."""
    described = _describing(_mechanical_link(), _ADJUDICATOR)

    assert rule_system_unmet(RECOMMENDED, _served(described), need) is None


@pytest.mark.parametrize(("need", "description"), [
    pytest.param(RULE_SYSTEM_HELD, _describing(), id="held, with an empty chain"),
    pytest.param(MECHANICAL_RULES, _describing(_without_revisions()),
                 id="mechanical rules, without revisions"),
    pytest.param(CONTESTED_RULINGS, _describing(_ADJUDICATOR),
                 id="the adjudicator, without mechanical rules"),
])
def test_a_module_needs_nothing_more_of_the_rule_system(need, description) -> None:
    assert rule_system_unmet(RECOMMENDED, _served(description), need) is None


@pytest.mark.parametrize(("need", "description"), [
    pytest.param(MECHANICAL_RULES, _describing(_ADJUDICATOR), id="no mechanical link"),
    pytest.param(MECHANICAL_RULES, _describing({"id": "mechanical", "rules": {}}),
                 id="mechanical rules for no delivery_end"),
    pytest.param(MECHANICAL_RULES, _describing(_mechanical_link(), accepts=["effects"]),
                 id="mechanical rules, delivery_end not accepted"),
    pytest.param(MECHANICAL_REVISIONS, _describing(_ADJUDICATOR),
                 id="revisions, no mechanical link"),
    pytest.param(MECHANICAL_REVISIONS, _describing(_without_revisions()), id="no revisions"),
    pytest.param(CONTESTED_RULINGS, _describing(_mechanical_link()), id="no adjudicator"),
    pytest.param(CONTESTED_RULINGS, _describing(_ADJUDICATOR, accepts=["effects"]),
                 id="the adjudicator, delivery_end not accepted"),
])
def test_a_rule_system_without_what_the_module_needs_is_the_unmet_requirement(
        need, description) -> None:
    """The authority's default rules revisions mechanically in every one, so
    none is met by the default."""
    assert rule_system_unmet(RECOMMENDED, _served(description), need) == (
        f"{need.requirement}; it is {RECOMMENDED}")


@pytest.mark.parametrize("need", _NEEDS.values(), ids=_NEEDS)
def test_a_recommended_rule_system_the_authority_lacks_is_the_unmet_requirement(need) -> None:
    """The authority's default would take the case, so the requirement names
    both what the registry recommends and what the authority holds."""
    description = vectors()["description"]

    assert rule_system_unmet(RECOMMENDED, _served(description), need) == (
        f"{RULE_SYSTEM_REQUIREMENT}; it names {RECOMMENDED}, and the authority holds "
        f"{', '.join(entry['id'] for entry in description['rule_systems'])}")


def test_a_registry_recommending_no_rule_system_is_the_unmet_requirement_unread() -> None:
    """There is nothing to look for in the description, so it is not read."""
    describe = MagicMock()

    assert rule_system_unmet(None, describe, RULE_SYSTEM_HELD) == (
        f"{RULE_SYSTEM_REQUIREMENT}; it names none")
    describe.assert_not_called()


def test_a_description_the_vendored_contract_refuses_is_the_unmet_requirement() -> None:
    """A description in a shape the vendored schema refuses — the single-string
    advertisement of an authority ruling one mechanical claim per Agreement —
    names the requirement and the schema's refusal."""
    refused = _describing({"id": "mechanical", "rules": {
        "delivery_end": "payee_endorsed_delivery_end_once_per_agreement"}})

    unmet = rule_system_unmet(RECOMMENDED, _served(refused), MECHANICAL_REVISIONS)

    assert unmet is not None
    assert unmet.startswith(f"{MECHANICAL_REVISIONS.requirement}; the vendored contract refuses "
                            "its description: "), unmet
    assert "payee_endorsed_delivery_end_once_per_agreement" in unmet, unmet


@pytest.mark.parametrize(("description", "status"), [
    pytest.param({**vectors()["description"],
                  "dispute": {**vectors()["description"]["dispute"],
                              "account": "44444444-4444-4444-8444-444444444444"}}, 200,
                 id="another authority"),
    pytest.param({**vectors()["description"], "default_rule_system": "unlisted"}, 200,
                 id="an unlisted default rule system"),
    pytest.param("not a description", 200, id="no JSON"),
    pytest.param(vectors()["description"], 503, id="an error status"),
])
def test_any_other_failure_of_the_read_is_raised_rather_than_unproven(description, status) -> None:
    """Only what the authority holds is the topology's requirement: a
    description naming another authority than the pinned one or a default rule
    system it does not list, a body that is no JSON, or an error answer is the
    authority's, and fails the stage."""
    with pytest.raises(MediationError):
        rule_system_unmet(RECOMMENDED, _served(description, status=status), RULE_SYSTEM_HELD)


def _recommending(*entries: dict[str, Any]) -> MagicMock:
    """The buyer's registry, its descriptor recommending ``entries``."""
    registry = MagicMock(spec=SyncRegistryClient)
    registry.get_registry_descriptor.return_value = MagicMock(
        spec=["recommended_dispute_authorities"], recommended_dispute_authorities=list(entries))
    return registry


def _run_target() -> tuple[MediationTarget, dict[str, Any]]:
    """The run's target, and its authority as a registry recommends it."""
    peer = MediationContractFake()
    return MediationTarget(
        service_url=peer.authority["origin"], account=peer.authority["account"],
        record_key=peer.authority["record_key"], api_key_env="MEDIATION_BUYER_API_KEY",
        lane_owned=False, buyer_api_key="fixture-payer"), dict(peer.authority)


def test_a_module_takes_the_rule_system_its_buyers_registry_recommends() -> None:
    """The description read is the recommended authority's own."""
    target, authority = _run_target()
    described: list[tuple[MediationTarget, DisputeAuthority]] = []

    def describe(target: MediationTarget, asked: DisputeAuthority) -> dict[str, Any]:
        described.append((target, asked))
        return _describing(_mechanical_link(), _ADJUDICATOR)

    taken = recommended_rule_system(
        target, _recommending({**authority, "rule_system": RECOMMENDED}), CONTESTED_RULINGS,
        describe=describe)

    assert taken == RECOMMENDED
    assert described == [(target, DisputeAuthority.model_validate(authority))]


@pytest.mark.parametrize(("recommends", "reason"), [
    pytest.param(lambda authority: [], "blocked: the buyer's registry recommends no dispute "
                 "authority with the run's target's identity", id="no authority"),
    pytest.param(lambda authority: [authority],
                 f"blocked: {RULE_SYSTEM_REQUIREMENT}; it names none", id="no rule system"),
    pytest.param(lambda authority: [{**authority, "rule_system": RECOMMENDED}],
                 f"blocked: {CONTESTED_RULINGS.requirement}; it is {RECOMMENDED}",
                 id="one without the adjudicator"),
])
def test_a_module_whose_need_is_unmet_is_a_blocked_skip_naming_it(recommends, reason) -> None:
    target, authority = _run_target()

    with pytest.raises(Skipped) as skipped:
        recommended_rule_system(
            target, _recommending(*recommends(authority)), CONTESTED_RULINGS,
            describe=lambda target, asked: _describing(_mechanical_link()))

    assert str(skipped.value).startswith(reason), skipped.value


@pytest.mark.parametrize("module", FILING_MODULES, ids=_module_name)
def test_an_unmet_rule_system_leaves_every_observation_of_a_module_unproven(module) -> None:
    """With every stage skipped at setup by the requirement's reason, as the
    module's ``rule_system`` fixture skips them, nothing is made or failed."""
    unmet = rule_system_unmet(RECOMMENDED, _served(vectors()["description"]),
                              module.RULE_SYSTEM_NEED)
    reason = f"blocked: {unmet}"

    outcomes = _module_outcomes(module, lambda stage: ("skipped", reason))

    assert {(outcome.outcome, frozenset(outcome.reasons)) for outcome in outcomes.values()} == {
        ("unproven", frozenset({reason}))}


# ---------------------------------------------------------------------------
# The rule system the bought deal names
# ---------------------------------------------------------------------------

class _Reached(Exception):
    """A stage went past its check of the Agreement, to its first use of a
    collaborator."""


class _Collaborator:
    """Any collaborator of a stage: its first use ends the stage."""

    def __getattr__(self, name: str) -> Any:
        raise _Reached(name)


class _BoughtDeal:
    """A deal's state on which every earlier stage has passed: each field a
    stage requires is set, and its Agreement is the one given."""

    def __init__(self, agreement: dict[str, Any]) -> None:
        self.agreement = agreement
        self.agreement_start = _Collaborator()

    def __getattr__(self, name: str) -> bool:
        return True


#: Each stage that holds the bought deal to the recommended rule system, with
#: its test and the modules declaring it.
CHECKING_STAGES = {
    LiveDispute07_FirstPeriodHeld: (
        "test_ld07_the_payments_authority_holds_the_first_periods_earnings",
        {seller_filing, earlier_evidence, site_end_unheard, contested_case}),
    LiveContestedEvidence08_WatchdogStops: (
        "test_lce08_the_watchdog_observes_lost_access_and_stops_the_part", {contested_evidence}),
    LiveUndelivered05_NothingDeliveredAtTheStart: (
        "test_lu05_the_create_gate_holds_delivery_back_at_the_start", {undelivered}),
    LiveSetupAlone08_SetupChargeAloneHeld: (
        "test_la08_a_minute_into_the_first_period_only_the_setup_charge_is_held",
        {setup_alone_held}),
    LivePaidOut08_PartPaidOut: (
        "test_lpo08_the_stopped_part_pays_out_at_its_release", {paid_out_case}),
}


def test_every_filing_module_checks_its_deals_rule_system_before_it_files() -> None:
    """Each module declares its one checking stage ahead of every stage that
    files, contests or reads a ruling."""
    for module in FILING_MODULES:
        stages = [cls for cls, _ in declared_stages(module)]
        (checks,) = [index for index, cls in enumerate(stages)
                     if set(cls.__mro__) & CHECKING_STAGES.keys()]
        files = [index for index, cls in enumerate(stages)
                 if any(word in cls.__name__ for word in ("File", "Surrenders", "Contests", "Rul"))]
        assert files and checks < min(files), module.__name__
        (stage,) = set(stages[checks].__mro__) & CHECKING_STAGES.keys()
        assert module in CHECKING_STAGES[stage][1], module.__name__


def _check(stage: type, *, named: str | None, account: str | None = None) -> BaseException:
    """What ``stage`` raises on a deal whose Agreement names ``named`` as its
    rule system and pins the run's dispute authority, or, given ``account``, the
    run's target being another."""
    peer = MediationContractFake()
    agreement = json.loads(json.dumps(peer.data["filing"]["request"]["agreement"]))
    adjudication = agreement["settlement"]["lifecycle"]["adjudication"]
    adjudication.pop("rule_system", None)
    if named is not None:
        adjudication["rule_system"] = named
    target, _ = _run_target()
    if account is not None:
        target = dataclasses.replace(target, account=account)
    test = getattr(stage(), CHECKING_STAGES[stage][0])
    arguments: dict[str, Any] = {name: _Collaborator()
                                 for name in inspect.signature(test).parameters}
    arguments |= {"mediation_target": target, "rule_system": RECOMMENDED,
                  "deal_state": _BoughtDeal(agreement)}
    try:
        test(**arguments)
    except (AssertionError, Skipped, _Reached) as raised:
        return raised
    raise AssertionError(f"{stage.__name__} ended without using a collaborator")


@pytest.mark.parametrize("stage", CHECKING_STAGES)
def test_a_deal_naming_the_recommended_rule_system_goes_on(stage) -> None:
    assert isinstance(_check(stage, named=RECOMMENDED), _Reached)


@pytest.mark.parametrize("stage", CHECKING_STAGES)
@pytest.mark.parametrize("named", ["mechanical-only", None], ids=["another", "none"])
def test_a_deal_naming_another_rule_system_or_none_fails_before_anything_else(
        stage, named) -> None:
    """The failure is the check's own, before the stage uses any collaborator,
    so the module's observations fail rather than stay unproven."""
    raised = _check(stage, named=named)

    assert isinstance(raised, AssertionError)
    assert str(raised).startswith(
        f"the Agreement names the rule system {named}, not {RECOMMENDED}, which the buyer's "
        "registry recommends"), raised


@pytest.mark.parametrize("stage", CHECKING_STAGES)
def test_a_deal_pinning_another_authority_stays_a_blocked_skip(stage) -> None:
    raised = _check(stage, named=None, account="44444444-4444-4444-8444-444444444444")

    assert isinstance(raised, Skipped)
    assert str(raised).startswith("blocked: the Agreement pins the dispute authority "), raised


@pytest.mark.parametrize(("now", "claimed"), [
    (DELIVERY_END - 3, DELIVERY_END), (DELIVERY_END, DELIVERY_END),
    (DELIVERY_END + 3, DELIVERY_END + 3),
], ids=["runner behind", "level", "runner ahead"])
def test_the_buyers_contested_claim_is_never_inside_the_first_period(
        now: int, claimed: int) -> None:
    """The end the payments authority recorded bounds the claim, whichever way
    the runner's clock differs from it."""
    assert contested_claim_end(now, DELIVERY_END) == claimed


# ---------------------------------------------------------------------------
# The end a storefront records, whichever clock is ahead
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("stopped_at", "recorded"), [
    (DELIVERY_END - 1, ("payer", DELIVERY_END - 1)),
    (DELIVERY_END, ("buyer_surrender", DELIVERY_END)),
    (DELIVERY_END + 1, ("buyer_surrender", DELIVERY_END)),
], ids=["stop earlier", "one instant", "stop later"])
def test_a_surrendered_deal_ends_at_the_earlier_of_the_surrender_and_the_payers_stop(
        stopped_at: int, recorded: tuple[str, int]) -> None:
    assert surrendered_end(receipt=DELIVERY_END, stopped_at=stopped_at) == recorded


def _contested_read(*ruled: tuple[str, int]) -> LifecycleRead:
    """The storefront's read whose authority record rules each case at its instant."""
    return LifecycleRead.model_validate({
        "negotiation_id": "negotiation-1", "delivery": {"progress": "active"},
        "authority": {"outcome": {"status": "accepted"}, "disputes": [{
            "negotiation_id": "negotiation-1", "commitment_ref": "commitment-1",
            "case_ref": case_ref, "kind": "ruled", "actor": AUTHORITY, "at": at + 1,
            "sequence": number, "record_ref": f"record:{number}", "items": [], "outcome": [{
                "kind": "delivery_end", "effect_id": f"{case_ref}:end", "applied": True,
                "at": at}],
        } for number, (case_ref, at) in enumerate(ruled, 1)]},
    })


@pytest.mark.parametrize(("ruled", "standing", "recorded"), [
    ([], None, None),
    ([], ("payer", DELIVERY_END), ("payer", DELIVERY_END)),
    ([("another-case", DELIVERY_END)], None, None),
    ([("case-1", DELIVERY_END)], None, ("ruling", DELIVERY_END)),
    ([("case-1", DELIVERY_END - 1)], ("payer", DELIVERY_END), ("ruling", DELIVERY_END - 1)),
    ([("case-1", DELIVERY_END)], ("payer", DELIVERY_END), ("ruling", DELIVERY_END)),
    ([("case-1", DELIVERY_END + 1)], ("payer", DELIVERY_END), ("payer", DELIVERY_END)),
], ids=["unruled", "unruled over the payer's end", "another case ruled", "ruled",
        "ruled before the payer's end", "ruled at the payer's end", "ruled after the payer's end"])
def test_a_contested_deals_end_stands_until_its_case_is_ruled(ruled, standing, recorded) -> None:
    """An authority ruling on its own schedule may rule before the storefront's
    read that follows the contest, and that read then holds the ruling."""
    assert expected_end(_contested_read(*ruled), case_ref="case-1", standing=standing) == recorded


# ---------------------------------------------------------------------------
# A filing the authority's clock has not reached
# ---------------------------------------------------------------------------

def test_a_pending_filing_is_sent_again_until_it_is_answered() -> None:
    """Each repeat is the same request, and the first answer that is not
    pending ends the wait, whatever it is."""
    for last in ("accepted", "rejected"):
        answers = iter(["pending", "pending", last, "never sent"])

        answer = sent_until_answered(lambda: next(answers), lambda status: status,
                                     bound=timedelta(minutes=1), what="a filing",
                                     interval=timedelta(0))

        assert answer == last and next(answers) == "never sent"


def test_a_filing_still_pending_at_the_bound_fails_naming_it() -> None:
    with pytest.raises(PollBoundPassed, match="the dispute authority's answer to a filing"):
        sent_until_answered(lambda: "pending", lambda status: status, bound=timedelta(0),
                            what="a filing", interval=timedelta(0))


def test_the_storefronts_refusal_for_want_of_a_credential_is_not_sent_again() -> None:
    """Only a pending filing is repeated: the refusal naming the storefront's
    missing credential is a blocked skip on its first answer."""
    client = MagicMock(spec=SyncStorefrontClient)
    client.admin_interrupt_deal.return_value = {
        "lifecycle_outcome": {"status": "rejected", "reason": MISSING_CREDENTIAL_REPAIR}}
    state = LiveRateState(domain_identity="vms.compute")
    state._ready_to_file = True
    state.negotiation_id, state.settlement_id = "negotiation-1", "tx-1"

    with pytest.raises(Skipped, match="holds no dispute credential"):
        LiveSellerFiling09_StorefrontFilesAsPayee(
        ).test_ls09_the_administrators_end_files_as_the_payee(
            storefront_admin_client=client, live_settings=live_settings(setting=_reader()),
            deal_state=state)

    client.admin_interrupt_deal.assert_called_once()


# ---------------------------------------------------------------------------
# The payee's revision's observation
# ---------------------------------------------------------------------------

def test_the_revision_is_made_only_when_every_stage_passed() -> None:
    made = _module_outcomes(earlier_evidence, lambda stage: ("passed", ""))
    failed = _module_outcomes(earlier_evidence, lambda stage: (
        ("failed", "") if stage == "TestLiveRevision12_RevisionRulingRead" else ("passed", "")))

    assert (made[REVISION].outcome, failed[REVISION].outcome) == ("made", "failed")


# ---------------------------------------------------------------------------
# The paid-out case's short filing window
# ---------------------------------------------------------------------------

def _with_minimum(minimum: Any) -> dict[str, Any]:
    description = vectors()["description"]
    description["minimum_dispute_window_seconds"] = minimum
    return description


def _window_unmet(description: Any, *, status: int = 200, term_seconds: int = 900) -> str | None:
    return filing_window_requirement_unmet(_served(description, status=status),
                                           delivery_deadline_seconds=300,
                                           term_seconds=term_seconds)


@pytest.mark.parametrize("minimum", [0, 600])
def test_a_minimum_window_a_run_waits_out_within_its_term_meets_the_requirement(minimum) -> None:
    """The shortest window, the advertised minimum beside the deadline, no
    longer than the term."""
    assert _window_unmet(_with_minimum(minimum)) is None


def test_a_minimum_window_past_the_term_is_the_unmet_requirement() -> None:
    """A second past the term is unmet, naming the advertised minimum, the
    deadline and the term."""
    assert _window_unmet(_with_minimum(601)) == (
        f"{FILING_WINDOW_REQUIREMENT}; it advertises 601 seconds, which with the 300-second "
        "delivery deadline is 901, longer than the 900-second term")


def test_a_production_shaped_minimum_window_is_the_unmet_requirement() -> None:
    """The published default, fourteen days, is past any term a run buys."""
    unmet = _window_unmet(vectors()["description"], term_seconds=3600)

    assert unmet is not None and unmet.startswith(f"{FILING_WINDOW_REQUIREMENT}; it advertises "
                                                  f"{14 * 86400} seconds"), unmet


def test_a_description_the_vendored_contract_refuses_leaves_the_window_unmet() -> None:
    unmet = _window_unmet(_with_minimum(-1))

    assert unmet is not None and unmet.startswith(
        f"{FILING_WINDOW_REQUIREMENT}; the vendored contract refuses its description: "), unmet


def test_an_error_answer_to_the_window_read_is_raised_rather_than_unproven() -> None:
    """An authority answering the description's read with an error status
    fails the read, as any failure but the contract's refusal does."""
    with pytest.raises(MediationError):
        _window_unmet(_with_minimum(0), status=503)


@pytest.mark.parametrize("window", [600, 900])
def test_a_run_dispute_window_within_the_term_passes(window) -> None:
    assert dispute_window_past_the_term(window, 900) is None


def test_a_run_dispute_window_past_the_term_fails_naming_both_settings() -> None:
    """A second past the term fails, naming the run's window and its term."""
    assert dispute_window_past_the_term(901, 900) == (
        "PAYMENTS.DISPUTE_WINDOW_SECONDS is 901, longer than LIVE.MAXIMUM_TERM_SECONDS, 900, "
        "within which the paid-out case waits for the stopped part's release; the authority's "
        "advertised minimum filing window admits a shorter one")


def test_a_first_probe_released_the_lead_before_the_second_passes() -> None:
    """The first failed probe released at least the lead before the
    second's instant leaves the buyer's claim and the payer's end apart."""
    second_at = 1_000_120
    for now in (1_000_000, second_at - FIRST_PROBE_LEAD_SECONDS):
        assert first_probe_too_late(now, second_at=second_at, agreement_start=1_000_000) is None


def test_a_first_probe_inside_the_lead_fails_naming_the_poll_bound() -> None:
    """A second inside the lead fails, naming the poll bound and how long
    after the Agreement's start the stage must be reached."""
    second_at = 1_000_120
    now = second_at - FIRST_PROBE_LEAD_SECONDS + 1
    assert first_probe_too_late(now, second_at=second_at, agreement_start=1_000_000) == (
        f"the runner's clock is at {now}, less than {FIRST_PROBE_LEAD_SECONDS} seconds before "
        f"the watchdog's second probe at {second_at}, so the end the buyer claims, its first "
        "failed probe, may be the payer's end itself, which the storefront does not contest: "
        "the stages before it, each poll of them bounded by LIVE.POLL_BOUND_SECONDS, must "
        f"reach it within {120 - FIRST_PROBE_LEAD_SECONDS} seconds of the Agreement's start")


def test_a_production_shaped_window_leaves_the_paid_out_case_unproven() -> None:
    """Every stage skipped at setup with the requirement's reason, as the
    module's ``short_filing_window`` fixture skips them before its holds,
    leaves the case unproven by it, never made."""
    reason = f"blocked: {_window_unmet(vectors()['description'], term_seconds=3600)}"

    outcomes = _module_outcomes(paid_out_case, lambda stage: ("skipped", reason))

    (observation,) = paid_out_case.OBSERVATIONS
    assert outcomes[observation].outcome == "unproven"
    assert set(outcomes[observation].reasons) == {reason}


# ---------------------------------------------------------------------------
# The contested evidence module's observations
# ---------------------------------------------------------------------------

def test_a_payer_stopped_part_left_unruled_leaves_only_its_ruling_unproven() -> None:
    """The record poll's skip for a case nothing ruled, as the ruling stage
    polls it, leaves the ruling unproven by it and the evidence made."""
    skipped = _raised(_reads([_entry("filed"), _entry("appended")]),
                      ruling_requirement=ADJUDICATION_REQUIREMENT)
    assert isinstance(skipped, Skipped)
    reason = str(skipped)

    outcomes = _module_outcomes(contested_evidence, lambda stage: (
        ("skipped", reason) if stage == "TestLiveContestedEvidence12_AdjudicatorRuling"
        else ("passed", "")))

    assert contested_evidence.OBSERVATIONS == (CONTESTED_EVIDENCE, PAYER_STOPPED_RULING)
    assert {name: outcome.outcome for name, outcome in outcomes.items()} == {
        CONTESTED_EVIDENCE: "made", PAYER_STOPPED_RULING: "unproven"}
    assert outcomes[PAYER_STOPPED_RULING].reasons == (reason,)


def test_a_failed_evidence_record_leaves_the_adjudicators_ruling_to_its_own_stage() -> None:
    outcomes = _module_outcomes(contested_evidence, lambda stage: (
        ("failed", "") if stage == "TestLiveContestedEvidence11_BothClassesRecorded"
        else ("passed", "")))

    assert {name: outcome.outcome for name, outcome in outcomes.items()} == {
        CONTESTED_EVIDENCE: "failed", PAYER_STOPPED_RULING: "made"}


def test_a_storefront_without_a_credential_leaves_both_contested_observations_unproven() -> None:
    """The contest stage reads the storefront's lifecycle read before its
    servicing step, as the contested case's does: a read naming the missing
    credential is a blocked skip naming the requirement, and the stages after
    it skip at their prerequisite, so both observations are unproven."""
    state = LiveRateState(domain_identity="vms.compute")
    state.case_ref, state.negotiation_id, state.stop_landed_at = "case-1", "negotiation-1", 1
    driver = _ReadOnlyDriver(_lifecycle_read(
        {"status": "rejected", "reason": MISSING_CREDENTIAL_REPAIR}))
    with pytest.raises(Skipped) as skipped:
        LiveContestedEvidence10_StorefrontContests(
        ).test_lce10_a_servicing_step_contests_the_case_with_the_available_record(
            storefront_admin_client=None, deal_driver=driver, deal_state=state)
    reason = str(skipped.value)
    assert reason == f"blocked: {CREDENTIAL_REQUIREMENT}"
    assert not state._case_contested

    outcomes = _module_outcomes(contested_evidence, lambda stage: (
        ("skipped", reason) if stage in (
            "TestLiveContestedEvidence10_StorefrontContests",
            "TestLiveContestedEvidence11_BothClassesRecorded",
            "TestLiveContestedEvidence12_AdjudicatorRuling") else ("passed", "")))

    assert {name: outcome.outcome for name, outcome in outcomes.items()} == {
        CONTESTED_EVIDENCE: "unproven", PAYER_STOPPED_RULING: "unproven"}


def test_a_live_modules_state_carries_a_rate_dispute_rows_fields() -> None:
    """The live dispute stages hand each other what the lane twin's do, on the
    one state every live module builds."""
    names = {field.name for field in dataclasses.fields(LiveRateState)}

    assert {field.name for field in dataclasses.fields(RateDisputeState)} <= names
    assert {"_live_labelled", "_first_period_held", "_case_contested"} <= names


def test_a_failed_shared_stage_fails_every_observation() -> None:
    outcomes = _module_outcomes(contested_case, lambda stage: (
        ("failed", "") if stage == "TestRecurring04_MandateApproved" else ("passed", "")))

    assert {outcome.outcome for outcome in outcomes.values()} == {"failed"}


def test_the_lanes_terms_are_the_lanes_constants() -> None:
    assert (LANE_RATE_TERMS.period, LANE_RATE_TERMS.period_gross,
            LANE_RATE_TERMS.reserve_ahead_seconds) == (PERIOD, PERIOD_GROSS, RESERVE_AHEAD_SECONDS)


@pytest.mark.parametrize(("seconds", "period", "gross"), [
    (60, "PT1M", 16_666), (90, "PT90S", 25_000), (3600, "PT1H", 1_000_000),
])
def test_a_runs_period_is_written_in_its_largest_whole_unit_and_priced_at_the_hourly_rate(
    seconds, period, gross,
) -> None:
    terms = RateTerms(seconds)

    assert (terms.period, terms.period_gross, terms.reserve_ahead_seconds) == (
        period, gross, seconds)


def test_a_recurring_clause_states_its_terms_period_and_reserve_ahead() -> None:
    clause = recurring_settlement(seller_account="00000000-0000-4000-8000-0000000000b2",
                                  delivery_deadline_seconds=300, terms=RateTerms(60))

    assert clause["recurring"] == {"period": "PT1M", "reserve_ahead_seconds": 60}


def test_a_setup_priced_options_rate_part_follows_its_setup_once_part() -> None:
    assert (LANE_RATE_TERMS.rate_part, LANE_RATE_TERMS.setup_once) == (0, 0)
    priced = RateTerms(PERIOD_SECONDS, setup_amount=100_000)

    assert (priced.rate_part, priced.setup_once) == (1, 100_000)


def test_a_recurring_clause_states_a_setup_amount_only_where_its_terms_price_one() -> None:
    def clause(terms: RateTerms) -> dict:
        return recurring_settlement(seller_account="00000000-0000-4000-8000-0000000000b2",
                                    delivery_deadline_seconds=300, terms=terms)["recurring"]

    assert "setup_amount" not in clause(LANE_RATE_TERMS)
    assert clause(RateTerms(PERIOD_SECONDS, setup_amount=100_000))["setup_amount"] == "100000"


def test_a_live_purchase_asks_for_the_runs_term_in_seconds() -> None:
    driver = VmLiveRatePurchaseDriver.__new__(VmLiveRatePurchaseDriver)
    driver.term_seconds = 600
    driver.gpu_model = "RTX 3090 Ti"
    driver.buyer_config = {"ssh_public_key": "ssh-ed25519 AAAA test@e2e"}

    arguments = driver.buy_arguments("listing", "option")

    at = arguments.index("--duration-seconds")
    assert arguments[at + 1] == "600"
    assert "--duration-hours" not in arguments


def _vm_creating(error: Exception | None = None) -> MagicMock:
    """The seller's client, its ``create_listing`` refusing with ``error``."""
    seller = MagicMock()
    if error is not None:
        seller.create_listing.side_effect = error
    else:
        seller.create_listing.return_value = MagicMock(listing_id="listing-run")
    return seller


#: The refusal a VM storefront answers a listing whose one recurring option
#: prices a setup charge its declaration omits.
UNDECLARED_REFUSAL = (
    "VM source site-a/resource-run has no settlement option it may publish (dropped: none); "
    "publication refused: rate_servicing_undeclared: settlement_option_withdrawn_refetch: "
    "rate servicing for 'arkhai.payments.v1' does not declare a setup charge"
)


def test_a_vm_storefront_creating_the_live_modules_listing_returns_it() -> None:
    seller = _vm_creating()
    driver = VmLiveRatePurchaseDriver.__new__(VmLiveRatePurchaseDriver)

    created = driver.create_listing(seller, listing_resource={"resource_id": "r"})

    assert created.listing_id == "listing-run"
    seller.create_listing.assert_called_once_with(listing_resource={"resource_id": "r"})


@pytest.mark.parametrize("signed", [True, False], ids=["signed detail", "message only"])
def test_a_vm_storefront_refusing_the_option_as_undeclared_is_a_blocked_skip_naming_it(
    signed: bool,
) -> None:
    """The storefront's refusal names ``rate_servicing_undeclared``: the
    README's VM requirement is named in a blocked skip, with the refusal — the
    signed detail whole, or the message as the client cuts its body text."""
    text = json.dumps({"detail": UNDECLARED_REFUSAL})
    error = StorefrontClientError(
        f"POST /api/v1/listings/create returned 400: {text[:200]}",
        status_code=400, body={"detail": UNDECLARED_REFUSAL} if signed else None,
    )
    driver = VmLiveRatePurchaseDriver.__new__(VmLiveRatePurchaseDriver)

    with pytest.raises(Skipped) as skipped:
        driver.create_listing(_vm_creating(error))

    message = str(skipped.value)
    assert message.startswith("blocked: the topology's VM storefront declares rate "
                              "servicing"), message
    assert "setup = true" in message and "Live verification" in message, message
    assert "rate_servicing_undeclared" in message, message
    assert ("does not declare a setup charge" in message) is signed, message


@pytest.mark.parametrize("status, detail", [
    (400, "VM source site-a/resource-run has no settlement option it may publish (dropped: none)"),
    (500, UNDECLARED_REFUSAL),
], ids=["another refusal", "not a refusal of the request"])
def test_any_other_vm_listing_refusal_fails_the_stage(status: int, detail: str) -> None:
    error = StorefrontClientError(f"returned {status}", status_code=status,
                                  body={"detail": detail})
    driver = VmLiveRatePurchaseDriver.__new__(VmLiveRatePurchaseDriver)

    with pytest.raises(StorefrontClientError):
        driver.create_listing(_vm_creating(error))


def _bare_metal_live_driver(
    provisioning_client: Any | None = None, storefront_admin_client: Any | None = None,
) -> BareMetalLiveRatePurchaseDriver:
    """The bare-metal live driver on run ``run``, its collaborators doubles, the
    site's provisioning client and the storefront's administrator the ones a
    test passes where it reads them."""
    return BareMetalLiveRatePurchaseDriver(
        site_operator=MagicMock(),
        site_capacity_admin=MagicMock(),
        provisioning_client=provisioning_client or MagicMock(spec=SyncComputeProvisioningClient),
        provisioning_test_client=MagicMock(spec=ProvisioningTestClient),
        storefront_admin_client=storefront_admin_client or MagicMock(),
        fulfillment=MagicMock(),
        site_capacity=MagicMock(),
        buyer_config={"ssh_public_key": "ssh-ed25519 AAAA test@e2e"},
        site_id="site-run",
        purchase_registry=MagicMock(),
        pool_overrides=MagicMock(),
        storefront_pins=MagicMock(),
        config_path="buyer.toml",
        seller_account="00000000-0000-4000-8000-0000000000b2",
        dispute_window="P7D",
        term_seconds=600,
        run="run",
    )


def test_a_bare_metal_live_purchase_asks_for_the_runs_term_in_seconds() -> None:
    arguments = _bare_metal_live_driver().buy_arguments("listing", "option")

    assert arguments[:3] == ["bare-metal", "buy", "listing"]
    assert arguments.count("--duration-seconds") == 1
    at = arguments.index("--duration-seconds")
    assert arguments[at + 1] == "600"


def test_a_bare_metal_purchase_names_a_fresh_ed25519_ssh_public_key() -> None:
    first, second = buyer_ssh_config(), buyer_ssh_config()

    kind, encoded = first["ssh_public_key"].split(" ")
    blob = base64.b64decode(encoded)
    assert kind == "ssh-ed25519"
    assert blob[:4] == (11).to_bytes(4, "big") and blob[4:15] == b"ssh-ed25519"
    assert blob[15:19] == (32).to_bytes(4, "big") and len(blob) == 19 + 32
    assert first != second


def _site_hosts(error: Exception | None = None) -> MagicMock:
    """The site's provisioning client, refusing to disable a host with
    ``error``."""
    client = MagicMock(spec=SyncComputeProvisioningClient)
    client.disable_host.side_effect = error
    return client


def test_a_bare_metal_live_module_withdraws_its_machine_by_disabling_its_host() -> None:
    hosts = _site_hosts()

    _bare_metal_live_driver(hosts).withdraw_machine()

    hosts.disable_host.assert_called_once_with("machine-bm-deal-host-run")


def test_a_host_the_run_never_registered_leaves_nothing_to_withdraw() -> None:
    missing = ComputeProvisioningError("no such host", status_code=404)

    _bare_metal_live_driver(_site_hosts(missing)).withdraw_machine()


def test_any_other_refusal_to_disable_the_host_fails_the_withdrawal() -> None:
    refused = ComputeProvisioningError("unavailable", status_code=503)

    with pytest.raises(ComputeProvisioningError):
        _bare_metal_live_driver(_site_hosts(refused)).withdraw_machine()


def _previewing(*actions: dict[str, Any]) -> MagicMock:
    """The storefront's administrator, its publication preview ``actions``."""
    admin = MagicMock()
    admin.admin_dry_run_lifecycle_cycle.return_value = {"dry_run": True, "actions": list(actions)}
    return admin


def _undeclared(resource_id: str, detail: str) -> dict[str, Any]:
    return {"action": "report", "reason": "rate_servicing_undeclared", "detail": detail,
            "source": {"physical_resource_id": resource_id}}


#: The machine ``_bare_metal_live_driver``'s run declares.
LIVE_MACHINE = "bm-deal-host-run"


def test_a_storefront_publishing_the_live_modules_option_leaves_it_to_publication() -> None:
    admin = _previewing({"action": "publish", "source": {"physical_resource_id": LIVE_MACHINE}},
                        _undeclared("another-machine", "does not declare a setup charge"))

    _bare_metal_live_driver(storefront_admin_client=admin).require_servicing_declared()

    admin.admin_dry_run_lifecycle_cycle.assert_called_once_with("publication")


def test_a_storefront_not_declaring_the_options_servicing_is_a_blocked_skip_naming_it() -> None:
    """A storefront whose declaration omits the setup charge refuses the
    module's option in its preview: the README's requirement is named in a
    blocked skip. That the driver's ``seed_supply`` runs it, in Stage00f1
    before anything is bought, is the driver's code, not this test's."""
    detail = ("settlement_option_withdrawn_refetch: rate servicing for 'arkhai.payments.v1' "
              "does not declare a setup charge")
    admin = _previewing(_undeclared(LIVE_MACHINE, detail))

    with pytest.raises(Skipped) as skipped:
        _bare_metal_live_driver(storefront_admin_client=admin).require_servicing_declared()

    message = str(skipped.value)
    assert message.startswith("blocked: the topology's bare-metal storefront declares rate "
                              "servicing"), message
    assert "setup: true" in message and "Live verification" in message, message
    assert detail in message, message


def _cleanup_names(**options: Any) -> list[str]:
    """The names of the steps ``purchase_cleanup_steps`` returns; none runs."""
    test_client = MagicMock(spec=ProvisioningTestClient, bare_metal_rules=MagicMock())
    steps = purchase_cleanup_steps(MagicMock(), _bare_metal_live_driver(), MagicMock(),
                                   test_client, **options)
    return [name for name, _ in steps]


def test_a_bare_metal_live_cleanup_withdraws_the_machine_after_the_drain() -> None:
    """The step names ``purchase_cleanup_steps`` returns, none of them run: with
    ``withdraw_machine``, the machine's withdrawal falls once provisioning has
    drained and before the pool override is removed; by default, as a rate
    servicing row's conftest takes them, no step withdraws it."""
    row = _cleanup_names()
    live = _cleanup_names(withdraw_machine=True)

    assert "withdraw the machine from publication" not in row
    assert live == [*row[:-1], "withdraw the machine from publication", row[-1]]
    assert row[-2:] == ["drain provisioning", "remove the pool override"]


# ---------------------------------------------------------------------------
# The deal's parts, identified by its terms
# ---------------------------------------------------------------------------

#: A setup charge the engine's setup-priced deal is approved with.
SETUP = 100_000
SETUP_FREE = RateTerms(PERIOD_SECONDS)
SETUP_PRICED = RateTerms(PERIOD_SECONDS, setup_amount=SETUP)


def _engine_snapshot(*, setup_amount: int | None) -> dict[str, Any]:
    """The payments engine's snapshot of an on-demand deal approved and started,
    with a setup once part first where ``setup_amount`` prices one."""
    engine = Engine(funds=10 * PRICE + SETUP)
    return engine.snapshot(engine.approve_on_demand(setup_amount=setup_amount, start=True))


def test_a_setup_free_deals_rate_part_is_its_one_part() -> None:
    snapshot = _engine_snapshot(setup_amount=None)

    assert live_rate_part(snapshot, SETUP_FREE) is snapshot["parts"][0]


def test_a_setup_priced_deals_rate_part_follows_its_setup_part() -> None:
    snapshot = _engine_snapshot(setup_amount=SETUP)

    assert live_rate_part(snapshot, SETUP_PRICED) is snapshot["parts"][1]


def test_a_setup_priced_deal_missing_its_setup_part_fails() -> None:
    with pytest.raises(AssertionError, match="holds 1 parts, and the deal 2"):
        live_rate_part(_engine_snapshot(setup_amount=None), SETUP_PRICED)


def test_a_setup_free_deal_holding_an_extra_part_fails() -> None:
    with pytest.raises(AssertionError, match="holds 2 parts, and the deal 1"):
        live_rate_part(_engine_snapshot(setup_amount=SETUP), SETUP_FREE)


def test_a_rate_part_where_the_setup_part_belongs_fails() -> None:
    """The deal's two parts in the other order: the part at the rate part's
    index is the setup once part, which carries no rate."""
    snapshot = _engine_snapshot(setup_amount=SETUP)
    snapshot["parts"].reverse()

    with pytest.raises(AssertionError, match="part 1 is no rate part"):
        live_rate_part(snapshot, SETUP_PRICED)


def test_a_rate_part_where_the_setup_part_belongs_fails_as_no_setup_part() -> None:
    """The setup part's place taken by a rate part grossing the setup charge:
    its kind alone fails it."""
    snapshot = _engine_snapshot(setup_amount=SETUP)
    setup_gross = snapshot["parts"][0]["gross"]
    snapshot["parts"][0] = {**snapshot["parts"][1], "gross": setup_gross}

    with pytest.raises(AssertionError, match="part 0 is no setup part grossing 100000"):
        live_rate_part(snapshot, SETUP_PRICED)


def test_a_setup_part_grossing_another_charge_fails() -> None:
    snapshot = _engine_snapshot(setup_amount=SETUP)

    with pytest.raises(AssertionError, match="part 0 is no setup part grossing 200000"):
        live_rate_part(snapshot, RateTerms(PERIOD_SECONDS, setup_amount=2 * SETUP))


def test_a_poll_ends_at_once_on_a_read_whose_parts_are_not_the_deals() -> None:
    """A poll's condition holds of a read whose parts differ from the deal's,
    whatever the stage waits for, and of the deal's own parts only once the
    stage's condition holds."""
    setup_free, setup_priced = (_engine_snapshot(setup_amount=None),
                                _engine_snapshot(setup_amount=SETUP))
    waiting = until_or_other_parts(SETUP_PRICED, lambda read: False)

    assert waiting(setup_free)
    assert not waiting(setup_priced)
    assert until_or_other_parts(SETUP_PRICED, lambda read: "stop" in read["parts"][1])(
        {**setup_priced, "parts": [setup_priced["parts"][0], {**setup_priced["parts"][1],
                                                               "stop": {}}]})


# ---------------------------------------------------------------------------
# The late start's lateness
# ---------------------------------------------------------------------------

def test_the_late_start_is_the_least_lateness_ending_the_term_inside_a_period() -> None:
    """A one-minute period and a ten-minute term: a lateness of 45 seconds ends
    the term 15 seconds into a period, within the activation's latency of a
    boundary, so the least lateness past it ending the term further in is
    taken."""
    lateness = late_start_offset(term_seconds=600, period_seconds=60, deadline_seconds=300,
                                 earliest=45)

    assert lateness == 61
    assert (600 - lateness) % 60 > LATE_START_LATENCY_SECONDS
    assert all((600 - lateness - latency) % 60
               for latency in range(LATE_START_LATENCY_SECONDS + 1))


def test_a_late_start_waits_at_least_until_the_earliest_instant() -> None:
    assert late_start_offset(term_seconds=3600, period_seconds=900, deadline_seconds=300,
                             earliest=0) == 1
    assert late_start_offset(term_seconds=3600, period_seconds=900, deadline_seconds=300,
                             earliest=200) == 200


@pytest.mark.parametrize(("period", "deadline", "earliest"), [
    # The deadline leaves no lateness past the earliest with the latency after it.
    (60, 60, 45),
    # A period of at most the latency has no instant that far inside it.
    (LATE_START_LATENCY_SECONDS, 300, 1),
])
def test_settings_leaving_no_late_start_inside_a_period_leave_none(
    period, deadline, earliest,
) -> None:
    assert late_start_offset(term_seconds=600, period_seconds=period, deadline_seconds=deadline,
                             earliest=earliest) is None


@pytest.mark.parametrize(("approved", "deadline"), [(1_000_030, 1_000_330), (999_990, 1_000_300)])
def test_the_delivery_deadline_counts_from_the_later_of_the_start_and_the_approval(
        approved, deadline) -> None:
    snapshot = {"receipt": {"receipt": {"approvedAt": approved}}}
    assert live_delivery_deadline(snapshot, start=1_000_000, allowance=300) == deadline
