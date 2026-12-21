"""Key issuance by issuance id, over HTTP against the served application.

Application integration on SQLite and on PostgreSQL: each request reaches the
issuance routes as a caller's does, behind the administrator key, and the
issuance's own engine over the test's database serves them, as startup opens it.
The registry has no typed client for its administrator routes, so the requests
are raw, as the other key routes' tests send them.

A first issuance mints one key and one record holding no secret; its lost reply
is recovered by a repeat answering a receipt with no secret field, whatever has
happened to the key since, a restart included; other input is a conflict and a
malformed request is refused before a repeat is recognised; a request meant for
another registry is refused before any database work; a withdrawal closes an id
with no key, or reports the key it minted, leaving it usable. Two registries of
distinct authorities, each holding a key of one id, answer naming their own, as
each one's signed descriptor names it, and refuse an issuance, a withdrawal and
a revocation stating the other's before any effect; the one application serves
each in turn, rebinding its signer and its issuance engine as each one's startup
binds them. The concurrent cases are
``test_api_key_issuance_races.py``'s.
"""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

import httpx
import injected_time
import pytest
import pytest_asyncio
from injected_time import InjectedTime
from market_authenticated_requests.sqlalchemy_support import sqlalchemy_replay_store
from market_core import RegistryDescriptor, format_utc_instant
from market_identity import Ed25519Signer, principal_text
from registry_client import RegistryClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from core_registry.api import admission
from core_registry.api.api_key_auth import verify_api_key
from core_registry.config import settings
from core_registry.db.database import get_issuance_db, open_issuance_database
from core_registry.db.migrations import migrate_database
from core_registry.main import api, app, lifespan
from tests.integration.conftest import configure_startup

ADMIN_KEY = "admin-token"
SECRET = re.compile(r"^[A-Za-z0-9_-]{43}$")
WRITE = {"name": "storefront-a", "scope": "write"}
KEY_LINES = "core_registry.api.api_key_auth"


@pytest.fixture(autouse=True)
def admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY)


@pytest.fixture
def authority(registry_authority) -> str:
    """The registry's own authority principal, as its signed descriptor names it."""
    return principal_text(registry_authority.identity)


@pytest_asyncio.fixture
async def client():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as made:
        yield made


def _headers(authority: str | None, *, admin: str | None = ADMIN_KEY) -> dict[str, str]:
    headers = {}
    if admin is not None:
        headers["Authorization"] = f"Bearer {admin}"
    if authority is not None:
        headers["Expected-Registry-Authority"] = authority
    return headers


def _issuance(issuance_id: str) -> str:
    return f"/admin/api-keys/issuances/{issuance_id}"


def _rows(db_session: Session) -> dict[str, list[tuple]]:
    """Every key and issuance row, read fresh."""
    db_session.expire_all()
    return {
        "keys": [
            tuple(row)
            for row in db_session.execute(text("SELECT * FROM api_keys ORDER BY id"))
        ],
        "issuances": [
            tuple(row)
            for row in db_session.execute(
                text("SELECT * FROM api_key_issuances ORDER BY issuance_id")
            )
        ],
    }


def _instant(text_value: str) -> datetime:
    """An answer's or the list's time, as an aware UTC instant: the list states
    no zone, its times being UTC."""
    parsed = datetime.fromisoformat(text_value)
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


async def test_a_first_issuance_mints_one_key_and_a_record_holding_no_secret(
    client, authority, db_session
):
    answer = await client.put(
        _issuance("case-first-01"), json=WRITE, headers=_headers(authority)
    )

    assert answer.status_code == 201, answer.text
    body = answer.json()
    assert set(body) == {
        "registry_authority",
        "issuance_id",
        "id",
        "name",
        "scope",
        "created_at",
        "revoked_at",
        "key",
    }
    assert body["registry_authority"] == authority
    assert (body["issuance_id"], body["name"], body["scope"], body["revoked_at"]) == (
        "case-first-01",
        "storefront-a",
        "write",
        None,
    )
    assert SECRET.match(body["key"])
    assert _instant(body["created_at"]).tzinfo is not None
    rows = _rows(db_session)
    assert len(rows["keys"]) == 1 and len(rows["issuances"]) == 1
    issuance_id, key_id, _created_at, withdrawn_at = rows["issuances"][0]
    assert (issuance_id, key_id, withdrawn_at) == ("case-first-01", body["id"], None)
    stored_hash = db_session.execute(text("SELECT key_hash FROM api_keys")).scalar_one()
    assert stored_hash == hashlib.sha256(body["key"].encode()).hexdigest()
    assert body["key"] not in repr(rows) and stored_hash not in repr(rows["issuances"])
    assert verify_api_key(db_session, body["key"]).id == body["id"]


