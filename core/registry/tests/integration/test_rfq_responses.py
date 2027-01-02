"""Responses to an RFQ, their consents, selection, and the introductions it makes.

Application integration: the running registry, in process, over a database its
migration chain built, with the RFQ routes and introduction custody composed as
a registry started with RFQs on composes them (``rfqs_offered``), driven through
the registry's client -- the owner signing as a buyer, each respondent as a seller --
under a clock held by an injected time source. What custody holds is read back
through custody's own reads, and how many contacts it holds, the records the
registry keeps and the replay table's recorded outcomes straight from their
tables. The races are library integration instead: the registry's RFQ service
modules from two independent sessions, the first paused inside its transaction
once it holds the RFQ's or the respondent's lock, since the served application
runs its handlers on one event loop and so never interleaves two of them.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import injected_time
import pytest
from injected_time import InjectedTime
from market_authenticated_requests import REPLAY_TABLE
from market_authenticated_requests.sqlalchemy_support import sqlalchemy_replay_store
from market_core import format_utc_instant
from market_identity import Ed25519Signer, principal_text
from market_introduction_custody import RedactedIntroduction, RevealedIntroduction
from registry_client import RefusalError, RegistryClient, request_identity
from registry_client.generated.models import RfqClose, RfqDeadlineMove, RfqResponseSubmission, RfqSelection
from request_replay.harness import DoubleDispatchCase, run_double_dispatch
from sqlalchemy import create_engine, func, inspect, select, text

from core_registry.api import admission
from core_registry.db.models import Publisher, RfqConsentRecord, RfqResponse
from core_registry.main import app
from core_registry.rfq_declaration import current_rfq_declaration
from core_registry.rfq_records import ConsentSigner
from core_registry.rfq_responses import RfqResponses
from core_registry.rfqs import LOCK_STRIPES, RfqLimits, RfqRefused, Rfqs
from tests.integration.conftest import client_of, database_snapshot, full_app
from tests.integration.test_rfqs import _create_record, _LosesItsRecord, _Pause, _PausingRfqs, _race

T = 1_794_822_300
DAY = 86_400
OWNER = Ed25519Signer(bytes(range(40, 72)))
STRANGER = Ed25519Signer(bytes(range(80, 112)))
FIRST = Ed25519Signer(bytes(range(120, 152)))
SECOND = Ed25519Signer(bytes(range(160, 192)))
BUYER_CONTACT = {"email": "buyer@example.test"}
FIRST_CONTACT = {"email": "capacity@first.example.test"}
SECOND_CONTACT = {"email": "capacity@second.example.test"}


def _at(instant: int) -> str:
    return format_utc_instant(datetime.fromtimestamp(instant, timezone.utc))


@pytest.fixture(autouse=True)
def held_time():
    before = injected_time.installed()
    source = InjectedTime(start=T)
    injected_time.install(source)
    yield source
    injected_time.install(before)


def _client(registry_authority, signer: Ed25519Signer, role: str, **options) -> RegistryClient:
    return client_of(signer, registry_authority, role=role, application=full_app, **options)


@pytest.fixture
async def owner(registry_authority, rfqs_offered):
    async with _client(registry_authority, OWNER, "buyer") as client:
        yield client


@pytest.fixture
async def stranger(registry_authority, rfqs_offered):
    async with _client(registry_authority, STRANGER, "buyer") as client:
        yield client


@pytest.fixture
async def first(registry_authority, rfqs_offered):
    async with _client(registry_authority, FIRST, "seller") as client:
        yield client


@pytest.fixture
async def second(registry_authority, rfqs_offered):
    async with _client(registry_authority, SECOND, "seller") as client:
        yield client


async def _retention(client: RegistryClient) -> dict:
    """The retention disclosure as a party reads it, from the registry's descriptor."""
    descriptor = await client.read_descriptor()
    assert descriptor.rfqs.retention is not None
    return descriptor.rfqs.retention.model_dump(mode="json")


async def _respond(client: RegistryClient, rfq, contact=FIRST_CONTACT, *, _headers=None, **overrides):
    """A response naming what its respondent read: the RFQ's buyer reference, the
    descriptor's retention and the RFQ's latest deadline."""
    submission = {
        "counterparty": rfq.buyer_reference,
        "consent": True,
        "disclosed": {"retention": await _retention(client), "latest_respond_by": rfq.latest_respond_by},
        "contact": contact,
    } | overrides
    return await client.respond_to_rfq(rfq.rfq_id, RfqResponseSubmission(**submission), _headers=_headers)


async def _select(owner: RegistryClient, rfq_id: str, reference: str, *, _headers=None, **overrides):
    selection = {
        "counterparty": reference,
        "consent": True,
        "disclosed": {"retention": await _retention(owner)},
        "contact": BUYER_CONTACT,
    } | overrides
    return await owner.select_rfq_response(rfq_id, RfqSelection(**selection), _headers=_headers)


def _held(registry_custody, response_id: str):
    with registry_custody.engine.connect() as conn:
        return registry_custody.custody.read_held(conn, response_id)


