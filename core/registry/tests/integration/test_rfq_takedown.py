"""An operator's takedown of an RFQ, the administrator's read of it, and the
deadline worker's purge of ended RFQs.

Application integration: the running registry, in process, over a database its
migration chain built, with the RFQ routes, the administrator's RFQ routes and
introduction custody composed as a registry started with RFQs on composes them
(``rfqs_offered``), driven through the typed client -- the parties signing, the
administrator sending its key -- under a clock held by an injected time source
the client sets through ``POST /admin/time``. A worker is stepped only through
its lifecycle controls. What custody holds is read back through custody's own
reads, and what the purge removed straight from the tables. The race is
library integration: the takedown and a selection from two independent
sessions, the takedown paused once it holds the RFQ's lock; as is the case
reading a respondent's detail as the RFQ service answers it, which names what
the typed client's models would drop.
"""

from __future__ import annotations

import json

import injected_time
import pytest
from injected_time import InjectedTime
from market_identity import TrustedIdentitySet, principal_text, verify_request_evidence
from market_introduction_custody import RevealedIntroduction
from registry_client import RegistryClient, RegistryClientError
from sqlalchemy import func, select

from core_registry.config import settings
from core_registry.db.models import Rfq, RfqConsentRecord, RfqResponse, RfqSearchValue, RfqWriteRecord
from core_registry.rfq_administration import RfqAdministration
from tests.integration.conftest import database_snapshot, mount_time_route
from tests.integration.test_rfq_responses import (
    BUYER_CONTACT,
    DAY,
    FIRST,
    FIRST_CONTACT,
    OWNER,
    SECOND,
    SECOND_CONTACT,
    STRANGER,
    T,
    _client,
    _held,
    _introduction,
    _respond,
    _retention,
    _select,
    _rfqs,
    _World,
)
from tests.integration.test_rfqs import _Pause

ADMIN_KEY = "admin-token"  # A development fixture; never a deployment's key.
#: The registry's default retentions: an introduction's and an ended RFQ's.
INTRODUCTION_WINDOW = 30 * DAY
RFQ_RETENTION = 90 * DAY


@pytest.fixture(autouse=True)
def held_time(monkeypatch):
    monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY)
    before = injected_time.installed()
    source = InjectedTime(start=T)
    injected_time.install(source)
    mount_time_route()
    yield source
    injected_time.install(before)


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


def _count(db_session, model) -> int:
    db_session.expire_all()
    return db_session.scalar(select(func.count()).select_from(model))


async def _introduced(
    owner: RegistryClient, first: RegistryClient, second: RegistryClient, request: dict | None = None
):
    """An RFQ stating ``request``, by default nothing, with one introduction, the
    first respondent's, and one pending response, the second's."""
    rfq = await owner.create_rfq(request or {})
    chosen = await _respond(first, rfq)
    pending = await _respond(second, rfq, contact=SECOND_CONTACT)
    selected = await _select(owner, rfq.rfq_id, chosen.respondent_reference)
    return rfq, selected, pending


# -- Takedown --------------------------------------------------------------------


async def test_a_takedown_closes_the_pending_response_and_leaves_the_introduction(
    owner, first, second, stranger, rfqs_offered
) -> None:
    rfq, selected, pending = await _introduced(owner, first, second)

    taken = await owner.take_down_rfq(rfq.rfq_id, admin_key=ADMIN_KEY)

    assert (taken.state, taken.version) == ("taken_down", rfq.version + 1)
    states = {response.respondent_reference: response.state for response in taken.responses}
    assert states == {selected.respondent_reference: "selected", pending.respondent_reference: "closed"}
    assert _held(rfqs_offered, pending.response_id) is None
    assert isinstance(_introduction(rfqs_offered, selected.introduction_id), RevealedIntroduction)
    assert (await first.get_rfq_introduction(selected.introduction_id)).counterparty_contact == BUYER_CONTACT
    assert (await owner.get_rfq_introduction(selected.introduction_id)).counterparty_contact == FIRST_CONTACT
    assert (await owner.get_rfq(rfq.rfq_id)).state == "taken_down"
    assert (await second.get_rfq(rfq.rfq_id)).state == "taken_down"
    with pytest.raises(RegistryClientError) as unknown:
        await stranger.get_rfq(rfq.rfq_id)
    assert unknown.value.status_code == 404