async def test_a_lost_reply_is_recovered_by_a_receipt_with_no_secret(
    client, authority, db_session
):
    minted = (
        await client.put(
            _issuance("case-lost-01"), json=WRITE, headers=_headers(authority)
        )
    ).json()

    repeat = await client.put(
        _issuance("case-lost-01"), json=WRITE, headers=_headers(authority)
    )

    assert repeat.status_code == 200, repeat.text
    assert "key" not in repeat.json()
    assert repeat.json() == {
        name: value for name, value in minted.items() if name != "key"
    }
    assert len(_rows(db_session)["keys"]) == 1


async def test_a_padded_name_repeats_the_issuance_its_stripped_name_minted(
    client, authority, db_session
):
    await client.put(
        _issuance("case-strip-01"), json=WRITE, headers=_headers(authority)
    )

    repeat = await client.put(
        _issuance("case-strip-01"),
        json={"name": "  storefront-a\n", "scope": "write"},
        headers=_headers(authority),
    )

    assert repeat.status_code == 200, repeat.text
    assert repeat.json()["name"] == "storefront-a"
    assert len(_rows(db_session)["keys"]) == 1


async def test_a_repeat_after_the_key_is_revoked_reports_its_revocation(
    client, authority, db_session
):
    minted = (
        await client.put(
            _issuance("case-revoked-01"), json=WRITE, headers=_headers(authority)
        )
    ).json()
    revoked = await client.delete(
        f"/admin/api-keys/{minted['id']}", headers=_headers(None)
    )
    assert revoked.status_code == 204

    repeat = await client.put(
        _issuance("case-revoked-01"), json=WRITE, headers=_headers(authority)
    )

    assert repeat.status_code == 200, repeat.text
    listed = (await client.get("/admin/api-keys", headers=_headers(None))).json()
    assert repeat.json()["revoked_at"] is not None
    assert _instant(repeat.json()["revoked_at"]) == _instant(listed[0]["revoked_at"])
    assert len(_rows(db_session)["keys"]) == 1


async def test_a_repeat_after_a_restart_answers_the_receipt(
    client,
    authority,
    db_session,
    registry_database,
    registry_authority,
    tmp_path,
    monkeypatch,
):
    """The registry's own startup between the issuance and its repeat: the
    record, not the process, answers the repeat."""
    minted = (
        await client.put(
            _issuance("case-restart-01"), json=WRITE, headers=_headers(authority)
        )
    ).json()
    configure_startup(tmp_path, monkeypatch, registry_database, registry_authority)
    monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY)

    async with lifespan(api):
        repeat = await client.put(
            _issuance("case-restart-01"), json=WRITE, headers=_headers(authority)
        )

    assert repeat.status_code == 200, repeat.text
    assert repeat.json()["id"] == minted["id"] and "key" not in repeat.json()
    assert len(_rows(db_session)["keys"]) == 1


@pytest.mark.parametrize(
    "other",
    [
        {"name": "storefront-b", "scope": "write"},
        {"name": "storefront-a", "scope": "read"},
    ],
)
async def test_other_input_under_an_issuance_id_is_a_conflict_writing_nothing(
    client, authority, db_session, other
):
    await client.put(
        _issuance("case-conflict-01"), json=WRITE, headers=_headers(authority)
    )
    before = _rows(db_session)

    answer = await client.put(
        _issuance("case-conflict-01"), json=other, headers=_headers(authority)
    )

    assert answer.status_code == 409, answer.text
    assert answer.json() == {
        "code": "issuance_conflict",
        "detail": answer.json()["detail"],
        "issuance_id": "case-conflict-01",
    }
    assert _rows(db_session) == before