def _introduction(registry_custody, introduction_id: str):
    with registry_custody.engine.connect() as conn:
        return registry_custody.custody.read(conn, introduction_id)


def _held_count(registry_custody) -> int:
    """How many contacts custody holds, of any response."""
    with registry_custody.engine.connect() as conn:
        return conn.execute(text("SELECT count(*) FROM custody_held_contacts")).scalar_one()


def _count(db_session, model) -> int:
    db_session.expire_all()
    return db_session.scalar(select(func.count()).select_from(model))


def _kept(db_session, registry_custody) -> tuple[int, int, int]:
    """How many responses, consent records and held contacts there are."""
    return _count(db_session, RfqResponse), _count(db_session, RfqConsentRecord), _held_count(registry_custody)


# -- Responding --------------------------------------------------------------------


async def test_a_partial_response_is_accepted_and_its_contact_held(owner, first, rfqs_offered) -> None:
    rfq = await owner.create_rfq({"node_count": 100})

    response = await _respond(first, rfq, node_count=40)

    assert (response.state, response.node_count, response.rfq_id) == ("pending", 40, rfq.rfq_id)
    held = _held(rfqs_offered, response.response_id)
    assert (held.role, held.contact) == ("respondent", FIRST_CONTACT)


async def test_a_response_to_an_rfq_stating_no_count_may_state_one_or_none(owner, first, second) -> None:
    rfq = await owner.create_rfq({})

    interest = await _respond(first, rfq)
    offer = await _respond(second, rfq, contact=SECOND_CONTACT, node_count=7)

    assert (interest.node_count, offer.node_count) == (None, 7)


async def test_a_count_above_the_rfq_s_is_refused_naming_it(owner, first, db_session, rfqs_offered) -> None:
    rfq = await owner.create_rfq({"node_count": 10})

    with pytest.raises(RefusalError) as refused:
        await _respond(first, rfq, node_count=11)

    assert refused.value.status == 422
    assert refused.value.body["problems"] == ["node_count: at most the RFQ's 10"]
    assert _kept(db_session, rfqs_offered) == (0, 0, 0)


async def test_a_respondent_that_never_published_a_listing_responds(owner, first, db_session) -> None:
    assert _count(db_session, Publisher) == 0
    rfq = await owner.create_rfq({})

    assert (await _respond(first, rfq)).state == "pending"


async def test_the_owner_may_not_respond_to_its_own_rfq(registry_authority, owner, db_session, rfqs_offered) -> None:
    rfq = await owner.create_rfq({})

    async with _client(registry_authority, OWNER, "seller") as owner_as_seller:
        with pytest.raises(RefusalError) as refused:
            await _respond(owner_as_seller, rfq)

    assert refused.value.status == 403
    assert refused.value.code == "rfq_owner_may_not_respond"
    assert _kept(db_session, rfqs_offered) == (0, 0, 0)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"counterparty": "br_not-the-buyer"}, "rfq_counterparty_changed"),
        ("retention", "stale_disclosure"),
        ("latest_respond_by", "stale_disclosure"),
    ],
    ids=["counterparty", "retention", "latest_respond_by"],
)
async def test_a_stale_consent_is_refused_holding_nothing(
    owner, first, db_session, rfqs_offered, change, code
) -> None:
    rfq = await owner.create_rfq({})
    retention = await _retention(first)
    disclosed = {"retention": retention, "latest_respond_by": rfq.latest_respond_by}
    if change == "retention":
        disclosed["retention"] = retention | {"window_seconds": retention["window_seconds"] + 1}
        overrides = {"disclosed": disclosed}
    elif change == "latest_respond_by":
        disclosed["latest_respond_by"] = _at(T + 60 * DAY)
        overrides = {"disclosed": disclosed}
    else:
        overrides = change

    with pytest.raises(RefusalError) as refused:
        await _respond(first, rfq, **overrides)

    assert refused.value.status == 409
    assert refused.value.code == code
    assert _kept(db_session, rfqs_offered) == (0, 0, 0)


async def test_one_respondent_holds_one_pending_response_and_may_respond_again_once_it_withdraws(
    owner, first, db_session, rfqs_offered
) -> None:
    rfq = await owner.create_rfq({})
    pending = await _respond(first, rfq)

    with pytest.raises(RefusalError) as refused:
        await _respond(first, rfq)
    assert refused.value.status == 409
    assert refused.value.code == "rfq_response_pending"
    assert _kept(db_session, rfqs_offered) == (1, 1, 1)

    withdrawn = await first.withdraw_rfq_response(rfq.rfq_id, pending.respondent_reference, {})
    assert withdrawn.state == "withdrawn"
    assert _held(rfqs_offered, pending.response_id) is None
    again = await _respond(first, rfq)
    assert again.respondent_reference != pending.respondent_reference


async def test_a_withdrawal_stating_an_unknown_field_is_refused_naming_it(owner, first) -> None:
    rfq = await owner.create_rfq({})
    pending = await _respond(first, rfq)

    with pytest.raises(RefusalError) as refused:
        await first.withdraw_rfq_response(rfq.rfq_id, pending.respondent_reference, {"colour": "red"})

    assert refused.value.status == 422
    assert [problem["loc"] for problem in refused.value.body["detail"]] == [["body", "colour"]]
    (kept,) = (await first.list_own_rfq_responses()).items
    assert kept.state == "pending"