async def test_a_repeated_takedown_changes_nothing(owner, first, second, registry_database, held_time) -> None:
    rfq, _, _ = await _introduced(owner, first, second)
    taken = await owner.take_down_rfq(rfq.rfq_id, admin_key=ADMIN_KEY)
    snapshot = database_snapshot(registry_database)
    before = snapshot()

    held_time.set(T + DAY)
    repeated = await owner.take_down_rfq(rfq.rfq_id, admin_key=ADMIN_KEY)

    assert repeated == taken
    assert snapshot() == before


async def test_a_takedown_of_an_unknown_rfq_or_without_the_key_is_refused(owner) -> None:
    rfq = await owner.create_rfq({})

    with pytest.raises(RegistryClientError) as unknown:
        await owner.take_down_rfq("no-such-rfq", admin_key=ADMIN_KEY)
    with pytest.raises(RegistryClientError) as unknown_read:
        await owner.get_admin_rfq("no-such-rfq", admin_key=ADMIN_KEY)
    with pytest.raises(RegistryClientError) as unkeyed:
        await owner.take_down_rfq(rfq.rfq_id, admin_key="not-the-key")
    with pytest.raises(RegistryClientError) as unread:
        await owner.get_admin_rfq(rfq.rfq_id, admin_key="not-the-key")

    for refused in (unknown, unknown_read):
        assert (refused.value.status_code, json.loads(refused.value.body)["code"]) == (404, "rfq_not_found")
    assert unkeyed.value.status_code == unread.value.status_code == 401
    assert (await owner.get_rfq(rfq.rfq_id)).state == "open"


async def test_a_takedown_frees_the_owner_s_open_slot(owner, monkeypatch) -> None:
    monkeypatch.setattr(settings, "rfq_max_open_per_principal", 1)
    rfq = await owner.create_rfq({})
    with pytest.raises(RegistryClientError) as capped:
        await owner.create_rfq({})
    assert json.loads(capped.value.body)["code"] == "rfq_open_limit_reached"

    await owner.take_down_rfq(rfq.rfq_id, admin_key=ADMIN_KEY)

    assert (await owner.create_rfq({})).state == "open"


async def test_an_expired_rfq_taken_down_keeps_its_deadline_as_its_end_and_its_responses_expired(
    owner, first, held_time, rfqs_offered
) -> None:
    rfq = await owner.create_rfq({})
    await _respond(first, rfq)
    # Past the default thirty-day deadline, before the deadline worker runs.
    held_time.set(T + 31 * DAY)

    taken = await owner.take_down_rfq(rfq.rfq_id, admin_key=ADMIN_KEY)

    assert taken.state == "taken_down"
    assert taken.ended_at == rfq.respond_by
    (response,) = taken.responses
    assert response.state == "expired"
    assert _held(rfqs_offered, response.response_id) is None


# -- The administrator's read ----------------------------------------------------


async def test_the_administrator_reads_the_records_and_no_contact(owner, first, second, registry_authority) -> None:
    rfq, selected, pending = await _introduced(owner, first, second)
    retention = await _retention(owner)

    read = await owner.get_admin_rfq(rfq.rfq_id, admin_key=ADMIN_KEY)

    assert (read.state, read.owner_principal, read.buyer_reference) == (
        "open",
        principal_text(OWNER.identity),
        rfq.buyer_reference,
    )
    verification = verify_request_evidence(
        read.create_record,
        body=read.body.encode("utf-8"),
        trusted=TrustedIdentitySet(identities=(OWNER.identity,)),
        expected_role="buyer",
        expected_operation="rfq.create",
        expected_resource=None,
    )
    assert verification.verified, verification
    responses = {response.respondent_reference: response for response in read.responses}
    chosen = responses[selected.respondent_reference]
    assert (chosen.state, chosen.introduction_id, chosen.respondent_principal) == (
        "selected",
        selected.introduction_id,
        principal_text(FIRST.identity),
    )
    respond, choose = sorted(chosen.consents, key=lambda consent: consent.kind)
    assert (respond.kind, respond.principal, respond.counterparty) == (
        "respond",
        principal_text(FIRST.identity),
        rfq.buyer_reference,
    )
    assert respond.disclosed == {"retention": retention, "latest_respond_by": rfq.latest_respond_by}
    assert (choose.kind, choose.principal, choose.counterparty) == (
        "select",
        principal_text(OWNER.identity),
        selected.respondent_reference,
    )
    assert choose.disclosed == {"retention": retention}
    waiting = responses[pending.respondent_reference]
    (waiting_consent,) = waiting.consents
    assert (waiting.state, waiting_consent.kind, waiting_consent.principal) == (
        "pending",
        "respond",
        principal_text(SECOND.identity),
    )


