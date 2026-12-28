#!/usr/bin/env python3
"""Refuse a service's specification whose TypeScript client does not compile.

The pinned OpenAPI Generator writes the client from its stock `typescript-fetch`
templates into a temporary directory, and the pinned TypeScript compiles it under
`--strict`. The compiler's archive is kept in the user's cache, verified each time it is
unpacked. Node, which runs the compiler, is the machine's own.

Usage: `make check-typescript-clients`.
"""

from __future__ import annotations

import http.client
import io
import json
import os
import sys
import tarfile
import tempfile
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import install_openapi_generator as generator
from api_specifications import ROOT, SERVICES, Service
from generate_api_code import GenerationError, Run, Tools, openapi_generator, pinned_tools, run_tool
from install_openapi_generator import Artifact
from pinned_artifacts import Fetch, InstallError, download, verified

PINS_PATH = Path(__file__).resolve().with_name("typescript-pins.toml")
COMPILER_OPTIONS: Mapping[str, Any] = {
    "strict": True,
    "noEmit": True,
    "target": "es2022",
    "module": "esnext",
    "moduleResolution": "bundler",
    "lib": ["es2022", "dom"],
    # No declaration but the compiler's own, whatever a directory above holds.
    "types": [],
}


def read_pin() -> Artifact:
    pinned = tomllib.loads(PINS_PATH.read_text("utf-8"))["typescript"]
    return Artifact(pinned["url"], pinned["sha256"])


def _archive(pin: Artifact, cache: Path, fetch: Fetch) -> bytes:
    kept = cache / f"typescript-{pin.sha256}.tgz"
    if not kept.is_file():
        content = verified(pin.url, pin.sha256, fetch)
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as partial:
            partial.write(content)
        os.replace(partial.name, kept)
    return verified(str(kept), pin.sha256, lambda path: Path(path).read_bytes())


def unpack_compiler(
    into: Path, *, pin: Artifact | None = None, cache: Path | None = None, fetch: Fetch = download,
) -> Path:
    """Unpack the pinned compiler into `into`, and give the program Node runs."""

    archive = _archive(pin or read_pin(), cache or generator.default_cache().with_name("typescript"), fetch)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        tar.extractall(into, filter="data")
    return into / "package" / "lib" / "tsc.js"


def problems(root: Path, service: Service, compiler: Path, run: Run = run_tool, tools: Tools = pinned_tools,
             options: Mapping[str, Any] = COMPILER_OPTIONS) -> list[str]:
    """What the compiler reports of one service's client, naming its specification."""

    with tempfile.TemporaryDirectory(prefix="typescript-client-") as name:
        work = Path(name)
        client = openapi_generator(root / service.specification, "typescript-fetch", {}, work, run, tools)
        (client / "tsconfig.json").write_text(json.dumps({"compilerOptions": options}), encoding="utf-8")
        try:
            run(["node", str(compiler), "--project", str(client / "tsconfig.json"), "--pretty", "false"], client)
        except GenerationError as exc:
            return [f"{service.specification}: its TypeScript client does not compile: {exc}"]
    return []


def main(*, root: Path = ROOT, services: Sequence[Service] = SERVICES) -> int:
    try:
        with tempfile.TemporaryDirectory(prefix="typescript-") as name:
            compiler = unpack_compiler(Path(name)) if services else Path(name)
            found = [problem for service in services for problem in problems(root, service, compiler)]
    except (GenerationError, InstallError, OSError, http.client.HTTPException, tarfile.TarError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if found:
        print("\n".join(found))
        return 1
    print(f"OK: {len(services)} specifications yield a TypeScript client that compiles under --strict.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
