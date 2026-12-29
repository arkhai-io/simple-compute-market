"""Key issuance by issuance id, over HTTP against the served application.

Application integration on SQLite and on PostgreSQL: each request reaches the
issuance routes as a caller's does, behind the administrator key, and the
issuance's own engine over the test's database serves them, as startup opens it.
The requests are the registry client's, but for the rejection-path tests of
inputs its classes and signatures cannot hold.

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
from datetime import datetime, timezone
from typing import Any

import injected_time
import pytest
import pytest_asyncio
from injected_time import InjectedTime
from market_core import format_utc_instant
from market_identity import principal_text
from market_signed_http.fixtures.answer_check import rejection_test
from registry_client import RegistryClient
from registry_client.generated.models.api_key_create import ApiKeyCreate
from registry_client.generated.models.api_key_issuance_request import ApiKeyIssuanceRequest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from core_registry.api.api_key_auth import verify_api_key
from core_registry.config import settings
from core_registry.db.database import get_issuance_db
from core_registry.main import app, lifespan
from tests.integration.conftest import (
    Registry,
    answered,
    client_of,
    configure_startup,
    signed_descriptor_principal,
)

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
async def client(maker_signer, registry_authority):
    async with client_of(maker_signer, registry_authority, admin_key=ADMIN_KEY) as made:
        yield made


async def _issue(
    client: RegistryClient, authority: str, issuance_id: str, **changed: str
) -> tuple[int, Any]:
    """The status and body an issuance of ``WRITE``, with ``changed``, is answered with."""
    request = ApiKeyIssuanceRequest(**(WRITE | changed))
    return await answered(
        client.issue_api_key_with_http_info(issuance_id, authority, request)
    )


async def _withdraw(
    client: RegistryClient, authority: str, issuance_id: str
) -> tuple[int, Any]:
    return await answered(
        client.withdraw_api_key_issuance_with_http_info(issuance_id, authority)
    )


async def _revoke(
    client: RegistryClient, key_id: int, authority: str | None = None
) -> tuple[int, Any]:
    return await answered(client.revoke_api_key_with_http_info(key_id, authority))


def _headers(authority: str | None, *, admin: str | None = ADMIN_KEY) -> dict[str, str]:
    """The headers of a rejection-path test's raw request."""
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
    status, body = await _issue(client, authority, "case-first-01")

    assert status == 201, body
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
    _, minted = await _issue(client, authority, "case-lost-01")

    status, repeat = await _issue(client, authority, "case-lost-01")

    assert status == 200, repeat
    assert "key" not in repeat
    assert repeat == {name: value for name, value in minted.items() if name != "key"}
    assert len(_rows(db_session)["keys"]) == 1


async def test_a_padded_name_repeats_the_issuance_its_stripped_name_minted(
    client, authority, db_session
):
    await _issue(client, authority, "case-strip-01")

    status, repeat = await _issue(
        client, authority, "case-strip-01", name="  storefront-a\n"
    )

    assert status == 200, repeat
    assert repeat["name"] == "storefront-a"
    assert len(_rows(db_session)["keys"]) == 1


async def test_a_repeat_after_the_key_is_revoked_reports_its_revocation(
    client, authority, db_session
):
    _, minted = await _issue(client, authority, "case-revoked-01")
    await client.revoke_api_key(minted["id"])

    status, repeat = await _issue(client, authority, "case-revoked-01")

    assert status == 200, repeat
    (listed,) = await client.list_api_keys()
    assert repeat["revoked_at"] is not None
    assert _instant(repeat["revoked_at"]) == _instant(listed.revoked_at)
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
    _, minted = await _issue(client, authority, "case-restart-01")
    configure_startup(tmp_path, monkeypatch, registry_database, registry_authority)
    monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY)

    async with lifespan(app):
        status, repeat = await _issue(client, authority, "case-restart-01")

    assert status == 200, repeat
    assert repeat["id"] == minted["id"] and "key" not in repeat
    assert len(_rows(db_session)["keys"]) == 1


