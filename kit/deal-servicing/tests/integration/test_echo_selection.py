"""A request naming a controlling end is that end's evidence, never the deal's end:
a site report correlated as it is recorded, and a pending local end resolved as
an authority stop's echo.

Library integration: real SQLite, the journal and the site ingress over it, and
a stand-in verifier and classifier standing for the domain's. The rig's deal is
once-only, nothing was ever available, and it has the Agreement start 100,
commitment 100 and a 500-second delivery deadline, so the deadline is 600.
"""

import pytest

from market_deal_servicing import Classification, DeliveryIngress, EndSession, FinalRequest, VerifiedSiteEnd
from market_deal_servicing.evidence import transaction
from market_deal_servicing.journal import stable_ref

DEADLINE = 600


def ingress(rig, event, classification):
    """Site ingress whose verified report is ``event``, classified as ``classification``."""
    return DeliveryIngress(
        rig["path"], clock=lambda: rig["clock"][0], verify_site=lambda *_: event,
        classify_site=lambda *_: classification,
    )


def site_end(rig, event_id, ended_at, cause, controlling_source_ref=None):
    return VerifiedSiteEnd(
        event_id=event_id, capacity_reservation_id="reservation", ended_at=ended_at,
        actor=rig["authority_signer"].identity, cause=cause, controlling_source_ref=controlling_source_ref,
    )


def admit_at(rig, at):
    with transaction(rig["path"]) as conn:
        session = EndSession(conn)
        record = session.read("deal")
        return session.admit("deal", record.phase, record.revision, now=at)


def journal(rig):
    """The deal's requests, selected end, recorded end, filings, revision and kept site reports."""
    with transaction(rig["path"]) as conn:
        session = EndSession(conn)
        view = session.view("deal")
        return (
            session.requests("deal"), session.selected_end("deal"), view.recorded_end,
            [intent for intent in session.intents("deal") if intent.kind == "filing"],
            session.read("deal").revision, view.site_reports,
        )


def test_a_site_lapse_timed_before_the_missed_deadline_echoes_it_and_never_becomes_the_end(rig):
    admission = admit_at(rig, 650)
    assert admission.status == "ended" and admission.ended_at == DEADLINE

    # The site's clock runs behind the storefront's: its report of the same
    # lapse names an instant before the deadline the journal recorded.
    rig["clock"][0] = 660
    echo = site_end(rig, "lapse", DEADLINE - 10, "activation_lapsed", controlling_source_ref="delivery-deadline")
    view = ingress(rig, echo, Classification(
        kind="non_delivery", evidence_refs=["site-event:lapse", "delivery-deadline"],
    )).site_report("deal", body=b'{"lapse":"skewed"}', headers={})

    requests, selected, recorded, filings, _, _ = journal(rig)
    # The echo sorts first by instant and is retained, yet the deal's end stays the deadline.
    assert [item.source_ref for item in requests] == ["site-event:lapse", "delivery-deadline"]
    assert selected.source_ref == "delivery-deadline"
    assert recorded == view.recorded_end == selected.attribution
    assert (recorded.ended_at, recorded.source, recorded.cause) == (DEADLINE, "delivery_deadline", "non_delivery")
    [filing] = filings
    assert filing.operation_key == stable_ref("deal", "filing", "delivery-deadline")
    later = admit_at(rig, 700)
    assert later.status == "ended" and later.ended_at == DEADLINE


def lawful_surrender(end):
    request = FinalRequest(
        negotiation_id="deal", source_ref="buyer-surrender:stop", ended_at=400, observed_at=400,
        actor=end.read("deal").seller, cause="buyer_surrender", source="end_delivery",
        evidence_refs=["buyer-surrender:stop"],
    )
    end.record_end(request, now=400, classification=Classification(
        kind="buyer_surrender", evidence_refs=request.evidence_refs,
    ))
    return request


def operator_failure(end):
    request = FinalRequest(
        negotiation_id="deal", source_ref="operator:stop", ended_at=400, observed_at=400,
        actor=end.read("deal").seller, cause="operator_end", source="administrator",
        evidence_refs=["operator:stop"],
    )
    end.record_end(
        request, now=400, classification=Classification(kind="unentitled_withdrawal", evidence_refs=request.evidence_refs),
        filing_intent=end.failure_filing(request, now=400, delivered=False),
    )
    return request