async def test_the_pending_response_cap_refuses_a_response_past_it(
    owner, first, monkeypatch, db_session, rfqs_offered
) -> None:
    monkeypatch.setattr("core_registry.config.settings.rfq_max_pending_responses_per_principal", 1)
    one, two = await owner.create_rfq({}), await owner.create_rfq({})
    held = await _respond(first, one)

    with pytest.raises(RefusalError) as refused:
        await _respond(first, two)
    assert refused.value.status == 409
    assert refused.value.body | {"detail": None} == {"code": "rfq_pending_limit_reached", "limit": 1, "detail": None}
    assert _kept(db_session, rfqs_offered) == (1, 1, 1)

    # Settling the pending response frees the slot.
    await first.withdraw_rfq_response(one.rfq_id, held.respondent_reference, {})
    await _respond(first, two)


async def test_the_respond_retry_is_answered_from_its_recorded_answer_with_no_contact(
    owner, first, db_session
) -> None:
    rfq = await owner.create_rfq({})
    answered = await _respond(first, rfq, _headers=request_identity(request_id="respond-1", origin=T))
    retried = await _respond(first, rfq, _headers=request_identity(request_id="respond-1", origin=T))

    assert retried == answered
    assert _count(db_session, RfqResponse) == 1
    # The outcome recorded for the retry is the answer, which holds no contact.
    recorded = db_session.execute(text(f'SELECT * FROM "{REPLAY_TABLE}"')).all()
    assert recorded and FIRST_CONTACT["email"] not in repr(recorded)


async def test_a_deadline_move_naming_the_version_read_before_a_response_applies(owner, first) -> None:
    rfq = await owner.create_rfq({})
    read = await owner.get_rfq(rfq.rfq_id)
    await _respond(first, rfq)

    moved = await owner.move_rfq_deadline(
        rfq.rfq_id, RfqDeadlineMove(version=read.version, respond_by=_at(T + 40 * DAY))
    )

    assert (moved.version, moved.respond_by) == (2, _at(T + 40 * DAY))


async def test_a_pending_response_reads_expired_once_the_deadline_passes(owner, first, held_time) -> None:
    rfq = await owner.create_rfq({"respond_by": _at(T + DAY)})
    response = await _respond(first, rfq)

    held_time.set(T + DAY)

    (seen,) = (await owner.get_rfq(rfq.rfq_id)).responses
    assert seen.state == "expired"
    (mine,) = (await first.list_own_rfq_responses()).items
    assert mine.state == "expired"
    with pytest.raises(RefusalError) as refused:
        await first.withdraw_rfq_response(rfq.rfq_id, response.respondent_reference, {})
    assert refused.value.body | {"detail": None} == {
        "code": "rfq_response_not_pending",
        "state": "expired",
        "detail": None,
    }


async def test_dismissal_and_close_leave_custody_holding_no_contact(owner, first, second, rfqs_offered) -> None:
    rfq = await owner.create_rfq({})
    dismissed = await _respond(first, rfq)
    closed = await _respond(second, rfq, contact=SECOND_CONTACT)

    after_dismissal = await owner.dismiss_rfq_response(rfq.rfq_id, dismissed.respondent_reference, {})
    assert after_dismissal.state == "dismissed"
    assert _held(rfqs_offered, dismissed.response_id) is None
    assert _held(rfqs_offered, closed.response_id) is not None

    await owner.close_rfq(rfq.rfq_id, RfqClose())
    assert _held(rfqs_offered, closed.response_id) is None
    states = {item.respondent_reference: item.state for item in (await owner.get_rfq(rfq.rfq_id)).responses}
    assert states == {dismissed.respondent_reference: "dismissed", closed.respondent_reference: "closed"}


async def test_respondents_read_a_closed_rfq_naming_its_replacement_and_a_non_party_does_not(
    owner, first, second, stranger
) -> None:
    rfq = await owner.create_rfq({})
    replacement = await owner.create_rfq({"node_count": 2})
    responses = {"first": await _respond(first, rfq), "second": await _respond(second, rfq, contact=SECOND_CONTACT)}

    await owner.close_rfq(rfq.rfq_id, RfqClose(replacement=replacement.rfq_id))

    for name, client in (("first", first), ("second", second)):
        read = await client.get_rfq(rfq.rfq_id)
        assert (read.state, read.replacement) == ("closed", replacement.rfq_id)
        (own,) = read.responses
        assert (own.response_id, own.state) == (responses[name].response_id, "closed")
    with pytest.raises(RefusalError) as unknown:
        await stranger.get_rfq(rfq.rfq_id)
    assert unknown.value.status == 404


# -- The parties' views and lists --------------------------------------------------


