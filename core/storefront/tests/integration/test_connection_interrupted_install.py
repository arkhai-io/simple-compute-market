"""An installation interrupted around its overlay write and resumed.

Library integration: the installation's preparation, the state record, the write,
the resumption's rules and the rollback composed on real files, the candidate
resolved through Dynaconf's explicit layers. The write recorded ahead is found by
its digest within the window and rolled back past it; a write stopped after its
backup is made again within the window, its own backup refusing nothing, and past
it ends with that backup discarded and the overlay untouched.
"""

from __future__ import annotations

import os
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from connection_layers import storefront_resolver, write_defaults
from core_storefront.connection.installation import install_prepared, prepare_installation
from core_storefront.connection.overlay import backup_path, overlay_sha256
from core_storefront.connection.resume import (
    REDEMPTION_WINDOW,
    Installed,
    Lapse,
    Resend,
    resume_step,
)
from core_storefront.connection.rollback import roll_back_overlay
from core_storefront.connection.settings import ConnectionValues
from core_storefront.connection.state import (
    ConnectionState,
    create_state_record,
    read_state_record,
    state_record_path,
    write_state_record,
)

CONNECTION = "sc_01JF8Q2W7KEXAMPLE"
REGISTRY = "https://registry.example.test"
WRITTEN = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
ORIGINAL = b"# The operator's overlay.\n[Wallet]\nprivate_key = \"0x01\"\n"


@pytest.fixture
def layout(tmp_path: Path) -> dict[str, Path]:
    secrets = tmp_path / "secrets"
    secrets.mkdir(mode=0o700)
    public = tmp_path / "storefront.toml"
    public.write_text('agent_id = "operator"\n', encoding="utf-8")
    overlay = secrets / "storefront.secrets.toml"
    overlay.write_bytes(ORIGINAL)
    return {"overlay": overlay, "public": public, "defaults": write_defaults(tmp_path)}


def _prepare(layout):
    values = ConnectionValues(
        connection=CONNECTION, case="paid", registry_keys={REGISTRY: "rk_issued_example"}
    )
    return prepare_installation(
        layout["overlay"],
        values,
        public=tomllib.loads(layout["public"].read_text()),
        resolve=storefront_resolver(defaults=layout["defaults"], public=layout["public"]),
    )


def _redeeming(layout) -> tuple[Path, ConnectionState]:
    record = state_record_path(layout["overlay"])
    state = (
        ConnectionState(
            service_origin="https://connect.example.test",
            environment="prod",
            case="paid",
            registries=("arkhai",),
            phase="starting",
        )
        .advanced("started", connection=CONNECTION)
        .sending(operation="token", request_id="req_1", body="{}", now=WRITTEN, phase="redeeming")
    )
    create_state_record(record, state)
    return record, state


def _resume(layout, record: Path, now: datetime):
    state = read_state_record(record)
    assert state is not None and state.overlay is not None
    backup = state.overlay.backup
    return state, resume_step(
        state,
        now=now,
        overlay_sha256=overlay_sha256(layout["overlay"]),
        backup_present=backup is not None and Path(backup).exists(),
    )


def _interrupted_after_the_write(layout) -> Path:
    record, state = _redeeming(layout)
    prepared = _prepare(layout)
    write_state_record(record, state.installing(prepared.intended.recorded()))
    install_prepared(prepared)
    return record


def test_within_the_window_a_landed_write_is_installed_without_writing_again(layout) -> None:
    record = _interrupted_after_the_write(layout)
    written = layout["overlay"].read_bytes()

    state, step = _resume(layout, record, WRITTEN + REDEMPTION_WINDOW - timedelta(seconds=1))

    assert step == Installed()
    assert state.overlay is not None
    installed = state.with_installation(state.overlay)
    assert installed.phase == "installed" and installed.issued_at == WRITTEN
    assert layout["overlay"].read_bytes() == written


def test_past_the_window_a_landed_write_is_rolled_back(layout) -> None:
    record = _interrupted_after_the_write(layout)

    state, step = _resume(layout, record, WRITTEN + REDEMPTION_WINDOW)

    assert step == Lapse(case="paid", roll_back=True)
    assert state.overlay is not None and state.overlay.backup is not None
    roll_back_overlay(
        layout["overlay"],
        written_sha256=state.overlay.written_sha256,
        created=state.overlay.created,
        backup=Path(state.overlay.backup),
        settings=(f'registry.auth."{REGISTRY}"',),
        original_sha256=state.overlay.original_sha256,
    )
    assert layout["overlay"].read_bytes() == ORIGINAL
    assert sorted(path.name for path in layout["overlay"].parent.iterdir()) == [
        "storefront.secrets.toml",
        "storefront.secrets.toml.connection.json",
    ]


