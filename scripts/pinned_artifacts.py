"""Fetching a pinned release artifact: the running platform's name in the pins, and a
download refused unless its sha256 is the pinned one."""

from __future__ import annotations

import hashlib
import platform
import urllib.request
from collections.abc import Callable

DOWNLOAD_TIMEOUT_SECONDS = 120
_SYSTEMS = {"Linux": "linux", "Darwin": "darwin"}
_MACHINES = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}

# Downloads a URL and returns its bytes.
Fetch = Callable[[str], bytes]


class InstallError(Exception):
    """A pinned artifact could not be installed, or is not."""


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