@pytest.mark.parametrize("controlling", [lawful_surrender, operator_failure], ids=["lawful", "seller-failure"])
def test_a_report_earlier_than_a_controlling_end_other_than_the_missed_deadline_is_refused(rig, controlling):
    rig["clock"][0] = 400
    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        request = controlling(end)
        kind = end.classification("deal", request.source_ref).kind
    before = journal(rig)

    rig["clock"][0] = 410
    report = site_end(rig, "early", 390, "termination", controlling_source_ref=request.source_ref)
    with pytest.raises(ValueError, match="preserve its controlling classification and end"):
        ingress(rig, report, Classification(
            kind=kind, evidence_refs=["site-event:early", request.source_ref],
        )).site_report("deal", body=b'{"early":true}', headers={})

    # Neither the request, its evidence, a filing nor a revision was written.
    assert journal(rig) == before


def test_a_release_failure_echoing_a_lapse_at_its_instant_is_retained_and_never_a_second_end(rig):
    rig["clock"][0] = 520
    lapse = site_end(rig, "site-lapse", 500, "activation_lapsed")
    ingress(rig, lapse, Classification(
        kind="activation_lapse", evidence_refs=["site-event:site-lapse"],
    )).site_report("deal", body=b'{"lapse":true}', headers={})

    # The site failed to release the lapse it reported, at the same instant.
    release = site_end(rig, "release-failed", 500, "release_failed", controlling_source_ref="site-event:site-lapse")
    view = ingress(rig, release, Classification(
        kind="activation_lapse", evidence_refs=["site-event:release-failed", "site-event:site-lapse"],
    )).site_report("deal", body=b'{"release":"failed"}', headers={})

    requests, selected, recorded, filings, _, site_reports = journal(rig)
    # At the equal instant the echo's reference sorts first; it is still not the end.
    assert [item.source_ref for item in requests] == ["site-event:release-failed", "site-event:site-lapse"]
    assert selected.source_ref == "site-event:site-lapse"
    assert recorded == view.recorded_end == selected.attribution
    assert (recorded.ended_at, recorded.cause) == (500, "activation_lapsed")
    assert {item.evidence_id for item in site_reports} == {"site-event:site-lapse", "site-event:release-failed"}
    # The one filing is the lapse's: a never-delivered correction over the whole term.
    [filing] = filings
    assert filing.operation_key == stable_ref("deal", "filing", "site-event:site-lapse")
    claim = filing.payload["payload"]
    assert (claim["ended_at"], claim["delivered"], claim["cause"]) == (100, False, "payee")


def test_an_echo_at_the_same_instant_as_the_stop_it_echoes_leaves_the_stop_selected(rig):
    rig["clock"][0] = 450
    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        seller = end.read("deal").seller
        local = FinalRequest(
            negotiation_id="deal", source_ref="funding-unconfirmed:300", ended_at=400, observed_at=450,
            actor=seller, cause="funding_unconfirmed", source="pool", evidence_refs=["read:300"],
        )
        end.record_end(local, now=450, pending_classification=True)
        stop = FinalRequest(
            negotiation_id="deal", source_ref="payment-stop:record", ended_at=400, observed_at=450,
            actor=seller, cause="terms", source="record", evidence_refs=["record"],
        )
        end.record_end(stop, now=450, classification=Classification(kind="exhaustion", evidence_refs=["record"]))
        # Before the link, the local end's source identity sorts first at the equal instant.
        assert end.selected_end("deal").source_ref == local.source_ref

    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        end.resolve_correction(
            "deal", local.source_ref, end.read("deal").revision, evidence=["record"],
            classification=Classification(kind="exhaustion", evidence_refs=["record"]),
            controlling_source_ref=stop.source_ref,
        )

    requests, selected, recorded, filings, _, _ = journal(rig)
    assert [item.source_ref for item in requests] == [local.source_ref, stop.source_ref]
    stored = requests[0]
    assert stored.controlling_source_ref == stop.source_ref
    assert stored.attribution == local.attribution
    assert (stored.source_ref, stored.observed_at) == (local.source_ref, local.observed_at)
    assert selected.source_ref == stop.source_ref
    assert recorded == stop.attribution
    assert filings == []