def test_a_write_that_never_landed_is_made_again_its_own_backup_refusing_nothing(layout) -> None:
    record, state = _redeeming(layout)
    prepared = _prepare(layout)
    write_state_record(record, state.installing(prepared.intended.recorded()))
    # Stopped after the backup was made and before the overlay was replaced.
    own = backup_path(layout["overlay"], CONNECTION)
    own.write_bytes(ORIGINAL)

    resumed, step = _resume(layout, record, WRITTEN + timedelta(minutes=1))
    assert step == Resend(request=resumed.request)
    written = install_prepared(_prepare(layout))

    assert written.written_sha256 == prepared.intended.written_sha256
    assert overlay_sha256(layout["overlay"]) == written.written_sha256
    assert own.read_bytes() == ORIGINAL


def test_past_the_window_a_write_that_never_landed_rolls_nothing_back(layout) -> None:
    record, state = _redeeming(layout)
    prepared = _prepare(layout)
    write_state_record(record, state.installing(prepared.intended.recorded()))

    _, step = _resume(layout, record, WRITTEN + REDEMPTION_WINDOW)

    assert step == Lapse(case="paid", roll_back=False)
    assert layout["overlay"].read_bytes() == ORIGINAL


def test_past_the_window_a_write_stopped_after_its_backup_discards_it_and_nothing_else(
    layout,
) -> None:
    record, state = _redeeming(layout)
    prepared = _prepare(layout)
    write_state_record(record, state.installing(prepared.intended.recorded()))
    # Stopped after the backup was made and before the overlay was replaced.
    backup_path(layout["overlay"], CONNECTION).write_bytes(ORIGINAL)

    resumed, step = _resume(layout, record, WRITTEN + REDEMPTION_WINDOW)

    assert step == Lapse(case="paid", roll_back=True)
    assert resumed.overlay is not None and resumed.overlay.backup is not None
    rolled = roll_back_overlay(
        layout["overlay"],
        written_sha256=resumed.overlay.written_sha256,
        created=resumed.overlay.created,
        backup=Path(resumed.overlay.backup),
        settings=(f'registry.auth."{REGISTRY}"',),
        original_sha256=resumed.overlay.original_sha256,
    )
    assert rolled.outcome == "not_written"
    assert layout["overlay"].read_bytes() == ORIGINAL
    assert sorted(path.name for path in layout["overlay"].parent.iterdir()) == [
        "storefront.secrets.toml",
        "storefront.secrets.toml.connection.json",
    ]


class _Stopped(BaseException):
    """The process stopping: nothing after the point it is raised runs."""


def _roll_back_recorded(layout, record: Path):
    state = read_state_record(record)
    assert state is not None and state.overlay is not None
    backup = state.overlay.backup
    return roll_back_overlay(
        layout["overlay"],
        written_sha256=state.overlay.written_sha256,
        created=state.overlay.created,
        backup=None if backup is None else Path(backup),
        settings=(f'registry.auth."{REGISTRY}"',),
        original_sha256=state.overlay.original_sha256,
    )


def _stop(*_args, **_kwargs):
    raise _Stopped


def test_a_restore_stopped_before_its_backup_was_discarded_ends_with_it_discarded(
    layout, monkeypatch
) -> None:
    record = _interrupted_after_the_write(layout)
    with monkeypatch.context() as patched:
        patched.setattr(Path, "unlink", _stop_at_backup(backup_path(layout["overlay"], CONNECTION)))
        with pytest.raises(_Stopped):
            _roll_back_recorded(layout, record)
    assert layout["overlay"].read_bytes() == ORIGINAL

    assert _roll_back_recorded(layout, record).outcome == "not_written"
    assert layout["overlay"].read_bytes() == ORIGINAL
    assert not backup_path(layout["overlay"], CONNECTION).exists()


def _stop_at_backup(backup: Path):
    unlink = Path.unlink

    def stopping(self: Path, missing_ok: bool = False) -> None:
        if self == backup:
            raise _Stopped
        unlink(self, missing_ok=missing_ok)

    return stopping


def test_a_removal_stopped_after_its_rename_lapses_to_a_rollback_that_finishes_it(
    layout, monkeypatch
) -> None:
    layout["overlay"].unlink()
    record = _interrupted_after_the_write(layout)
    held = layout["overlay"].name
    fsync = os.fsync

    def stop_once_renamed(fd: int) -> None:
        if not layout["overlay"].exists():
            raise _Stopped
        fsync(fd)

    with monkeypatch.context() as patched:
        # The removal renames the overlay aside, then the process stops.
        patched.setattr(os, "fsync", stop_once_renamed)
        patched.setattr(os, "link", _stop)
        with pytest.raises(_Stopped):
            _roll_back_recorded(layout, record)
    assert not layout["overlay"].exists()

    _, step = _resume(layout, record, WRITTEN + REDEMPTION_WINDOW)
    assert step == Lapse(case="paid", roll_back=True)

    assert _roll_back_recorded(layout, record).outcome == "removed"
    assert sorted(path.name for path in layout["overlay"].parent.iterdir()) == [
        f"{held}.connection.json"
    ]
