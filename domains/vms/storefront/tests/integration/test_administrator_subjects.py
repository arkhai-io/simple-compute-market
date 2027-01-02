"""The VM storefront's administrator subjects, through its real app and lifespan.

The storefront is composed from configuration over the degraded startup's
dependencies, which refuse every connection, so nothing but the storefront itself
answers. Each administrator read is signed through the typed client and verified
under the storefront's principal. A storefront restarted over the same database
keeps its durable administrator bindings, so configuration that names a principal
durable state does not hold as active is reported, never activated.

Every key and principal here is a deterministic development value, never used on a
public network.
"""

from __future__ import annotations

import logging
from contextlib import ExitStack, asynccontextmanager
from unittest.mock import patch

import injected_time
import pytest
from core_storefront.identity_authority import ADMINISTRATOR_AUTHORITY
from core_storefront.identity_config import AdministratorConfigurationError
from market_identity import Ed25519Signer, Identity, RotationIntent, sign_rotation
from market_identity.credential_file import RETIRED_CREDENTIAL_VARIABLE
from core_storefront.identity_authority import InactiveConfiguredPrincipal
from vm_storefront_client import RefusalError

import market_storefront.server as server
from market_storefront import lifecycle
from market_storefront.domain_runtime import (
    build_vm_storefront_domain,
    build_vm_storefront_registry,
)
from market_storefront.utils import config as storefront_config
from market_storefront.utils import sqlite_client as sqlite_module
from market_storefront.utils.migrations import migrate_storefront_database
from tests.admission import identity_of, retire, rotate, system_status
from tests._settings_overrides import replaced_setting
from tests.credential_files import credential_file
from tests.integration.test_degraded_startup import (
    _CHAINS,
    _CONFIGURATION,
    _SEED,
    ADMIN,
    _admin,
    _Chain,
    _principal,
    lifecycle_registry,  # noqa: F401 - a fixture the tests below request
)

pytestmark = pytest.mark.asyncio

_OPERATOR = Ed25519Signer(b"\x81" * 32)
_SECOND_OPERATOR = Ed25519Signer(b"\x82" * 32)
_UNBOUND = Ed25519Signer(b"\x83" * 32)


def _administrators(**subjects: tuple[Ed25519Signer, ...]) -> dict:
    return {
        subject: {"principals": [_principal(signer) for signer in signers]}
        for subject, signers in subjects.items()
    }


def _inactive(status) -> list[InactiveConfiguredPrincipal]:
    return [
        InactiveConfiguredPrincipal(**{**entry, "principal": Identity.model_validate(entry["principal"])})
        for entry in status["identity"]["inactive_configured"]
    ]


def _entry(subject: str, signer: Ed25519Signer, cause: str) -> InactiveConfiguredPrincipal:
    return InactiveConfiguredPrincipal(
        authority=ADMINISTRATOR_AUTHORITY,
        subject=subject,
        principal=signer.identity,
        cause=cause,
    )


@pytest.fixture
def storefront(tmp_path, monkeypatch, lifecycle_registry):
    """Starts the storefront, as often as a test restarts it, over one migrated
    database, configured with the administrators each start names."""
    monkeypatch.delenv(RETIRED_CREDENTIAL_VARIABLE, raising=False)
    db_path = str(tmp_path / "storefront.db")
    migrate_storefront_database(db_path)
    credential = credential_file(tmp_path, _SEED)

    @asynccontextmanager
    async def start(administrators: dict, *, pausing: Ed25519Signer = ADMIN):
        # Each start is a fresh process's: no loop is left registered and no
        # database client is held from the last.
        await lifecycle.reset_for_tests()
        monkeypatch.setattr(sqlite_module, "_sqlite_client", None)
        chain = _Chain()
        app = server.build_vm_storefront_app(
            registry=build_vm_storefront_registry(build_vm_storefront_domain()),
            seams=server.VmCompositionSeams(
                alkahest_client_constructor=chain.constructor,
                alkahest_json_rpc=chain.rpc,
            ),
        )
        configuration = {
            **_CONFIGURATION,
            "db_path": db_path,
            "identity": {
                **_CONFIGURATION["identity"],
                "credential_file": credential,
                "administrators": administrators,
            },
        }
        with ExitStack() as stack:
            for key, value in configuration.items():
                stack.enter_context(replaced_setting(key, value))
            stack.enter_context(patch.dict(storefront_config.CHAINS, _CHAINS, clear=True))
            async with app.router.lifespan_context(app):
                # Held, so no loop runs while the test reads.
                async with _admin(app, pausing) as admin:
                    await admin.admin_pause_lifecycle_loops()
                yield app

    start.db_path = db_path
    return start


