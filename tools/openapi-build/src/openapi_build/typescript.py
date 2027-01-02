"""Refuses a specification whose TypeScript client does not compile. The client is written
and compiled in a temporary folder. Node, which runs the compiler, is the machine's own."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from openapi_build import openapi_generator, programs
from openapi_build.documents import Unreadable
from openapi_build.openapi_generator import Tools
from openapi_build.programs import Artifact, Fetch, ProgramFailed, Run
from openapi_build.report import Report, specifications
from openapi_build.settings import Service, Settings

PINS_FILE = programs.PINS / "typescript.toml"
COMPILER_OPTIONS: Mapping[str, Any] = {
    "strict": True,
    "noEmit": True,
    "target": "es2022",
    "module": "esnext",
    "moduleResolution": "bundler",
    "lib": ["es2022", "dom"],
    # No declaration but the compiler's own, whatever a folder above holds.
    "types": [],
}


def read_pin() -> Artifact:
    pinned = programs.read_pins(PINS_FILE)["typescript"]
    return Artifact(pinned["url"], pinned["sha256"])


def unpack_compiler(into: Path, *, pin: Artifact | None = None, cache: Path | None = None,
                    fetch: Fetch = programs.download) -> Path:
    """Unpack the pinned compiler into `into`, and give the program Node runs."""

    archive = programs.kept_archive(pin or read_pin(), cache or programs.cache_folder() / "typescript", fetch)
    programs.unpack(archive, into)
    return into / "package" / "lib" / "tsc.js"


def problems(root: Path, service: Service, compiler: Path, run: Run = programs.run,
             tools: Tools = openapi_generator.pinned) -> list[str]:
    """What the generator refuses of one service's specification, or the compiler of its
    client."""

    with tempfile.TemporaryDirectory(prefix="typescript-client-") as name:
        work = Path(name)
        try:
            client = openapi_generator.write(root / service.specification, "typescript-fetch", {}, work, run, tools)
        except Unreadable as exc:
            return [str(exc)]
        except ProgramFailed as exc:
            return [f"no TypeScript client can be made from it: {exc}"]
        project = client / "tsconfig.json"
        project.write_text(json.dumps({"compilerOptions": COMPILER_OPTIONS}), encoding="utf-8")
        try:
            run(["node", str(compiler), "--project", str(project), "--pretty", "false"], client)
        except ProgramFailed as exc:
            return [f"its TypeScript client does not compile: {exc}"]
    return []


def compile_typescript(settings: Settings) -> Report:
    """Compile a TypeScript client of every service's specification."""

    refusals = []
    with tempfile.TemporaryDirectory(prefix="typescript-") as name:
        compiler = unpack_compiler(Path(name))
        for service in settings.services:
            refusals += [f"{service.label}: {problem}" for problem in problems(settings.root, service, compiler)]
    return Report(
        done=f"a TypeScript client of {specifications(len(settings.services))} compiles under strict checking.",
        refusals=refusals)
