"""Compute-end classification from exact commands, not site arrival order."""

from types import SimpleNamespace

import pytest

from arkhai_compute.end_classification import (
    ClassifiedEnd,
    CommandEnd,
    SiteClassification,
    classify_payment_stop,
    classify_site_end,
    classify_terminal_settlement,
    site_classification,
)


def classify(**changes):
    values = dict(event_id="event", effective_at=100, cause="release", source_state="reserved",
                  caller=None, reason="command", deadline_phase=None, claimed_deadline=None)
    values.update(changes)
    return SimpleNamespace(**values)


@pytest.mark.parametrize("kind", ["buyer_surrender", "ruling", "provisioning_failure"])
def test_direct_release_echo_keeps_controlling_source_even_for_failure(kind):
    result = classify_site_end(
        classify(), seller="seller", term_end=200, deadline=None, available=False, payment_unobserved=False,
        commands=[CommandEnd("command", "terminate", 100, "source", kind, ["proof"])], ends=[],
        termination_ref="command",
    )
    assert result.kind == kind
    assert result.controlling_source_ref == "source"
    assert result.evidence_refs == ["site-event:event", "source", "proof"]


def test_ambiguity_remains_pending_but_independent_earlier_failure_is_not_an_echo():
    args = dict(seller="seller", term_end=200, deadline=None, available=True, payment_unobserved=False, ends=[],
                termination_ref="command")
    command = CommandEnd("command", "terminate", 100, "source", "buyer_surrender", ["proof"])
    assert classify_site_end(classify(reason="unresolved", cause="release_failure"), commands=[], **args).kind is None
    assert classify_site_end(classify(effective_at=99, cause="force_release", caller="site", reason="independent failure"), commands=[command], **args).kind == "unentitled_withdrawal"
    assert classify_site_end(classify(reason="command", caller="seller"), commands=[], **args).kind is None


def test_only_exact_truncation_or_agreement_deadline_is_lawful_expiry():
    args = dict(seller="seller", term_end=200, deadline=None, available=True, payment_unobserved=False, ends=[],
                termination_ref="command")
    event = classify(cause="expiry", reason=None, effective_at=150, deadline_phase="lease", claimed_deadline=150)
    command = CommandEnd("truncate", "truncate", 150, "ruling", "ruling", ["proof"])
    assert classify_site_end(event, commands=[], **args).kind is None
    result = classify_site_end(event, commands=[command], **args)
    assert result.kind == "ruling" and result.controlling_source_ref == "ruling"
    assert classify_site_end(classify(cause="expiry", deadline_phase="lease", claimed_deadline=200, effective_at=200), commands=[], **args).kind == "terms"
    assert classify_site_end(classify(cause="expiry", deadline_phase="reservation", claimed_deadline=100), commands=[], **(args | {"available": False})).kind == "provisioning_failure"


def test_a_lease_held_past_the_service_end_by_the_clock_bound_is_the_terms():
    args = dict(seller="seller", term_end=200, deadline=None, available=True, payment_unobserved=False,
                commands=[], ends=[], termination_ref="command")
    late = classify(cause="expiry", deadline_phase="lease", claimed_deadline=230, effective_at=230)

    assert classify_site_end(late, **args).kind is None
    assert classify_site_end(late, clock_bound=30, **args).kind == "terms"
    assert classify_site_end(late, clock_bound=29, **args).kind is None


#: The activation deadline the site claimed, before the Agreement's end.
LAPSED_AT = 150
LAPSE_REF = "site-event:lapse"


def site_report(event_id="lapse", cause="activation_lapsed", phase="activation"):
    return classify(event_id=event_id, cause=cause, reason=None, source_state="leased",
                    effective_at=LAPSED_AT, claimed_deadline=LAPSED_AT, deadline_phase=phase)


def lapse_args(**changes):
    args = dict(seller="seller", term_end=200, deadline=None, available=False, payment_unobserved=False,
                commands=[], ends=[], termination_ref="terminate")
    args.update(changes)
    return args


def classified_lapse(kind="activation_lapse"):
    return ClassifiedEnd(LAPSE_REF, "lease_ended", LAPSED_AT, kind, False, [LAPSE_REF])


def test_the_site_reclaims_a_lease_the_storefront_never_delivered():
    result = classify_site_end(site_report(), **lapse_args())
    assert result == SiteClassification("activation_lapse", [LAPSE_REF])


