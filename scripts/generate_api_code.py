#!/usr/bin/env python3
"""Generate each service's classes and client from its specification, when they are not current.

A generated folder records in its stamp the digest of everything that determined it and
the digest of its own files. Where both still hold, nothing runs. Otherwise the folder is
replaced whole, from the user's cache under the same inputs or by generating, so no
build, environment or test meets code its specification does not yield.

Usage: `make generate-api-code`; `uv_project.py reinit` runs it for the project it syncs.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import http.client
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import Any

import install_openapi_generator as generator
from api_specifications import (
    FIXTURE_CLIENTS,
    GENERATED_FOLDER,
    ROOT,
    SERVICES,
    SPECIFICATION_FILE,
    Service,
    mapped_classes,
)

STAMP_FILE = "stamp.json"
CLASS_GENERATOR = Path(__file__).resolve().with_name("class-generator")
#: The module of a service's generated folder that holds its classes.
CLASSES_MODULE = "models.py"

#: A schema's unknown members are kept, its types are not converted and its formats are
#: annotations, as the specification says of an instance, so a class admits what its schema
#: does and gives text back as it was written.
CLASS_SETTINGS = (
    "--input-file-type", "openapi",
    "--output-model-type", "pydantic_v2.BaseModel",
    "--target-python-version", "3.10",
    "--formatters", "black", "isort",
    "--strict-types", "str", "bytes", "int", "float", "bool",
    "--read-format-as-annotation",
    "--extra-fields", "allow",
    "--use-annotated",
    "--strict-nullable",
    "--disable-timestamp",
)
#: The stock Python templates' client over `httpx`, with a synchronous form of every
#: method beside the asynchronous one. A member the schema does not name is kept.
CLIENT_SETTINGS: Mapping[str, str] = {
    "library": "httpx",
    "supportHttpxSync": "true",
    "generateSourceCodeOnly": "true",
    "disallowAdditionalPropertiesIfNotPresent": "false",
}


class GenerationError(Exception):
    """Generated code could not be made."""


class Kind(Enum):
    CLASSES = "classes"
    CLIENT = "client"


class Outcome(Enum):
    CURRENT = "is current"
    CACHED = "was filled from the cache"
    GENERATED = "was generated"


@dataclass(frozen=True)
class Target:
    """One generated folder: what of which service it holds."""

    service: Service
    kind: Kind

    @property
    def package(self) -> str:
        return self.service.package if self.kind is Kind.CLASSES else self.service.client

    @property
    def folder(self) -> str:
        return f"{self.package}/{GENERATED_FOLDER}"

    @property
    def import_name(self) -> str:
        """The folder's own import path: under its project's `src/`, or from its
        project's `tests` package."""

        parts = PurePosixPath(self.folder).parts
        return ".".join(parts[parts.index("src") + 1:] if "src" in parts else parts[parts.index("tests"):])


#: Writes a target's files, given the repository, into a directory that is empty.
Generate = Callable[[Target, Path, Path], None]
#: Runs a command in a directory and returns what it printed.
Run = Callable[[Sequence[str], Path], str]
#: Where the pinned OpenAPI Generator and its Java runtime are.
Tools = Callable[[], generator.Installed]


def targets(services: Sequence[Service] = SERVICES) -> list[Target]:
    return [Target(service, kind) for service in services for kind in Kind]


#: Every folder the build fills.
TARGETS = (*targets(), *(Target(each, Kind.CLIENT) for each in FIXTURE_CLIENTS))


def default_cache() -> Path:
    return generator.default_cache().with_name("generated-api-code")


def _sha256(content: bytes) -> str:
    return "sha256:" + hashlib.sha256(content).hexdigest()


def _digest(stated: Any) -> str:
    return _sha256(json.dumps(stated, sort_keys=True).encode())


def input_files(target: Target, root: Path) -> list[Path]:
    """The files that determine a target's: its specification, what pins its generator,
    and this script, which holds the generators' settings."""

    common = [root / target.service.specification, Path(__file__)]
    if target.kind is Kind.CLASSES:
        return [*common, root / target.service.class_mapping, CLASS_GENERATOR / "uv.lock"]
    return [*common, generator.PINS_PATH]


def inputs_digest(target: Target, root: Path) -> str:
    return _digest({
        "kind": target.kind.value,
        "import_name": target.import_name,
        "files": {path.name: _sha256(path.read_bytes()) for path in input_files(target, root) if path.is_file()},
    })


def output_digest(folder: Path) -> str:
    """The digest of a generated folder's files, but its stamp and Python's bytecode."""

    return _digest({
        path.relative_to(folder).as_posix(): _sha256(path.read_bytes())
        for path in folder.rglob("*")
        if path.is_file() and path != folder / STAMP_FILE and "__pycache__" not in path.parts
    })


def is_current(folder: Path, inputs: str) -> bool:
    """Whether a folder was generated from `inputs` and holds what was generated."""

    try:
        stamp = json.loads((folder / STAMP_FILE).read_bytes())
    except (OSError, ValueError):
        return False
    return stamp == {"inputs": inputs, "output": output_digest(folder)}


