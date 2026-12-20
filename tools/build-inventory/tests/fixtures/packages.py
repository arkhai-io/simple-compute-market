"""Chart packages the tests write as gzipped tar archives, with no Helm."""

from __future__ import annotations

import io
import tarfile
from pathlib import Path

CHART_FILES = [("chart/Chart.yaml", b"apiVersion: v2\nname: chart\nversion: 0.1.0\n"),
               ("chart/values.yaml", b"image: {}\n")]


def archive(path: Path, files: list[tuple[str, bytes]], mtime: int = 0, uid: int = 0,
            mode: int = 0o644) -> Path:
    """A gzipped tar archive of `files`, under a `chart` directory entry, every
    member carrying `mtime`, `uid` and `mode`."""
    with tarfile.open(path, "w:gz") as tar:
        directory = tarfile.TarInfo("chart")
        directory.type, directory.mtime = tarfile.DIRTYPE, mtime
        tar.addfile(directory)
        for name, data in files:
            info = tarfile.TarInfo(name)
            info.size, info.mtime, info.uid, info.mode = len(data), mtime, uid, mode
            tar.addfile(info, io.BytesIO(data))
    return path


def nothing_ignored(_paths: list[str]) -> set[str]:
    """The `ignored` answer where what the repository ignores is not under test."""
    return set()