@pytest.mark.parametrize(
    "other",
    [
        {"name": "storefront-b"},
        {"scope": "read"},
    ],
)
async def test_other_input_under_an_issuance_id_is_a_conflict_writing_nothing(
    client, authority, db_session, other
):
    await _issue(client, authority, "case-conflict-01")
    before = _rows(db_session)

    status, refusal = await _issue(client, authority, "case-conflict-01", **other)

    assert status == 409, refusal
    assert refusal == {
        "code": "issuance_conflict",
        "detail": refusal["detail"],
        "issuance_id": "case-conflict-01",
    }
    assert _rows(db_session) == before


async def test_a_malformed_issuance_id_is_refused_writing_nothing(
    client, authority, db_session
):
    issued, _ = await _issue(client, authority, "-case-malformed-01")
    withdrawn, _ = await _withdraw(client, authority, "-case-malformed-01")

    assert (issued, withdrawn) == (422, 422)
    assert _rows(db_session) == {"keys": [], "issuances": []}


# Rejection-path tests: each request has a body or lacks a header that the client's
# request class and its required arguments refuse, so each is sent raw, and only its
# status and code are asserted. One case per refusal; the model's edge cases are
# ``tests/unit/test_key_issuance_request.py``'s.
MALFORMED = {
    "missing scope": ({"name": "storefront-a"}, True),
    "unknown field": ({**WRITE, "signer": "ed25519:x"}, True),
    "no authority header": (WRITE, False),
}


@pytest.mark.parametrize(
    "body, with_authority", MALFORMED.values(), ids=MALFORMED.keys()
)
async def test_a_malformed_request_is_refused_before_a_repeat_is_recognised(
    client, raw, authority, db_session, body, with_authority
):
    """Under an issuance id that minted, a malformed request is refused 422, not
    answered as a repeat or a conflict, and writes nothing."""
    await _issue(client, authority, "case-malformed-01")
    before = _rows(db_session)

    await raw.request(
        "PUT",
        _issuance("case-malformed-01"),
        json=body,
        headers=_headers(authority if with_authority else None),
        extensions=rejection_test(422),
    )

    assert _rows(db_session) == before


async def test_a_withdrawal_stating_no_authority_is_refused_writing_nothing(
    raw, db_session
):
    """Rejection path: the client's withdrawal requires the authority."""
    await raw.request(
        "DELETE",
        _issuance("case-malformed-02"),
        headers=_headers(None),
        extensions=rejection_test(422),
    )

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

    app.dependency_overrides[get_issuance_db] = sessions
    yield
    app.dependency_overrides.pop(get_issuance_db, None)
    refusing.dispose()


WRONG_AUTHORITY = "ed25519:" + "A" * 43


def _is_a_mismatch(status: int, refusal: Any, authority: str) -> bool:
    return status == 412 and refusal == {
        "code": "authority_mismatch",
        "detail": refusal["detail"],
        "registry_authority": authority,
    }


@pytest.mark.parametrize("send", [_issue, _withdraw], ids=["issue", "withdraw"])
async def test_the_administrator_key_then_the_form_then_the_authority_each_before_any_database_work(
    client, maker_signer, registry_authority, authority, no_database_work, send
):
    async with (
        client_of(maker_signer, registry_authority) as keyless,
        client_of(maker_signer, registry_authority, admin_key="not-the-admin-key") as misled,
    ):
        unauthorized, _ = await send(keyless, WRONG_AUTHORITY, "-case-order-01")
        wrong_key, _ = await send(misled, WRONG_AUTHORITY, "-case-order-01")
    malformed, _ = await send(client, WRONG_AUTHORITY, "-case-order-01")
    mismatched = await send(client, WRONG_AUTHORITY, "case-order-01")

    assert (unauthorized, wrong_key, malformed) == (401, 401, 422)
    assert _is_a_mismatch(*mismatched, authority), mismatched


async def test_a_revoke_stating_an_authority_is_judged_in_the_same_order(
    client, raw, authority, no_database_work
):
    """Rejection path but for the last: the client's revoke takes only a whole
    number as the key's id."""
    for admin, status in ((None, 401), ("not-the-admin-key", 401), (ADMIN_KEY, 422)):
        await raw.request(
            "DELETE",
            "/admin/api-keys/not-a-key-id",
            headers=_headers(WRONG_AUTHORITY, admin=admin),
            extensions=rejection_test(status),
        )

    mismatched = await _revoke(client, 42, WRONG_AUTHORITY)

    assert _is_a_mismatch(*mismatched, authority), mismatched


