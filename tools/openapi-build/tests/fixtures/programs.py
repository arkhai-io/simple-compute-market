"""The programs an external-process test runs. A test whose program the machine has not got
skips, except under `API_GENERATORS_REQUIRED=1`: the generator is then installed from its
pins, and a machine without Node, or that cannot download the others, fails."""

from __future__ import annotations

import http.client
import io
import os
import shutil
import tarfile
from collections.abc import Callable
from pathlib import Path

import pytest

from openapi_build import openapi_generator
from openapi_build.compare import unpack_oasdiff
from openapi_build.programs import InstallError
from openapi_build.typescript import unpack_compiler

REQUIRED = os.environ.get("API_GENERATORS_REQUIRED") == "1"


def need_openapi_generator() -> None:
    if REQUIRED:
        openapi_generator.pinned()
        return
    try:
        openapi_generator.installed()
    except InstallError as exc:
        pytest.skip(str(exc))


def need_node() -> None:
    if shutil.which("node") is None:
        if REQUIRED:
            pytest.fail("API_GENERATORS_REQUIRED=1, and node is not on PATH")
        pytest.skip("node is not on PATH")


def _downloaded(program: str, unpack: Callable[[Path], Path], into: Path) -> Path:
    try:
        return unpack(into)
    except (OSError, http.client.HTTPException) as exc:
        if REQUIRED:
            raise
        pytest.skip(f"{program} could not be downloaded: {exc}")


def need_oasdiff(into: Path) -> Path:
    """The pinned oasdiff's program, downloaded where no run has yet."""

    return _downloaded("oasdiff", unpack_oasdiff, into)


def need_typescript(into: Path) -> Path:
    """The pinned compiler, downloaded where no run has yet."""

    return _downloaded("TypeScript", unpack_compiler, into)


def archive(name: str, content: bytes) -> bytes:
    """A gzipped tar archive of one executable file."""

    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        info = tarfile.TarInfo(name)
        info.size, info.mode = len(content), 0o755
        tar.addfile(info, io.BytesIO(content))
    return buffer.getvalue()
