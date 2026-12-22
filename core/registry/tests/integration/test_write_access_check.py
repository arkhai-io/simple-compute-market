"""The write-access check: a presented key judged by the write rule, writing nothing.

Application integration: the registry's served application over a database its
migration chain built, on SQLite and on PostgreSQL, through httpx's in-process
transport with the clock held by an injected time source, driven through the typed
client's ``check_write_access``. Each case runs with the registry requiring write
keys and with it not, since the check judges the key either way. Each judged
check's ``[WRITE]`` line is read from the log records ``core_registry.writes``
emits, as pytest captures them, and each case reads every table but the replay
store's before and after the check to show it wrote nothing else. The check re-runs an
exact retry, so its double-dispatch case shows that an exact retry after the key's
revocation writes nothing and is answered as a check is answered now. The
administrator's key routes, which set a case up with a key, are reached through
``test_write_admission``'s helpers.
"""

from __future__ import annotations

import json
import logging

import httpx
import injected_time
import pytest
from injected_time import InjectedTime
from market_identity import Ed25519Signer, TrustedIdentitySet, principal_text
from registry_client import ListingRequest, RegistryClient, RegistryClientError
from request_replay.harness import DoubleDispatchCase, run_double_dispatch
from sqlalchemy import create_engine, text

from core_registry.api.write_attribution import WRITES_LOGGER
from core_registry.config import settings
from core_registry.main import app
from tests.integration.conftest import ED25519_SECRET, REPLAY_TABLE, database_snapshot
from tests.integration.test_write_admission import _mint, _revoke

T = 1_794_822_300
#: The administrator key ``_mint`` and ``_revoke`` present; a development fixture,
#: never a deployment's key.
ADMIN_KEY = "admin-token"
CALLER = Ed25519Signer(ED25519_SECRET)
PRINCIPAL = principal_text(CALLER.identity)


@pytest.fixture(autouse=True)
def held_time():
    before = injected_time.installed()
    injected_time.install(InjectedTime(start=T))
    yield
    injected_time.install(before)


@pytest.fixture(autouse=True)
def admin_key(monkeypatch):
    monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY)


@pytest.fixture(params=[True, False], ids=["write-key-required", "write-key-not-required"])
def write_key_required(request, monkeypatch) -> bool:
    monkeypatch.setattr(settings, "require_write_api_key", request.param)
    return request.param


@pytest.fixture
def writes(caplog):
    """The ``[WRITE]`` lines the registry logs, as ``(level, fields)``, captured at
    INFO, the registry's default level; ``messages`` gives each line whole."""

    caplog.set_level(logging.INFO, logger=WRITES_LOGGER)

    def lines() -> list[tuple[str, dict]]:
        found = []
        for record in caplog.records:
            if record.name != WRITES_LOGGER:
                continue
            tag, _, fields = record.getMessage().partition(" ")
            assert tag == "[WRITE]"
            found.append((record.levelname, json.loads(fields)))
        return found

    lines.messages = lambda: [record.getMessage() for record in caplog.records if record.name == WRITES_LOGGER]
    return lines


def _client(registry_authority, *, api_key: str | None) -> RegistryClient:
    return RegistryClient(
        "http://test",
        signer=CALLER,
        caller_role="seller",
        expected_registries=TrustedIdentitySet(identities=(registry_authority.identity,)),
        registry_authority="test-registry",
        transport=httpx.ASGITransport(app=app),
        api_key=api_key,
    )


def _replay_entries(url: str) -> int:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return connection.execute(text(f'SELECT count(*) FROM "{REPLAY_TABLE}"')).scalar_one()
    finally:
        engine.dispose()


def _line(**fields) -> dict:
    """A check's ``[WRITE]`` line: every field, ``null`` where it does not apply."""

    return {
        "event": None,
        "reason": None,
        "operation": "write_access.check",
        "resource": None,
        "status": None,
        "principal": PRINCIPAL,
        "request_id": fields.pop("request_id"),
        "exact_retry": False,
        "granted_by": None,
        "key": None,
        "account": None,
    } | fields


async def _refused_check(registry_authority, api_key: str | None) -> RegistryClientError:
    async with _client(registry_authority, api_key=api_key) as client:
        with pytest.raises(RegistryClientError) as refused:
            await client.check_write_access()
    return refused.value


def _request_id(writes) -> str:
    ((_, line),) = writes()
    return line["request_id"]


async def test_a_write_scoped_key_is_granted_naming_it_and_nothing_is_written(
    write_key_required, registry_authority, registry_database, writes
):
    key, key_id = await _mint("write")
    snapshot = database_snapshot(registry_database)
    before = snapshot()
    replay_before = _replay_entries(registry_database)

    async with _client(registry_authority, api_key=key) as client:
        checked = await client.check_write_access()

    assert (checked.granted, checked.scope, checked.key_id) == (True, "write", key_id)
    assert checked.write_key_required is write_key_required
    assert snapshot() == before
    # The one thing the check leaves: its signed request's replay entry.
    assert _replay_entries(registry_database) == replay_before + 1
    assert writes() == [
        (
            "INFO",
            _line(
                event="admitted",
                status=200,
                granted_by="write_key",
                key={"id": key_id, "name": "write"},
                request_id=_request_id(writes),
            ),
        )
    ]
    assert not any(key in message for message in writes.messages())


