"""End ordering and delayed classification share one immutable correction journal."""

import pytest

from market_deal_servicing.evidence import transaction
from market_deal_servicing.journal import Classification, EndSession, FinalRequest
from test_review_fix_a import BUYER, SELLER, failure, service


@pytest.mark.parametrize("delivered", [False, True])
@pytest.mark.parametrize("lawful", [False, True])
def test_pending_echo_adopts_verified_controlling_source_after_restart(tmp_path, delivered, lawful):
    path = tmp_path / "servicing.sqlite"
    service(path, delivered=delivered)
    echo = FinalRequest(
        negotiation_id="deal", source_ref="site:event", observed_at=120, ended_at=120,
        actor=SELLER.identity, cause="termination", source="lease_ended", evidence_refs=["site:event"],
    )
    with transaction(path) as conn:
        EndSession(conn).record_end(echo, now=120, pending_classification=True)
    kind = "buyer_surrender" if lawful else "unentitled_withdrawal"
    with transaction(path) as conn:
        end = EndSession(conn)
        controlling = FinalRequest(
            negotiation_id="deal", source_ref="operator:first", observed_at=120, ended_at=120,
            actor=BUYER.identity if lawful else SELLER.identity,
            cause="buyer_surrender" if lawful else "operator_end",
            source="end_delivery" if lawful else "administrator", evidence_refs=["operator:first"],
        )
        end.record_end(
            controlling, now=120, classification=Classification(kind=kind, evidence_refs=controlling.evidence_refs),
            filing_intent=None if lawful else end.failure_filing(controlling, now=120, delivered=delivered),
        )
    classification = Classification(kind=kind, evidence_refs=["site:event", controlling.source_ref])
    for _ in range(2):
        with transaction(path) as conn:
            end = EndSession(conn)
            assert end.resolve_correction(
                "deal", echo.source_ref, end.read("deal").revision,
                evidence=classification.evidence_refs, classification=classification,
                controlling_source_ref=controlling.source_ref,
            ).status == "admitted"
            # The echo now names its controlling end; nothing else of it changed.
            stored = next(r for r in end.requests("deal") if r.source_ref == echo.source_ref)
            assert stored == echo.model_copy(update={"controlling_source_ref": controlling.source_ref})
            assert stored.attribution == echo.attribution
            assert end.selected_end("deal").source_ref == controlling.source_ref
            assert len([i for i in end.intents("deal") if i.kind == "filing"]) == (0 if lawful else 1)


def test_correction_cannot_adopt_an_unverified_or_conflicting_source(tmp_path):
    path = tmp_path / "servicing.sqlite"
    service(path)
    with transaction(path) as conn:
        end = EndSession(conn)
        original = failure(end)
        echo = original.model_copy(update={"source_ref": "site:event", "source": "lease_ended"})
        end.record_end(echo, now=120, pending_classification=True)
        for source, kind in [("missing", "unentitled_withdrawal"), (original.source_ref, "terms")]:
            with pytest.raises(ValueError, match="controlling"):
                end.resolve_correction(
                    "deal", echo.source_ref, end.read("deal").revision,
                    evidence=["site:event", source],
                    classification=Classification(kind=kind, evidence_refs=["site:event", source]),
                    controlling_source_ref=source,
                )
        assert conn.execute(
            "SELECT classification FROM servicing_final_requests WHERE source_ref='site:event'",
        ).fetchone()[0] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("pending_report", [False, True], ids=["classified", "pending-report"])
