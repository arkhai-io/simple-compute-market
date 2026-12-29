"""The programs the tool runs: fetching one its pins name, refused unless its sha256 is the
pinned one, and running it. What is fetched is kept in the user's cache."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import io
import os
import platform
import subprocess
import tarfile
import tempfile
import tomllib
import urllib.request
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, TypeVar

from openapi_build.errors import Refused

PINS = Path(__file__).resolve().with_name("pins")
DOWNLOAD_TIMEOUT_SECONDS = 120
_SYSTEMS = {"Linux": "linux", "Darwin": "darwin"}
_MACHINES = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}

#: Downloads a URL and returns its bytes.
Fetch = Callable[[str], bytes]


class Run(Protocol):
    """Runs a command in a directory and returns what it printed; with `environment`, in
    that environment alone."""

    def __call__(self, command: Sequence[str], directory: Path,
                 environment: Mapping[str, str] | None = None) -> str: ...


class InstallError(Refused):
    """A pinned artifact could not be installed, or is not."""


class ProgramMissing(Refused):
    """A program the machine supplies is not on its PATH."""


class ProgramFailed(Refused):
    """A program that ran and failed, with what it printed."""


@dataclass(frozen=True)
class Artifact:
    """A pinned artifact: where it is downloaded from, and the sha256 it must have."""

    url: str
    sha256: str


A = TypeVar("A", bound=Artifact)


def cache_folder() -> Path:
    """The user's cache of what the tool downloads and generates. Each entry is named by
    its content, so every checkout and repository shares it."""

    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "openapi-build"


@contextlib.contextmanager
def alone(cache: Path) -> Iterator[None]:
    """Hold the lock of a folder of the cache, which the system releases should this
    process die."""

    cache.mkdir(parents=True, exist_ok=True)
    with open(cache / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def read_pins(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text("utf-8"))


def platform_name(system: str | None = None, machine: str | None = None) -> str:
    """The running platform as the pins name it, such as `linux_x64`."""

    system, machine = system or platform.system(), (machine or platform.machine()).lower()
    return f"{_SYSTEMS.get(system, system.lower())}_{_MACHINES.get(machine, machine)}"


def for_platform(program: str, archives: Mapping[str, A], name: str) -> A:
    """The archive of `program` for the platform `name`."""

    if name not in archives:
        raise InstallError(f"no {program} is pinned for {name}; one is for {', '.join(sorted(archives))}")
    return archives[name]


def download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
        content: bytes = response.read()
    return content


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


def unpack(archive: bytes, into: Path) -> None:
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        tar.extractall(into, filter="data")


def run(command: Sequence[str], directory: Path, environment: Mapping[str, str] | None = None) -> str:
    program = Path(command[0]).name
    try:
        done = subprocess.run(
            command, cwd=directory, env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    except FileNotFoundError:
        raise ProgramMissing(f"{program} is not on PATH, and this command runs it") from None
    if done.returncode != 0:
        raise ProgramFailed(f"{program} failed with exit {done.returncode}:\n{done.stdout}")
    return done.stdout
