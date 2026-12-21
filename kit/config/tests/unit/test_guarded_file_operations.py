"""The atomic replacement's backup choices and the guarded removal, on real files."""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

import pytest
from market_config import (
    GuardedRemoval,
    StaleConfigurationError,
    atomic_write_with_backup,
    guarded_remove,
)

ORIGINAL = b'[registry.auth]\n"https://registry.example" = "rk_original"\n'
CANDIDATE = b'[registry.auth]\n"https://registry.example" = "rk_candidate"\n'


def _overlay(tmp_path: Path, content: bytes = ORIGINAL, mode: int = 0o600) -> Path:
    path = tmp_path / "storefront.secrets.toml"
    path.write_bytes(content)
    path.chmod(mode)
    return path


def _replace(path: Path, **backup: object) -> Path | None:
    return atomic_write_with_backup(
        path,
        original=path.read_bytes(),
        candidate=CANDIDATE,
        original_stat=path.lstat(),
        **backup,  # type: ignore[arg-type]
    )


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def test_a_caller_chosen_backup_is_written_exclusively_and_owner_only(tmp_path: Path) -> None:
    path = _overlay(tmp_path, mode=0o640)
    chosen = tmp_path / "storefront.secrets.toml.sc_01.bak"

    backup = _replace(path, backup_path=chosen)

    assert backup == chosen
    assert chosen.read_bytes() == ORIGINAL
    assert stat.S_IMODE(chosen.stat().st_mode) == 0o600
    assert path.read_bytes() == CANDIDATE
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not path.with_name("storefront.secrets.toml.bak").exists()
    assert sorted(item.name for item in tmp_path.iterdir()) == [
        "storefront.secrets.toml",
        "storefront.secrets.toml.sc_01.bak",
    ]


def test_an_existing_backup_at_the_chosen_path_refuses_the_replacement(tmp_path: Path) -> None:
    path = _overlay(tmp_path)
    chosen = tmp_path / "storefront.secrets.toml.sc_00.bak"
    chosen.write_bytes(b"another operation's backup")

    with pytest.raises(FileExistsError):
        _replace(path, backup_path=chosen)

    assert path.read_bytes() == ORIGINAL
    assert chosen.read_bytes() == b"another operation's backup"
    assert not any(item.suffix == ".tmp" for item in tmp_path.iterdir())


def test_the_mode_with_no_backup_writes_none(tmp_path: Path) -> None:
    path = _overlay(tmp_path)

    assert _replace(path, backup_path=None) is None

    assert path.read_bytes() == CANDIDATE
    assert [item.name for item in tmp_path.iterdir()] == ["storefront.secrets.toml"]


def test_the_default_backup_is_beside_the_file(tmp_path: Path) -> None:
    path = _overlay(tmp_path)

    backup = _replace(path)

    assert backup == path.with_name("storefront.secrets.toml.bak")
    assert backup.read_bytes() == ORIGINAL


@pytest.mark.parametrize(
    "backup",
    [{"backup_path": None}, {"backup_path": Path("chosen.bak")}],
    ids=["no-backup", "chosen-backup"],
)
def test_a_changed_original_is_refused_and_nothing_written(
    tmp_path: Path, backup: dict[str, object]
) -> None:
    path = _overlay(tmp_path)
    original = path.read_bytes()
    original_stat = path.lstat()
    if backup["backup_path"] is not None:
        backup = {"backup_path": tmp_path / "chosen.bak"}
    path.write_bytes(b"# the seller's edit\n" + ORIGINAL)

    with pytest.raises(StaleConfigurationError):
        atomic_write_with_backup(
            path,
            original=original,
            candidate=CANDIDATE,
            original_stat=original_stat,
            **backup,  # type: ignore[arg-type]
        )

    assert path.read_bytes() == b"# the seller's edit\n" + ORIGINAL
    assert [item.name for item in tmp_path.iterdir()] == ["storefront.secrets.toml"]


def test_an_unchanged_file_is_removed(tmp_path: Path) -> None:
    path = _overlay(tmp_path)

    result = guarded_remove(path, written_sha256=_digest(ORIGINAL))

    assert result == GuardedRemoval(removed=True)
    assert list(tmp_path.iterdir()) == []


def test_an_edit_landing_before_the_rename_is_refused_with_the_file_in_place(
    tmp_path: Path,
) -> None:
    path = _overlay(tmp_path)
    path.write_bytes(ORIGINAL + b"# the seller's edit\n")

    result = guarded_remove(path, written_sha256=_digest(ORIGINAL))

    assert result == GuardedRemoval(removed=False, kept_at=path)
    assert path.read_bytes() == ORIGINAL + b"# the seller's edit\n"
    assert [item.name for item in tmp_path.iterdir()] == ["storefront.secrets.toml"]


def test_a_new_file_at_the_path_after_the_rename_is_untouched_and_the_copy_kept(
    tmp_path: Path,
) -> None:
    path = _overlay(tmp_path)

    def rename_then_edit(source: Path, destination: Path) -> None:
        os.rename(source, destination)
        # The seller's editor wrote the renamed file, then saved a new one.
        destination.write_bytes(ORIGINAL + b"# edited in the renamed file\n")
        path.write_bytes(b"# a new file the seller saved\n")

    result = guarded_remove(path, written_sha256=_digest(ORIGINAL), rename=rename_then_edit)

    assert result.removed is False
    assert result.kept_at is not None and result.kept_at != path
    assert result.kept_at.parent.parent == tmp_path
    assert result.kept_at.read_bytes() == ORIGINAL + b"# edited in the renamed file\n"
    assert path.read_bytes() == b"# a new file the seller saved\n"


def test_a_symlink_at_the_path_is_linked_back_not_followed(tmp_path: Path) -> None:
    target = tmp_path / "elsewhere.toml"
    target.write_bytes(ORIGINAL)
    path = tmp_path / "storefront.secrets.toml"
    path.symlink_to(target)

    result = guarded_remove(path, written_sha256=_digest(ORIGINAL))

    assert result == GuardedRemoval(removed=False, kept_at=path)
    assert path.is_symlink() and path.read_bytes() == ORIGINAL
    assert sorted(item.name for item in tmp_path.iterdir()) == [
        "elsewhere.toml",
        "storefront.secrets.toml",
    ]


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file whatever its mode")
def test_a_file_that_cannot_be_read_is_put_back_and_the_error_raised(tmp_path: Path) -> None:
    path = _overlay(tmp_path, mode=0o000)

    with pytest.raises(PermissionError):
        guarded_remove(path, written_sha256=_digest(ORIGINAL))

    path.chmod(0o600)
    assert path.read_bytes() == ORIGINAL
    assert [item.name for item in tmp_path.iterdir()] == ["storefront.secrets.toml"]


def test_a_missing_file_raises_and_leaves_nothing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        guarded_remove(tmp_path / "storefront.secrets.toml", written_sha256=_digest(ORIGINAL))

    assert list(tmp_path.iterdir()) == []
