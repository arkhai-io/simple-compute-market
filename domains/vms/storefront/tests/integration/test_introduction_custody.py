"""Introduction custody on the VM storefront, started as the server starts it.

Application integration: the real app and lifespan compose the storefront from
its configuration, its signer from a development credential supplied as the
Secret boundary supplies it, and custody from ``[introduction_custody] keyset``
while contact exchange is composed. A storefront refuses to start with no
keyset, with a malformed one, and with one lacking a key a stored contact
names; one composing no contact exchange needs none. A started storefront has
run custody's startup sweep before it serves, so an introduction that fell due
while it was down reads deleted from the first request; and it registers the
retention sweep and the re-encryption worker with its loop controller, which an
operator holds, previews and steps through the administrator lifecycle routes.

Each introduction is revealed on the full-app harness first, over the database
the started storefront then opens, as a storefront restarted over its own
database finds it. The registry, the site and the chain are at a port nothing
listens on, or refuse through the composition root's chain seams; nothing here
reaches them. Every key, address and principal is a deterministic development
value, never used on a public network.
"""

from __future__ import annotations

import base64
import logging
import re
import sqlite3
import traceback
from collections.abc import AsyncIterator, Mapping
from contextlib import ExitStack, asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from market_config.config_loader import ChainConfig
from market_contact_exchange import (
    IntroductionBuyerClient,
    IntroductionPayloadsDeleted,
    IntroductionReveal,
)
from market_contact_exchange_storefront import (
    KeysetConfigurationError,
    MissingKeysError,
)
from market_identity import Ed25519Signer, TrustedIdentitySet
from storefront_client import StorefrontClient

import market_storefront.server as server
from market_storefront import lifecycle
from market_storefront.domain_runtime import (
    build_vm_storefront_domain,
    build_vm_storefront_registry,
)
from market_storefront.utils import config as storefront_config
from market_storefront.utils import sqlite_client as sqlite_module
from market_storefront.utils.migrations import migrate_storefront_database
from tests._settings_overrides import replaced_setting
from tests.custody_keysets import Rotation, keyset_text
from tests.fake_site import TEST_MARKETPLACE_SIGNER
from tests.introduction_deals import (
    BUYER_CONTACT,
    CONTACT_PUBLISHABLE,
    accept_introduction,
    buyer_introductions,
    offer_introduction,
    publish,
)
from tests.loopback import served, serving
from tests.publication_app import (
    ADMIN_SIGNER,
    BUYER_SIGNER,
    HARNESS_KEYSET,
    SERVICE_SIGNER,
    SETTLEMENT,
    SITE,
    SITE_CONTACTS,
    contact_settlement,
    pool,
    publication_app,
)

pytestmark = pytest.mark.asyncio

#: The seed of the harness's seller, ``TEST_MARKETPLACE_SIGNER``: the started
#: storefront is the same seller, so the buyer verifies its answers as before.
_SELLER_SEED = b"\x41" * 32
_REGISTRY = Ed25519Signer(b"\x7b" * 32)
#: Nothing listens on the discard port, so every connection to it is refused.
_REFUSED = "http://127.0.0.1:9"
_CHAINS = {"anvil": ChainConfig(name="anvil", rpc_url=_REFUSED, chain_id=31337)}
#: Contact exchange's default retention window, which the configuration keeps.
_WINDOW_DAYS = 30
_SETTING = "[introduction_custody] keyset"
_RETENTION_LOGGER = "market_contact_exchange_storefront.custody_loops"
#: Text that is not a keyset; a refusal must never repeat it.
_MALFORMED = '{"primaryKeyId": 7, "key": "not-key-material-0f3c"}'


def _principal(signer: Ed25519Signer) -> dict:
    return signer.identity.model_dump(mode="json")