@pytest.mark.parametrize("deadline", [None, LAPSED_AT + 5, LAPSED_AT])
def test_a_lapse_at_or_before_the_deals_own_deadline_or_of_a_deal_with_none_is_the_sellers(deadline):
    """A lapse at the deal's own deadline precedes it: end service counts a
    deadline missed only after its instant, and never records it behind an end
    already selected there, so a report waiting for it would wait for ever."""
    result = classify_site_end(site_report(), **lapse_args(deadline=deadline))
    assert result == SiteClassification("activation_lapse", [LAPSE_REF])


@pytest.mark.parametrize("deadline", [LAPSED_AT - 300, LAPSED_AT - 1])
def test_a_lapse_after_the_deals_own_unrecorded_deadline_waits_for_it(deadline):
    """End service records the deal's own missed deadline, with its filing, at
    its next admission; the lapse then echoes it rather than file a second
    failure."""
    assert classify_site_end(site_report(), **lapse_args(deadline=deadline)) == SiteClassification(None, [LAPSE_REF])
    missed = ClassifiedEnd("delivery-deadline", "delivery_deadline", deadline, "non_delivery", False,
                           ["delivery-deadline"])
    echoed = classify_site_end(site_report(), **lapse_args(deadline=deadline, ends=[missed]))
    assert echoed.kind == "non_delivery" and echoed.controlling_source_ref == "delivery-deadline"


def test_a_lapse_echoes_the_storefronts_own_missed_deadline():
    missed = ClassifiedEnd("delivery-deadline", "delivery_deadline", 100, "non_delivery", False, ["delivery-deadline"])
    result = classify_site_end(site_report(), **lapse_args(ends=[missed]))
    assert result.kind == "non_delivery" and result.controlling_source_ref == "delivery-deadline"
    assert result.evidence_refs == [LAPSE_REF, "delivery-deadline", "delivery-deadline"]


def test_a_missed_deadline_recorded_at_a_later_instant_is_echoed():
    """A site clock behind the storefront's can name an earlier instant for a
    lapse the storefront's own deadline preceded in real time: the lapse echoes
    that deadline, as evidence of the same end, never a second seller failure."""
    missed = ClassifiedEnd("delivery-deadline", "delivery_deadline", LAPSED_AT + 5, "non_delivery", False,
                           ["delivery-deadline"])
    result = classify_site_end(site_report(), **lapse_args(ends=[missed]))
    assert result.kind == "non_delivery" and result.controlling_source_ref == "delivery-deadline"


def test_a_lapse_after_an_earlier_lawful_end_echoes_it_and_a_later_one_does_not_count():
    earlier = ClassifiedEnd("buyer-end", "buyer", 120, "buyer_surrender", True, ["buyer-end"])
    later = ClassifiedEnd("ruling", "authority", 160, "ruling", True, ["ruling"])
    result = classify_site_end(site_report(), **lapse_args(ends=[later, earlier]))
    assert result.kind == "buyer_surrender" and result.controlling_source_ref == "buyer-end"
    assert classify_site_end(site_report(), **lapse_args(ends=[later])).kind == "activation_lapse"


@pytest.mark.parametrize("changes", [dict(payment_unobserved=True), dict(available=True)])
def test_a_lapse_stays_pending_for_a_deal_awaiting_payment_or_one_with_something_available(changes):
    result = classify_site_end(site_report(), **lapse_args(**changes))
    assert result == SiteClassification(None, [LAPSE_REF])


def test_a_teardown_fails_after_a_lapse():
    failure = site_report(event_id="failure", cause="release_failed")
    result = classify_site_end(failure, **lapse_args(ends=[classified_lapse()]))
    # The failure is retained as evidence of the end already classified, so
    # it files nothing of its own.
    assert result.kind == "activation_lapse" and result.controlling_source_ref == LAPSE_REF
    assert result.evidence_refs == ["site-event:failure", LAPSE_REF, LAPSE_REF]


def test_a_release_failure_with_no_classified_lapse_waits_for_it():
    failure = site_report(event_id="failure", cause="release_failed")
    assert classify_site_end(failure, **lapse_args()).kind is None
    # A lease-end report at another instant is not the lapse it failed to release.
    other = ClassifiedEnd("site-event:other", "lease_ended", LAPSED_AT + 1, "terms", True, ["site-event:other"])
    assert classify_site_end(failure, **lapse_args(ends=[other])).kind is None


