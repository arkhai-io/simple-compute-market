"""The registry as introduction custody's host: its keyset, its workers, their
controls, restore redaction and an operator's deletion.

Application integration: the registry started through its own lifespan over a
database its migration chain built, on SQLite and PostgreSQL, and driven through
the typed client's administrator calls, under an injected clock the client sets
through ``POST /admin/time``. What a case seeds -- an RFQ through the registry's
RFQ service module, a pending response row beside it, an introduction or a held
contact through custody itself -- is written before the step it tests, and what
a step changed is read back from the database. A worker is stepped only through
its lifecycle controls, never by patching it. Restore redaction is the migration
command, run as an operator runs it, with no keyset configured.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import injected_time
import pytest
from injected_time import InjectedTime
from market_core import format_utc_instant
from market_identity import Ed25519Signer, TrustedIdentitySet, principal_text
from market_introduction_custody import (
    IntroductionCustody,
    KeysetConfigurationError,
    MissingKeysError,
    Party,
    RedactedIntroduction,
    RevealedIntroduction,
    load_keyset,
)
from registry_client import RegistryClient, RegistryClientError, sign_registry_request
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from core_registry import migrate
from core_registry.config import INTRODUCTION_CUSTODY_KEYSET_SETTING, settings
from core_registry.db.models import RfqResponse
from core_registry.main import api, app, lifespan
from core_registry.rfq_declaration import current_rfq_declaration
from core_registry.rfqs import RfqLimits, Rfqs
from tests.integration.conftest import configure_startup, mount_time_route, new_keyset_text, write_keyset

T = 1_794_822_300
DAY = 86_400
#: A short window, so a case passes it with one setting of the clock.
WINDOW = 3_600
ADMIN_KEY = "admin-token"  # A development fixture; never a deployment's key.
OWNER = Ed25519Signer(bytes(range(40, 72)))
RESPONDENT = "ed25519:respondent"
BUYER = Party(role="buyer", contact={"email": "buyer@example.test"})
SELLER = Party(role="seller", contact={"email": "seller@example.test"})

_responses = RfqResponse.__table__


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
def keyset_text() -> str:
    return new_keyset_text()


@pytest.fixture
def custody(keyset_text: str) -> IntroductionCustody:
    """Custody under the keyset the registry is started with, for seeding."""
    return IntroductionCustody(load_keyset(keyset_text, setting=INTRODUCTION_CUSTODY_KEYSET_SETTING))


@pytest.fixture
def start(tmp_path, monkeypatch, registry_database, registry_authority, keyset_text):
    """Configure the registry's startup: RFQs on with the case's keyset unless
    the case says otherwise, and a one-hour introduction retention."""

    def configure(*, rfqs_enabled: bool = True, keyset: str | None = keyset_text, **overrides) -> None:
        if keyset is not None and "introduction_custody_keyset_file" not in overrides:
            overrides["introduction_custody_keyset_file"] = str(write_keyset(tmp_path, keyset))
        configure_startup(
            tmp_path,
            monkeypatch,
            registry_database,
            registry_authority,
            rfqs_enabled=rfqs_enabled,
            introduction_retention_seconds=WINDOW,
            **overrides,
        )

    return configure


def _at(instant: int) -> str:
    return format_utc_instant(datetime.fromtimestamp(instant, timezone.utc))


def _seed_pending_response(db_engine: Engine, registry_authority, custody: IntroductionCustody, *, respond_by: int) -> str:
    """An RFQ created through the registry's RFQ service module, and a pending
    response to it whose contact custody holds under the response's id."""

    body = json.dumps({"respond_by": _at(respond_by)}).encode()
    record = sign_registry_request(
        signer=OWNER,
        role="buyer",
        method="POST",
        path="/rfqs",
        body=body,
        audience=TrustedIdentitySet(identities=(registry_authority.identity,)),
    ).record
    with Session(db_engine) as session:
        created = Rfqs(
            session,
            declaration=current_rfq_declaration(),
            limits=RfqLimits(max_horizon_seconds=90 * DAY, max_open_per_principal=100),
            registry="test-registry",
        ).create(owner=principal_text(OWNER.identity), body=body, record=record)
    now = injected_time.now_datetime().replace(tzinfo=None)
    response_id = "response-1"
    with db_engine.begin() as conn:
        conn.execute(
            _responses.insert().values(
                response_id=response_id,
                rfq_id=created["rfq_id"],
                respondent_principal=RESPONDENT,
                respondent_reference="respondent-reference-1",
                state="pending",
                created_at=now,
            )
        )
        custody.hold(conn, response_id, "seller", SELLER.contact)
    return response_id