def _configuration(
    db_path: Path, *, settlement: Mapping[str, Any], keyset: str | None
) -> dict[str, Any]:
    """The storefront's configuration over ``db_path``: the harness's seller,
    administrator and site, with ``settlement`` and, unless None, the keyset."""
    configuration: dict[str, Any] = {
        "registry": {
            "urls": [_REFUSED],
            "discovery_timeout": 1.0,
            "authorities": {_REFUSED: {"authority": "registry", "principals": [_principal(_REGISTRY)]}},
            "auth": {},
        },
        "settlement": dict(settlement),
        # Anvil's first published development account, a key and the address it
        # signs as; never use it on a public network.
        "wallet": {
            "address": "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266",
            "private_key": "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80",
        },
        "capacity.sites": {SITE: _REFUSED},
        "provisioning.service_url": _REFUSED,
        # The harness's identities, which its first run made durable.
        "identity": {
            "principal": _principal(TEST_MARKETPLACE_SIGNER),
            "administrators": {"operator": {"principals": [_principal(ADMIN_SIGNER)]}},
            "service_peers": {
                "provisioning": {
                    "role": "service",
                    "site_id": SITE,
                    "principals": [_principal(SERVICE_SIGNER)],
                }
            },
        },
        "db_path": str(db_path),
    }
    if keyset is not None:
        configuration["introduction_custody"] = {"keyset": keyset}
    return configuration


def _refuse(*_args: Any) -> Any:
    raise ConnectionRefusedError("connection refused")


def _app() -> Any:
    """The server's own app, its chains refusing through the root's seams."""
    return server.build_vm_storefront_app(
        registry=build_vm_storefront_registry(build_vm_storefront_domain()),
        seams=server.VmCompositionSeams(
            alkahest_client_constructor=lambda _policy: _refuse,
            alkahest_json_rpc=_refuse,
        ),
    )


@pytest.fixture
async def process(monkeypatch):
    """A fresh process's loop registry, database client and credential; every
    timer a startup started is cancelled and awaited before the loop closes."""
    for variable in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
        monkeypatch.delenv(variable, raising=False)
        monkeypatch.delenv(variable.lower(), raising=False)
    monkeypatch.setenv(
        "ARKHAI_IDENTITY_CREDENTIAL",
        base64.urlsafe_b64encode(_SELLER_SEED).rstrip(b"=").decode(),
    )
    await lifecycle.reset_for_tests()
    yield monkeypatch
    await lifecycle.reset_for_tests()


@asynccontextmanager
async def _configured(
    monkeypatch, db_path: Path, *, settlement: Mapping[str, Any], keyset: str | None
) -> AsyncIterator[None]:
    """The storefront's configuration in place, as a deployed process reads it."""
    # Each start creates the process's database client afresh.
    monkeypatch.setattr(sqlite_module, "_sqlite_client", None)
    await lifecycle.reset_for_tests()
    migrate_storefront_database(db_path)
    with ExitStack() as stack:
        # Emptied at its root, so a keyset a test leaves out is unset.
        stack.enter_context(replaced_setting("introduction_custody", {}))
        for key, value in _configuration(db_path, settlement=settlement, keyset=keyset).items():
            stack.enter_context(replaced_setting(key, value))
        stack.enter_context(patch.dict(storefront_config.CHAINS, _CHAINS, clear=True))
        yield


def _contact_settlement() -> dict[str, Any]:
    return contact_settlement({SITE: SITE_CONTACTS[SITE]})


@asynccontextmanager
async def _started(
    monkeypatch, db_path: Path, *, keyset: str = HARNESS_KEYSET
) -> AsyncIterator[tuple[str, StorefrontClient]]:
    """The storefront composing contact exchange, started by its lifespan under
    uvicorn on the test's loop; yields its URL and an administrator's client."""
    async with _configured(
        monkeypatch, db_path, settlement=_contact_settlement(), keyset=keyset
    ):
        async with served(_app()) as base_url, StorefrontClient(
            base_url,
            signer=ADMIN_SIGNER,
            caller_role="admin",
            expected_publishers=TrustedIdentitySet(identities=(TEST_MARKETPLACE_SIGNER.identity,)),
        ) as admin:
            yield base_url, admin