# Rejection-path tests: each request is one the registry's own request model or
# path refuses, so each is sent as it is, and only its status is asserted. One
# case per refusal; the model's and the pattern's edge cases are
# ``tests/unit/test_key_issuance_request.py``'s.
MALFORMED = {
    "missing scope": (_issuance("case-malformed-01"), {"name": "storefront-a"}, True),
    "unknown field": (
        _issuance("case-malformed-01"),
        {**WRITE, "signer": "ed25519:x"},
        True,
    ),
    "malformed issuance id": (_issuance("-case-malformed-01"), WRITE, True),
    "no authority header": (_issuance("case-malformed-01"), WRITE, False),
}


@pytest.mark.parametrize(
    "path, body, with_authority", MALFORMED.values(), ids=MALFORMED.keys()
)
async def test_a_malformed_request_is_refused_before_a_repeat_is_recognised(
    client, authority, db_session, path, body, with_authority
):
    """Under an issuance id that minted, a malformed request is refused 422, not
    answered as a repeat or a conflict, and writes nothing."""
    await client.put(
        _issuance("case-malformed-01"), json=WRITE, headers=_headers(authority)
    )
    before = _rows(db_session)

    answer = await client.put(
        path, json=body, headers=_headers(authority if with_authority else None)
    )

    assert answer.status_code == 422, answer.text
    assert _rows(db_session) == before


async def test_a_malformed_withdrawal_is_refused_writing_nothing(
    client, authority, db_session
):
    for path, headers in (
        (_issuance("-case-malformed-02"), _headers(authority)),
        (_issuance("case-malformed-02"), _headers(None)),
    ):
        answer = await client.delete(path, headers=headers)
        assert answer.status_code == 422, answer.text
    assert _rows(db_session) == {"keys": [], "issuances": []}


@pytest.fixture
def no_database_work():
    """Serve the issuance routes a session whose engine refuses every connection,
    so any request reaching the database fails rather than answering."""
    refusing = create_engine("sqlite://")

    @event.listens_for(refusing, "connect")
    def refuse(dbapi_connection, connection_record) -> None:
        raise AssertionError("the request reached the database")

    def sessions():
        session = Session(bind=refusing)
        try:
            yield session
        finally:
            session.close()

    api.dependency_overrides[get_issuance_db] = sessions
    yield
    api.dependency_overrides.pop(get_issuance_db, None)
    refusing.dispose()


@pytest.mark.parametrize("operation", ["issue", "withdraw", "revoke"])
async def test_the_administrator_key_then_the_form_then_the_authority_each_before_any_database_work(
    client, authority, no_database_work, operation
):
    """The issuance, the withdrawal, and the revoke stating an authority."""
    wrong = "ed25519:" + "A" * 43
    malformed_path, path = {
        "issue": (_issuance("-case-order-01"), _issuance("case-order-01")),
        "withdraw": (_issuance("-case-order-01"), _issuance("case-order-01")),
        "revoke": ("/admin/api-keys/not-a-key-id", "/admin/api-keys/42"),
    }[operation]

    def send(path: str, headers: dict[str, str], body=None):
        if operation == "issue":
            return client.put(
                path,
                json=body if body is not None else {"name": "storefront-a"},
                headers=headers,
            )
        return client.delete(path, headers=headers)

    unauthorized = await send(malformed_path, _headers(wrong, admin=None))
    wrong_key = await send(malformed_path, _headers(wrong, admin="not-the-admin-key"))
    malformed = await send(malformed_path, _headers(wrong))
    mismatched = await send(path, _headers(wrong), WRITE)

    assert (unauthorized.status_code, wrong_key.status_code) == (401, 401)
    assert malformed.status_code == 422
    assert mismatched.status_code == 412, mismatched.text
    assert mismatched.json() == {
        "code": "authority_mismatch",
        "detail": mismatched.json()["detail"],
        "registry_authority": authority,
    }


@pytest.mark.parametrize("route", ["issuance", "manual"])
async def test_a_body_that_is_not_json_is_refused_422_before_the_administrator_key(
    client, authority, no_database_work, route
):
    """The framework parses a JSON body before any dependency runs, so a body
    that is not JSON is refused 422 whether or not the administrator key is
    sent; the same request with a JSON body, and no key, is refused 401."""
    unparsable = {"content": b"{not json", "headers": {"content-type": "application/json"}}

    async def send(**request):
        if route == "issuance":
            return await client.put(
                _issuance("case-order-02"),
                headers={**_headers(authority, admin=None), **request.pop("headers", {})},
                **request,
            )
        return await client.post(
            "/admin/api-keys", headers=request.pop("headers", {}), **request
        )

    without_key = await send(**unparsable)
    with_json = await send(json={"name": "storefront-a"})

    assert without_key.status_code == 422
    assert with_json.status_code == 401