@pytest.mark.parametrize("cause", ["release", "expiry", "termination"])
def test_the_activation_phase_alone_states_no_lapse(cause):
    assert classify_site_end(site_report(cause=cause), **lapse_args()).kind is None


def test_a_release_fails_at_the_sites_claim():
    """One site transaction records the lapse, then its release failure; the
    journal classifies the first as the lapse and retains the second as
    evidence of the same end."""
    requests = []
    classifications = {}

    def journal(event):
        requests.append(SimpleNamespace(source_ref="site-event:" + event.event_id, source="lease_ended",
                                        ended_at=event.effective_at))
        result = site_classification(
            event, seller="seller", term_end=200, deadline=None, available=False, payment_unobserved=False,
            intents=[],
            requests=requests, classifications=classifications, termination_ref="terminate",
        )
        classifications[requests[-1].source_ref] = SimpleNamespace(
            kind=result.kind, evidence_refs=result.evidence_refs, lawful=False,
        )
        return result

    lapse = journal(site_report())
    failure = journal(site_report(event_id="failure", cause="release_failed"))
    assert lapse == SiteClassification("activation_lapse", [LAPSE_REF])
    assert failure.kind == "activation_lapse" and failure.controlling_source_ref == LAPSE_REF


TERM_END = 1_000
BOTH = {"payer": {"notice_seconds": 0}, "payee": {"notice_seconds": 60}}


def stop(cause, at=500):
    return SimpleNamespace(cause=cause, at=at)


@pytest.mark.parametrize(("cause", "kind"), [
    ("payer", "entitled_stop"), ("payee", "entitled_stop"), ("authority", "ruling"), ("terms", "exhaustion"),
])
def test_each_payment_stop_cause_of_an_entitled_deal_is_classified(cause, kind):
    assert classify_payment_stop(stop(cause), entitlements=BOTH, term_end=TERM_END) == kind


@pytest.mark.parametrize(("cause", "entitled"), [("payer", "payee"), ("payee", "payer")])
def test_an_unentitled_party_payment_stop_is_pending(cause, entitled):
    entitlements = {entitled: BOTH[entitled]}
    assert classify_payment_stop(stop(cause), entitlements=entitlements, term_end=TERM_END) is None
    assert classify_payment_stop(stop(cause), entitlements={}, term_end=TERM_END) is None


def test_an_unknown_payment_stop_cause_is_pending():
    assert classify_payment_stop(stop("seller"), entitlements=BOTH, term_end=TERM_END) is None


@pytest.mark.parametrize(("at", "kind"), [
    (TERM_END - 1, "exhaustion"), (TERM_END, "terms"), (TERM_END + 1, "terms"),
])
def test_a_terms_payment_stop_is_split_by_the_agreement_end(at, kind):
    assert classify_payment_stop(stop("terms", at), entitlements={}, term_end=TERM_END) == kind


@pytest.mark.parametrize("outcome", ["expired", "reclaimed", "failed"])
@pytest.mark.parametrize(("at", "kind"), [
    (TERM_END - 1, "exhaustion"), (TERM_END, "terms"), (TERM_END + 1, "terms"),
])
def test_an_uncollected_settlement_is_classified_as_a_terms_stop(outcome, at, kind):
    assert classify_terminal_settlement(outcome, at=at, term_end=TERM_END) == kind


@pytest.mark.parametrize("outcome", ["collected", "manual_required"])
@pytest.mark.parametrize("at", [TERM_END - 1, TERM_END, TERM_END + 1])
def test_a_collection_or_an_unreadable_escrow_ends_nothing(outcome, at):
    assert classify_terminal_settlement(outcome, at=at, term_end=TERM_END) is None


@pytest.mark.parametrize("outcome", ["terminal", "ready", "Failed", "", "worker error text"])
def test_any_other_outcome_ends_nothing(outcome):
    assert classify_terminal_settlement(outcome, at=TERM_END - 1, term_end=TERM_END) is None


def test_an_early_failure_is_exhaustion_never_the_term_end():
    assert classify_terminal_settlement("failed", at=1, term_end=TERM_END) == "exhaustion"
