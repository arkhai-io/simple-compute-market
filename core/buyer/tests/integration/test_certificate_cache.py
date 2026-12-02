"""The certificate cache over a real file: owner-only, never read through a link
or when others may read it."""

from __future__ import annotations

import stat
from pathlib import Path

from core_buyer.account_certificates import CertificateCache


def test_the_cache_is_written_owner_only_in_an_owner_only_directory(tmp_path: Path) -> None:
    cache = CertificateCache(tmp_path / "state" / "certificates" / "profile.jwt")
    cache.store("a.b.c")
    cache.store("d.e.f")
    assert cache.load() == "d.e.f"
    assert stat.S_IMODE(cache.path.stat().st_mode) == 0o600
    assert stat.S_IMODE(cache.path.parent.stat().st_mode) == 0o700


def test_a_cache_others_can_read_or_a_link_is_not_read(tmp_path: Path) -> None:
    cache = CertificateCache(tmp_path / "profile.jwt")
    assert cache.load() is None
    cache.path.write_text("a.b.c")
    cache.path.chmod(0o644)
    assert cache.load() is None
    cache.path.unlink()
    target = tmp_path / "target"
    target.write_text("a.b.c")
    target.chmod(0o600)
    cache.path.symlink_to(target)
    assert cache.load() is None