async def test_each_reader_sees_the_responses_its_part_allows(owner, first, second, stranger, held_time) -> None:
    rfq = await owner.create_rfq({})
    one = await _respond(first, rfq)
    held_time.set(T + 1)
    two = await _respond(second, rfq, contact=SECOND_CONTACT)

    assert [item.respondent_reference for item in (await owner.get_rfq(rfq.rfq_id)).responses] == [
        one.respondent_reference,
        two.respondent_reference,
    ]
    assert [item.response_id for item in (await first.get_rfq(rfq.rfq_id)).responses] == [one.response_id]
    assert (await stranger.get_rfq(rfq.rfq_id)).responses == []


async def test_the_owner_s_detail_carries_no_request_id(owner, first) -> None:
    """Only the respondent's own list carries a response's request ID. The client
    keeps a field its specification does not name, so the detail is read whole."""
    rfq = await owner.create_rfq({})
    await _respond(first, rfq)

    detail = (await owner.get_rfq(rfq.rfq_id)).to_dict()

    assert detail["responses"] and "request_id" not in json.dumps(detail)


async def test_an_uncertain_respond_is_resolved_by_its_request_id(
    owner, first, stranger, registry_authority, registry_database, held_time
) -> None:
    rfq = await owner.create_rfq({})
    engine = create_engine(registry_database)
    admission.bind(
        signer=registry_authority, store=_LosesItsRecord(sqlalchemy_replay_store(engine)), account_issuers=()
    )
    try:
        answered = await _respond(first, rfq, _headers=request_identity(request_id="uncertain-respond", origin=T))
        held_time.set(T + 31)
        with pytest.raises(RefusalError) as unknown:
            await _respond(first, rfq, _headers=request_identity(request_id="uncertain-respond", origin=T))
    finally:
        engine.dispose()

    assert unknown.value.status == 409
    assert unknown.value.code == "exact_retry_outcome_unknown"
    mine = await first.list_own_rfq_responses()
    assert mine.count == 1
    (entry,) = mine.items
    assert (entry.request_id, entry.response_id) == ("uncertain-respond", answered.response_id)
    assert (await stranger.list_own_rfq_responses()).count == 0


# -- Selection ---------------------------------------------------------------------


async def test_two_selections_make_two_introductions_each_private_to_its_pair(
    owner, first, second, stranger, rfqs_offered
) -> None:
    rfq = await owner.create_rfq({"node_count": 100})
    one = await _respond(first, rfq, node_count=40)
    two = await _respond(second, rfq, contact=SECOND_CONTACT)

    selected_one = await _select(owner, rfq.rfq_id, one.respondent_reference)
    selected_two = await _select(owner, rfq.rfq_id, two.respondent_reference)

    assert selected_one.state == selected_two.state == "selected"
    assert selected_one.introduction_id != selected_two.introduction_id
    assert (await owner.get_rfq(rfq.rfq_id)).state == "open"
    record = _introduction(rfqs_offered, selected_one.introduction_id)
    assert isinstance(record, RevealedIntroduction)
    assert (record.a.contact, record.b.contact) == (BUYER_CONTACT, FIRST_CONTACT)
    assert _held(rfqs_offered, one.response_id) is None
    with pytest.raises(RefusalError) as foreign:
        await second.get_rfq_introduction(selected_one.introduction_id)
    with pytest.raises(RefusalError) as outsider:
        await stranger.get_rfq_introduction(selected_two.introduction_id)
    assert foreign.value.status == outsider.value.status == 404


async def test_the_respond_and_select_consent_records_name_what_each_signer_consented_to(
    owner, first, db_session
) -> None:
    rfq = await owner.create_rfq({})
    retention = await _retention(first)
    response = await _respond(first, rfq, _headers=request_identity(request_id="respond-consent", origin=T))
    await _select(
        owner,
        rfq.rfq_id,
        response.respondent_reference,
        _headers=request_identity(request_id="select-consent", origin=T),
    )

    db_session.expire_all()
    records = {
        record.kind: record
        for record in db_session.scalars(select(RfqConsentRecord).where(RfqConsentRecord.response_id == response.response_id))
    }
    respond, chosen = records["respond"], records["select"]
    assert (respond.principal, respond.request_id, respond.signed_at) == (
        principal_text(FIRST.identity),
        "respond-consent",
        T,
    )
    assert respond.counterparty == rfq.buyer_reference
    assert respond.disclosed == {"retention": retention, "latest_respond_by": rfq.latest_respond_by}
    assert (chosen.principal, chosen.request_id, chosen.signed_at) == (principal_text(OWNER.identity), "select-consent", T)
    assert chosen.counterparty == response.respondent_reference
    assert chosen.disclosed == {"retention": retention}
    assert respond.consent is chosen.consent is True
    assert (respond.account_issuer, chosen.account_issuer) == (None, None)
    # A consent record keeps no contact, the respondent's or the owner's.
    kept = json.dumps(
        [
            {column.name: getattr(record, column.name) for column in RfqConsentRecord.__table__.columns}
            for record in (respond, chosen)
        ],
        default=str,
    )
    assert FIRST_CONTACT["email"] not in kept and BUYER_CONTACT["email"] not in kept


