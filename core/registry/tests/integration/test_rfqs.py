"""The RFQ as its buyer posts, reads, searches, lists, extends and closes it.

Application integration: the running registry, in process, over a database its
migration chain built, driven through the registry's client signing as a buyer, with
RFQs offered as a registry started with them on offers them
(``rfqs_offered``) and the clock held by an injected time source. Two cases are
library integration instead: the races of a create at the cap and of a deadline
move with a close drive the registry's RFQ service module from two independent
sessions, one paused inside its transaction once it holds its lock, since the
served application runs its handlers on one event loop and so never interleaves
two of them.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone

import injected_time
import pytest
from injected_time import InjectedTime
from market_authenticated_requests.sqlalchemy_support import sqlalchemy_replay_store
from market_core import format_utc_instant
from market_identity import (
    Ed25519Signer,
    MarketRequest,
    RequestRecord,
    SignedRequest,
    TrustedIdentitySet,
    principal_text,
    sign_market_request,
    verify_request_evidence,
)
from market_signed_http.fixtures.answer_check import rejection_test
from registry_client import RefusalError, RegistryClient, request_identity
from registry_client.generated.models import RfqClose, RfqDeadlineMove, RfqDetail, RfqSummary
from sqlalchemy import create_engine

from core_registry.api import admission
from core_registry.api.filter_eval import build_criteria, evaluate_all
from core_registry.config import settings
from core_registry.db.models import Rfq, RfqWriteRecord
from core_registry.rfq_declaration import current_rfq_declaration
from core_registry.rfqs import RfqLimits, RfqRefused, Rfqs
from tests.integration.conftest import RawClient, client_of, full_app, search_listings
from tests.integration.test_capacity_backing_filter import _listing

T = 1_794_822_300
DAY = 86_400
WAIT_SECONDS = 10
#: How long the second caller of a race is given to take a lock the first holds.
BLOCKED_SECONDS = 1
OWNER = Ed25519Signer(bytes(range(40, 72)))
OTHER = Ed25519Signer(bytes(range(80, 112)))

#: An RFQ stating every field it may, its deadline ten days after the held
#: instant and its note two lines long.
WHOLE_RFQ = {
    "requirements": {"gpu_model": "B300", "gpu_count": 8, "sla": 99.9},
    "node_count": 100,
    "regions": ["DE", "150"],
    "start_window": {"earliest": "2027-01-15T00:00:00Z", "latest": "2027-02-01T00:00:00Z"},
    "term_seconds": 15552000,
    "target_rate": {"amount": "20.00", "asset": "USD", "period": "hour"},
    "respond_by": format_utc_instant(datetime.fromtimestamp(T + 10 * DAY, timezone.utc)),
    "note": "30% deposit, balance monthly.\nPrefer settlement in USDC.",
}


def _at(instant: int) -> str:
    return format_utc_instant(datetime.fromtimestamp(instant, timezone.utc))


@pytest.fixture(autouse=True)
def held_time():
    before = injected_time.installed()
    source = InjectedTime(start=T)
    injected_time.install(source)
    yield source
    injected_time.install(before)


def _buyer(registry_authority, signer: Ed25519Signer = OWNER) -> RegistryClient:
    return client_of(signer, registry_authority, role="buyer", application=full_app)


@pytest.fixture
async def owner(registry_authority, rfqs_offered):
    async with _buyer(registry_authority) as client:
        yield client


@pytest.fixture
async def other(registry_authority, rfqs_offered):
    async with _buyer(registry_authority, OTHER) as client:
        yield client


def _stated(rfq: RfqDetail | RfqSummary) -> dict:
    """What a served RFQ's buyer asked for, its deadline included: the specification
    names the deadline alone, and the rest is the RFQ declaration's."""
    return {"respond_by": rfq.respond_by} | rfq.additional_properties


# -- Create -------------------------------------------------------------------


async def test_an_empty_rfq_is_created_with_the_default_deadline(owner) -> None:
    created = await owner.create_rfq({})

    assert created.state == "open"
    assert created.version == 1
    assert created.respond_by == _at(T + 30 * DAY)
    assert created.latest_respond_by == _at(T + 90 * DAY)
    assert created.note is None
    assert _stated(created) == {"respond_by": _at(T + 30 * DAY)}
    assert created.registry == "test-registry"


