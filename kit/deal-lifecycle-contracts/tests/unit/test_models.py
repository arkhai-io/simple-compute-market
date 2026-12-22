"""The lifecycle wire is closed and preserves every public record on replay."""

import base64
from typing import get_args

import pytest
from pydantic import TypeAdapter, ValidationError

from market_deal_lifecycle_contracts import models as m


RAW = b'{"signed": true}\n'
ITEM = dict(evidence_id="e1", kind="acceptance", classification="independent",
            recorded_at=100, body=base64.b64encode(RAW).decode())
PAYMENT = dict(negotiation_id="n", commitment_ref="c", part="p", actor="account",
               at=100, amount="20", cause="case", case_ref="case", extension_ref="ext",
               sequence=1, authority_record_ref="r")
DISPUTE = dict(negotiation_id="n", commitment_ref="c", case_ref="case", actor="account",
               at=100, sequence=1, record_ref="r")
HOLD = dict(part="p", status="held", reason="extended", extension_ref="ext")
FILING = dict(case_ref="case", parts=[HOLD], record_ref="r")


def roundtrip(model, data):
    adapter = TypeAdapter(model)
    value = adapter.validate_python(data)
    replay = adapter.validate_json(adapter.dump_json(value))
    assert replay == value
    return value


@pytest.mark.parametrize("kind", ["start", "stop", "reverse", "dispute", "delivery_end", "append"])
def test_commands_roundtrip(kind):
    roundtrip(m.LifecycleCommand, dict(negotiation_id="n", kind=kind, operation_key="op", at=100))


@pytest.mark.parametrize("kind", ["start", "stop", "collect", "reverse", "award", "return", "extend", "lift"])
def test_payment_events_roundtrip(kind):
    roundtrip(m.PaymentEvent, dict(PAYMENT, kind=kind))


@pytest.mark.parametrize("kind", ["filed", "appended", "ruled", "closed"])
def test_dispute_events_roundtrip(kind):
    roundtrip(m.DisputeEvent, dict(DISPUTE, kind=kind, items=[ITEM]))


@pytest.mark.parametrize("kind", ["reverse", "award", "stop", "delivery_end"])
def test_effects_roundtrip(kind):
    data = dict(effect_id="effect", kind=kind, at=100, applied=False)
    if kind != "delivery_end":
        data.update(part="p", amount="20", settles_through="last_boundary")
    roundtrip(m.Effect, data)


@pytest.mark.parametrize("status", ["accepted", "rejected", "pending", "unknown"])
def test_outcomes_roundtrip(status):
    data = dict(status=status)
    if status == "accepted":
        data.update(records=[dict(PAYMENT, kind="reverse"), dict(DISPUTE, kind="filed")], filing=FILING)
    else:
        data["reason"] = "authority unavailable"
    roundtrip(m.LifecycleOutcome, data)


@pytest.mark.parametrize("kind", ["commit", "hint"])
def test_peer_messages_roundtrip(kind):
    data = dict(kind=kind, negotiation_id="n", operation_key="op", payload={"opaque": True})
    if kind == "commit":
        data["commitment_ref"] = "c"
    roundtrip(m.PeerMessage, data)


def test_evidence_case_and_read_roundtrip():
    assert roundtrip(m.EvidenceItem, ITEM).body == RAW
    roundtrip(m.CasePayload, dict(negotiation_id="n", commitment_ref="c",
              agreement=base64.b64encode(b'{"agreement": 1}').decode(), items=[ITEM],
              request={"opaque": "adapter request"}))
    roundtrip(m.LifecycleRead, dict(negotiation_id="n", commitment_ref="c",
              authority=dict(outcome={"status": "accepted"}, state="ending",
                             cases=[dict(case_ref="case", state="filed", record_ref="r")],
                             extensions=[dict(part="p", extension_ref="ext", case_ref="case", until=None)]),
              delivery=dict(progress="tearing_down", site_reports=[ITEM])))
    roundtrip(m.DealPage, dict(deals=[dict(negotiation_id="n", commitment_ref="c", domain="d",
              mechanism="m", entitlements={}, state="running", has_open_extension=False, open_cases=[])]))
    roundtrip(m.ListDealsRequest, {"limit": 1})
    roundtrip(m.SubmitResponse, {"outcome": {"status": "pending", "reason": "pending"}})


@pytest.mark.parametrize("model,data,field", [
    (m.LifecycleCommand, dict(negotiation_id="n", kind="stop", operation_key="op"), "kind"),
    (m.PaymentEvent, dict(PAYMENT, kind="stop"), "kind"),
    (m.DisputeEvent, dict(DISPUTE, kind="filed"), "kind"),
    (m.PeerMessage, dict(kind="hint", negotiation_id="n", operation_key="op"), "kind"),
    (m.LifecycleOutcome, {"status": "accepted"}, "status"),
    (m.Effect, dict(kind="delivery_end", effect_id="e", at=100, applied=True), "kind"),
])
def test_unknown_kinds_are_refused(model, data, field):
    with pytest.raises(ValidationError):
        TypeAdapter(model).validate_python(dict(data, **{field: "unknown_kind"}))


SUMMARY = dict(negotiation_id="n", commitment_ref="c", domain="d", mechanism="m", entitlements={},
               state="running", has_open_extension=False, open_cases=[])