@pytest.mark.parametrize(
    "content_type, status",
    [("application/json", 422), (None, 422), ("text/plain", 401)],
    ids=["sent as JSON", "no content type", "sent as text"],
)
@pytest.mark.parametrize(
    "method, path",
    [("PUT", _issuance("case-order-02")), ("POST", "/admin/api-keys")],
    ids=["issuance", "manual"],
)
async def test_an_unparsable_body_read_as_json_is_refused_before_the_administrator_key(
    raw, authority, no_database_work, method, path, content_type, status
):
    """Rejection path. The framework parses a body it reads as JSON, one sent as
    JSON or with no content type, before any dependency runs, so one that does not
    parse is refused 422 whether or not the administrator key is sent. A body of
    another type, and a JSON body that parses though it names no key, are refused
    401 without the key."""
    keyless = _headers(authority, admin=None)
    typed = {} if content_type is None else {"content-type": content_type}

    await raw.request(
        method,
        path,
        content=b"{not json",
        headers=keyless | typed,
        extensions=rejection_test(status),
    )
    await raw.request(
        method,
        path,
        json={"scope": "write"},
        headers=keyless,
        extensions=rejection_test(401),
    )


@pytest.mark.parametrize(
    "stated",
    [
        WRONG_AUTHORITY,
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

    issued = await _issue(client, stated, "case-authority-01")
    withdrawn = await _withdraw(client, stated, "case-authority-01")

    assert _is_a_mismatch(*issued, authority), issued
    assert _is_a_mismatch(*withdrawn, authority), withdrawn
    assert _rows(db_session) == {"keys": [], "issuances": []}


async def test_a_withdrawal_with_no_key_closes_the_id(client, authority, db_session):
    status, withdrawn = await _withdraw(client, authority, "case-withdrawn-01")

    assert status == 200, withdrawn
    assert set(withdrawn) == {
        "registry_authority",
        "issuance_id",
        "withdrawn_at",
        "key",
    }
    assert withdrawn["registry_authority"] == authority
    assert withdrawn["key"] is None
    status, later = await _issue(client, authority, "case-withdrawn-01")
    assert status == 409, later
    assert later == {
        "code": "issuance_withdrawn",
        "detail": later["detail"],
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

    _, minted = await _issue(client, authority, "case-instant-01")
    _, withdrawn = await _withdraw(client, authority, "case-instant-01")

    assert minted["created_at"] == format_utc_instant(instant)
    assert minted["created_at"].endswith("Z")
    assert withdrawn["withdrawn_at"] == format_utc_instant(instant)
    assert "+00:00" not in minted["created_at"] + withdrawn["withdrawn_at"]


async def test_a_withdrawal_reports_the_key_minted_and_leaves_it_usable(
    client, authority, db_session, clock
):
    _, minted = await _issue(client, authority, "case-minted-01")
    clock.set(clock.now() + 60)

    status, withdrawn = await _withdraw(client, authority, "case-minted-01")

    assert status == 200, withdrawn
    assert withdrawn["key"] == {
        name: minted[name]
        for name in ("id", "name", "scope", "created_at", "revoked_at")
    }
    assert _instant(withdrawn["withdrawn_at"]) == datetime.fromtimestamp(
        clock.now(), timezone.utc
    )
    assert verify_api_key(db_session, minted["key"]) is not None
    status, repeat = await _issue(client, authority, "case-minted-01")
    assert status == 200 and repeat["id"] == minted["id"]
    assert len(_rows(db_session)["keys"]) == 1


@pytest.mark.parametrize("minting", [True, False], ids=["minted", "no key"])
async def test_a_repeated_withdrawal_answers_the_same_record(
    client, authority, db_session, clock, minting
):
    if minting:
        await _issue(client, authority, "case-again-01")
    first = await _withdraw(client, authority, "case-again-01")
    before = _rows(db_session)
    clock.set(clock.now() + 60)

    again = await _withdraw(client, authority, "case-again-01")

    assert again[0] == 200 and again == first
    assert _rows(db_session) == before


async def test_no_issuance_route_answers_404(client, authority):
    """An id the registry never saw is minted or withdrawn, never 404: a 404
    means only that a registry serves no issuance."""
    assert (await _issue(client, authority, "case-unseen-01"))[0] == 201
    assert (await _withdraw(client, authority, "case-unseen-02"))[0] == 200
    assert (await _withdraw(client, authority, "case-unseen-01"))[0] == 200


async def test_the_manual_mint_and_the_list_answer_as_before_beside_issuances(
    client, authority
):
    _, issued = await _issue(client, authority, "case-manual-01")

    status, manual = await answered(
        client.create_api_key_with_http_info(ApiKeyCreate(name="ops-laptop"))
    )
    listed = [row.to_dict() for row in await client.list_api_keys()]

    assert status == 201
    assert set(manual) == {"id", "name", "scope", "key", "created_at"}
    assert manual["scope"] == "read"
    assert {row["id"]: row["name"] for row in listed} == {
        issued["id"]: "storefront-a",
        manual["id"]: "ops-laptop",
    }
    assert all(
        set(row) == {"id", "name", "scope", "created_at", "revoked_at"}
        for row in listed
    )


async def test_each_issuance_line_is_logged_with_no_secret_or_hash(
    client, authority, db_session, caplog
):
    caplog.set_level(logging.INFO, logger=KEY_LINES)

    _, minted = await _issue(client, authority, "case-log-01")
    await _issue(client, authority, "case-log-01")
    await _issue(client, authority, "case-log-01", scope="read")
    await _withdraw(client, authority, "case-log-01")
    await _withdraw(client, authority, "case-log-02")
    await _issue(client, authority, "case-log-02")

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


@pytest_asyncio.fixture
async def two_registries(client, registry_pair):
    """The suite's registry and a second of another authority, each having minted
    its first key under the issuance id ``case-collision-01``, so both hold a
    key of the same id."""
    registries, serving = registry_pair
    key_ids = []
    for registry in registries:
        with serving(registry):
            status, minted = await _issue(
                client, registry.authority, "case-collision-01"
            )
            assert status == 201, minted
            key_ids.append(minted["id"])
    assert key_ids[0] == key_ids[1]
    yield registries, serving, key_ids[0]


async def test_two_registries_answer_one_key_id_naming_their_own_authority(
    client, two_registries
):
    registries, serving, key_id = two_registries

    answers = []
    for registry in registries:
        with serving(registry):
            status, answer = await _issue(
                client, registry.authority, "case-collision-01"
            )
            assert status == 200, answer
            assert (
                answer["registry_authority"]
                == await signed_descriptor_principal()
                == registry.authority
            )
            answers.append(answer)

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
        refused = [
            await _issue(client, other.authority, "case-collision-02"),
            await _withdraw(client, other.authority, "case-collision-01"),
            await _revoke(client, key_id, other.authority),
        ]

    for refusal in refused:
        assert _is_a_mismatch(*refusal, registry.authority), refusal
    assert [each.rows() for each in registries] == before


async def test_after_its_credential_is_replaced_a_withdrawal_names_an_issuances_key(
    client, registry_pair
):
    """The registry's database served under a replacement signer: the issuance,
    its reply lost, is refused under the former principal and, withdrawn under
    the new one, names exactly the key it minted, which is then revoked."""
    (former, other), serving = registry_pair
    replaced = Registry(other.signer, former.database)
    with serving(former):
        minted_status, minted = await _issue(
            client, former.authority, "case-replaced-01"
        )
        unrelated_status, unrelated = await _issue(
            client, former.authority, "case-replaced-02"
        )
    assert (minted_status, unrelated_status) == (201, 201)

    with serving(replaced):
        assert await signed_descriptor_principal() == replaced.authority
        before = replaced.rows()
        stale = await _withdraw(client, former.authority, "case-replaced-01")
        assert _is_a_mismatch(*stale, replaced.authority), stale
        assert replaced.rows() == before

        status, withdrawn = await _withdraw(
            client, replaced.authority, "case-replaced-01"
        )
        assert status == 200, withdrawn
        assert withdrawn["registry_authority"] == replaced.authority
        assert withdrawn["key"]["id"] == minted["id"]

        await client.revoke_api_key(withdrawn["key"]["id"], replaced.authority)

    revocations = {key.id: key.revoked_at for key in await client.list_api_keys()}
    assert revocations[minted["id"]] is not None
    assert revocations[unrelated["id"]] is None