async def test_every_field_round_trips(owner) -> None:
    created = await owner.create_rfq(WHOLE_RFQ)
    read = await owner.get_rfq(created.rfq_id)

    assert read == created
    assert read.note == WHOLE_RFQ["note"]
    assert _stated(read) == {key: value for key, value in WHOLE_RFQ.items() if key != "note"}


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"node_count": 0}, "node_count"),
        ({"term_seconds": 1800}, "term_seconds"),
        ({"regions": []}, "regions"),
        ({"regions": ["999"]}, "regions[0]"),
        ({"note": "a\ttab"}, "note"),
        ({"note": "x" * 1001}, "note"),
        ({"target_rate": {"amount": "20.00", "asset": "USD"}}, "target_rate"),
        ({"start_window": {"earliest": "2027-02-01T00:00:00Z", "latest": "2027-01-15T00:00:00Z"}}, "start_window"),
        ({"requirements": {"cpu_type": "x86"}}, "requirements"),
        ({"node_count": None}, "node_count"),
        ({"listing_id": "l-1"}, "<root>"),
    ],
    ids=lambda value: value if isinstance(value, str) else None,
)
async def test_each_field_bound_is_refused_naming_the_field(owner, db_session, body, field) -> None:
    with pytest.raises(RefusalError) as refused:
        await owner.create_rfq(body)

    assert refused.value.status == 422
    refusal = refused.value.body
    assert refusal["code"] == "rfq_invalid"
    assert any(problem.startswith(f"{field}:") for problem in refusal["problems"]), refusal
    assert db_session.query(Rfq).count() == 0


@pytest.mark.parametrize(
    "body",
    [
        {"regions": ["\ud800", "DE"]},
        {"note": "a\udfffb"},
        {"requirements": {"gpu_model": "H\ud800"}},
        {"requirements": {"\ud800": 1}},
    ],
    ids=["region", "note", "requirement", "key"],
)
async def test_a_text_holding_a_lone_surrogate_is_refused(registry_authority, rfqs_offered, db_session, body) -> None:
    """A lone surrogate, which JSON's escapes admit and the declaration's check
    passes in a region or the note, is refused wherever it is, since no answer
    serving the RFQ could carry it."""
    # Rejection-path test: the client writes a body's text as UTF-8, which has no lone
    # surrogate, so the test escapes it and signs the body itself.
    escaped = json.dumps(body).encode()
    async with RawClient(registry_authority, full_app) as raw:
        response = await raw.request(
            "POST",
            "/rfqs",
            content=escaped,
            headers={"Content-Type": "application/json", **_signed_create(registry_authority, escaped).headers},
            extensions=rejection_test(422, "rfq_invalid"),
        )

    assert response.status_code == 422
    assert db_session.query(Rfq).count() == 0


@pytest.mark.parametrize(
    "respond_by", [_at(T), _at(T - 60), _at(T + 90 * DAY + 1)], ids=["now", "past", "past-the-horizon"]
)
async def test_a_deadline_outside_the_horizon_is_refused(owner, respond_by) -> None:
    with pytest.raises(RefusalError) as refused:
        await owner.create_rfq({"respond_by": respond_by})

    assert refused.value.status == 422
    assert refused.value.code == "rfq_deadline_out_of_range"


@pytest.mark.parametrize(
    "body",
    [
        b'{"requirements": {"sla": NaN}}',
        b'{"requirements": {"sla": Infinity}}',
        '{"node_count": 2}'.encode("utf-16"),
        b'{"regions": ["\\ud800"]}',
    ],
    ids=["nan", "infinity", "utf-16", "lone-surrogate"],
)
def test_a_body_no_json_answer_can_carry_is_refused(registry_authority, db_sessions, body) -> None:
    """Library integration: the RFQ service over a session, given the exact
    bytes of a body; each is refused before anything is kept."""

    with db_sessions() as session:
        with pytest.raises(RfqRefused) as refused:
            _service(session).create(
                owner=principal_text(OWNER.identity), body=body, record=_create_record(registry_authority, body)
            )
        assert (refused.value.status, refused.value.code) == (422, "rfq_invalid")
        assert session.query(Rfq).count() == 0