async def test_a_withdrawn_response_s_selection_is_refused_with_no_introduction(owner, first, db_session) -> None:
    rfq = await owner.create_rfq({})
    response = await _respond(first, rfq)
    await first.withdraw_rfq_response(rfq.rfq_id, response.respondent_reference, {})

    with pytest.raises(RefusalError) as refused:
        await _select(owner, rfq.rfq_id, response.respondent_reference)

    assert refused.value.body | {"detail": None} == {
        "code": "rfq_response_not_pending",
        "state": "withdrawn",
        "detail": None,
    }
    db_session.expire_all()
    assert db_session.get(RfqResponse, response.response_id).introduction_id is None


async def test_a_selection_naming_a_changed_retention_is_refused(owner, first) -> None:
    rfq = await owner.create_rfq({})
    response = await _respond(first, rfq)
    retention = await _retention(owner)

    with pytest.raises(RefusalError) as refused:
        await _select(
            owner,
            rfq.rfq_id,
            response.respondent_reference,
            disclosed={"retention": retention | {"basis": "another_policy"}},
        )

    assert refused.value.code == "stale_disclosure"
    assert (await owner.get_rfq(rfq.rfq_id)).responses[0].state == "pending"


def _select_case(
    owner: RegistryClient, respondent: RegistryClient, state: dict, *, later_write=None
) -> DoubleDispatchCase:
    """The identity specification's re-run test for a selection: the selection,
    then what follows it -- by default the respondent ending the introduction --
    then the selection's exact retry, which is recognised before any check of a
    new selection and changes nothing."""

    async def select_once():
        # The exact retry re-sends the disclosure the first request named, read
        # once, whatever the registry discloses by then.
        return await _select(
            owner,
            state["rfq_id"],
            state["reference"],
            disclosed=state["disclosed"],
            _headers=request_identity(request_id="select-rerun", origin=T),
        )

    async def end_introduction():
        await respondent.end_rfq_introduction(state["introduction_id"], {})

    async def current_answer():
        return await _select(owner, state["rfq_id"], state["reference"])

    async def first_request():
        state["disclosed"] = {"retention": await _retention(owner)}
        selected = await select_once()
        state["introduction_id"] = selected.introduction_id
        return selected

    return DoubleDispatchCase("rfq.select", first_request, later_write or end_introduction, select_once, current_answer)


def _end_case(ending: RegistryClient, other: RegistryClient, state: dict) -> DoubleDispatchCase:
    """The re-run test for an introduction's end: the end, the other party's
    end of the same introduction, then the first end's exact retry, which
    answers when the contacts were deleted and changes nothing.

    No write can change an ended introduction: custody's redaction is one-way,
    so the other party's end converges without writing, and the case shows the
    retry against the state its own end left, which is what the end's safety as
    a re-run rests on, not an interleaved write it survives."""

    async def end_once():
        return await ending.end_rfq_introduction(
            state["introduction_id"], {}, _headers=request_identity(request_id="end-rerun", origin=T)
        )

    async def later_write():
        await other.end_rfq_introduction(state["introduction_id"], {})

    async def current_answer():
        return await ending.end_rfq_introduction(state["introduction_id"], {})

    return DoubleDispatchCase("rfq.introduction.end", end_once, later_write, end_once, current_answer)


async def test_a_selection_retried_after_its_introduction_ended_finds_it_ended(
    owner, first, registry_database, rfqs_offered
) -> None:
    rfq = await owner.create_rfq({})
    response = await _respond(first, rfq)
    state = {"rfq_id": rfq.rfq_id, "reference": response.respondent_reference}

    await run_double_dispatch(_select_case(owner, first, state), snapshot=database_snapshot(registry_database))

    assert isinstance(_introduction(rfqs_offered, state["introduction_id"]), RedactedIntroduction)


async def test_a_selection_retried_after_the_deadline_passed_is_answered_as_applied(
    owner, first, registry_database, held_time
) -> None:
    rfq = await owner.create_rfq({"respond_by": _at(T + DAY)})
    response = await _respond(first, rfq)
    state = {"rfq_id": rfq.rfq_id, "reference": response.respondent_reference}

    async def deadline_passes():
        held_time.set(T + 2 * DAY)

    await run_double_dispatch(
        _select_case(owner, first, state, later_write=deadline_passes), snapshot=database_snapshot(registry_database)
    )

    with pytest.raises(RefusalError) as refused:
        await _respond(first, rfq)
    assert refused.value.code == "rfq_not_open"


async def test_a_selection_retried_after_the_retention_disclosure_changed_is_answered_as_applied(
    owner, first, second, registry_database, monkeypatch
) -> None:
    rfq = await owner.create_rfq({})
    response = await _respond(first, rfq)
    state = {"rfq_id": rfq.rfq_id, "reference": response.respondent_reference}
    descriptor = app.state.registry_descriptor
    retention = descriptor.rfqs.retention

    async def retention_changes():
        changed = retention.model_copy(update={"window_seconds": retention.window_seconds + DAY})
        rfqs = descriptor.rfqs.model_copy(update={"retention": changed})
        monkeypatch.setattr(app.state, "registry_descriptor", descriptor.model_copy(update={"rfqs": rfqs}))

    await run_double_dispatch(
        _select_case(owner, first, state, later_write=retention_changes), snapshot=database_snapshot(registry_database)
    )

    # The change took effect: a new selection naming the earlier disclosure is refused.
    other = await _respond(second, rfq, contact=SECOND_CONTACT, disclosed={
        "retention": state["disclosed"]["retention"] | {"window_seconds": retention.window_seconds + DAY},
        "latest_respond_by": rfq.latest_respond_by,
    })
    with pytest.raises(RefusalError) as refused:
        await _select(owner, rfq.rfq_id, other.respondent_reference, disclosed=state["disclosed"])
    assert refused.value.code == "stale_disclosure"