async def _refusal(monkeypatch, db_path: Path, *, keyset: str | None) -> BaseException:
    """What the server's lifespan raises starting with contact exchange composed."""
    async with _configured(
        monkeypatch, db_path, settlement=_contact_settlement(), keyset=keyset
    ):
        app = _app()
        with pytest.raises(BaseException) as refused:
            async with app.router.lifespan_context(app):
                pass
    return refused.value


def _reported(error: BaseException) -> str:
    """The refusal as a process reports it: its message and traceback."""
    return "".join(traceback.format_exception(error))


async def _revealed(tmp_path: Path, *, keyset: str = HARNESS_KEYSET) -> str:
    """One introduction revealed on the full-app harness over ``tmp_path``'s
    database under ``keyset``; its obligation reference."""
    async with publication_app(
        tmp_path,
        mechanism_fulfillment=CONTACT_PUBLISHABLE,
        contacts={SITE: SITE_CONTACTS[SITE]},
        custody_keyset=keyset,
    ) as app:
        app.pools.append(pool("broker-a", backing="unbacked"))
        await offer_introduction(app, SITE, "broker-a")
        listing = (await publish(app))["broker-a"]
        negotiation_id, obligation_ref = await accept_introduction(app, listing)
        with serving(app.app) as base_url:
            revealed = buyer_introductions(base_url).start_introduction(
                obligation_ref, negotiation_id=negotiation_id, contact_payload=BUYER_CONTACT
            )
    assert revealed.counterparty_contact == SITE_CONTACTS[SITE]
    return obligation_ref