async def test_the_stored_body_and_its_record_verify_offline(owner, db_session) -> None:
    created = await owner.create_rfq(WHOLE_RFQ)

    db_session.expire_all()
    stored = db_session.get(Rfq, created.rfq_id)
    record = db_session.get(RfqWriteRecord, created.rfq_id)
    verification = verify_request_evidence(
        record.request,
        body=stored.body.encode("utf-8"),
        trusted=TrustedIdentitySet(identities=(OWNER.identity,)),
        expected_role="buyer",
        expected_operation="rfq.create",
        expected_resource=None,
    )
    assert verification.verified, verification
    assert stored.owner_principal == principal_text(OWNER.identity)
    assert json.loads(stored.body) == WHOLE_RFQ


async def test_the_open_rfq_cap_refuses_a_create_past_it(owner, monkeypatch) -> None:
    monkeypatch.setattr(settings, "rfq_max_open_per_principal", 1)
    first = await owner.create_rfq({})

    with pytest.raises(RefusalError) as refused:
        await owner.create_rfq({})
    assert refused.value.status == 409
    assert refused.value.body | {"detail": None} == {"code": "rfq_open_limit_reached", "limit": 1, "detail": None}

    # Closing frees the slot.
    await owner.close_rfq(first.rfq_id, RfqClose())
    await owner.create_rfq({})


class _Pause:
    """Pauses the first caller once it holds its lock, until the test lets it
    go on; signals when another thread asks for the lock meanwhile, and when
    another thread comes to hold it, which a lock that holds never lets happen
    while the first is paused."""

    def __init__(self) -> None:
        self.paused = threading.Event()
        self.may_proceed = threading.Event()
        self.another_caller_waits = threading.Event()
        self.another_caller_holds = threading.Event()
        self._holder: threading.Thread | None = None

    def before_lock(self) -> None:
        if self.paused.is_set() and threading.current_thread() is not self._holder:
            self.another_caller_waits.set()

    def after_lock(self) -> None:
        if self._holder is None:
            self._holder = threading.current_thread()
            self.paused.set()
            assert self.may_proceed.wait(WAIT_SECONDS)
        elif threading.current_thread() is not self._holder and not self.may_proceed.is_set():
            self.another_caller_holds.set()