def _reveal(db_engine: Engine, custody: IntroductionCustody, introduction_id: str = "introduction-1") -> str:
    with db_engine.begin() as conn:
        custody.reveal(conn, introduction_id, BUYER, SELLER, {"rfq_id": "rfq-1"})
    return introduction_id


def _introduction(db_engine: Engine, custody: IntroductionCustody, introduction_id: str = "introduction-1"):
    with db_engine.connect() as conn:
        return custody.read(conn, introduction_id)


def _held(db_engine: Engine, custody: IntroductionCustody, held_id: str):
    with db_engine.connect() as conn:
        return custody.read_held(conn, held_id)


def _rfq_of(db_engine: Engine, response_id: str) -> str:
    with db_engine.connect() as conn:
        return conn.execute(select(_responses.c.rfq_id).where(_responses.c.response_id == response_id)).scalar_one()


def _buyer(registry_authority) -> RegistryClient:
    """The RFQ's owner, reading through the typed client as a buyer."""
    return RegistryClient(
        "http://test",
        transport=httpx.ASGITransport(app=app),
        signer=OWNER,
        caller_role="buyer",
        expected_registries=TrustedIdentitySet(identities=(registry_authority.identity,)),
        registry_authority="test-registry",
    )


def _response_states(db_engine: Engine) -> list[str]:
    with db_engine.connect() as conn:
        return list(conn.execute(select(_responses.c.state)).scalars())


# -- The keyset ----------------------------------------------------------------


@pytest.mark.parametrize("keyset_file", ["unset", "missing", "unusable"])
async def test_rfqs_on_refuse_startup_without_a_usable_keyset_naming_the_setting(
    start, tmp_path, keyset_file
) -> None:
    secret = "not-a-keyset-but-a-secret-value"
    files = {
        "unset": None,
        "missing": str(tmp_path / "absent.json"),
        "unusable": str(write_keyset(tmp_path, secret, name="unusable.json")),
    }
    start(introduction_custody_keyset_file=files[keyset_file])

    with pytest.raises(KeysetConfigurationError) as refused:
        async with lifespan(api):
            raise AssertionError("the registry started with RFQs on and no usable keyset")

    assert INTRODUCTION_CUSTODY_KEYSET_SETTING in str(refused.value)
    assert secret not in str(refused.value)
    assert not hasattr(api.state, "registry_custody")


async def test_rfqs_on_refuse_startup_naming_a_stored_key_the_keyset_lacks(
    start, db_engine, registry_authority, custody
) -> None:
    _seed_pending_response(db_engine, registry_authority, custody, respond_by=T + DAY)
    stored_key = custody.keyset.primary_key_id
    start(keyset=new_keyset_text())

    with pytest.raises(MissingKeysError) as refused:
        async with lifespan(api):
            raise AssertionError("the registry started without a key its contacts name")

    assert refused.value.key_ids == frozenset({stored_key})
    assert str(stored_key) in str(refused.value)


async def test_rfqs_off_start_without_a_keyset_and_run_no_re_encryption(
    start, registry_client
) -> None:
    start(rfqs_enabled=False, keyset=None)

    async with lifespan(api):
        status = await registry_client.get_admin_status(admin_key=ADMIN_KEY)
        with pytest.raises(RegistryClientError) as absent:
            await registry_client.run_loop_cycle("introduction_rekey", admin_key=ADMIN_KEY)

    assert sorted(status.loops) == ["introduction_retention", "rfq_deadline"]
    assert absent.value.status_code == 404
    assert json.loads(absent.value.body)["loops"] == ["introduction_retention", "rfq_deadline"]