async def _status(app, signer: Ed25519Signer):
    async with _admin(app, signer) as admin:
        return await system_status(admin)


async def _refused(app, signer: Ed25519Signer) -> int:
    with pytest.raises(RefusalError) as refused:
        await _status(app, signer)
    return refused.value.status


async def _rotate_operator(app, *, nonce: str, overlap_seconds: int, expires_at: int):
    async with _admin(app, ADMIN) as admin:
        return await rotate(
            admin,
            authority=ADMINISTRATOR_AUTHORITY,
            subject="operator",
            current=ADMIN,
            replacement=_OPERATOR,
            nonce=nonce,
            overlap_seconds=overlap_seconds,
            expires_at=expires_at,
        )


async def test_three_administrators_are_each_admitted(storefront):
    """Spec scenario "Every storefront admits a list of administrator subjects",
    on the VM storefront: each subject's principal signs an admitted read, and the
    status reports no inactive principal."""
    async with storefront(
        _administrators(
            operator=(ADMIN,), first=(_OPERATOR,), second=(_SECOND_OPERATOR,)
        )
    ) as app:
        statuses = [await _status(app, signer) for signer in (ADMIN, _OPERATOR, _SECOND_OPERATOR)]

    assert [_inactive(status) for status in statuses] == [[], [], []]


async def test_one_unbound_principal_under_two_initialized_subjects_is_refused_naming_both(
    storefront,
):
    """Spec scenario "One principal under two subjects": the whole map is checked
    before any subject is seeded, though durable state binds the principal to
    neither."""
    async with storefront(_administrators(operator=(ADMIN,), first=(_OPERATOR,))):
        pass

    with pytest.raises(AdministratorConfigurationError) as refused:
        async with storefront(
            _administrators(operator=(ADMIN, _UNBOUND), first=(_OPERATOR, _UNBOUND))
        ):
            pass

    message = str(refused.value)
    assert _UNBOUND.identity.identifier in message
    assert "administrator subjects first and operator" in message


async def test_a_second_principal_under_an_initialized_subject_is_warned_and_reported(
    storefront, caplog
):
    """Spec scenario "A second principal is configured under an initialized
    administrator"."""
    async with storefront(_administrators(operator=(ADMIN,))):
        pass

    caplog.set_level(logging.WARNING, logger="market_storefront.server")
    async with storefront(_administrators(operator=(ADMIN, _UNBOUND))) as app:
        status = await _status(app, ADMIN)
        refusal = await _refused(app, _UNBOUND)

    assert _inactive(status) == [_entry("operator", _UNBOUND, "never_bound")]
    assert refusal == 403
    (warning,) = [
        record.getMessage()
        for record in caplog.records
        if record.name == "market_storefront.server" and "is not an active principal" in record.getMessage()
    ]
    assert _UNBOUND.identity.identifier in warning
    assert "'operator'" in warning
    assert "never_bound" in warning


async def test_a_rotated_out_principal_left_in_configuration_is_reported_not_active(storefront):
    """Spec scenario "A rotated-out principal is left in configuration": a rotation
    with no overlap retires the old principal at once."""
    async with storefront(_administrators(operator=(ADMIN,))) as app:
        await _rotate_operator(
            app,
            nonce="rotate-operator-1",
            overlap_seconds=0,
            expires_at=int(injected_time.now()) + 300,
        )

    async with storefront(
        _administrators(operator=(_OPERATOR, ADMIN)), pausing=_OPERATOR
    ) as app:
        status = await _status(app, _OPERATOR)
        refusal = await _refused(app, ADMIN)

    assert _inactive(status) == [_entry("operator", ADMIN, "not_active")]
    assert refusal == 403


