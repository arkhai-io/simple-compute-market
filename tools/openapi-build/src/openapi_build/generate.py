"""Makes each generated folder current with its inputs.

A folder records in its stamp the digest of everything that determined it and the digest of
its own files. Where both still hold, nothing runs. Otherwise the folder is replaced whole,
from the user's cache under the same inputs or by generating."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import Any

from openapi_build import programs, writers
from openapi_build.errors import Refused
from openapi_build.report import Report
from openapi_build.settings import Output, Service, Settings, import_name

STAMP_FILE = "stamp.json"


class Outcome(Enum):
    CURRENT = "is current"
    CACHED = "was filled from the cache"
    GENERATED = "was generated"


#: Writes an output's files, given the repository, into a folder that is empty.
Write = Callable[[Path, Service, Output, Path], None]
#: The files that determine an output's, given the repository.
InputFiles = Callable[[Path, Service, Output], list[Path]]


def _sha256(content: bytes) -> str:
    return "sha256:" + hashlib.sha256(content).hexdigest()


def _digest(stated: Any) -> str:
    return _sha256(json.dumps(stated, sort_keys=True).encode())


def inputs_digest(root: Path, service: Service, output: Output, input_files: InputFiles = writers.input_files) -> str:
    files = []
    for path in input_files(root, service, output):
        if not path.is_file():
            raise Refused(f"{path} does not exist, and {output.folder} is generated from it")
        files.append((path.name, _sha256(path.read_bytes())))
    return _digest({"kind": output.kind.value, "import_name": import_name(root, output.folder), "files": files})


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
    return bool(stamp == {"inputs": inputs, "output": output_digest(folder)})


def _replace(folder: Path, fill: Callable[[Path], object]) -> None:
    """Put what `fill` writes in `folder`'s place.

    It is written beside the folder and renamed into place whole, so a run that is
    interrupted leaves the old folder, the new one, or none, never part of one.
    """

    folder.parent.mkdir(parents=True, exist_ok=True)
    beside = Path(tempfile.mkdtemp(dir=folder.parent, prefix=f".{folder.name}-"))
    try:
        fill(beside / "new")
        if folder.exists():
            os.rename(folder, beside / "old")
        os.rename(beside / "new", folder)
    finally:
        shutil.rmtree(beside, ignore_errors=True)


def refresh(root: Path, service: Service, output: Output, *, cache: Path, write: Write = writers.write,
            stale: Callable[[], None] = lambda: None) -> Outcome:
    """Make one generated folder current, by the least work that does.

    `stale` is called when the folder is found not to be, before the cache's lock is
    taken.
    """

    folder, inputs = root / output.folder, inputs_digest(root, service, output)
    if is_current(folder, inputs):
        return Outcome.CURRENT
    stale()
    with programs.alone(cache):
        # Another run may have replaced the folder while this one waited.
        if is_current(folder, inputs):
            return Outcome.CURRENT
        kept, outcome = cache / inputs.removeprefix("sha256:"), Outcome.CACHED
        if not is_current(kept, inputs):
            def fill(new: Path) -> None:
                new.mkdir()
                write(root, service, output, new)
                stamp = {"inputs": inputs, "output": output_digest(new)}
                (new / STAMP_FILE).write_text(json.dumps(stamp) + "\n", encoding="utf-8")

            _replace(kept, fill)
            outcome = Outcome.GENERATED
        _replace(folder, lambda new: shutil.copytree(kept, new))
        return outcome


def generate(settings: Settings, *, within: Path | None = None, cache: Path | None = None,
             write: Write = writers.write) -> Report:
    """Make every generated folder current, or those beneath `within` alone."""

    beneath = (within or settings.root).resolve()
    cache = cache or programs.cache_folder() / "generated"
    outcomes = {}
    for service in (*settings.services, *settings.test_clients):
        for output in service.outputs:
            if (settings.root / output.folder).resolve().is_relative_to(beneath):
                try:
                    outcomes[output.folder] = refresh(settings.root, service, output, cache=cache, write=write)
                except Refused as exc:
                    raise Refused(f"{service.label}: {exc}") from exc
    count = len(outcomes)
    return Report(
        done=f"{count} generated folder{' is' if count == 1 else 's are'} current.",
        notes=[f"{folder} {outcome.value}" for folder, outcome in outcomes.items() if outcome is not Outcome.CURRENT])