# -- The workers -----------------------------------------------------------------


async def test_a_stepped_deadline_cycle_discards_a_held_contact_and_is_reported(
    start, db_engine, registry_authority, custody, registry_client
) -> None:
    response_id = _seed_pending_response(db_engine, registry_authority, custody, respond_by=T + DAY)
    start()

    async with lifespan(api):
        await registry_client.pause_loop("rfq_deadline", admin_key=ADMIN_KEY)
        await registry_client.set_time(T + DAY, admin_key=ADMIN_KEY)
        preview = await registry_client.preview_loop("rfq_deadline", admin_key=ADMIN_KEY)
        held_before = _held(db_engine, custody, response_id)
        cycle = await registry_client.run_loop_cycle("rfq_deadline", admin_key=ADMIN_KEY)
        status = await registry_client.get_admin_status(admin_key=ADMIN_KEY)

    assert preview["eligible"] == [response_id]
    assert held_before is not None
    assert cycle == {"loop": "rfq_deadline", "expired": 1, "purged": 0}
    assert _held(db_engine, custody, response_id) is None
    assert _response_states(db_engine) == ["expired"]
    assert sorted(status.loops) == ["introduction_rekey", "introduction_retention", "rfq_deadline"]
    deadline = status.loops["rfq_deadline"]
    assert deadline["paused"] is True
    assert deadline["last_cycle"]["expired"] == 1
    assert deadline["pending_past_deadline"] == 0


async def test_a_retention_preview_reports_and_changes_nothing(
    start, db_engine, custody, registry_client
) -> None:
    introduction_id = _reveal(db_engine, custody)
    start()

    async with lifespan(api):
        await registry_client.set_time(T + WINDOW, admin_key=ADMIN_KEY)
        before = await registry_client.get_admin_status(admin_key=ADMIN_KEY)
        preview = await registry_client.preview_loop("introduction_retention", admin_key=ADMIN_KEY)
        after = await registry_client.get_admin_status(admin_key=ADMIN_KEY)

    assert preview["loop"] == "introduction_retention"
    assert preview["eligible"] == [introduction_id]
    assert isinstance(_introduction(db_engine, custody), RevealedIntroduction)
    # The last cycle is still startup's, which found nothing past the window.
    assert after.loops["introduction_retention"]["last_cycle"] == before.loops["introduction_retention"]["last_cycle"]
    assert before.loops["introduction_retention"]["last_cycle"]["redacted"] == 0


async def test_a_registry_restarted_with_rfqs_off_redacts_once_the_window_passes(
    start, db_engine, custody, registry_client
) -> None:
    _reveal(db_engine, custody)
    start(rfqs_enabled=False, keyset=None)

    async with lifespan(api):
        early = await registry_client.run_loop_cycle("introduction_retention", admin_key=ADMIN_KEY)
        unredacted = _introduction(db_engine, custody)
        await registry_client.set_time(T + WINDOW, admin_key=ADMIN_KEY)
        due = await registry_client.run_loop_cycle("introduction_retention", admin_key=ADMIN_KEY)

    assert early["redacted"] == 0
    assert isinstance(unredacted, RevealedIntroduction)
    assert due["redacted"] == 1
    assert isinstance(_introduction(db_engine, custody), RedactedIntroduction)


async def test_a_registry_restarted_with_rfqs_on_redacts_before_any_rfq_route_answers(
    start, db_engine, registry_authority, custody, held_time, rfqs_offered
) -> None:
    _reveal(db_engine, custody)
    response_id = _seed_pending_response(db_engine, registry_authority, custody, respond_by=T + WINDOW)
    rfq_id = _rfq_of(db_engine, response_id)
    # The window and the deadline both pass while the registry is down.
    held_time.set(T + WINDOW)
    start()

    async with lifespan(api):
        # Nothing has been requested yet: startup did this before serving.
        introduction = _introduction(db_engine, custody)
        held = _held(db_engine, custody, response_id)
        states = _response_states(db_engine)
        async with _buyer(registry_authority) as owner:
            rfq = await owner.get_rfq(rfq_id)

    assert isinstance(introduction, RedactedIntroduction)
    assert held is None
    assert states == ["expired"]
    assert rfq.state == "expired"