async def test_an_administrator_removed_from_configuration_is_refused_at_once(storefront):
    """Spec scenario "An administrator is removed"."""
    async with storefront(_administrators(operator=(ADMIN,), first=(_OPERATOR,))) as app:
        await _status(app, _OPERATOR)

    async with storefront(_administrators(operator=(ADMIN,))) as app:
        refusal = await _refused(app, _OPERATOR)
        status = await _status(app, ADMIN)

    assert refusal == 403
    assert _inactive(status) == []


async def test_an_administrator_begins_rotation_and_both_principals_are_admitted_in_overlap(
    storefront,
):
    """Spec scenario "Administrator or service peer begins rotation", for a VM
    administrator through its rotation route."""
    now = int(injected_time.now())
    async with storefront(_administrators(operator=(ADMIN,))) as app:
        rotated = await _rotate_operator(
            app, nonce="rotate-operator-1", overlap_seconds=600, expires_at=now + 300
        )
        during = [await _status(app, signer) for signer in (ADMIN, _OPERATOR)]

    assert (rotated.authority, rotated.subject, rotated.role) == (
        ADMINISTRATOR_AUTHORITY,
        "operator",
        "admin",
    )
    assert identity_of(rotated.primary) == _OPERATOR.identity
    assert {
        binding.principal.identifier: binding.status for binding in rotated.bindings
    } == {ADMIN.identity.identifier: "overlap", _OPERATOR.identity.identifier: "primary"}
    # Both principals were admitted during the overlap, and the one configuration
    # names, the old, is still active, so none is reported.
    assert [_inactive(status) for status in during] == [[], []]


async def test_a_retirement_naming_another_rotation_is_refused_and_changes_nothing(storefront):
    """Spec scenario "Retirement names another rotation"."""
    now = int(injected_time.now())
    async with storefront(_administrators(operator=(ADMIN,))) as app:
        await _rotate_operator(
            app, nonce="rotate-operator-1", overlap_seconds=600, expires_at=now + 300
        )
        another = sign_rotation(
            current_signer=ADMIN,
            replacement_signer=_OPERATOR,
            intent=RotationIntent(
                authority=ADMINISTRATOR_AUTHORITY,
                subject="operator",
                nonce="rotate-operator-unapplied",
                current=ADMIN.identity,
                replacement=_OPERATOR.identity,
                overlap_seconds=600,
                expires_at=now + 300,
            ),
        )
        async with _admin(app, _OPERATOR) as replacement:
            with pytest.raises(RefusalError) as refused:
                await retire(replacement, another)
            status = await replacement.get_identity_status(
                authority=ADMINISTRATOR_AUTHORITY, subject="operator"
            )

    assert refused.value.status == 409
    assert {binding.principal.identifier: binding.status for binding in status.bindings} == {
        ADMIN.identity.identifier: "overlap",
        _OPERATOR.identity.identifier: "primary",
    }


async def test_startup_configuration_stale_during_a_rotation_refuses_startup(storefront):
    """Spec scenario "Startup configuration is stale during rotation", for a VM
    administrator: configuration that omits the active overlap principal, or names
    only the old primary, fails closed rather than overwriting durable state."""
    now = int(injected_time.now())
    async with storefront(_administrators(operator=(ADMIN,))) as app:
        await _rotate_operator(
            app, nonce="rotate-operator-1", overlap_seconds=600, expires_at=now + 300
        )

    for stale in ((ADMIN,), (_OPERATOR,)):
        with pytest.raises(Exception, match="does not cover durable active identities"):
            async with storefront(_administrators(operator=stale), pausing=_OPERATOR):
                pass

    async with storefront(
        _administrators(operator=(_OPERATOR, ADMIN)), pausing=_OPERATOR
    ) as app:
        covered = await _status(app, ADMIN)

    assert _inactive(covered) == []