# -- Introductions -----------------------------------------------------------------


async def test_each_of_the_pair_reads_the_other_s_contact_and_the_disclosure(owner, first) -> None:
    rfq = await owner.create_rfq({})
    response = await _respond(first, rfq)
    selected = await _select(owner, rfq.rfq_id, response.respondent_reference)
    retention = await _retention(owner)

    as_owner = await owner.get_rfq_introduction(selected.introduction_id)
    as_respondent = await first.get_rfq_introduction(selected.introduction_id)

    assert (as_owner.counterparty_contact, as_owner.retention.to_dict()) == (FIRST_CONTACT, retention)
    assert (as_respondent.counterparty_contact, as_respondent.retention.to_dict()) == (BUYER_CONTACT, retention)
    assert as_owner.rfq_id == as_respondent.rfq_id == rfq.rfq_id
    assert (await first.get_rfq(rfq.rfq_id)).responses[0].introduction_id == selected.introduction_id


@pytest.mark.parametrize("ender", ["owner", "respondent"])
async def test_an_end_by_either_makes_a_later_read_answer_ended(owner, first, ender) -> None:
    rfq = await owner.create_rfq({})
    response = await _respond(first, rfq)
    selected = await _select(owner, rfq.rfq_id, response.respondent_reference)

    ended = await {"owner": owner, "respondent": first}[ender].end_rfq_introduction(selected.introduction_id, {})

    assert ended.code == "introduction_payloads_deleted"
    for client in (owner, first):
        with pytest.raises(RefusalError) as gone:
            await client.get_rfq_introduction(selected.introduction_id)
        assert gone.value.status == 410
        assert gone.value.body["payloads_deleted_at"] == ended.payloads_deleted_at


async def test_a_third_principal_may_not_end_an_introduction(owner, first, stranger, rfqs_offered) -> None:
    rfq = await owner.create_rfq({})
    response = await _respond(first, rfq)
    selected = await _select(owner, rfq.rfq_id, response.respondent_reference)

    with pytest.raises(RefusalError) as refused:
        await stranger.end_rfq_introduction(selected.introduction_id, {})

    assert refused.value.status == 404
    assert isinstance(_introduction(rfqs_offered, selected.introduction_id), RevealedIntroduction)


async def test_an_end_retried_after_the_other_party_s_end_changes_nothing(owner, first, registry_database) -> None:
    rfq = await owner.create_rfq({})
    response = await _respond(first, rfq)
    selected = await _select(owner, rfq.rfq_id, response.respondent_reference)

    await run_double_dispatch(
        _end_case(owner, first, {"introduction_id": selected.introduction_id}), snapshot=database_snapshot(registry_database)
    )


# -- The flow ends at the introduction ------------------------------------------------

#: The tables an RFQ, its responses and its introductions write, and the replay
#: table every recorded write writes.
_RFQ_FLOW_TABLES = {
    "rfqs",
    "rfq_responses",
    "rfq_principal_locks",
    "rfq_write_records",
    "rfq_search_values",
    "rfq_consent_records",
    "custody_introductions",
    "custody_held_contacts",
    REPLAY_TABLE,
}


def _row_counts(database_url: str) -> dict[str, int]:
    engine = create_engine(database_url)
    try:
        with engine.connect() as conn:
            return {
                name: conn.execute(select(func.count()).select_from(text(f'"{name}"'))).scalar_one()
                for name in inspect(conn).get_table_names()
            }
    finally:
        engine.dispose()


async def test_a_completed_introduction_leaves_no_deal_reservation_or_payment(
    owner, first, registry_database
) -> None:
    before = _row_counts(registry_database)

    rfq = await owner.create_rfq({"node_count": 4})
    response = await _respond(first, rfq, node_count=4)
    selected = await _select(owner, rfq.rfq_id, response.respondent_reference)
    await owner.get_rfq_introduction(selected.introduction_id)
    await first.get_rfq_introduction(selected.introduction_id)

    after = _row_counts(registry_database)
    assert {name for name in after if after[name] != before.get(name)} <= _RFQ_FLOW_TABLES
    # The registry holds no deal, reservation or payment state at all.
    assert not [
        name
        for name in after
        if any(word in name for word in ("deal", "reservation", "payment", "escrow", "settlement", "provision"))
    ]


# -- Races: one pending response, and a response settling once ------------------------