@pytest.mark.parametrize("report_first", [True, False], ids=["earlier-first", "failure-first"])
async def test_only_a_new_selected_failure_journals_a_filing(tmp_path, pending_report, report_first):
    path = tmp_path / "servicing.sqlite"
    api = service(path)
    earlier = FinalRequest(
        negotiation_id="deal", source_ref="site-event:first" if pending_report else "operator:first",
        observed_at=110, ended_at=110, actor=SELLER.identity,
        cause="release_failed" if pending_report else "operator_end",
        source="lease_ended" if pending_report else "administrator", evidence_refs=["first"],
    )
    later = FinalRequest(
        negotiation_id="deal", source_ref="fulfillment-failure:job", observed_at=120, ended_at=120,
        actor=SELLER.identity, cause="provisioning_failed", source="fulfillment_failure",
        evidence_refs=["fulfillment-failure:job"],
    )
    order = (earlier, later) if report_first else (later, earlier)
    expected_filings = 1 if pending_report or report_first else 2
    for _ in range(2):
        for request in order:
            with transaction(path) as conn:
                end = EndSession(conn)
                if pending_report and request == earlier:
                    end.record_end(request, now=120, pending_classification=True)
                else:
                    end.record_end(
                        request, now=120,
                        classification=Classification(
                            kind="provisioning_failure" if request == later else "unentitled_withdrawal",
                            evidence_refs=request.evidence_refs,
                        ),
                        filing_intent=end.failure_filing(request, now=120, delivered=True),
                    )
        with transaction(path) as conn:
            end = EndSession(conn)
            assert len(end.requests("deal")) == 2
            filings = [i for i in end.intents("deal") if i.kind == "filing"]
            assert len(filings) == expected_filings
            assert end.selected_end("deal") == earlier
        view = await api.read("deal")
        assert view.delivery.recorded_end == earlier.attribution
        assert {item.intent_ref for item in view.filings} == {item.intent_ref for item in filings}
        assert len(view.filings) == expected_filings
        assert all(item.outcome.status == "pending" for item in view.filings)


def _stop(end, source_ref="payment-stop:first", at=120, kind="exhaustion", pending=False):
    """A watched authority stop, classified ``kind`` or left pending."""
    request = FinalRequest(
        negotiation_id="deal", source_ref=source_ref, observed_at=120, ended_at=at,
        actor=SELLER.identity, cause="terms", source=source_ref, evidence_refs=[source_ref],
    )
    if pending:
        end.record_end(request, now=120, pending_classification=True)
    else:
        end.record_end(request, now=120, classification=Classification(kind=kind, evidence_refs=[source_ref]))
    return request


def _local_end(end, at=120):
    request = FinalRequest(
        negotiation_id="deal", source_ref="funding-unconfirmed:100", observed_at=120, ended_at=at,
        actor=SELLER.identity, cause="funding_unconfirmed", source="pool", evidence_refs=["read:100"],
    )
    end.record_end(request, now=120, pending_classification=True)
    return request


def test_evidence_after_a_pending_end_resolves_it_as_seller_failure_with_its_filing(tmp_path):
    path = tmp_path / "servicing.sqlite"
    service(path, delivered=True)
    with transaction(path) as conn:
        # Recorded at an instant before the one it was observed at, so the
        # filing's basis shows which of the two it took.
        local = _local_end(EndSession(conn), at=110)
    with transaction(path) as conn:
        physical = [i.intent_ref for i in EndSession(conn).intents("deal") if i.kind in {"terminate", "truncate"}]
    classification = Classification(kind="unentitled_withdrawal", evidence_refs=["read:200"])
    with transaction(path) as conn:
        end = EndSession(conn)
        assert end.resolve_correction(
            "deal", local.source_ref, end.read("deal").revision, evidence=["read:200"],
            classification=classification,
            filing_intent=end.failure_filing(local, now=120, delivered=True),
        ).status == "admitted"
    with transaction(path) as conn:
        end = EndSession(conn)
        [filing] = [i for i in end.intents("deal") if i.kind == "filing"]
        claim = filing.payload["payload"]
        assert (claim["ended_at"], claim["delivered"], claim["cause"]) == (110, True, "payee")
        assert end.classification("deal", local.source_ref) == classification
        assert next(r for r in end.requests("deal") if r.source_ref == local.source_ref) == local
        # Physical work was neither repeated nor restarted by the resolution.
        assert [i.intent_ref for i in end.intents("deal") if i.kind in {"terminate", "truncate"}] == physical


