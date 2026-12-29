"""Fetching a pinned release artifact: the running platform's name in the pins, a download
refused unless its sha256 is the pinned one, and an archive kept in the user's cache."""

from __future__ import annotations

import hashlib
import os
import platform
import tempfile
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

DOWNLOAD_TIMEOUT_SECONDS = 120
_SYSTEMS = {"Linux": "linux", "Darwin": "darwin"}
_MACHINES = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}

# Downloads a URL and returns its bytes.
Fetch = Callable[[str], bytes]


class InstallError(Exception):
    """A pinned artifact could not be installed, or is not."""


@dataclass(frozen=True)
class Artifact:
    """A pinned artifact: where it is downloaded from, and the sha256 it must have."""

    url: str
    sha256: str


def platform_name(system: str | None = None, machine: str | None = None) -> str:
    """The running platform as the pins name it, such as `linux_x64`."""

    system, machine = system or platform.system(), (machine or platform.machine()).lower()
    return f"{_SYSTEMS.get(system, system.lower())}_{_MACHINES.get(machine, machine)}"


def download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
        return response.read()


def verified(url: str, sha256: str, fetch: Fetch) -> bytes:
    """The artifact at `url`, refused unless its sha256 is the pinned one."""

    content = fetch(url)
    digest = hashlib.sha256(content).hexdigest()
    if digest != sha256:
        raise InstallError(f"{url} has sha256 {digest}, not the pinned {sha256}; nothing was installed")
    return content


def kept_archive(pin: Artifact, cache: Path, fetch: Fetch) -> bytes:
    """The pinned archive, from `cache` once a run has downloaded it, verified each time."""

    kept = cache / pin.sha256
    if not kept.is_file():
        content = verified(pin.url, pin.sha256, fetch)
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as partial:
            partial.write(content)
        os.replace(partial.name, kept)
    return verified(str(kept), pin.sha256, lambda path: Path(path).read_bytes())
