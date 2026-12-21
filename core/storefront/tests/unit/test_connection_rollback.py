"""The guarded rollback of an operation's overlay write, on real files: an unchanged
overlay restored with no other backup, a created file removed, a write that never
replaced the overlay ending with its backup discarded, and an edited overlay
refused with its backup kept."""

from __future__ import annotations

import stat
import tomllib
from pathlib import Path

import pytest

from connection_layers import install, storefront_resolver, write_defaults
from core_storefront.connection.rollback import RollbackConflict, roll_back_overlay
from core_storefront.connection.settings import ConnectionValues

CONNECTION = "sc_01JF8Q2W7KEXAMPLE"
REGISTRY = "https://registry.example.test"
SENTINEL = "sk_sentinel_never_printed"
ORIGINAL = b"# The operator's overlay.\n[Wallet]\nprivate_key = \"0x01\"  # dev only\n"


@pytest.fixture
def layout(tmp_path: Path) -> dict[str, Path]:
    secrets = tmp_path / "secrets"
    secrets.mkdir(mode=0o700)
    public = tmp_path / "storefront.toml"
    public.write_text('agent_id = "operator"\n', encoding="utf-8")
    return {
        "overlay": secrets / "storefront.secrets.toml",
        "public": public,
        "defaults": write_defaults(tmp_path),
    }


def _install(layout):
    values = ConnectionValues(
        connection=CONNECTION, case="introductions", registry_keys={REGISTRY: f"rk_{SENTINEL}"}
    )
    written = install(
        layout["overlay"],
        values,
        public=tomllib.loads(layout["public"].read_text()),
        resolve=storefront_resolver(defaults=layout["defaults"], public=layout["public"]),
    )
    return written, tuple(setting.setting for setting in values.settings())


def _roll_back(layout, written, settings):
    return roll_back_overlay(
        layout["overlay"],
        written_sha256=written.written_sha256,
        created=written.created,
        backup=written.backup,
        settings=settings,
    )


def test_an_unchanged_overlay_is_restored_from_its_backup_and_no_other_backup_written(
    layout,
) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(ORIGINAL)
    overlay.chmod(0o640)
    written, settings = _install(layout)

    rolled = _roll_back(layout, written, settings)

    assert rolled.outcome == "restored"
    assert overlay.read_bytes() == ORIGINAL
    # The installation wrote the overlay owner-only, and the restore keeps that.
    assert stat.S_IMODE(overlay.stat().st_mode) == 0o600
    # The operation's backup is gone with the operation, and no other was written.
    assert sorted(path.name for path in overlay.parent.iterdir()) == [overlay.name]


def test_a_created_overlay_is_removed(layout) -> None:
    written, settings = _install(layout)
    assert written.created

    rolled = _roll_back(layout, written, settings)

    assert rolled.outcome == "removed"
    assert list(layout["overlay"].parent.iterdir()) == []


def test_an_edited_overlay_is_left_as_the_seller_left_it_and_its_backup_kept(layout) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(ORIGINAL)
    written, settings = _install(layout)
    edited = overlay.read_bytes() + b"\n[Edited]\nby = 'the seller'\n"
    overlay.write_bytes(edited)

    with pytest.raises(RollbackConflict) as conflict:
        _roll_back(layout, written, settings)

    message = str(conflict.value)
    assert str(overlay) in message and str(written.backup) in message
    assert f'registry.auth."{REGISTRY}"' in message
    assert SENTINEL not in message
    assert overlay.read_bytes() == edited
    assert written.backup is not None and written.backup.read_bytes() == ORIGINAL


def test_an_edited_created_overlay_is_kept(layout) -> None:
    overlay = layout["overlay"]
    written, settings = _install(layout)
    edited = overlay.read_bytes() + b"\n[Edited]\nby = 'the seller'\n"
    overlay.write_bytes(edited)

    with pytest.raises(RollbackConflict) as conflict:
        _roll_back(layout, written, settings)

    assert conflict.value.backup is None
    assert overlay.read_bytes() == edited


def test_a_removed_overlay_is_a_conflict_with_its_backup_kept(layout) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(ORIGINAL)
    written, settings = _install(layout)
    overlay.unlink()

    with pytest.raises(RollbackConflict) as conflict:
        _roll_back(layout, written, settings)

    assert "no longer exists" in str(conflict.value)
    assert written.backup is not None and written.backup.read_bytes() == ORIGINAL


def test_a_missing_backup_is_a_conflict_with_the_overlay_left(layout) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(ORIGINAL)
    written, settings = _install(layout)
    installed = overlay.read_bytes()
    assert written.backup is not None
    written.backup.unlink()

    with pytest.raises(RollbackConflict) as conflict:
        _roll_back(layout, written, settings)

    assert "its backup no longer exists" in str(conflict.value)
    assert f"its backup {written.backup} is missing" in str(conflict.value)
    assert overlay.read_bytes() == installed


def test_an_overlay_never_replaced_has_its_backup_discarded_and_nothing_else(layout) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(ORIGINAL)
    written, settings = _install(layout)
    # As if the operation had stopped after its backup and before its write.
    overlay.write_bytes(ORIGINAL)

    rolled = _roll_back(layout, written, settings)

    assert rolled.outcome == "not_written"
    assert overlay.read_bytes() == ORIGINAL
    assert sorted(path.name for path in overlay.parent.iterdir()) == [overlay.name]
