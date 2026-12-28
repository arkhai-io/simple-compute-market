#!/usr/bin/env python3
"""Install the OpenAPI Generator and Java runtime the repository pins, verified first.

`scripts/openapi-generator-pins.toml` names the generator's jar and, for each platform,
the archive of the Java runtime it runs on, each with its sha256. This script downloads
both, refuses either unless its sha256 is the pinned one, and only then unpacks the
runtime. It installs under the user's cache, in a directory named by the two digests, so
another pin never meets an earlier install. It does nothing when a verified install is
present.

Usage: `make install-openapi-generator`.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import io
import os
import shutil
import sys
import tarfile
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

from pinned_artifacts import Fetch, InstallError, download, platform_name, verified

PINS_PATH = Path(__file__).resolve().with_name("openapi-generator-pins.toml")
INSTALL_COMMAND = "make install-openapi-generator"
JAR_FILE = "openapi-generator-cli.jar"
RUNTIME_DIRECTORY = "java"
#: What the unpacked runtime held when it was installed, so a damaged one is found.
RUNTIME_DIGEST_FILE = "java.sha256"


@dataclass(frozen=True)
class Artifact:
    url: str
    sha256: str


@dataclass(frozen=True)
class Runtime(Artifact):
    java: str


@dataclass(frozen=True)
class Pins:
    generator_version: str
    generator: Artifact
    java_version: str
    runtimes: dict[str, Runtime]


@dataclass(frozen=True)
class Installed:
    java: Path
    jar: Path


def read_pins(path: Path = PINS_PATH) -> Pins:
    data = tomllib.loads(path.read_text("utf-8"))
    generator, java = data["generator"], data["java"]
    return Pins(generator["version"], Artifact(generator["url"], generator["sha256"]), java["version"],
                {name: Runtime(entry["url"], entry["sha256"], entry["java"])
                 for name, entry in java["archives"].items()})


def default_cache() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "simple-compute-market" / "openapi-generator"


def _runtime(pins: Pins, name: str) -> Runtime:
    if name not in pins.runtimes:
        raise InstallError(f"scripts/openapi-generator-pins.toml pins no Java runtime for {name}; it pins "
                           f"{', '.join(sorted(pins.runtimes))}")
    return pins.runtimes[name]


def _directory(cache: Path, pins: Pins, runtime: Runtime) -> Path:
    return cache / f"{pins.generator.sha256[:16]}-{runtime.sha256[:16]}"


def _tree_digest(directory: Path) -> str:
    """The sha256 of every file and link beneath `directory`, by path."""

    digest = hashlib.sha256()
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            content = os.readlink(path).encode()
        elif path.is_file():
            content = hashlib.sha256(path.read_bytes()).digest()
        else:
            continue
        digest.update(path.relative_to(directory).as_posix().encode() + b"\0" + content + b"\0")
    return digest.hexdigest()


def installed(*, pins: Pins | None = None, cache: Path | None = None, platform_: str | None = None) -> Installed:
    """The verified install, refused as `InstallError` when it is absent or altered.

    Generation finds the tools through it; it fetches nothing."""

    pins, cache = pins or read_pins(), cache or default_cache()
    runtime = _runtime(pins, platform_ or platform_name())
    directory = _directory(cache, pins, runtime)
    jar, tree, record = directory / JAR_FILE, directory / RUNTIME_DIRECTORY, directory / RUNTIME_DIGEST_FILE
    if not directory.is_dir():
        raise InstallError(f"OpenAPI Generator {pins.generator_version} is not installed; run `{INSTALL_COMMAND}`")
    if (not jar.is_file() or hashlib.sha256(jar.read_bytes()).hexdigest() != pins.generator.sha256
            or not record.is_file() or record.read_text("utf-8").strip() != _tree_digest(tree)):
        raise InstallError(f"the install in {directory} is not what was installed there; run `{INSTALL_COMMAND}`")
    return Installed(tree / runtime.java, jar)


def install(*, pins: Pins | None = None, cache: Path | None = None, fetch: Fetch = download,
            platform_: str | None = None) -> Installed:
    """Download, verify and install both pinned artifacts, replacing an altered install."""

    pins, cache, platform_ = pins or read_pins(), cache or default_cache(), platform_ or platform_name()
    runtime = _runtime(pins, platform_)
    jar = verified(pins.generator.url, pins.generator.sha256, fetch)
    archive = verified(runtime.url, runtime.sha256, fetch)
    cache.mkdir(parents=True, exist_ok=True)
    # Built beside its final place and renamed into it, so an interrupted install
    # never leaves a partial one where generation would run it.
    partial = Path(tempfile.mkdtemp(dir=cache, prefix=".partial-"))
    try:
        (partial / JAR_FILE).write_bytes(jar)
        tree = partial / RUNTIME_DIRECTORY
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            tar.extractall(tree, filter="data")
        if not (tree / runtime.java).is_file():
            raise InstallError(f"{runtime.url} holds no {runtime.java}")
        (partial / RUNTIME_DIGEST_FILE).write_text(_tree_digest(tree) + "\n", encoding="utf-8")
        target = _directory(cache, pins, runtime)
        if target.exists():
            shutil.rmtree(target)
        os.replace(partial, target)
    finally:
        shutil.rmtree(partial, ignore_errors=True)
    return installed(pins=pins, cache=cache, platform_=platform_)


def main(argv: list[str] | None = None, *, fetch: Fetch = download) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.parse_args(argv)
    pins = read_pins()
    release = f"OpenAPI Generator {pins.generator_version} on Java {pins.java_version}"
    try:
        found = installed(pins=pins)
    except InstallError:
        found = None
    if found is not None:
        print(f"OK: {release} is already installed.")
        return 0
    try:
        found = install(pins=pins, fetch=fetch)
    except (InstallError, OSError, http.client.HTTPException, tarfile.TarError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"OK: installed {release} at {found.jar.parent}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
