"""The pinned OpenAPI Generator: its install, with the Java runtime it runs on, and its
stock templates run over a specification."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openapi_build import documents, programs
from openapi_build.programs import Artifact, Fetch, InstallError, Run

PINS_FILE = programs.PINS / "openapi-generator.toml"
JAR_FILE = "openapi-generator-cli.jar"
RUNTIME_FOLDER = "java"
#: What the unpacked runtime held when it was installed, so a damaged one is found.
RUNTIME_DIGEST_FILE = "java.sha256"
_INSTALL_COMMAND = "openapi-build install"


@dataclass(frozen=True)
class Runtime(Artifact):
    """A platform's Java runtime, and its program in the archive."""

    java: str


@dataclass(frozen=True)
class Pins:
    generator_version: str
    generator: Artifact
    java_version: str
    runtimes: Mapping[str, Runtime]

    @property
    def release(self) -> str:
        return f"OpenAPI Generator {self.generator_version} on Java {self.java_version}"


@dataclass(frozen=True)
class Installed:
    java: Path
    jar: Path


#: Where the pinned generator and its runtime are.
Tools = Callable[[], Installed]


def read_pins() -> Pins:
    pinned = programs.read_pins(PINS_FILE)
    generator, java = pinned["generator"], pinned["java"]
    return Pins(generator["version"], Artifact(generator["url"], generator["sha256"]), java["version"],
                {name: Runtime(entry["url"], entry["sha256"], entry["java"])
                 for name, entry in java["archives"].items()})


def default_cache() -> Path:
    return programs.cache_folder() / "openapi-generator"


def _folder(cache: Path, pins: Pins, runtime: Runtime) -> Path:
    # Named by the two digests, so another pin never meets an earlier install.
    return cache / f"{pins.generator.sha256[:16]}-{runtime.sha256[:16]}"


def _tree_digest(folder: Path) -> str:
    """The sha256 of every file and link beneath `folder`, by path."""

    digest = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            content = os.readlink(path).encode()
        elif path.is_file():
            content = hashlib.sha256(path.read_bytes()).digest()
        else:
            continue
        digest.update(path.relative_to(folder).as_posix().encode() + b"\0" + content + b"\0")
    return digest.hexdigest()


def installed(*, pins: Pins | None = None, cache: Path | None = None, platform: str | None = None) -> Installed:
    """The verified install, refused as `InstallError` when it is absent or altered. It
    fetches nothing."""

    pins, cache = pins or read_pins(), cache or default_cache()
    runtime = programs.for_platform("Java runtime", pins.runtimes, platform or programs.platform_name())
    folder = _folder(cache, pins, runtime)
    jar, tree, record = folder / JAR_FILE, folder / RUNTIME_FOLDER, folder / RUNTIME_DIGEST_FILE
    if not folder.is_dir():
        raise InstallError(f"OpenAPI Generator {pins.generator_version} is not installed; run `{_INSTALL_COMMAND}`")
    if (not jar.is_file() or hashlib.sha256(jar.read_bytes()).hexdigest() != pins.generator.sha256
            or not record.is_file() or record.read_text("utf-8").strip() != _tree_digest(tree)):
        raise InstallError(f"the install in {folder} is not what was installed there; run `{_INSTALL_COMMAND}`")
    return Installed(tree / runtime.java, jar)


def _install(pins: Pins, cache: Path, fetch: Fetch, runtime: Runtime) -> None:
    jar = programs.verified(pins.generator.url, pins.generator.sha256, fetch)
    archive = programs.verified(runtime.url, runtime.sha256, fetch)
    # Built beside its final place and renamed into it, so an interrupted install
    # never leaves a partial one where generation would run it.
    partial = Path(tempfile.mkdtemp(dir=cache, prefix=".partial-"))
    try:
        (partial / JAR_FILE).write_bytes(jar)
        tree = partial / RUNTIME_FOLDER
        programs.unpack(archive, tree)
        if not (tree / runtime.java).is_file():
            raise InstallError(f"{runtime.url} holds no {runtime.java}")
        (partial / RUNTIME_DIGEST_FILE).write_text(_tree_digest(tree) + "\n", encoding="utf-8")
        target = _folder(cache, pins, runtime)
        if target.exists():
            shutil.rmtree(target)
        os.replace(partial, target)
    finally:
        shutil.rmtree(partial, ignore_errors=True)


def ensure_installed(*, pins: Pins | None = None, cache: Path | None = None, fetch: Fetch = programs.download,
                     platform: str | None = None) -> tuple[Installed, bool]:
    """The verified install, and whether this call made it: one that is absent or altered is
    downloaded, verified and put in its place."""

    pins, cache, platform = pins or read_pins(), cache or default_cache(), platform or programs.platform_name()
    runtime = programs.for_platform("Java runtime", pins.runtimes, platform)
    with programs.alone(cache):
        try:
            return installed(pins=pins, cache=cache, platform=platform), False
        except InstallError:
            _install(pins, cache, fetch, runtime)
        return installed(pins=pins, cache=cache, platform=platform), True


def pinned() -> Installed:
    """The pinned generator, installed the first time something is generated."""

    return ensure_installed()[0]


def _open_booleans(stated: Any) -> None:
    """Take from each boolean schema the one value it is held to. The generator writes
    that value as text, which no boolean equals, so its client would refuse every value;
    the service still refuses the other one."""

    if isinstance(stated, dict):
        if stated.get("type") == "boolean":
            stated.pop("const", None)
            stated.pop("enum", None)
        stated = list(stated.values())
    if isinstance(stated, list):
        for each in stated:
            _open_booleans(each)


def write(specification: Path, language: str, properties: Mapping[str, str], work: Path, run: Run = programs.run,
          tools: Tools = pinned) -> Path:
    """Write a client in `language` from the generator's stock templates; returns the
    folder it is in. `work` is a folder of the caller's own."""

    found = tools()
    # A client has one class whatever tags its operations carry: the generator would
    # write a class for each.
    stated = documents.read(specification)
    with documents.reading():
        # It writes no operation of a path that is stated by a reference.
        stated["paths"] = dict(documents.path_items(stated))
        for _, _, _, operation in documents.operations(stated):
            operation.pop("tags", None)
        _open_booleans(stated)
    document = work / "openapi.json"
    document.write_text(json.dumps(stated), encoding="utf-8")
    output = work / "output"
    # The user's own Java options and settings do not reach it.
    run([
        str(found.java), f"-Duser.home={work}", "-Dfile.encoding=UTF-8", "-jar", str(found.jar), "generate",
        "--generator-name", language, "--input-spec", str(document), "--output", str(output),
        "--additional-properties", ",".join(f"{name}={value}" for name, value in properties.items()),
        # Neither the tests nor the pages it would write for a caller to fill in.
        "--global-property", "apiTests=false,modelTests=false,apiDocs=false,modelDocs=false",
    ], work, {"LC_ALL": "C.UTF-8", "HOME": str(work)})
    return output