async def test_the_administrator_s_routes_are_served_with_rfqs_off(registry_authority) -> None:
    async with _client(registry_authority, OWNER, "buyer") as client:
        with pytest.raises(RegistryClientError) as unknown:
            await client.get_admin_rfq("no-such-rfq", admin_key=ADMIN_KEY)

    assert json.loads(unknown.value.body)["code"] == "rfq_not_found"


def test_the_administrator_s_read_carries_no_contact(world) -> None:
    """Library integration: the administrator's read as the service answers it,
    every field included, since the typed client's models drop a field they do
    not name."""

    response = world.respond_once()
    with world.sessions() as session:
        world.select(session, response["respondent_reference"])

    with world.sessions() as session:
        read = RfqAdministration(session).read(world.rfq["rfq_id"])

    answered = json.dumps(read)
    assert read["responses"][0]["state"] == "selected"
    assert FIRST_CONTACT["email"] not in answered and BUYER_CONTACT["email"] not in answered


def test_a_respondent_s_own_read_carries_neither_record(world) -> None:
    """Library integration: the respondent's detail as the RFQ service answers
    it, every field included, since the typed client's models drop a field they
    do not name."""

    world.respond_once()

    with world.sessions() as session:
        detail = _rfqs(session).read(world.rfq["rfq_id"], reader=principal_text(FIRST.identity))

    assert "create_record" not in detail
    (response,) = detail["responses"]
    assert "consents" not in response and "respondent_principal" not in response


# -- The race --------------------------------------------------------------------