async def test_an_unknown_key_is_refused_401_naming_no_key(
    write_key_required, registry_authority, registry_database, writes
):
    snapshot = database_snapshot(registry_database)
    before = snapshot()

    refused = await _refused_check(registry_authority, "not-a-key")

    assert refused.status_code == 401
    assert json.loads(refused.body) == {"code": "key_refused", "detail": "Invalid or revoked API key"}
    assert snapshot() == before
    assert writes() == [
        ("WARNING", _line(event="refused", reason="unknown_key", status=401, request_id=_request_id(writes)))
    ]


async def test_a_revoked_key_is_refused_with_the_unknown_key_s_answer_and_logged_naming_it(
    write_key_required, registry_authority, registry_database, writes
):
    key, key_id = await _mint("write")
    await _revoke(key_id)
    snapshot = database_snapshot(registry_database)
    before = snapshot()

    refused = await _refused_check(registry_authority, key)

    assert refused.status_code == 401
    assert json.loads(refused.body) == {"code": "key_refused", "detail": "Invalid or revoked API key"}
    assert snapshot() == before
    assert writes() == [
        (
            "WARNING",
            _line(
                event="refused",
                reason="revoked_key",
                status=401,
                key={"id": key_id, "name": "write"},
                request_id=_request_id(writes),
            ),
        )
    ]
    assert not any(key in message for message in writes.messages())


async def test_a_read_scoped_key_is_refused_403_and_logged_naming_it(
    write_key_required, registry_authority, registry_database, writes
):
    key, key_id = await _mint("read")
    snapshot = database_snapshot(registry_database)
    before = snapshot()

    refused = await _refused_check(registry_authority, key)

    assert refused.status_code == 403
    assert json.loads(refused.body) == {
        "code": "key_not_write_scoped",
        "detail": "Write access requires a write-scoped API key",
    }
    assert snapshot() == before
    assert writes() == [
        (
            "WARNING",
            _line(
                event="refused",
                reason="read_scoped_key",
                status=403,
                key={"id": key_id, "name": "read"},
                request_id=_request_id(writes),
            ),
        )
    ]


async def test_a_check_presenting_no_key_is_refused_401(
    write_key_required, registry_authority, registry_database, writes
):
    snapshot = database_snapshot(registry_database)
    before = snapshot()

    refused = await _refused_check(registry_authority, None)

    assert refused.status_code == 401
    assert json.loads(refused.body) == {"code": "key_required", "detail": "A bearer key is required"}
    assert snapshot() == before
    assert writes() == [
        ("INFO", _line(event="refused", reason="no_grant", status=401, request_id=_request_id(writes)))
    ]


async def test_a_role_the_check_does_not_admit_is_refused_by_the_admission_stating_no_key_code(
    write_key_required, registry_authority, registry_database, writes
):
    key, _ = await _mint("write")
    snapshot = database_snapshot(registry_database)
    before = snapshot()

    async with RegistryClient(
        "http://test",
        signer=CALLER,
        caller_role="buyer",
        expected_registries=TrustedIdentitySet(identities=(registry_authority.identity,)),
        registry_authority="test-registry",
        transport=httpx.ASGITransport(app=app),
        api_key=key,
    ) as client:
        with pytest.raises(RegistryClientError) as refused:
            await client.check_write_access()

    assert refused.value.status_code == 403
    assert refused.value.code is None
    assert snapshot() == before
    assert writes() == []


async def test_an_ordinary_write_with_a_revoked_key_is_still_admitted_where_write_keys_are_not_required(
    monkeypatch, registry_authority, writes
):
    # The check judges a key in either mode; an ordinary write keeps the open
    # mode's admission, which ignores any key it sends.
    monkeypatch.setattr(settings, "require_write_api_key", False)
    key, key_id = await _mint("write")
    await _revoke(key_id)

    async with _client(registry_authority, api_key=key) as client:
        await client.publish_listing(
            ListingRequest(
                listing_id="open-with-revoked-key",
                storefront_url="http://write-access-check/",
                listing_resource={"region": "example"},
                accepted_escrows=[],
                settlement_options=[{"option_id": "a" * 64, "settlement": {"schema": "example.payment.v1"}}],
            )
        )
        listing = await client.get_listing("open-with-revoked-key")

    assert listing.storefront_url == "http://write-access-check/"
    ((level, line),) = writes()
    assert (level, line["event"], line["granted_by"], line["key"], line["status"]) == (
        "INFO",
        "admitted",
        "open",
        None,
        201,
    )


def write_access_check_case(client: RegistryClient, key_id: int) -> DoubleDispatchCase:
    """The check writes nothing, so its exact retry after the key it judged is
    revoked changes nothing and is answered as a check of that key is answered
    now: refused 401, the key judged again."""

    origin = injected_time.now()

    async def judged(**retry) -> object:
        try:
            checked = await client.check_write_access(**retry)
        except RegistryClientError as refused:
            return refused.status_code
        return (checked.granted, checked.key_id)

    async def check():
        return await judged(request_id="check-1", origin=origin)

    async def later_write():
        await _revoke(key_id)

    async def current_answer():
        return await judged()

    return DoubleDispatchCase("write_access.check", check, later_write, check, current_answer)


async def test_a_check_retried_after_its_key_is_revoked_changes_nothing(
    write_key_required, registry_authority, registry_database, writes
):
    key, key_id = await _mint("write")

    async with _client(registry_authority, api_key=key) as client:
        await run_double_dispatch(
            write_access_check_case(client, key_id), snapshot=database_snapshot(registry_database)
        )

    # The retry ran the check again under the first attempt's request id.
    checks = [line for _, line in writes() if line["request_id"] == "check-1"]
    assert [(line["exact_retry"], line["event"], line["status"]) for line in checks] == [
        (False, "admitted", 200),
        (True, "refused", 401),
    ]