async def test_the_lifecycle_controls_and_the_deletion_refuse_a_caller_without_the_administrator_key(
    start, registry_client
) -> None:
    start()

    async with lifespan(api):
        refusals = []
        for call in (
            registry_client.pause_loop("rfq_deadline", admin_key="not-the-key"),
            registry_client.run_loop_cycle("introduction_retention", admin_key="not-the-key"),
            registry_client.delete_introduction("introduction-1", admin_key="not-the-key"),
        ):
            with pytest.raises(RegistryClientError) as refused:
                await call
            refusals.append(refused.value.status_code)
        status = await registry_client.get_admin_status(admin_key=ADMIN_KEY)

    assert refusals == [401, 401, 401]
    assert status.loops["rfq_deadline"]["paused"] is False
    assert status.loops["introduction_retention"]["last_cycle"]["redacted"] == 0


# -- An operator's deletion and restore redaction --------------------------------


async def test_the_administrator_deletes_one_introduction_and_a_repeat_converges(
    start, db_engine, custody, registry_client
) -> None:
    _reveal(db_engine, custody)
    _reveal(db_engine, custody, "introduction-2")
    start()

    async with lifespan(api):
        deleted = await registry_client.delete_introduction("introduction-1", admin_key=ADMIN_KEY)
        repeated = await registry_client.delete_introduction("introduction-1", admin_key=ADMIN_KEY)
        unknown = await registry_client.delete_introduction("introduction-unknown", admin_key=ADMIN_KEY)

    tombstone = _introduction(db_engine, custody)
    assert isinstance(tombstone, RedactedIntroduction)
    assert (deleted.redacted, repeated.redacted) == (True, False)
    assert deleted.redacted_at == repeated.redacted_at is not None
    assert (unknown.redacted, unknown.redacted_at) == (False, None)
    assert isinstance(_introduction(db_engine, custody, "introduction-2"), RevealedIntroduction)


def _operator_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, database_url: str) -> None:
    """The migration command's environment: the database URL alone, no keyset."""
    monkeypatch.chdir(tmp_path)
    for name in ("CONFIG_DIRECTORY", "ACTIVE_PROFILES", "LOG_LEVEL", INTRODUCTION_CUSTODY_KEYSET_SETTING):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", database_url)


def test_restore_redaction_previews_then_leaves_no_contact_and_no_pending_response(
    monkeypatch, tmp_path, registry_database, db_engine, registry_authority, custody, capsys
) -> None:
    _reveal(db_engine, custody)
    response_id = _seed_pending_response(db_engine, registry_authority, custody, respond_by=T + DAY)
    _operator_environment(monkeypatch, tmp_path, registry_database)

    migrate.main(["--redact-restored-introductions", "--preview"])
    previewed = capsys.readouterr().out
    unchanged = (_introduction(db_engine, custody), _held(db_engine, custody, response_id), _response_states(db_engine))
    migrate.main(["--redact-restored-introductions"])
    redacted = capsys.readouterr().out

    assert "would redact 1 introduction(s), would discard 1 held contact(s) and would close 1" in previewed
    assert isinstance(unchanged[0], RevealedIntroduction)
    assert unchanged[1] is not None
    assert unchanged[2] == ["pending"]
    assert "redacted 1 introduction(s), discarded 1 held contact(s) and closed 1" in redacted
    assert isinstance(_introduction(db_engine, custody), RedactedIntroduction)
    assert _held(db_engine, custody, response_id) is None
    assert _response_states(db_engine) == ["closed"]


def test_restore_redaction_refuses_a_database_not_at_the_script_head(
    monkeypatch, tmp_path, empty_database, capsys
) -> None:
    _operator_environment(monkeypatch, tmp_path, empty_database)

    with pytest.raises(SystemExit) as refused:
        migrate.main(["--redact-restored-introductions"])

    assert refused.value.code == 1
    assert "Run `registry-migrate`" in capsys.readouterr().err
