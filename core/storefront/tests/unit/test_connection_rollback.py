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
from core_storefront.connection.overlay import OverlayError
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
        original_sha256=written.original_sha256,
    )


def _stopped_removal(overlay: Path) -> None:
    """A removal of the created ``overlay`` stopped between moving it into its
    private holding directory and judging it."""
    holding = overlay.parent / f".{overlay.name}.abc123.removing"
    holding.mkdir(mode=0o700)
    overlay.rename(holding / overlay.name)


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


def test_a_removed_overlay_with_a_changed_backup_claims_nothing_of_it(layout) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(ORIGINAL)
    written, settings = _install(layout)
    written.backup.write_bytes(b"changed")
    overlay.unlink()

    with pytest.raises(RollbackConflict) as conflict:
        _roll_back(layout, written, settings)

    message = str(conflict.value)
    assert "no longer exists" in message
    assert "does not hold the original bytes" in message
    assert "which its backup holds" not in message
    assert "without printing its contents" in message
    assert written.backup.read_bytes() == b"changed"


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


def _listing(overlay: Path) -> list[str]:
    return sorted(path.name for path in overlay.parent.iterdir())


def test_a_created_overlay_already_gone_is_removed_however_often_run(layout) -> None:
    written, settings = _install(layout)

    assert _roll_back(layout, written, settings).outcome == "removed"
    assert _roll_back(layout, written, settings).outcome == "removed"
    assert _listing(layout["overlay"]) == []


def test_a_removal_stopped_part_way_is_finished(layout) -> None:
    written, settings = _install(layout)
    _stopped_removal(layout["overlay"])

    assert _roll_back(layout, written, settings).outcome == "removed"
    assert _listing(layout["overlay"]) == []


def test_an_edit_held_by_a_stopped_removal_is_put_back_and_kept(layout) -> None:
    overlay = layout["overlay"]
    written, settings = _install(layout)
    edited = overlay.read_bytes() + b"\n[Edited]\nby = 'the seller'\n"
    overlay.write_bytes(edited)
    _stopped_removal(overlay)

    with pytest.raises(RollbackConflict) as conflict:
        _roll_back(layout, written, settings)

    assert conflict.value.kept_at == overlay
    assert overlay.read_bytes() == edited
    assert _listing(overlay) == [overlay.name]


def test_a_created_overlay_conflict_is_resolved_by_deleting_it(layout) -> None:
    overlay = layout["overlay"]
    written, settings = _install(layout)
    overlay.write_bytes(overlay.read_bytes() + b"# edited\n")

    with pytest.raises(RollbackConflict) as conflict:
        _roll_back(layout, written, settings)
    assert "delete the file at that path" in str(conflict.value)
    overlay.unlink()

    assert _roll_back(layout, written, settings).outcome == "removed"


@pytest.mark.parametrize("backup_kept", [True, False], ids=["backup kept", "backup gone"])
def test_a_conflict_is_resolved_by_putting_back_the_original_bytes(layout, backup_kept) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(ORIGINAL)
    written, settings = _install(layout)
    overlay.write_bytes(overlay.read_bytes() + b"# edited\n")

    with pytest.raises(RollbackConflict) as conflict:
        _roll_back(layout, written, settings)
    assert "put back the overlay's original bytes" in str(conflict.value)
    overlay.write_bytes(ORIGINAL)
    assert written.backup is not None
    if not backup_kept:
        written.backup.unlink()

    rolled = _roll_back(layout, written, settings)

    assert rolled.outcome == ("not_written" if backup_kept else "restored")
    assert overlay.read_bytes() == ORIGINAL
    assert _listing(overlay) == [overlay.name]


CHANGED_BACKUP = b"# the seller's own\n"