def test_a_resolution_naming_another_controlling_end_is_refused_with_the_request_unchanged(tmp_path):
    path = tmp_path / "servicing.sqlite"
    service(path)
    with transaction(path) as conn:
        end = EndSession(conn)
        first, second = _stop(end, "payment-stop:first"), _stop(end, "payment-stop:second")
        local = _local_end(end)
        classification = Classification(kind="exhaustion", evidence_refs=[first.source_ref])
        end.resolve_correction(
            "deal", local.source_ref, end.read("deal").revision, evidence=[first.source_ref],
            classification=classification, controlling_source_ref=first.source_ref,
        )
        linked = next(r for r in end.requests("deal") if r.source_ref == local.source_ref)
        revision = end.read("deal").revision
        with pytest.raises(ValueError, match="controlling end cannot change"):
            end.resolve_correction(
                "deal", local.source_ref, revision, evidence=[second.source_ref],
                classification=Classification(kind="exhaustion", evidence_refs=[second.source_ref]),
                controlling_source_ref=second.source_ref,
            )
        assert linked.controlling_source_ref == first.source_ref
        assert next(r for r in end.requests("deal") if r.source_ref == local.source_ref) == linked
        assert end.classification("deal", local.source_ref) == classification
        assert end.read("deal").revision == revision


def test_a_controlling_end_still_pending_is_refused(tmp_path):
    path = tmp_path / "servicing.sqlite"
    service(path)
    with transaction(path) as conn:
        end = EndSession(conn)
        stop = _stop(end, pending=True)
        local = _local_end(end)
        with pytest.raises(ValueError, match="verified controlling request"):
            end.resolve_correction(
                "deal", local.source_ref, end.read("deal").revision, evidence=[stop.source_ref],
                classification=Classification(kind="exhaustion", evidence_refs=[stop.source_ref]),
                controlling_source_ref=stop.source_ref,
            )
        assert end.classification("deal", local.source_ref) is None
        assert next(r for r in end.requests("deal") if r.source_ref == local.source_ref) == local


def test_a_linked_echo_recorded_again_as_first_recorded_is_the_same_request(tmp_path):
    path = tmp_path / "servicing.sqlite"
    service(path)
    with transaction(path) as conn:
        end = EndSession(conn)
        stop = _stop(end)
        local = _local_end(end)
        end.resolve_correction(
            "deal", local.source_ref, end.read("deal").revision, evidence=[stop.source_ref],
            classification=Classification(kind="exhaustion", evidence_refs=[stop.source_ref]),
            controlling_source_ref=stop.source_ref,
        )
        revision = end.read("deal").revision
        end.record_end(local, now=120, pending_classification=True)
        assert end.read("deal").revision == revision
        with pytest.raises(ValueError, match="retry changes content"):
            end.record_end(local.model_copy(update={"ended_at": 121}), now=121, pending_classification=True)


def test_a_request_resolved_without_a_link_is_never_linked_later(tmp_path):
    path = tmp_path / "servicing.sqlite"
    service(path)
    with transaction(path) as conn:
        end = EndSession(conn)
        stop = _stop(end, kind="exhaustion")
        local = _local_end(end)
        lawful = Classification(kind="exhaustion", evidence_refs=["read:200"])
        end.resolve_correction(
            "deal", local.source_ref, end.read("deal").revision, evidence=["read:200"], classification=lawful,
        )
        revision = end.read("deal").revision
        with pytest.raises(ValueError, match="controlling end cannot change"):
            end.resolve_correction(
                "deal", local.source_ref, revision, evidence=[stop.source_ref, "read:200"],
                classification=lawful, controlling_source_ref=stop.source_ref,
            )
        assert next(r for r in end.requests("deal") if r.source_ref == local.source_ref) == local
        assert end.read("deal").revision == revision


def test_a_request_first_recorded_with_its_link_is_not_retried_without_it(tmp_path):
    path = tmp_path / "servicing.sqlite"
    service(path)
    with transaction(path) as conn:
        end = EndSession(conn)
        stop = _stop(end)
        linked = FinalRequest(
            negotiation_id="deal", source_ref="site:echo", observed_at=120, ended_at=120,
            actor=SELLER.identity, cause="termination", source="lease_ended", evidence_refs=["site:echo"],
            controlling_source_ref=stop.source_ref,
        )
        classification = Classification(kind="exhaustion", evidence_refs=["site:echo", stop.source_ref])
        end.record_end(linked, now=120, classification=classification)
        unlinked = linked.model_copy(update={"controlling_source_ref": None})
        with pytest.raises(ValueError, match="retry changes content"):
            end.record_end(unlinked, now=120, classification=classification)