class _PausingRfqs(Rfqs):
    """The RFQ service, pausing the first caller once it holds its lock."""

    def __init__(self, *args, pause: _Pause, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.pause = pause

    def _lock_principal(self, principal: str) -> None:
        self.pause.before_lock()
        super()._lock_principal(principal)
        self.pause.after_lock()

    def _lock_rfq(self, rfq_id: str):
        self.pause.before_lock()
        locked = super()._lock_rfq(rfq_id)
        self.pause.after_lock()
        return locked


def _service(session, *, max_open: int = 100, pause: _Pause | None = None) -> Rfqs:
    arguments = dict(
        declaration=current_rfq_declaration(),
        limits=RfqLimits(max_horizon_seconds=90 * DAY, max_open_per_principal=max_open),
        registry="test-registry",
    )
    if pause is None:
        return Rfqs(session, **arguments)
    return _PausingRfqs(session, pause=pause, **arguments)


def _signed_create(registry_authority, body: bytes) -> SignedRequest:
    """The owner's create of ``body``, signed as its client signs one."""
    now = injected_time.now()
    return sign_market_request(
        signer=OWNER,
        request=MarketRequest(
            method="POST",
            role="buyer",
            operation="rfq.create",
            resource=None,
            request_id=uuid.uuid4().hex,
            origin=now,
        ),
        body=body,
        created=now,
        audience=TrustedIdentitySet(identities=(registry_authority.identity,)),
    )


def _create_record(registry_authority, body: bytes = b"{}") -> RequestRecord:
    """The signed record of the owner's create of ``body``, which the service keeps."""
    return _signed_create(registry_authority, body).record


def _race(first, second, pause: _Pause) -> dict:
    """Run ``first`` until it holds its lock, start ``second``, and let ``first``
    go on once ``second`` has asked for the lock and, for a bounded wait, not
    come to hold it; answer each one's outcome."""

    outcomes: dict[str, object] = {}

    def run(name, call):
        def target() -> None:
            try:
                outcomes[name] = call()
            except RfqRefused as refused:
                outcomes[name] = refused

        return threading.Thread(target=target)

    holding, waiting = run("first", first), run("second", second)
    try:
        holding.start()
        assert pause.paused.wait(WAIT_SECONDS)
        waiting.start()
        assert pause.another_caller_waits.wait(WAIT_SECONDS)
        # The first stays paused while the second asks: were the lock not
        # held, the second would come to hold it within this bounded wait,
        # and the race fails every time rather than by the scheduler's choice.
        assert not pause.another_caller_holds.wait(BLOCKED_SECONDS), "the second caller took a held lock"
        assert "second" not in outcomes
    finally:
        pause.may_proceed.set()
        holding.join(WAIT_SECONDS)
        if waiting.ident is not None:
            waiting.join(WAIT_SECONDS)
    assert not holding.is_alive() and not waiting.is_alive()
    return outcomes


def test_two_creates_racing_at_the_cap_create_exactly_one(registry_authority, db_sessions) -> None:
    """Library integration: two creates by a principal holding 99 open RFQs under
    a cap of 100, from independent sessions; the second asks for the owner's lock
    while the first holds it, and is refused once the first commits."""

    owner = principal_text(OWNER.identity)
    record = _create_record(registry_authority)
    with db_sessions() as seeding:
        for _ in range(99):
            _service(seeding).create(owner=owner, body=b"{}", record=record)
    pause = _Pause()
    first_session, second_session = db_sessions(), db_sessions()
    try:
        outcomes = _race(
            lambda: _service(first_session, pause=pause).create(owner=owner, body=b"{}", record=record),
            lambda: _service(second_session, pause=pause).create(owner=owner, body=b"{}", record=record),
            pause,
        )
    finally:
        first_session.close()
        second_session.close()

    assert outcomes["first"]["state"] == "open"
    assert isinstance(outcomes["second"], RfqRefused) and outcomes["second"].code == "rfq_open_limit_reached"
    with db_sessions() as reading:
        assert reading.query(Rfq).filter(Rfq.owner_principal == owner).count() == 100


# -- Read and search ----------------------------------------------------------------


async def _search(client: RegistryClient, *, limit: int | None = None, offset: int | None = None, **filters: str):
    """A search under the ETag of the declaration its searcher has just read."""
    declaration = await client.get_rfq_filter_spec()
    return await client.search_rfqs(
        limit=limit, offset=offset, filter_spec_etag=declaration.etag, filters=filters
    )


async def _search_ids(client: RegistryClient, **filters) -> list[str]:
    return [item.rfq_id for item in (await _search(client, **filters)).items]


async def test_search_carries_no_note_and_the_detail_does(owner, other) -> None:
    created = await owner.create_rfq(WHOLE_RFQ)

    (found,) = (await _search(other)).items
    detail = await other.get_rfq(created.rfq_id)

    assert found.rfq_id == created.rfq_id
    assert "note" not in _stated(found) and "buyer_reference" not in _stated(found)
    assert _stated(found) == {key: value for key, value in WHOLE_RFQ.items() if key != "note"}
    assert detail.note == WHOLE_RFQ["note"]
    assert detail.buyer_reference == created.buyer_reference


async def test_each_projected_filter_searches_in_a_seller_s_direction(owner, other) -> None:
    high_sla = await owner.create_rfq({"requirements": {"sla": 99.9}})
    low_sla = await owner.create_rfq({"requirements": {"sla": 85.0}})
    paying = await owner.create_rfq({"target_rate": {"amount": "20.00", "asset": "USD", "period": "hour"}})
    in_europe = await owner.create_rfq({"regions": ["150"]})
    no_latest = await owner.create_rfq({"start_window": {"earliest": "2027-01-15T00:00:00Z"}})
    starts_early = await owner.create_rfq({"start_window": {"latest": "2027-01-10T00:00:00Z"}})
    open_ended = await owner.create_rfq({})
    b300 = await owner.create_rfq({"requirements": {"gpu_model": "B300"}})

    assert await _search_ids(other, sla_min="90.0") == [high_sla.rfq_id]
    assert low_sla.rfq_id not in await _search_ids(other, sla_min="90.0")
    assert await _search_ids(other, target_rate="18.00", target_rate_asset="USD", target_rate_period="hour") == [
        paying.rfq_id
    ]
    assert await _search_ids(other, target_rate="25.00", target_rate_asset="USD", target_rate_period="hour") == []
    assert await _search_ids(other, region="DE") == [in_europe.rfq_id]
    start_from = await _search_ids(other, start_from="2027-01-12T00:00:00Z")
    assert no_latest.rfq_id in start_from and starts_early.rfq_id not in start_from
    assert await _search_ids(other, gpu_model="B300") == [b300.rfq_id]
    assert open_ended.rfq_id in await _search_ids(other)
    assert (await _search(other)).count == 8


async def test_search_pages_newest_first(owner, other, held_time) -> None:
    created = []
    for index in range(5):
        held_time.set(T + index)
        created.append((await owner.create_rfq({})).rfq_id)

    page = await _search(other, limit=2, offset=2)

    assert [item.rfq_id for item in page.items] == [created[2], created[1]]
    assert page.count == 5


async def test_a_search_answers_what_the_evaluator_passes_over_every_open_rfq(owner, other, held_time) -> None:
    """buyer compute RFQs, "Results equal the evaluator's": over open RFQs stating
    and omitting each field searched, the answer's items and count are those the
    filter evaluator passes over every open RFQ, in the same order."""
    stated = [
        {"requirements": {"gpu_count": 8}, "regions": ["DE"], "start_window": {"latest": "2027-02-01T00:00:00Z"}},
        {"requirements": {"gpu_count": 4}, "regions": ["150"]},
        {"requirements": {"gpu_count": 16}, "regions": ["DE"]},
        {"regions": ["DE"], "start_window": {"latest": "2027-01-20T00:00:00Z"}},
        {"requirements": {"gpu_count": 2}, "start_window": {"earliest": "2027-01-01T00:00:00Z"}},
        {"requirements": {"gpu_count": 8}, "regions": ["FR"], "start_window": {"latest": "2027-01-10T00:00:00Z"}},
        {"requirements": {"gpu_count": 1}, "regions": ["eu-central-1", "DE"], "start_window": {"latest": "2027-01-15T00:00:00Z"}},
        {},
    ]
    for index, request in enumerate(stated):
        held_time.set(T + index // 2)
        await owner.create_rfq(request)
    asked = {"gpu_count": "8", "region": "DE", "start_from": "2027-01-15T00:00:00Z"}
    criteria = build_criteria(current_rfq_declaration().search_spec, asked)
    every_open = (await _search(other)).items

    found = await _search(other, **asked)

    expected = [item.rfq_id for item in every_open if evaluate_all(_stated(item), criteria)]
    assert [item.rfq_id for item in found.items] == expected
    assert found.count == len(expected) == 3


async def test_a_value_beside_a_bound_is_found_by_that_bound(owner, other) -> None:
    """buyer compute RFQs, "A value beside a bound": a decimal the number column
    rounds to its neighbour is still decided exactly."""
    beside = await owner.create_rfq(
        {"target_rate": {"amount": "18.000000000000000001", "asset": "USD", "period": "hour"}}
    )
    below = await owner.create_rfq({"target_rate": {"amount": "18", "asset": "USD", "period": "hour"}})
    priced = {"target_rate_asset": "USD", "target_rate_period": "hour"}

    assert await _search_ids(other, target_rate="18.000000000000000001", **priced) == [beside.rfq_id]
    assert await _search_ids(other, target_rate_max="18", **priced) == [below.rfq_id]


async def test_start_from_alone_finds_an_rfq_stating_no_latest_start(owner, other) -> None:
    """buyer compute RFQs, "A filter passing on a missing value"."""
    no_latest = await owner.create_rfq({"start_window": {"earliest": "2027-01-15T00:00:00Z"}})
    stating_nothing = await owner.create_rfq({})
    too_early = await owner.create_rfq({"start_window": {"latest": "2027-01-10T00:00:00Z"}})

    found = await _search_ids(other, start_from="2027-01-12T00:00:00Z")

    assert no_latest.rfq_id in found and stating_nothing.rfq_id in found
    assert too_early.rfq_id not in found


async def test_a_listing_query_beside_rfq_search_answers_the_listings_its_filters_pass(
    owner, other, registry_client
) -> None:
    """registry discovery, "RFQ search is narrowed without activation": with RFQs
    offered and searched by a filter, a listing query by the same filter answers
    the listings its filter passes, and no RFQ search value enters it."""
    await registry_client.publish_listing(_listing("backed-1", "backed"))
    await registry_client.publish_listing(_listing("unbacked-1", "unbacked"))
    wanted = await owner.create_rfq({"requirements": {"capacity_backing": "backed"}})

    assert await _search_ids(other, capacity_backing="backed") == [wanted.rfq_id]
    listings = await search_listings(registry_client, limit=100, filters={"capacity_backing": "backed"})
    assert {listing["listing_id"] for listing in listings} == {"backed-1"}


async def test_a_stale_filter_spec_etag_is_answered_412(owner, other) -> None:
    await owner.create_rfq({})
    declaration = await other.get_rfq_filter_spec()

    assert (await other.search_rfqs(filter_spec_etag=declaration.etag)).count == 1
    with pytest.raises(RefusalError) as refused:
        await other.search_rfqs(filter_spec_etag="0" * 64)
    assert refused.value.status == 412
    assert refused.value.body["current_etag"] == declaration.etag


async def test_a_search_carrying_no_etag_is_evaluated_under_the_current_declaration(owner, other) -> None:
    """Only a search naming another declaration is refused."""
    created = await owner.create_rfq({"regions": ["DE"]})
    await owner.create_rfq({"regions": ["JP"]})

    found = await other.search_rfqs(filters={"region": "DE"})

    assert [item.rfq_id for item in found.items] == [created.rfq_id]
    with pytest.raises(RefusalError) as refused:
        await other.search_rfqs(filter_spec_etag="0" * 64, filters={"region": "DE"})
    assert refused.value.status == 412


async def test_a_search_sending_if_match_is_refused(registry_authority, rfqs_offered) -> None:
    # Rejection-path test: the specification gives a search no If-Match, so the
    # client has no parameter for it.
    async with RawClient(registry_authority, full_app) as raw:
        response = await raw.request(
            "GET", "/rfqs", headers={"If-Match": '"etag"'}, extensions=rejection_test(400)
        )

    assert response.status_code == 400


async def test_two_rfqs_by_one_owner_carry_different_buyer_references(owner, other) -> None:
    first = await owner.create_rfq({})
    second = await owner.create_rfq({})

    assert (await other.get_rfq(first.rfq_id)).buyer_reference != (await other.get_rfq(second.rfq_id)).buyer_reference


async def test_a_closed_rfq_is_unknown_to_a_non_party_and_closed_to_its_owner(owner, other) -> None:
    created = await owner.create_rfq({})
    await owner.close_rfq(created.rfq_id, RfqClose())

    with pytest.raises(RefusalError) as refused:
        await other.get_rfq(created.rfq_id)
    assert refused.value.status == 404
    assert (await owner.get_rfq(created.rfq_id)).state == "closed"
    assert await _search_ids(other) == []


async def test_an_expired_rfq_is_unknown_to_a_non_party(owner, other, held_time) -> None:
    created = await owner.create_rfq({"respond_by": _at(T + DAY)})
    held_time.set(T + DAY)

    with pytest.raises(RefusalError) as refused:
        await other.get_rfq(created.rfq_id)
    assert refused.value.status == 404
    assert (await owner.get_rfq(created.rfq_id)).state == "expired"
    assert await _search_ids(other) == []


async def test_with_the_read_gate_on_a_read_needs_a_read_key(owner, monkeypatch) -> None:
    created = await owner.create_rfq({})
    declaration = await owner.get_rfq_filter_spec()
    monkeypatch.setattr(settings, "require_read_api_key", True)

    with pytest.raises(RefusalError) as refused:
        await owner.get_rfq(created.rfq_id)
    assert refused.value.status == 401
    with pytest.raises(RefusalError) as refused_search:
        await owner.search_rfqs(filter_spec_etag=declaration.etag)
    assert refused_search.value.status == 401


# -- The owner's list ----------------------------------------------------------------


class _LosesItsRecord:
    """The registry's replay store, whose record of an outcome never lands after
    the handler's commit, as when the registry stops before recording it."""

    def __init__(self, store) -> None:
        self._store = store

    def __getattr__(self, name: str):
        return getattr(self._store, name)

    def record(self, *args, **kwargs) -> bool:
        raise ConnectionError("the registry stopped before recording the outcome")


async def test_an_uncertain_create_is_resolved_by_its_request_id(
    owner, other, registry_authority, registry_database, held_time
) -> None:
    earlier = await owner.create_rfq({"node_count": 4})
    identity = request_identity(request_id="uncertain-create", origin=T)
    engine = create_engine(registry_database)
    admission.bind(
        signer=registry_authority,
        store=_LosesItsRecord(sqlalchemy_replay_store(engine)),
        account_issuers=(),
    )
    try:
        answered = await owner.create_rfq({"node_count": 4}, _headers=identity)
        held_time.set(T + 31)
        with pytest.raises(RefusalError) as unknown:
            await owner.create_rfq({"node_count": 4}, _headers=identity)
    finally:
        engine.dispose()

    assert unknown.value.status == 409
    assert unknown.value.code == "exact_retry_outcome_unknown"
    mine = await owner.list_own_rfqs()
    assert mine.count == 2
    (entry,) = [item for item in mine.items if item.request_id == "uncertain-create"]
    assert entry.rfq_id == answered.rfq_id != earlier.rfq_id
    assert (entry.state, entry.version, entry.respond_by) == ("open", 1, answered.respond_by)
    # No other reader is served a request ID.
    (found,) = [item for item in (await _search(other)).items if item.rfq_id == answered.rfq_id]
    assert "request_id" not in _stated(found)
    assert "request_id" not in _stated(await other.get_rfq(answered.rfq_id))
    assert (await other.list_own_rfqs()).count == 0


async def test_the_owner_s_list_holds_every_state_paged(owner, held_time) -> None:
    closed = await owner.create_rfq({})
    await owner.close_rfq(closed.rfq_id, RfqClose())
    held_time.set(T + 1)
    expiring = await owner.create_rfq({"respond_by": _at(T + 10)})
    held_time.set(T + 20)
    still_open = await owner.create_rfq({})

    mine = await owner.list_own_rfqs(limit=2)

    assert mine.count == 3
    assert [(item.rfq_id, item.state) for item in mine.items] == [
        (still_open.rfq_id, "open"),
        (expiring.rfq_id, "expired"),
    ]
    assert [(item.rfq_id, item.state, item.version) for item in (await owner.list_own_rfqs(offset=2)).items] == [
        (closed.rfq_id, "closed", 2)
    ]


# -- The deadline move and close -------------------------------------------------------


async def test_a_deadline_moved_past_the_horizon_is_refused_unchanged(owner) -> None:
    created = await owner.create_rfq({})

    with pytest.raises(RefusalError) as refused:
        await owner.move_rfq_deadline(created.rfq_id, RfqDeadlineMove(version=1, respond_by=_at(T + 90 * DAY + 1)))

    assert refused.value.status == 422
    assert refused.value.code == "rfq_deadline_out_of_range"
    assert await owner.get_rfq(created.rfq_id) == created


async def test_a_stale_deadline_move_is_refused(owner) -> None:
    created = await owner.create_rfq({})
    await owner.move_rfq_deadline(created.rfq_id, RfqDeadlineMove(version=1, respond_by=_at(T + 40 * DAY)))

    with pytest.raises(RefusalError) as refused:
        await owner.move_rfq_deadline(created.rfq_id, RfqDeadlineMove(version=1, respond_by=_at(T + 50 * DAY)))

    assert refused.value.status == 409
    assert refused.value.body | {"detail": None} == {"code": "rfq_version_stale", "version": 2, "detail": None}
    assert (await owner.get_rfq(created.rfq_id)).respond_by == _at(T + 40 * DAY)


async def test_a_deadline_move_naming_the_version_read_applies(owner) -> None:
    created = await owner.create_rfq({})
    read = await owner.get_rfq(created.rfq_id)

    moved = await owner.move_rfq_deadline(
        created.rfq_id, RfqDeadlineMove(version=read.version, respond_by=_at(T + 60 * DAY))
    )

    assert (moved.version, moved.respond_by, moved.latest_respond_by) == (2, _at(T + 60 * DAY), _at(T + 90 * DAY))


async def test_a_passed_deadline_is_terminal(owner, held_time) -> None:
    created = await owner.create_rfq({"respond_by": _at(T + DAY)})
    held_time.set(T + DAY)

    with pytest.raises(RefusalError) as refused:
        await owner.move_rfq_deadline(created.rfq_id, RfqDeadlineMove(version=1, respond_by=_at(T + 2 * DAY)))

    assert refused.value.status == 409
    assert refused.value.body["state"] == "expired"


async def test_closing_names_a_replacement_the_owner_holds(owner, other) -> None:
    replaced = await owner.create_rfq({})
    replacement = await owner.create_rfq({"node_count": 50})

    closed = await owner.close_rfq(replaced.rfq_id, RfqClose(replacement=replacement.rfq_id))

    assert (closed.state, closed.version, closed.replacement) == ("closed", 2, replacement.rfq_id)
    assert (await owner.get_rfq(replaced.rfq_id)).replacement == replacement.rfq_id


async def test_a_close_leaving_out_the_replacement_names_none(owner) -> None:
    created = await owner.create_rfq({})

    closed = await owner.close_rfq(created.rfq_id, RfqClose())

    assert (closed.state, closed.replacement) == ("closed", None)


async def test_a_close_naming_another_principal_s_rfq_is_refused(owner, other) -> None:
    mine = await owner.create_rfq({})
    theirs = await other.create_rfq({})

    with pytest.raises(RefusalError) as refused:
        await owner.close_rfq(mine.rfq_id, RfqClose(replacement=theirs.rfq_id))

    assert refused.value.status == 422
    assert refused.value.code == "rfq_replacement_refused"
    assert (await owner.get_rfq(mine.rfq_id)).state == "open"


async def test_a_non_owner_s_close_and_move_are_refused(owner, other) -> None:
    created = await owner.create_rfq({})

    with pytest.raises(RefusalError) as refused_close:
        await other.close_rfq(created.rfq_id, RfqClose())
    with pytest.raises(RefusalError) as refused_move:
        await other.move_rfq_deadline(created.rfq_id, RfqDeadlineMove(version=1, respond_by=_at(T + 40 * DAY)))

    assert refused_close.value.status == refused_move.value.status == 403
    assert refused_close.value.code == "rfq_not_owner"
    assert await owner.get_rfq(created.rfq_id) == created


def test_a_deadline_move_racing_a_close_cannot_change_the_closed_rfq(registry_authority, db_sessions) -> None:
    """Library integration: a close holds the RFQ's lock when a move of the same
    RFQ, from an independent session, asks for it; the move is refused once the
    close commits, and the RFQ keeps its deadline."""

    owner = principal_text(OWNER.identity)
    with db_sessions() as seeding:
        created = _service(seeding).create(owner=owner, body=b"{}", record=_create_record(registry_authority))
    pause = _Pause()
    closing, moving = db_sessions(), db_sessions()
    try:
        outcomes = _race(
            lambda: _service(closing, pause=pause).close(created["rfq_id"], owner=owner, replacement=None),
            lambda: _service(moving, pause=pause).move_deadline(
                created["rfq_id"], owner=owner, version=1, respond_by=_at(T + 40 * DAY)
            ),
            pause,
        )
    finally:
        closing.close()
        moving.close()

    assert outcomes["first"]["state"] == "closed"
    assert isinstance(outcomes["second"], RfqRefused) and outcomes["second"].code == "rfq_not_open"
    with db_sessions() as reading:
        stored = reading.get(Rfq, created["rfq_id"])
        assert stored.version == 2
        assert stored.respond_by == datetime.fromtimestamp(T + 30 * DAY, timezone.utc).replace(tzinfo=None)
        assert stored.closed_at is not None


async def test_each_write_s_exact_retry_is_answered_from_its_recorded_outcome(owner, db_session) -> None:
    creating = request_identity(request_id="create-1", origin=T)
    created = await owner.create_rfq({"node_count": 2}, _headers=creating)
    again = await owner.create_rfq({"node_count": 2}, _headers=creating)
    assert again == created
    assert db_session.query(Rfq).count() == 1

    moving = request_identity(request_id="move-1", origin=T)
    move = RfqDeadlineMove(version=1, respond_by=_at(T + 40 * DAY))
    moved = await owner.move_rfq_deadline(created.rfq_id, move, _headers=moving)
    await owner.move_rfq_deadline(created.rfq_id, RfqDeadlineMove(version=2, respond_by=_at(T + 50 * DAY)))
    retried_move = await owner.move_rfq_deadline(created.rfq_id, move, _headers=moving)
    assert retried_move == moved
    assert (await owner.get_rfq(created.rfq_id)).respond_by == _at(T + 50 * DAY)

    closing = request_identity(request_id="close-1", origin=T)
    closed = await owner.close_rfq(created.rfq_id, RfqClose(), _headers=closing)
    retried_close = await owner.close_rfq(created.rfq_id, RfqClose(), _headers=closing)
    assert retried_close == closed
    assert (await owner.get_rfq(created.rfq_id)).version == 4