class _PausingResponses(RfqResponses):
    """The response service, pausing the first caller once it holds the RFQ's
    lock, or, ``at_principal``, once it holds its principal's lock."""

    def __init__(self, *args, pause: _Pause, at_principal: bool = False, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.pause = pause
        self.at_principal = at_principal

    def _lock_rfq(self, rfq_id: str):
        # Paused at the principal's lock, a second caller asks for what blocks
        # it: on SQLite, where the first caller's write holds the whole
        # database, the RFQ's lock; on PostgreSQL, which locks rows, the
        # principal's own, the RFQs being different rows.
        if not self.at_principal or self.db.get_bind().dialect.name == "sqlite":
            self.pause.before_lock()
        locked = super()._lock_rfq(rfq_id)
        if not self.at_principal:
            self.pause.after_lock()
        return locked

    def _lock_principal(self, principal: str) -> None:
        if not self.at_principal:
            super()._lock_principal(principal)
            return
        if self.db.get_bind().dialect.name != "sqlite":
            self.pause.before_lock()
        super()._lock_principal(principal)
        self.pause.after_lock()


def _limits(max_pending: int = 100) -> RfqLimits:
    return RfqLimits(max_horizon_seconds=90 * DAY, max_open_per_principal=100, max_pending_per_principal=max_pending)


def _responses(
    session, registry_custody, disclosure: dict, pause: _Pause | None = None, *, max_pending: int = 100
) -> RfqResponses:
    arguments = dict(custody=registry_custody.custody, disclosure=disclosure, limits=_limits(max_pending))
    if pause is None:
        return RfqResponses(session, **arguments)
    return _PausingResponses(session, pause=pause, at_principal=max_pending < 100, **arguments)


def _rfqs(session, pause: _Pause | None = None) -> Rfqs:
    arguments = dict(declaration=current_rfq_declaration(), limits=_limits(), registry="test-registry")
    if pause is None:
        return Rfqs(session, **arguments)
    return _PausingRfqs(session, pause=pause, **arguments)


def _signer(signer: Ed25519Signer, request_id: str) -> ConsentSigner:
    return ConsentSigner(
        principal=principal_text(signer.identity),
        account_issuer=None,
        account_subject=None,
        request_id=request_id,
        signed_at=T,
    )


class _World:
    """An RFQ the owner created through the service, as the races start from."""

    def __init__(self, db_sessions, registry_custody, registry_authority) -> None:
        self.sessions = db_sessions
        self.custody = registry_custody
        self.disclosure = app.state.registry_descriptor.rfqs.retention.model_dump(mode="json")
        with db_sessions() as seeding:
            self.rfq = _rfqs(seeding).create(
                owner=principal_text(OWNER.identity), body=b"{}", record=_create_record(registry_authority)
            )

    def another_rfq(self, registry_authority) -> dict:
        with self.sessions() as seeding:
            return _rfqs(seeding).create(
                owner=principal_text(OWNER.identity), body=b"{}", record=_create_record(registry_authority)
            )

    def respond(
        self,
        session,
        signer: Ed25519Signer,
        request_id: str,
        pause: _Pause | None = None,
        *,
        rfq: dict | None = None,
        max_pending: int = 100,
    ):
        rfq = rfq or self.rfq
        return _responses(session, self.custody, self.disclosure, pause, max_pending=max_pending).respond(
            rfq["rfq_id"],
            signer=_signer(signer, request_id),
            counterparty=rfq["buyer_reference"],
            disclosed={"retention": self.disclosure, "latest_respond_by": rfq["latest_respond_by"]},
            contact=FIRST_CONTACT,
            node_count=None,
        )

    def select(self, session, reference: str, pause: _Pause | None = None):
        return _responses(session, self.custody, self.disclosure, pause).select(
            self.rfq["rfq_id"],
            signer=_signer(OWNER, f"select-{reference}"),
            counterparty=reference,
            disclosed={"retention": self.disclosure},
            contact=BUYER_CONTACT,
        )

    def withdraw(self, session, reference: str, pause: _Pause | None = None):
        return _responses(session, self.custody, self.disclosure, pause).withdraw(
            self.rfq["rfq_id"], reference, respondent=principal_text(FIRST.identity)
        )

    def dismiss(self, session, reference: str, pause: _Pause | None = None):
        return _responses(session, self.custody, self.disclosure, pause).dismiss(
            self.rfq["rfq_id"], reference, owner=principal_text(OWNER.identity)
        )

    def close(self, session, pause: _Pause | None = None):
        return _rfqs(session, pause).close(self.rfq["rfq_id"], owner=principal_text(OWNER.identity), replacement=None)

    def race(self, first, second) -> dict:
        pause = _Pause()
        sessions = self.sessions(), self.sessions()
        try:
            return _race(lambda: first(sessions[0], pause), lambda: second(sessions[1], pause), pause)
        finally:
            for session in sessions:
                session.close()

    def respond_once(self) -> dict:
        with self.sessions() as session:
            return self.respond(session, FIRST, "respond-1")

    def responses(self) -> list[RfqResponse]:
        with self.sessions() as reading:
            return list(reading.scalars(select(RfqResponse)))


@pytest.fixture
def world(db_sessions, rfqs_offered, registry_authority) -> _World:
    return _World(db_sessions, rfqs_offered, registry_authority)


def test_two_responses_racing_from_one_respondent_create_exactly_one(world) -> None:
    """Library integration: one respondent's two responses to one RFQ, from
    independent sessions; the second's insert meets the first's pending
    response in the partial unique index once the first commits."""

    outcomes = world.race(
        lambda session, pause: world.respond(session, FIRST, "respond-a", pause),
        lambda session, pause: world.respond(session, FIRST, "respond-b", pause),
    )

    assert outcomes["first"]["state"] == "pending"
    assert isinstance(outcomes["second"], RfqRefused) and outcomes["second"].code == "rfq_response_pending"
    (stored,) = world.responses()
    assert stored.response_id == outcomes["first"]["response_id"]


def test_two_responses_racing_at_the_pending_cap_create_exactly_one(world, registry_authority) -> None:
    """Library integration: one respondent's responses to two RFQs under a cap
    of one pending response, from independent sessions; the second asks for the
    respondent's lock while the first holds it, and is refused once the first
    commits."""

    other = world.another_rfq(registry_authority)

    outcomes = world.race(
        lambda session, pause: world.respond(session, FIRST, "respond-a", pause, max_pending=1),
        lambda session, pause: world.respond(session, FIRST, "respond-b", pause, rfq=other, max_pending=1),
    )

    assert outcomes["first"]["state"] == "pending"
    assert isinstance(outcomes["second"], RfqRefused) and outcomes["second"].code == "rfq_pending_limit_reached"
    (stored,) = world.responses()
    assert stored.response_id == outcomes["first"]["response_id"]


def test_the_principal_locks_are_fixed_stripes_naming_no_principal(world, registry_authority) -> None:
    """Library integration: after creates and responses by distinct principals,
    the lock table still holds exactly its seeded stripes, and no value in it
    names any of the principals that wrote."""

    owners = [Ed25519Signer(bytes(range(200 + index, 232 + index))) for index in range(3)]
    respondents = [FIRST, SECOND]
    rfqs = []
    with world.sessions() as writing:
        for owner in owners:
            rfqs.append(
                _rfqs(writing).create(
                    owner=principal_text(owner.identity), body=b"{}", record=_create_record(registry_authority)
                )
            )
    for index, respondent in enumerate(respondents):
        with world.sessions() as writing:
            world.respond(writing, respondent, f"respond-stripes-{index}", rfq=rfqs[index])

    principals = {principal_text(signer.identity) for signer in (OWNER, *owners, *respondents)}
    with world.sessions() as reading:
        rows = reading.execute(text("SELECT * FROM rfq_principal_locks")).all()
    assert sorted(row.stripe for row in rows) == list(range(LOCK_STRIPES))
    assert not {str(value) for row in rows for value in row} & principals


def test_a_selection_racing_a_withdrawal_settles_the_response_once(world) -> None:
    """Library integration: the selection holds the RFQ's lock when the
    respondent's withdrawal asks for it; the withdrawal is refused once the
    selection commits."""

    response = world.respond_once()
    reference = response["respondent_reference"]

    outcomes = world.race(
        lambda session, pause: world.select(session, reference, pause),
        lambda session, pause: world.withdraw(session, reference, pause),
    )

    assert outcomes["first"]["state"] == "selected"
    assert isinstance(outcomes["second"], RfqRefused) and outcomes["second"].code == "rfq_response_not_pending"
    (stored,) = world.responses()
    assert (stored.state, stored.introduction_id) == ("selected", outcomes["first"]["introduction_id"])


def test_a_dismissal_racing_a_selection_leaves_no_introduction(world) -> None:
    """Library integration: the dismissal holds the RFQ's lock when the
    selection asks for it; the selection is refused once the dismissal commits,
    and no introduction exists."""

    response = world.respond_once()
    reference = response["respondent_reference"]

    outcomes = world.race(
        lambda session, pause: world.dismiss(session, reference, pause),
        lambda session, pause: world.select(session, reference, pause),
    )

    assert outcomes["first"]["state"] == "dismissed"
    assert isinstance(outcomes["second"], RfqRefused) and outcomes["second"].code == "rfq_response_not_pending"
    (stored,) = world.responses()
    assert (stored.state, stored.introduction_id) == ("dismissed", None)
    assert _held(world.custody, stored.response_id) is None


def test_a_close_racing_a_selection_leaves_no_introduction(world) -> None:
    """Library integration: the close holds the RFQ's lock when the selection
    asks for it; the selection is refused once the close commits, which closed
    the response and discarded its contact."""

    response = world.respond_once()
    reference = response["respondent_reference"]

    outcomes = world.race(
        lambda session, pause: world.close(session, pause),
        lambda session, pause: world.select(session, reference, pause),
    )

    assert outcomes["first"]["state"] == "closed"
    assert isinstance(outcomes["second"], RfqRefused) and outcomes["second"].code == "rfq_not_open"
    (stored,) = world.responses()
    assert (stored.state, stored.introduction_id) == ("closed", None)
    assert _held(world.custody, stored.response_id) is None