@pytest.mark.parametrize(
    "stated",
    [
        "ed25519:" + "A" * 43,
        "{identifier}",
        "ED25519:{identifier}",
        "ed25519:{swapped}",
        "",
    ],
)
async def test_only_the_registrys_own_authority_exactly_proceeds(
    client, authority, registry_authority, db_session, stated
):
    identifier = registry_authority.identity.identifier
    stated = stated.format(identifier=identifier, swapped=identifier.swapcase())

    issued = await client.put(
        _issuance("case-authority-01"), json=WRITE, headers=_headers(stated)
    )
    withdrawn = await client.delete(
        _issuance("case-authority-01"), headers=_headers(stated)
    )

    assert (issued.status_code, withdrawn.status_code) == (412, 412)
    assert (
        issued.json()["registry_authority"]
        == withdrawn.json()["registry_authority"]
        == authority
    )
    assert _rows(db_session) == {"keys": [], "issuances": []}


async def test_a_withdrawal_with_no_key_closes_the_id(client, authority, db_session):
    withdrawn = await client.delete(
        _issuance("case-withdrawn-01"), headers=_headers(authority)
    )

    assert withdrawn.status_code == 200, withdrawn.text
    assert set(withdrawn.json()) == {
        "registry_authority",
        "issuance_id",
        "withdrawn_at",
        "key",
    }
    assert withdrawn.json()["registry_authority"] == authority
    assert withdrawn.json()["key"] is None
    later = await client.put(
        _issuance("case-withdrawn-01"), json=WRITE, headers=_headers(authority)
    )
    assert later.status_code == 409, later.text
    assert later.json() == {
        "code": "issuance_withdrawn",
        "detail": later.json()["detail"],
        "issuance_id": "case-withdrawn-01",
    }
    rows = _rows(db_session)
    assert rows["keys"] == []
    assert [(issuance_id, key_id) for issuance_id, key_id, *_ in rows["issuances"]] == [
        ("case-withdrawn-01", None)
    ]


@pytest.fixture
def clock():
    before = injected_time.installed()
    installed = InjectedTime(start=1_797_000_000)
    injected_time.install(installed)
    yield installed
    injected_time.install(before)


async def test_an_answers_instants_are_canonical_utc_text(
    client, authority, clock
):
    clock.set(1_797_000_000)
    instant = datetime.fromtimestamp(clock.now(), timezone.utc)

    minted = (
        await client.put(
            _issuance("case-instant-01"), json=WRITE, headers=_headers(authority)
        )
    ).json()
    withdrawn = (
        await client.delete(_issuance("case-instant-01"), headers=_headers(authority))
    ).json()

    assert minted["created_at"] == format_utc_instant(instant)
    assert minted["created_at"].endswith("Z")
    assert withdrawn["withdrawn_at"] == format_utc_instant(instant)
    assert "+00:00" not in minted["created_at"] + withdrawn["withdrawn_at"]


async def test_a_withdrawal_reports_the_key_minted_and_leaves_it_usable(
    client, authority, db_session, clock
):
    minted = (
        await client.put(
            _issuance("case-minted-01"), json=WRITE, headers=_headers(authority)
        )
    ).json()
    clock.set(clock.now() + 60)

    withdrawn = await client.delete(
        _issuance("case-minted-01"), headers=_headers(authority)
    )

    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["key"] == {
        name: minted[name]
        for name in ("id", "name", "scope", "created_at", "revoked_at")
    }
    assert _instant(withdrawn.json()["withdrawn_at"]) == datetime.fromtimestamp(
        clock.now(), timezone.utc
    )
    assert verify_api_key(db_session, minted["key"]) is not None
    repeat = await client.put(
        _issuance("case-minted-01"), json=WRITE, headers=_headers(authority)
    )
    assert repeat.status_code == 200 and repeat.json()["id"] == minted["id"]
    assert len(_rows(db_session)["keys"]) == 1