def _backdate_reveal(db_path: Path, obligation_ref: str, *, days: int) -> None:
    """Make one revealed introduction ``days`` old.

    Service-internal precondition state no API can express: the reveal time is
    the storefront's clock when custody stores it, and custody's triggers refuse
    any change to it. The fixture steps around them the way a database owner
    repairing data would, and restores them before the storefront reads again.
    """
    conn = sqlite3.connect(db_path)
    try:
        triggers = conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='trigger' "
            "AND tbl_name='custody_introductions'"
        ).fetchall()
        for name, _ in triggers:
            conn.execute(f"DROP TRIGGER {name}")
        conn.execute(
            "UPDATE custody_introductions SET revealed_at=? WHERE introduction_id=?",
            (
                (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                obligation_ref,
            ),
        )
        for _, sql in triggers:
            conn.execute(sql)
        conn.commit()
    finally:
        conn.close()


async def _read(base_url: str, obligation_ref: str) -> IntroductionReveal:
    """The buyer's read through the contact-exchange kit's buyer client, over an
    async storefront client on the loop serving the storefront."""
    async with StorefrontClient(
        base_url,
        signer=BUYER_SIGNER,
        caller_role="buyer",
        expected_publishers=TrustedIdentitySet(identities=(TEST_MARKETPLACE_SIGNER.identity,)),
    ) as buyer:
        return await IntroductionBuyerClient(buyer).read_introduction(obligation_ref)


def _holdings(answer: Mapping[str, Any]) -> dict[int, int]:
    return {key["key_id"]: key["introduction_contacts"] for key in answer["keys"]}


async def _held(admin: StorefrontClient) -> dict[str, str]:
    """Hold every loop through the administrator route; each loop's state."""
    held = await admin.admin_pause_lifecycle_loops()
    return held["loops"]


# -- startup refusals ---------------------------------------------------------


async def test_a_storefront_composing_contact_exchange_refuses_to_start_without_a_keyset(
    tmp_path, process
):
    """Spec scenario "A storefront starts without a keyset"."""
    refused = await _refusal(process, tmp_path / "storefront.db", keyset=None)

    assert isinstance(refused, KeysetConfigurationError), _reported(refused)
    assert _SETTING in str(refused)


async def test_a_malformed_keyset_refuses_the_start_naming_the_setting_and_not_its_text(
    tmp_path, process
):
    refused = await _refusal(process, tmp_path / "storefront.db", keyset=_MALFORMED)

    assert isinstance(refused, KeysetConfigurationError), _reported(refused)
    assert _SETTING in str(refused)
    assert "not-key-material-0f3c" not in _reported(refused)


async def test_a_keyset_lacking_a_stored_contacts_key_refuses_the_start_naming_the_key(
    tmp_path, process
):
    """Spec scenario "A host starts with a key missing": the contacts were
    stored under one keyset, and the storefront starts again over the same
    database with an unrelated one."""
    rotation = Rotation()
    await _revealed(tmp_path, keyset=rotation.before)

    unrelated = keyset_text()
    refused = await _refusal(process, tmp_path / "storefront.db", keyset=unrelated)

    assert isinstance(refused, MissingKeysError), _reported(refused)
    assert refused.key_ids == frozenset({rotation.old_key})
    assert str(rotation.old_key) in str(refused)
    assert unrelated not in _reported(refused)


async def test_a_storefront_composing_no_contact_exchange_starts_without_a_keyset(
    tmp_path, process
):
    async with _configured(
        process, tmp_path / "storefront.db", settlement=SETTLEMENT, keyset=None
    ):
        assert storefront_config.introduction_custody_keyset() is None
        app = _app()
        async with app.router.lifespan_context(app):
            async with StorefrontClient(
                "http://seller",
                signer=ADMIN_SIGNER,
                caller_role="admin",
                expected_publishers=TrustedIdentitySet(
                    identities=(TEST_MARKETPLACE_SIGNER.identity,)
                ),
                transport=httpx.ASGITransport(app=app),
            ) as admin:
                health = await admin.get_health()
                loops = await _held(admin)
                status = await admin.get_system_status()

    assert health.checks["database"] == "ok"
    assert status.extra["introduction_custody"] is None
    assert "introduction_retention" not in health.disclosures
    assert loops and "introduction_retention" not in loops
    assert "introduction_rekey" not in loops


# -- the startup sweep --------------------------------------------------------


async def test_startup_deletes_an_overdue_introduction_before_serving_it(
    tmp_path, process, caplog
):
    """Spec scenarios "A host restarts after downtime" and "The window is
    shortened after a reveal": an introduction a day past the window when the
    storefront starts is deleted by the startup sweep, so the first read after
    startup answers the deleted outcome; the sweep's own timer is a whole
    interval from its first cycle, and no loop was stepped."""
    obligation_ref = await _revealed(tmp_path)
    _backdate_reveal(tmp_path / "storefront.db", obligation_ref, days=_WINDOW_DAYS + 1)

    caplog.set_level(logging.INFO, logger=_RETENTION_LOGGER)
    async with _started(process, tmp_path / "storefront.db") as (base_url, _admin):
        with pytest.raises(IntroductionPayloadsDeleted):
            await _read(base_url, obligation_ref)

    (drained,) = [
        record.getMessage()
        for record in caplog.records
        if record.name == _RETENTION_LOGGER and "drained" in record.getMessage()
    ]
    assert "deleted payloads of 1 introduction(s)" in drained
    overdue = int(re.search(r"oldest_overdue_seconds=(\d+)", drained).group(1))
    # A day past the window, measured when the storefront started.
    assert 86_400 <= overdue < 86_400 + 3_600


async def test_startup_with_nothing_overdue_deletes_nothing(tmp_path, process, caplog):
    obligation_ref = await _revealed(tmp_path)

    caplog.set_level(logging.INFO, logger=_RETENTION_LOGGER)
    async with _started(process, tmp_path / "storefront.db") as (base_url, _admin):
        read = await _read(base_url, obligation_ref)

    assert read.counterparty_contact == SITE_CONTACTS[SITE]
    assert any(
        "deleted payloads of 0 introduction(s); oldest_overdue_seconds=None" in record.getMessage()
        for record in caplog.records
        if record.name == _RETENTION_LOGGER
    )


# -- the loops through the administrator routes --------------------------------


async def test_a_held_retention_sweep_previews_then_steps_through_the_lifecycle_routes(
    tmp_path, process
):
    """Spec scenario "An operator previews and steps the sweep", on the loop the
    started storefront registered: held, its preview names the introduction now
    past the window and deletes nothing, and one step deletes it."""
    obligation_ref = await _revealed(tmp_path)

    async with _started(process, tmp_path / "storefront.db") as (base_url, admin):
        loops = await _held(admin)
        # Past the window only once the storefront is serving, so the startup
        # sweep had nothing to delete and the loop's step is what deletes it.
        _backdate_reveal(tmp_path / "storefront.db", obligation_ref, days=_WINDOW_DAYS + 1)
        overdue = await admin.get_system_status()
        preview = await admin.admin_dry_run_lifecycle_cycle("introduction-retention")
        before = await _read(base_url, obligation_ref)
        stepped = await admin.admin_run_lifecycle_cycle("introduction-retention")
        with pytest.raises(IntroductionPayloadsDeleted):
            await _read(base_url, obligation_ref)
        again = await admin.admin_dry_run_lifecycle_cycle("introduction-retention")
        status = await admin.get_system_status()

    assert loops["introduction_retention"] == "paused"
    assert preview["eligible"] == [obligation_ref]
    # The sweep's status: how far past the window the oldest introduction is.
    assert preview["window_seconds"] == _WINDOW_DAYS * 86400
    assert 86400 <= preview["oldest_overdue_seconds"] < 90000
    assert before.counterparty_contact == SITE_CONTACTS[SITE]
    assert stepped == {
        "loop": "introduction_retention",
        "deleted": 1,
        "window_seconds": _WINDOW_DAYS * 86400,
        "oldest_overdue_seconds": None,
    }
    assert again["eligible"] == []
    outcome = status.lifecycle["introduction_retention"]["last_outcome"]
    assert (outcome["trigger"], outcome["completed"]) == ("step", True), outcome
    # Spec scenario "An operator reads overdue contacts": system status reads
    # the overdue age live, before any cycle has run, and none once deleted.
    overdue_retention = overdue.extra["introduction_custody"]["retention"]
    assert overdue_retention["window_seconds"] == _WINDOW_DAYS * 86400
    assert 86400 <= overdue_retention["oldest_overdue_seconds"] < 90000
    assert status.extra["introduction_custody"]["retention"]["oldest_overdue_seconds"] is None


async def test_a_rotation_is_stepped_until_the_old_key_holds_nothing(tmp_path, process):
    """Spec scenario "An operator rotates a storefront's key": contacts stored
    under the old primary, the storefront restarted with a new key made
    primary, and the held re-encryption loop previewed and stepped through the
    lifecycle routes until the old key holds no contact; the introduction reads
    as before throughout."""
    rotation = Rotation()
    obligation_ref = await _revealed(tmp_path, keyset=rotation.before)

    async with _started(process, tmp_path / "storefront.db", keyset=rotation.after) as (
        base_url,
        admin,
    ):
        loops = await _held(admin)
        rotated = await admin.get_system_status()
        preview = await admin.admin_dry_run_lifecycle_cycle("introduction-rekey")
        stepped = await admin.admin_run_lifecycle_cycle("introduction-rekey")
        settled = await admin.admin_dry_run_lifecycle_cycle("introduction-rekey")
        reencrypted = await admin.get_system_status()
        read = await _read(base_url, obligation_ref)

    assert loops["introduction_rekey"] == "paused"
    # Both parties' contacts are under the old key before the step.
    assert preview["introductions"] == [obligation_ref]
    assert preview["primary_key_id"] == rotation.new_key
    assert _holdings(preview) == {rotation.old_key: 2}
    # One step re-encrypts the introduction under the new primary.
    assert stepped["loop"] == "introduction_rekey"
    assert (stepped["reencrypted"], stepped["held_reencrypted"]) == (1, 0)
    assert _holdings(stepped).get(rotation.old_key, 0) == 0
    assert _holdings(stepped)[rotation.new_key] == 2
    assert settled["introductions"] == []
    assert read.counterparty_contact == SITE_CONTACTS[SITE]
    # System status reports each key's holdings live, before and after the step.
    for status, holdings in ((rotated, {rotation.old_key: 2}), (reencrypted, {rotation.new_key: 2})):
        custody = status.extra["introduction_custody"]["rekey"]
        assert custody["primary_key_id"] == rotation.new_key
        assert _holdings(custody) == holdings