ONCE_EVENT = dict(PAYMENT, kind="reverse")
# A running rate part with a stop requested and no final stop: its request
# carries no treatment, so its settles_through is at its default.
RATE_PART = dict(part="0", started_at=100, evidence_ref="c:snapshot:1:100",
                 pending_stop=dict(PAYMENT, kind="stop_request", amount=None))


@pytest.mark.parametrize("parts", [[], [RATE_PART]], ids=["once-only", "rate"])
def test_a_summary_dumps_every_field_at_its_default(parts):
    wire = m.DealSummary(**SUMMARY, parts=parts).model_dump(mode="json")
    assert set(wire) == set(m.DealSummary.model_fields)
    assert wire["ending"] == [] and len(wire["parts"]) == len(parts)
    for part in wire["parts"]:
        assert set(part) == set(m.PaymentPartObservation.model_fields) and part["final_stop"] is None
        assert set(part["pending_stop"]) == set(m.PaymentEvent.model_fields)
        assert part["pending_stop"]["settles_through"] is None


def test_an_authority_view_dumps_parts_and_settles_through_at_their_defaults():
    wire = m.AuthorityView(outcome={"status": "accepted"}, events=[ONCE_EVENT]).model_dump(mode="json")
    assert wire["parts"] == [] and wire["events"][0]["settles_through"] is None


@pytest.mark.parametrize("state,ending", [
    ("ended", ["case_open"]), ("running", ["release_pending"]), ("ending", ["case_open", "case_open"]),
])
def test_ending_codes_are_listed_once_and_only_while_ending(state, ending):
    with pytest.raises(ValidationError):
        m.DealSummary(**dict(SUMMARY, state=state), ending=ending)


def test_an_ending_summary_names_its_codes_with_their_text():
    summary = m.DealSummary(**dict(SUMMARY, state="ending"), ending=["release_pending", "case_open"])
    assert summary.ending_reasons == [
        ("release_pending", m.ENDING_TEXT["release_pending"]), ("case_open", m.ENDING_TEXT["case_open"]),
    ]
    assert roundtrip(m.DealSummary, summary.model_dump(mode="json")) == summary


@pytest.mark.parametrize("state", ["unstarted", "running", "ended", "repair_required"])
def test_an_unanswered_filing_is_listed_only_while_ending(state):
    summary = m.DealSummary(**dict(SUMMARY, state="ending"), ending=["filing_unanswered"])
    assert summary.ending_reasons == [("filing_unanswered", m.ENDING_TEXT["filing_unanswered"])]
    assert roundtrip(m.DealSummary, summary.model_dump(mode="json")) == summary
    with pytest.raises(ValidationError):
        m.DealSummary(**dict(SUMMARY, state=state), ending=["filing_unanswered"])


def test_an_unknown_ending_code_is_refused():
    with pytest.raises(ValidationError):
        m.DealSummary(**dict(SUMMARY, state="ending"), ending=["unknown_code"])


def test_every_ending_code_has_text():
    assert set(m.ENDING_TEXT) == set(get_args(m.EndingCode))
    assert all(text.strip() for text in m.ENDING_TEXT.values())


@pytest.mark.parametrize("kind", ["extend", "lift"])
def test_extensions_require_the_case_and_extension_reference(kind):
    with pytest.raises(ValidationError):
        m.PaymentEvent(**dict(PAYMENT, kind=kind, extension_ref=None))
    with pytest.raises(ValidationError):
        m.PaymentEvent(**dict(PAYMENT, kind=kind, case_ref=None))


DIGEST_ITEM = dict(ITEM, kind="delivery_verification", classification="seller_assertion")
DELIVERY = dict(
    negotiation_id="n", commitment_ref="c", agreement_digest="d", rule="paid_term.v1",
    paid_term_start="verified_delivery", availability={"state": "recorded", "available_at": 100},
    paid_term={"start": 100, "end": 200}, verification=DIGEST_ITEM,
)
EXISTING = dict(
    negotiation_id="n", commitment_ref="c", agreement_digest="d", rule="existing",
    availability={"state": "none_recorded"},
)


@pytest.mark.parametrize("data", [
    DELIVERY,
    EXISTING,
    dict(DELIVERY, paid_term_start="start_utc", verification=None,
         availability={"state": "recorded", "opened_at": 100, "available_at": 101},
         arming=dict(DIGEST_ITEM, kind="delivery_arming")),
])
def test_delivery_reads_roundtrip(data):
    roundtrip(m.LifecycleDeliveryRead, data)


@pytest.mark.parametrize("change", [
    {"rule": "existing"},
    {"paid_term_start": None},
    {"availability": {"state": "none_recorded", "available_at": 100}},
    {"availability": {"state": "recorded"}},
    {"availability": {"state": "none_recorded"}},
    {"availability": {"state": "recorded", "available_at": 100, "opened_at": 100}},
    {"paid_term": {"start": 200, "end": 100}},
    {"verification": dict(DIGEST_ITEM, kind="delivery_arming")},
    {"verification": dict(DIGEST_ITEM, context={"host": "198.51.100.1"})},
    {"verification": dict(DIGEST_ITEM, headers={"host": "198.51.100.1"})},
    {"endpoint": "198.51.100.1:22"},
])
def test_an_incoherent_delivery_read_is_refused(change):
    with pytest.raises(ValidationError):
        m.LifecycleDeliveryRead.model_validate_json(
            TypeAdapter(dict).dump_json({**DELIVERY, **change}),
        )