@pytest.mark.parametrize("minting", [True, False], ids=["minted", "no key"])
async def test_a_repeated_withdrawal_answers_the_same_record(
    client, authority, db_session, clock, minting
):
    if minting:
        await client.put(
            _issuance("case-again-01"), json=WRITE, headers=_headers(authority)
        )
    first = await client.delete(_issuance("case-again-01"), headers=_headers(authority))
    before = _rows(db_session)
    clock.set(clock.now() + 60)

    again = await client.delete(_issuance("case-again-01"), headers=_headers(authority))

    assert again.status_code == 200 and again.json() == first.json()
    assert _rows(db_session) == before


async def test_no_issuance_route_answers_404(client, authority):
    """An id the registry never saw is minted or withdrawn, never 404: a 404
    means only that a registry serves no issuance."""
    assert (
        await client.put(
            _issuance("case-unseen-01"), json=WRITE, headers=_headers(authority)
        )
    ).status_code == 201
    assert (
        await client.delete(_issuance("case-unseen-02"), headers=_headers(authority))
    ).status_code == 200
    assert (
        await client.delete(_issuance("case-unseen-01"), headers=_headers(authority))
    ).status_code == 200


async def test_the_manual_mint_and_the_list_answer_as_before_beside_issuances(
    client, authority
):
    issued = (
        await client.put(
            _issuance("case-manual-01"), json=WRITE, headers=_headers(authority)
        )
    ).json()

    manual = await client.post(
        "/admin/api-keys", json={"name": "ops-laptop"}, headers=_headers(None)
    )
    listed = await client.get("/admin/api-keys", headers=_headers(None))

    assert manual.status_code == 201
    assert set(manual.json()) == {"id", "name", "scope", "key", "created_at"}
    assert manual.json()["scope"] == "read"
    assert listed.status_code == 200
    assert {row["id"]: row["name"] for row in listed.json()} == {
        issued["id"]: "storefront-a",
        manual.json()["id"]: "ops-laptop",
    }
    assert all(
        set(row) == {"id", "name", "scope", "created_at", "revoked_at"}
        for row in listed.json()
    )


async def test_each_issuance_line_is_logged_with_no_secret_or_hash(
    client, authority, db_session, caplog
):
    caplog.set_level(logging.INFO, logger=KEY_LINES)

    minted = (
        await client.put(
            _issuance("case-log-01"), json=WRITE, headers=_headers(authority)
        )
    ).json()
    await client.put(_issuance("case-log-01"), json=WRITE, headers=_headers(authority))
    await client.put(
        _issuance("case-log-01"),
        json={**WRITE, "scope": "read"},
        headers=_headers(authority),
    )
    await client.delete(_issuance("case-log-01"), headers=_headers(authority))
    await client.delete(_issuance("case-log-02"), headers=_headers(authority))
    await client.put(_issuance("case-log-02"), json=WRITE, headers=_headers(authority))

    lines = [
        record.getMessage() for record in caplog.records if record.name == KEY_LINES
    ]
    key_id = minted["id"]
    assert lines == [
        f"[API_KEY] minted key id={key_id} name=storefront-a scope=write issuance=case-log-01",
        f"[API_KEY] issuance repeated issuance=case-log-01 key id={key_id}",
        "[API_KEY] issuance refused issuance=case-log-01 reason=conflict",
        f"[API_KEY] issuance withdrawn issuance=case-log-01 key id={key_id}",
        "[API_KEY] issuance withdrawn issuance=case-log-02 key none",
        "[API_KEY] issuance refused issuance=case-log-02 reason=withdrawn",
    ]
    stored_hash = db_session.execute(text("SELECT key_hash FROM api_keys")).scalar_one()
    assert not any(minted["key"] in line or stored_hash in line for line in lines)


class Registry:
    """One served registry: its signer, which its descriptor names, and its
    database."""

    def __init__(self, signer: Ed25519Signer, database: str) -> None:
        self.signer = signer
        self.database = database
        self.authority = principal_text(signer.identity)

    def rows(self) -> dict[str, list[tuple]]:
        engine = create_engine(self.database)
        try:
            with engine.connect() as connection:
                return {
                    table: [
                        tuple(row)
                        for row in connection.execute(
                            text(f"SELECT * FROM {table} ORDER BY 1")
                        )
                    ]
                    for table in ("api_keys", "api_key_issuances")
                }
        finally:
            engine.dispose()