@contextlib.contextmanager
def _alone(cache: Path) -> Iterator[None]:
    """Hold the cache's lock, which the system releases should this process die."""

    cache.mkdir(parents=True, exist_ok=True)
    with open(cache / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _replace(folder: Path, fill: Callable[[Path], None]) -> None:
    """Put what `fill` writes in `folder`'s place.

    It is written beside the folder and renamed into place whole, so a run that is
    interrupted leaves the old folder, the new one, or none, never part of one.
    """

    folder.parent.mkdir(parents=True, exist_ok=True)
    beside = Path(tempfile.mkdtemp(dir=folder.parent, prefix=f".{GENERATED_FOLDER}-"))
    try:
        fill(beside / "new")
        if folder.exists():
            os.rename(folder, beside / "old")
        os.rename(beside / "new", folder)
    finally:
        shutil.rmtree(beside, ignore_errors=True)


def refresh(target: Target, *, root: Path, cache: Path, generate: Generate,
            stale: Callable[[], None] = lambda: None) -> Outcome:
    """Make one generated folder current, by the least work that does.

    `stale` is called when the folder is found not to be, before the cache's lock is
    taken.
    """

    folder, inputs = root / target.folder, inputs_digest(target, root)
    if is_current(folder, inputs):
        return Outcome.CURRENT
    stale()
    with _alone(cache):
        # Another run may have replaced the folder while this one waited.
        if is_current(folder, inputs):
            return Outcome.CURRENT
        kept, outcome = cache / inputs.removeprefix("sha256:"), Outcome.CACHED
        if not is_current(kept, inputs):
            def fill(new: Path) -> None:
                new.mkdir()
                generate(target, root, new)
                stamp = {"inputs": inputs, "output": output_digest(new)}
                (new / STAMP_FILE).write_text(json.dumps(stamp) + "\n", encoding="utf-8")

            _replace(kept, fill)
            outcome = Outcome.GENERATED
        _replace(folder, lambda new: shutil.copytree(kept, new))
        return outcome


def run_tool(command: Sequence[str], directory: Path) -> str:
    done = subprocess.run(command, cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if done.returncode != 0:
        raise GenerationError(f"{Path(command[0]).name} failed with exit {done.returncode}:\n{done.stdout}")
    return done.stdout


def pinned_tools() -> generator.Installed:
    """The pinned generator, installed the first time something is generated."""

    try:
        return generator.installed()
    except generator.InstallError:
        return generator.install()


def _generate_classes(service: Service, root: Path, into: Path, run: Run) -> None:
    run([
        "uv", "run", "--isolated", "--locked", "--project", str(CLASS_GENERATOR), "datamodel-codegen",
        "--input", str(root / service.specification), "--output", str(into / CLASSES_MODULE),
        *CLASS_SETTINGS, "--type-overrides", json.dumps(mapped_classes(root, service)),
    ], into)
    (into / "__init__.py").touch()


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


def openapi_generator(document: Path, language: str, settings: Mapping[str, str], work: Path, run: Run,
                      tools: Tools) -> Path:
    """Run the pinned OpenAPI Generator's stock templates; returns the directory it wrote.

    `work` is a directory of the caller's own.
    """

    found = tools()
    # A client has one class whatever tags its operations carry: the generator would
    # write a class for each.
    stated = json.loads(document.read_bytes())
    for item in stated.get("paths", {}).values():
        for operation in item.values():
            if isinstance(operation, dict):
                operation.pop("tags", None)
    _open_booleans(stated.get("components", {}).get("schemas", {}))
    (work / SPECIFICATION_FILE).write_text(json.dumps(stated), encoding="utf-8")
    output = work / "output"
    run([
        # The user's own Java options and settings do not reach it.
        "env", "-i", "LC_ALL=C.UTF-8", f"HOME={work}",
        str(found.java), f"-Duser.home={work}", "-Dfile.encoding=UTF-8", "-jar", str(found.jar), "generate",
        "--generator-name", language, "--input-spec", str(work / SPECIFICATION_FILE), "--output", str(output),
        "--additional-properties", ",".join(f"{name}={value}" for name, value in settings.items()),
        # Neither the tests nor the pages it would write for a caller to fill in.
        "--global-property", "apiTests=false,modelTests=false,apiDocs=false,modelDocs=false",
    ], work)
    return output


def _generate_client(target: Target, root: Path, into: Path, run: Run, tools: Tools) -> None:
    document = root / target.service.specification
    with tempfile.TemporaryDirectory(prefix="api-client-") as work:
        output = openapi_generator(
            document, "python", {**CLIENT_SETTINGS, "packageName": target.import_name}, Path(work), run, tools)
        shutil.copytree(output.joinpath(*target.import_name.split(".")), into, dirs_exist_ok=True)
    # The transport beneath the client reads each operation's declaration from it.
    shutil.copyfile(document, into / SPECIFICATION_FILE)


def generate(target: Target, root: Path, into: Path, run: Run = run_tool, tools: Tools = pinned_tools) -> None:
    """Write a target's files with the generator its kind takes."""

    if target.kind is Kind.CLASSES:
        _generate_classes(target.service, root, into, run)
    else:
        _generate_client(target, root, into, run, tools)


def refresh_all(
    *, root: Path = ROOT, project: Path | None = None, wanted: Sequence[Target] = TARGETS,
    cache: Path | None = None, generate: Generate = generate,
) -> dict[str, Outcome]:
    """Make every generated folder current, or those of `project` alone."""

    within = (project or root).resolve()
    return {
        target.folder: refresh(target, root=root, cache=cache or default_cache(), generate=generate)
        for target in wanted
        if (root / target.folder).resolve().is_relative_to(within)
    }


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT, wanted: Sequence[Target] = TARGETS,
         cache: Path | None = None, generate: Generate = generate) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--project", type=Path, help="a project directory, to refresh its generated folders alone")
    args = parser.parse_args(argv)
    try:
        outcomes = refresh_all(root=root, project=args.project, wanted=wanted, cache=cache, generate=generate)
    except (GenerationError, generator.InstallError, OSError, http.client.HTTPException, tarfile.TarError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    for folder, outcome in outcomes.items():
        if outcome is not Outcome.CURRENT:
            print(f"{folder} {outcome.value}")
    print(f"OK: {len(outcomes)} generated folders are current.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