@pytest.mark.parametrize("overlay_bytes", ["written", "original"])
def test_a_changed_backup_is_neither_restored_from_nor_removed(layout, overlay_bytes) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(ORIGINAL)
    written, settings = _install(layout)
    assert written.backup is not None
    written.backup.write_bytes(CHANGED_BACKUP)
    if overlay_bytes == "original":
        overlay.write_bytes(ORIGINAL)
    before = overlay.read_bytes()

    with pytest.raises(RollbackConflict) as conflict:
        _roll_back(layout, written, settings)

    message = str(conflict.value)
    assert "does not hold the original bytes" in message
    assert "without printing its contents" in message
    assert "which its backup holds" not in message
    assert ("put back the overlay's original bytes" in message) == (overlay_bytes == "written")
    assert "the seller's own" not in message and SENTINEL not in message
    assert overlay.read_bytes() == before
    assert written.backup.read_bytes() == CHANGED_BACKUP


def test_an_edited_overlay_and_backup_holding_the_same_bytes_are_left(layout) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(ORIGINAL)
    written, settings = _install(layout)
    assert written.backup is not None
    written.backup.write_bytes(CHANGED_BACKUP)
    overlay.write_bytes(CHANGED_BACKUP)

    with pytest.raises(RollbackConflict):
        _roll_back(layout, written, settings)

    assert overlay.read_bytes() == CHANGED_BACKUP
    assert written.backup.read_bytes() == CHANGED_BACKUP


def test_a_changed_backup_moved_away_lets_the_rollback_finish(layout, tmp_path) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(ORIGINAL)
    written, settings = _install(layout)
    assert written.backup is not None
    written.backup.write_bytes(CHANGED_BACKUP)
    overlay.write_bytes(ORIGINAL)
    with pytest.raises(RollbackConflict):
        _roll_back(layout, written, settings)
    # The backup still marks the operation open, so no other can start.
    with pytest.raises(OverlayError):
        _install(layout)

    written.backup.rename(tmp_path / "moved-aside")

    assert _roll_back(layout, written, settings).outcome == "restored"
    assert _listing(overlay) == [overlay.name]
    assert _install(layout)[0].backup is not None


def test_a_held_edit_beside_a_file_at_the_path_is_reported_before_success(layout) -> None:
    overlay = layout["overlay"]
    written, settings = _install(layout)
    installed = overlay.read_bytes()
    edited = installed + b"\n[Edited]\nby = 'the seller'\n"
    overlay.write_bytes(edited)
    _stopped_removal(overlay)
    overlay.write_bytes(installed)

    with pytest.raises(RollbackConflict) as conflict:
        _roll_back(layout, written, settings)

    held = conflict.value.kept_at
    assert held is not None and held != overlay
    assert str(held) in str(conflict.value)
    assert held.read_bytes() == edited
    assert overlay.read_bytes() == installed

    held.unlink()
    held.parent.rmdir()
    assert _roll_back(layout, written, settings).outcome == "removed"
    assert _listing(overlay) == []


@pytest.mark.parametrize("at_path", ["written", "other"])
def test_a_held_written_copy_is_deleted_whatever_is_at_the_path(layout, at_path) -> None:
    overlay = layout["overlay"]
    written, settings = _install(layout)
    installed = overlay.read_bytes()
    _stopped_removal(overlay)
    other = b"# another file\n"
    overlay.write_bytes(installed if at_path == "written" else other)

    if at_path == "written":
        assert _roll_back(layout, written, settings).outcome == "removed"
        assert _listing(overlay) == []
    else:
        with pytest.raises(RollbackConflict):
            _roll_back(layout, written, settings)
        assert _listing(overlay) == [overlay.name]
        assert overlay.read_bytes() == other


def test_a_completed_restore_run_again_stays_restored(layout) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(ORIGINAL)
    written, settings = _install(layout)

    assert _roll_back(layout, written, settings).outcome == "restored"
    assert _roll_back(layout, written, settings).outcome == "restored"
    assert overlay.read_bytes() == ORIGINAL