@pytest.fixture
def other_database(dialect: str, tmp_path, request) -> Iterator[str]:
    """A second registry's database, built by the chain."""
    if dialect == "sqlite":
        url = f"sqlite:///{tmp_path / 'other-registry.db'}"
        migrate_database(url)
        yield url
        return
    with request.getfixturevalue("postgres_server").database(migrated=True) as url:
        yield url


@pytest_asyncio.fixture
async def two_registries(client, registry_authority, registry_database, other_database):
    """The suite's registry and a second of another authority, the application
    serving each in turn: its signer bound and its issuance engine opened over
    its own database, as its startup binds them, and its descriptor naming its
    principal. Each mints its first key under the issuance id
    ``case-collision-01``, so both hold a key of the same id."""
    registries = (
        Registry(registry_authority, registry_database),
        Registry(Ed25519Signer(bytes(range(2, 34))), other_database),
    )
    descriptor = api.state.registry_descriptor
    stores = []

    @contextmanager
    def serving(registry: Registry):
        store_engine = create_engine(registry.database)
        stores.append(store_engine)
        admission.bind(
            signer=registry.signer,
            store=sqlalchemy_replay_store(store_engine),
            account_issuers=(),
        )
        open_issuance_database(registry.database)
        api.state.registry_descriptor = RegistryDescriptor.model_validate(
            descriptor.to_wire()
            | {
                "authority": {
                    "name": "test-registry",
                    "principals": [registry.signer.identity.model_dump(mode="json")],
                }
            }
        )
        yield

    key_ids = []
    for registry in registries:
        with serving(registry):
            minted = await client.put(
                _issuance("case-collision-01"),
                json=WRITE,
                headers=_headers(registry.authority),
            )
            assert minted.status_code == 201, minted.text
            key_ids.append(minted.json()["id"])
    assert key_ids[0] == key_ids[1]
    yield registries, serving, key_ids[0]
    # The suite's registry is served again for the fixtures' own teardown.
    with serving(registries[0]):
        pass
    for store_engine in stores:
        store_engine.dispose()


async def _signed_descriptor_principal() -> str:
    """The authority principal the served registry's descriptor names, read
    and verified as a caller reads it: signed by a key the descriptor names."""
    descriptor = await RegistryClient.bootstrap_registry_descriptor(
        "http://test", allow_insecure_http=True, transport=httpx.ASGITransport(app=app)
    )
    (principal,) = descriptor.authority.principals
    named = principal.model_dump(mode="json")
    return f"{named['scheme']}:{named['identifier']}"


async def test_two_registries_answer_one_key_id_naming_their_own_authority(
    client, two_registries
):
    registries, serving, key_id = two_registries

    answers = []
    for registry in registries:
        with serving(registry):
            answer = await client.put(
                _issuance("case-collision-01"),
                json=WRITE,
                headers=_headers(registry.authority),
            )
            assert answer.status_code == 200, answer.text
            assert (
                answer.json()["registry_authority"]
                == await _signed_descriptor_principal()
                == registry.authority
            )
            answers.append(answer.json())

    assert [answer["id"] for answer in answers] == [key_id, key_id]
    assert answers[0]["registry_authority"] != answers[1]["registry_authority"]


@pytest.mark.parametrize("answering", [0, 1])
async def test_a_request_stating_the_other_registrys_authority_is_refused_before_effect(
    client, two_registries, answering
):
    registries, serving, key_id = two_registries
    registry, other = registries[answering], registries[1 - answering]
    before = [each.rows() for each in registries]

    with serving(registry):
        stated = _headers(other.authority)
        refused = [
            await client.put(
                _issuance("case-collision-02"), json=WRITE, headers=stated
            ),
            await client.delete(_issuance("case-collision-01"), headers=stated),
            await client.delete(f"/admin/api-keys/{key_id}", headers=stated),
        ]

    for answer in refused:
        assert answer.status_code == 412, answer.text
        assert answer.json()["code"] == "authority_mismatch"
        assert answer.json()["registry_authority"] == registry.authority
    assert [each.rows() for each in registries] == before