class _PausingAdministration(RfqAdministration):
    """The administrator's service, pausing the first caller once it holds the
    RFQ's lock."""

    def __init__(self, *args, pause: _Pause, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.pause = pause

    def _lock_rfq(self, rfq_id: str):
        self.pause.before_lock()
        locked = super()._lock_rfq(rfq_id)
        self.pause.after_lock()
        return locked


@pytest.fixture
def world(db_sessions, rfqs_offered, registry_authority) -> _World:
    return _World(db_sessions, rfqs_offered, registry_authority)


def test_a_takedown_racing_a_selection_leaves_no_introduction(world) -> None:
    """Library integration: the takedown holds the RFQ's lock when the
    selection asks for it; the selection is refused once the takedown commits,
    which closed the response and discarded its contact."""

    response = world.respond_once()
    reference = response["respondent_reference"]

    outcomes = world.race(
        lambda session, pause: _PausingAdministration(session, pause=pause).take_down(world.rfq["rfq_id"]),
        lambda session, pause: world.select(session, reference, pause),
    )

    assert outcomes["first"]["state"] == "taken_down"
    assert outcomes["second"].code == "rfq_not_open"
    (stored,) = world.responses()
    assert (stored.state, stored.introduction_id) == ("closed", None)
    assert _held(world.custody, stored.response_id) is None


# -- The purge -------------------------------------------------------------------


async def _step(client: RegistryClient, loop: str) -> dict:
    return await client.run_loop_cycle(loop, admin_key=ADMIN_KEY)


def _kept(db_session) -> tuple[int, int, int, int]:
    return (
        _count(db_session, Rfq),
        _count(db_session, RfqResponse),
        _count(db_session, RfqWriteRecord),
        _count(db_session, RfqConsentRecord),
    )


async def test_an_ended_rfq_past_its_retention_with_its_introduction_redacted_is_purged(
    owner, first, second, db_session
) -> None:
    rfq, selected, _ = await _introduced(owner, first, second, {"regions": ["DE"], "node_count": 4})
    await owner.close_rfq(rfq.rfq_id)
    await owner.set_time(T + INTRODUCTION_WINDOW + 1, admin_key=ADMIN_KEY)
    await _step(owner, "introduction_retention")

    await owner.set_time(T + RFQ_RETENTION - 1, admin_key=ADMIN_KEY)
    early = await _step(owner, "rfq_deadline")
    assert early["purged"] == 0
    assert _kept(db_session) == (1, 2, 1, 3)
    assert _count(db_session, RfqSearchValue) == 2

    await owner.set_time(T + RFQ_RETENTION, admin_key=ADMIN_KEY)
    preview = await owner.preview_loop("rfq_deadline", admin_key=ADMIN_KEY)
    due = await _step(owner, "rfq_deadline")

    assert preview["purgeable"] == [rfq.rfq_id]
    assert due["purged"] == 1
    assert _kept(db_session) == (0, 0, 0, 0)
    # The purge deletes the search values itself: the registry's SQLite
    # connections enforce no foreign key, so no cascade would.
    assert _count(db_session, RfqSearchValue) == 0
    with pytest.raises(RegistryClientError) as gone:
        await owner.get_rfq(rfq.rfq_id)
    assert gone.value.status_code == 404
    assert (await owner.list_own_rfqs()).count == 0
    assert (await first.list_own_rfq_responses()).count == 0


async def test_while_the_retention_sweep_is_paused_a_live_introduction_keeps_its_rfq(
    owner, first, second, db_session, rfqs_offered
) -> None:
    rfq, selected, _ = await _introduced(owner, first, second)
    await owner.take_down_rfq(rfq.rfq_id, admin_key=ADMIN_KEY)
    await owner.pause_loop("introduction_retention", admin_key=ADMIN_KEY)
    await owner.set_time(T + RFQ_RETENTION + DAY, admin_key=ADMIN_KEY)

    held = await _step(owner, "rfq_deadline")

    assert held["purged"] == 0
    assert _kept(db_session) == (1, 2, 1, 3)
    assert isinstance(_introduction(rfqs_offered, selected.introduction_id), RevealedIntroduction)
    assert (await first.get_rfq_introduction(selected.introduction_id)).counterparty_contact == BUYER_CONTACT
    assert (await owner.get_rfq_introduction(selected.introduction_id)).counterparty_contact == FIRST_CONTACT

    await owner.resume_loop("introduction_retention", admin_key=ADMIN_KEY)
    await _step(owner, "introduction_retention")
    purged = await _step(owner, "rfq_deadline")

    assert purged["purged"] == 1
    assert _kept(db_session) == (0, 0, 0, 0)


async def test_an_expired_rfq_is_purged_once_the_retention_has_passed_since_its_deadline(
    owner, first, db_session
) -> None:
    rfq = await owner.create_rfq({})
    await _respond(first, rfq)
    deadline = T + 30 * DAY

    await owner.set_time(deadline + RFQ_RETENTION - 1, admin_key=ADMIN_KEY)
    early = await _step(owner, "rfq_deadline")
    assert (early["expired"], early["purged"]) == (1, 0)
    assert _kept(db_session) == (1, 1, 1, 1)

    await owner.set_time(deadline + RFQ_RETENTION, admin_key=ADMIN_KEY)
    due = await _step(owner, "rfq_deadline")

    assert due["purged"] == 1
    assert _kept(db_session) == (0, 0, 0, 0)


async def test_an_rfq_whose_response_is_still_pending_waits_for_the_deadline_to_settle_it(
    owner, first, held_time, db_session, rfqs_offered, monkeypatch
) -> None:
    # One response a batch: the older RFQ's response is the newer, so the first
    # cycle settles the newer RFQ's alone, leaving the older's pending.
    monkeypatch.setattr("core_registry.rfq_deadline.DEADLINE_BATCH_LIMIT", 1)
    older = await owner.create_rfq({})
    held_time.set(T + 1)
    newer = await owner.create_rfq({})
    held_time.set(T + 2)
    newer_response = await _respond(first, newer)
    held_time.set(T + 3)
    older_response = await _respond(first, older)
    await owner.set_time(T + 1 + 30 * DAY + RFQ_RETENTION, admin_key=ADMIN_KEY)

    first_cycle = await _step(owner, "rfq_deadline")

    assert (first_cycle["expired"], first_cycle["purged"]) == (1, 1)
    assert _held(rfqs_offered, older_response.response_id) is not None
    assert _held(rfqs_offered, newer_response.response_id) is None
    assert (await owner.get_rfq(older.rfq_id)).state == "expired"

    second_cycle = await _step(owner, "rfq_deadline")

    assert (second_cycle["expired"], second_cycle["purged"]) == (1, 1)
    assert _held(rfqs_offered, older_response.response_id) is None
    assert _kept(db_session) == (0, 0, 0, 0)


async def test_an_rfq_retained_after_its_replacement_is_purged_names_no_replacement(
    owner, first, second, db_session
) -> None:
    kept, _, _ = await _introduced(owner, first, second)
    replacement = await owner.create_rfq({})
    await owner.close_rfq(replacement.rfq_id)
    await owner.close_rfq(kept.rfq_id, replacement=replacement.rfq_id)
    await owner.pause_loop("introduction_retention", admin_key=ADMIN_KEY)
    await owner.set_time(T + RFQ_RETENTION, admin_key=ADMIN_KEY)

    purged = await _step(owner, "rfq_deadline")

    assert purged["purged"] == 1
    assert (await owner.get_admin_rfq(kept.rfq_id, admin_key=ADMIN_KEY)).replacement is None
    assert (await owner.get_rfq(kept.rfq_id)).replacement is None
