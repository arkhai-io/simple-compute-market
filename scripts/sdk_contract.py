#!/usr/bin/env python3
"""Check the discovery contract in `sdk/contracts/discovery/`, and generate its bindings.

`validate` refuses a bundle whose OpenAPI document, `x-scm-operation` declarations or
manifest are incomplete or contradict each other, naming the operation and the field.
The declarations' fields and rules are the bundle's README; the tables here are the
values this version of the extension profile knows.

`refresh-manifest` rewrites the manifest's file digests after an edit of the bundle.

`generate` writes the Python client and FastAPI bindings from the bundle and the
templates and configurations in `sdk/generators/`, with the generator
`install_openapi_generator.py` installed. It fetches nothing, and hands the generator
copies of its inputs in a temporary directory, so no other file can shape a binding.
`check-bindings` generates them again and compares them with the committed trees.

Usage: `make check-sdk-contract`, `make refresh-sdk-contract`,
`make generate-sdk-bindings`, `make check-sdk-bindings`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import keyword
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from openapi_spec_validator import OpenAPIV31SpecValidator

import install_openapi_generator as generator

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "sdk" / "contracts" / "discovery"
DOCUMENT_FILE = "openapi.json"
MANIFEST_FILE = "manifest.json"
#: A release's capture is evidence the bundle is compared with, not part of it.
BASELINE_DIRECTORY = "baseline"

EXTENSION = "x-scm-operation"
EXTENSION_VERSIONS = frozenset({"1"})
REQUEST_PROFILES = frozenset({"arkhai.market-request-signature.v3"})
RESPONSE_PROFILES = frozenset({"arkhai.market-response-signature.v3"})
AUDIENCES = frozenset({"registry-authority"})
ROLES = frozenset({"buyer", "seller", "service"})
CREDENTIAL_POLICIES = frozenset({"registry.read-key"})
EXACT_RETRIES = frozenset({"rerun", "recorded"})
FIELDS = ("version", "signed_operation", "access", "request_profile", "response_profile",
          "audience", "roles", "resource", "credential_policy", "exact_retry")
#: What a public operation's declaration states for each field a signed one uses.
PUBLIC_VALUES: Mapping[str, Any] = {
    "audience": None, "roles": [], "resource": None, "credential_policy": None, "exact_retry": None}

GENERATORS = ROOT / "sdk" / "generators"
#: The templates every Python binding shares: its models and its declarations.
SHARED_TEMPLATES = "python-models"
CONFIGURATION_FILE = "config.json"
#: The project whose tests use the bindings; each binding's configuration names its
#: package from there.
BINDINGS_PROJECT = ROOT / "core" / "registry"

METHODS = frozenset({"get", "put", "post", "delete", "options", "head", "patch", "trace"})


class ContractError(Exception):
    """The bundle could not be read, or is refused; one problem per line."""


@dataclass(frozen=True)
class Binding:
    """One generated tree: its language, its directory in `sdk/generators/`, and its
    path in the project that uses it."""

    language: str
    source: str
    tree: str

    def inputs(self) -> list[Path]:
        """The configuration and the templates, the generator's inputs beside the bundle."""

        return sorted(path for name in (SHARED_TEMPLATES, self.source)
                      for path in (GENERATORS / name).iterdir())


BINDINGS = (
    Binding("python", "python-client", "tests/contract_bindings/discovery_client"),
    Binding("python", "python-fastapi", "tests/contract_bindings/discovery_server"),
)

# Runs a command in a directory and returns what it printed; it raises when it fails.
Run = Callable[[Sequence[str], Path], str]


@dataclass(frozen=True)
class Operation:
    method: str
    path: str
    item: Mapping[str, Any]

    @property
    def name(self) -> str:
        """The operation as a refusal names it."""

        return str(self.item.get("operationId") or f"{self.method.upper()} {self.path}")

    @property
    def declaration(self) -> Any:
        return self.item.get(EXTENSION)


@dataclass(frozen=True)
class Bundle:
    directory: Path

    @cached_property
    def document(self) -> dict[str, Any]:
        return _read_json(self.directory / DOCUMENT_FILE)

    @cached_property
    def manifest(self) -> dict[str, Any]:
        return _read_json(self.directory / MANIFEST_FILE)

    def operations(self) -> list[Operation]:
        return [Operation(method, path, item)
                for path, methods in self.document.get("paths", {}).items()
                for method, item in methods.items() if method in METHODS]

    def file_digests(self) -> list[dict[str, str]]:
        """Each file of the bundle but its manifest, in path order, with its sha256."""

        files = []
        for path in sorted(p for p in self.directory.rglob("*") if p.is_file()):
            name = path.relative_to(self.directory).as_posix()
            if name != MANIFEST_FILE and not name.startswith(f"{BASELINE_DIRECTORY}/"):
                files.append({"path": name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        return files


def bundle_digest(files: Sequence[Mapping[str, str]]) -> str:
    """The sha256 of the file list as `sha256sum` prints it."""

    listing = "".join(f"{entry['sha256']}  {entry['path']}\n" for entry in files)
    return hashlib.sha256(listing.encode("utf-8")).hexdigest()


def python_name(name: str) -> str:
    """The Python method name a manifest's name converts to."""

    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    converted = re.sub(r"[^A-Za-z0-9]+", "_", words).strip("_").lower()
    return f"{converted}_" if keyword.iskeyword(converted) else converted


#: Each client language's conversion of a public method name.
METHOD_NAMES: Mapping[str, Callable[[str], str]] = {"python": python_name}


def _read_json(path: Path) -> dict[str, Any]:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        # `json` keeps the last of two equal keys, which would hide one of two
        # conflicting declarations.
        names = [name for name, _ in pairs]
        if repeated := sorted({name for name in names if names.count(name) > 1}):
            raise ContractError(f"{path.name}: the field {', '.join(repeated)} is given twice in one object")
        return dict(pairs)

    try:
        document = json.loads(path.read_text("utf-8"), object_pairs_hook=unique)
    except (OSError, ValueError) as exc:
        raise ContractError(f"{path.name} cannot be read: {exc}") from exc
    if not isinstance(document, dict):
        raise ContractError(f"{path.name} is not a JSON object")
    return document


def _resolve(document: Any, reference: str) -> Any:
    """The value a document-local reference names; `KeyError` when there is none."""

    if not reference.startswith("#/"):
        raise KeyError(reference)
    value = document
    for part in reference[2:].split("/"):
        value = value[part.replace("~1", "/").replace("~0", "~")]
    return value


def _unresolved(document: Any, value: Any, where: str, followed: set[str]) -> Iterator[tuple[str, str]]:
    """Each unresolved reference reachable from `value`: where it is, and what it names."""

    if isinstance(value, list):
        for index, item in enumerate(value):
            yield from _unresolved(document, item, f"{where}[{index}]", followed)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key != "$ref" or not isinstance(item, str):
                yield from _unresolved(document, item, f"{where}.{key}" if where else key, followed)
            elif item not in followed:
                followed.add(item)
                try:
                    target = _resolve(document, item)
                except (KeyError, TypeError):
                    yield f"{where}.$ref" if where else "$ref", item
                else:
                    yield from _unresolved(document, target, item, followed)


def _reference_problems(bundle: Bundle) -> Iterator[str]:
    for operation in bundle.operations():
        for where, reference in _unresolved(bundle.document, operation.item, "", set()):
            yield f"{operation.name}: {where}: {reference} resolves to nothing"
    for where, reference in _unresolved(bundle.document, bundle.document.get("components", {}), "components", set()):
        yield f"{where}: {reference} resolves to nothing"


def _structure_problems(bundle: Bundle) -> Iterator[str]:
    for error in OpenAPIV31SpecValidator(bundle.document).iter_errors():
        yield f"{DOCUMENT_FILE}: {'.'.join(str(part) for part in error.absolute_path) or 'document'}: {error.message}"


def _known(value: Any, known: frozenset[str]) -> bool:
    return isinstance(value, str) and value in known


def _declaration_problems(operation: Operation, declared_version: Any) -> Iterator[str]:
    declaration = operation.declaration
    if not isinstance(declaration, dict):
        yield f"{EXTENSION} is missing"
        return
    version = declaration.get("version")
    if "version" in declaration and not _known(version, EXTENSION_VERSIONS):
        # Another version's fields mean what that version says, so none is judged.
        yield f"{EXTENSION}.version: {version!r} is not a version of the extension this check knows"
        return
    if "version" in declaration and version != declared_version:
        yield f"{EXTENSION}.version: {version!r} is not the version the manifest declares, {declared_version!r}"
    for name in FIELDS:
        if name not in declaration:
            yield f"{EXTENSION}.{name} is missing"
    for name in sorted(set(declaration) - set(FIELDS)):
        yield f"{EXTENSION}.{name} is not a field of the extension"
    present = {name: declaration[name] for name in FIELDS if name in declaration}

    def unknown(name: str, known: frozenset[str]) -> Iterator[str]:
        if name in present and not _known(present[name], known):
            yield f"{EXTENSION}.{name}: {present[name]!r} is unknown; it is one of {', '.join(sorted(known))}"

    yield from unknown("request_profile", REQUEST_PROFILES)
    yield from unknown("response_profile", RESPONSE_PROFILES)
    if "signed_operation" in present and not (isinstance(present["signed_operation"], str) and present["signed_operation"]):
        yield f"{EXTENSION}.signed_operation names no operation"
    access = present.get("access")
    if access == "public":
        for name, absent in PUBLIC_VALUES.items():
            if name in present and present[name] != absent:
                yield f"{EXTENSION}.{name}: a public operation declares {json.dumps(absent)}, not {json.dumps(present[name])}"
    elif access == "signed":
        yield from unknown("audience", AUDIENCES)
        yield from unknown("exact_retry", EXACT_RETRIES)
        if present.get("credential_policy") is not None:
            yield from unknown("credential_policy", CREDENTIAL_POLICIES)
        roles = present.get("roles")
        if "roles" in present and not (isinstance(roles, list) and roles and len(set(map(str, roles))) == len(roles)):
            yield f"{EXTENSION}.roles: a signed operation lists each role it admits once"
        elif unlisted := [role for role in roles or [] if not _known(role, ROLES)]:
            yield f"{EXTENSION}.roles: {unlisted[0]!r} is unknown; a role is one of {', '.join(sorted(ROLES))}"
        yield from _resource_problems(operation, present.get("resource"))
    elif "access" in present:
        yield f"{EXTENSION}.access: {access!r} is unknown; it is one of public, signed"


def _resource_problems(operation: Operation, resource: Any) -> Iterator[str]:
    if resource is None:
        return
    if not isinstance(resource, dict) or set(resource) != {"parameter"}:
        yield f"{EXTENSION}.resource is null, or an object naming its path parameter alone"
    elif f"{{{resource['parameter']}}}" not in operation.path.split("/"):
        yield f"{EXTENSION}.resource: {resource['parameter']!r} is no parameter of the path {operation.path}"


def _repeated(operations: Sequence[Operation], field: str, value: Callable[[Operation], Any]) -> Iterator[str]:
    first: dict[Any, Operation] = {}
    for operation in operations:
        name = value(operation)
        if not isinstance(name, str):
            continue
        if name in first:
            earlier = first[name]
            yield (f"{operation.method.upper()} {operation.path}: {field}: {name!r} is also "
                   f"{earlier.method.upper()} {earlier.path}'s")
        else:
            first[name] = operation


def _method_problems(manifest: Mapping[str, Any], operations: Sequence[Operation]) -> Iterator[str]:
    methods = manifest.get("methods")
    if not isinstance(methods, dict) or set(methods) != set(METHOD_NAMES):
        yield f"{MANIFEST_FILE}: methods: names one table per language, for {', '.join(sorted(METHOD_NAMES))}"
        return
    identifiers = {operation.item.get("operationId") for operation in operations}
    for language, convert in METHOD_NAMES.items():
        names = methods[language]
        if not isinstance(names, dict) or not all(isinstance(name, str) for name in names.values()):
            yield f"{MANIFEST_FILE}: methods.{language} is not a table of names by operationId"
            continue
        for missing in sorted(identifiers - set(names) - {None}):
            yield f"{missing}: {MANIFEST_FILE}: methods.{language} gives it no name"
        for unknown in sorted(set(names) - identifiers):
            yield f"{unknown}: {MANIFEST_FILE}: methods.{language} names an operation the document lacks"
        first: dict[str, str] = {}
        for identifier, name in names.items():
            converted = convert(name)
            if converted in first:
                yield (f"{identifier}: {MANIFEST_FILE}: methods.{language}: {name!r} becomes {converted!r}, "
                       f"which is also {first[converted]}'s name")
            elif not converted.isidentifier():
                yield f"{identifier}: {MANIFEST_FILE}: methods.{language}: {name!r} makes no method name"
            first.setdefault(converted, identifier)


def _manifest_problems(bundle: Bundle, operations: Sequence[Operation]) -> Iterator[str]:
    manifest = bundle.manifest
    version = bundle.document.get("info", {}).get("version")
    if manifest.get("version") != version:
        yield f"{MANIFEST_FILE}: version: {manifest.get('version')!r} is not the document's {version!r}"
    used = {declaration.get(name) for operation in operations
            if isinstance(declaration := operation.declaration, dict)
            for name in ("request_profile", "response_profile")}
    if manifest.get("identity_profiles") != sorted(name for name in used if isinstance(name, str)):
        yield f"{MANIFEST_FILE}: identity_profiles are not those the declarations name, in order"
    yield from _method_problems(manifest, operations)
    files = bundle.file_digests()
    actual = {entry["path"]: entry["sha256"] for entry in files}
    entries = manifest.get("files")
    if not isinstance(entries, list) or not all(
            isinstance(entry, dict) and set(entry) == {"path", "sha256"} for entry in entries):
        yield f"{MANIFEST_FILE}: files: is not a list of each file's path and sha256"
        return
    listed = {entry["path"]: entry["sha256"] for entry in entries}
    for path in sorted(set(actual) | set(listed)):
        if path not in listed:
            yield f"{MANIFEST_FILE}: files: {path} is not listed"
        elif path not in actual:
            yield f"{MANIFEST_FILE}: files: {path} is listed and does not exist"
        elif actual[path] != listed[path]:
            yield f"{MANIFEST_FILE}: files: {path} has sha256 {actual[path]}, not {listed[path]}"
    if manifest.get("digest") != bundle_digest(files):
        yield f"{MANIFEST_FILE}: digest: the files' digest is {bundle_digest(files)}, not {manifest.get('digest')}"


def problems(bundle: Bundle) -> list[str]:
    """Why the bundle is refused, one line each; empty for a bundle that is not."""

    # A document with an unresolved reference cannot be walked by its validator.
    if unresolved := list(_reference_problems(bundle)):
        return unresolved
    operations = bundle.operations()
    extension = bundle.manifest.get("extension_profile")
    declared = extension if isinstance(extension, dict) else {}
    found = list(_structure_problems(bundle))
    if declared.get("name") != EXTENSION or not _known(declared.get("version"), EXTENSION_VERSIONS):
        found.append(f"{MANIFEST_FILE}: extension_profile: declares no version of {EXTENSION} this check knows")
    for operation in operations:
        if not isinstance(operation.item.get("operationId"), str):
            found.append(f"{operation.name}: operationId is missing")
        found += [f"{operation.name}: {problem}"
                  for problem in _declaration_problems(operation, declared.get("version"))]
    found += _repeated(operations, "operationId", lambda o: o.item.get("operationId"))
    found += _repeated(operations, f"{EXTENSION}.signed_operation",
                       lambda o: o.declaration.get("signed_operation") if isinstance(o.declaration, dict) else None)
    found += _manifest_problems(bundle, operations)
    return found


def validate(directory: Path) -> Bundle:
    """The bundle in `directory`, refused as `ContractError` naming every problem."""

    bundle = Bundle(directory)
    if found := problems(bundle):
        raise ContractError("\n".join(found))
    return bundle


def refresh_manifest(directory: Path) -> None:
    bundle = Bundle(directory)
    files = bundle.file_digests()
    manifest = {**bundle.manifest, "files": files, "digest": bundle_digest(files)}
    (directory / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _run(command: Sequence[str], directory: Path) -> str:
    # The generator gets no environment but these, so no user's Java options reach it.
    done = subprocess.run(command, cwd=directory, env={"LC_ALL": "C.UTF-8", "HOME": str(directory)},
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if done.returncode != 0:
        raise ContractError(f"the generator failed with exit {done.returncode}:\n{done.stdout}")
    return done.stdout


def _generate_tree(bundle: Bundle, binding: Binding, target: Path, tools: generator.Installed, run: Run) -> None:
    """Generate one binding into `target`, which does not exist yet."""

    with tempfile.TemporaryDirectory(prefix="sdk-bindings-") as name:
        work = Path(name)
        templates, output = work / "templates", work / "output"
        templates.mkdir()
        shutil.copyfile(bundle.directory / DOCUMENT_FILE, work / DOCUMENT_FILE)
        for path in binding.inputs():
            # The configuration is not a template, and stays out of their directory.
            shutil.copyfile(path, (work if path.name == CONFIGURATION_FILE else templates) / path.name)
        names = {identifier: METHOD_NAMES[binding.language](method)
                 for identifier, method in bundle.manifest["methods"][binding.language].items()}
        printed = run([
            str(tools.java), f"-Duser.home={work}", "-Dfile.encoding=UTF-8", "-jar", str(tools.jar), "generate",
            "--input-spec", str(work / DOCUMENT_FILE),
            "--config", str(work / CONFIGURATION_FILE),
            "--template-dir", str(templates),
            "--output", str(output),
            "--operation-id-name-mappings", ",".join(f"{key}={value}" for key, value in names.items()),
            "--additional-properties",
            f"contractVersion={bundle.manifest['version']},contractDigest={bundle.manifest['digest']}",
        ], work)
        if not (output / binding.tree).is_dir():
            raise ContractError(f"the generator wrote no {binding.tree}:\n{printed}")
        shutil.copytree(output / binding.tree, target)


def compare_trees(expected: Path, actual: Path) -> list[str]:
    """How `actual` differs from `expected`, one line for each file."""

    def files(directory: Path) -> dict[str, bytes]:
        return {path.relative_to(directory).as_posix(): path.read_bytes()
                for path in directory.rglob("*") if path.is_file() and "__pycache__" not in path.parts}

    wanted, found = files(expected), files(actual)
    return [f"{path} is missing" if path not in found else
            f"{path} is not generated" if path not in wanted else f"{path} differs"
            for path in sorted(set(wanted) | set(found)) if wanted.get(path) != found.get(path)]


def _generate_all(bundle: Bundle, target: Path, tools: generator.Installed, run: Run) -> None:
    """Generate every binding under `target` twice, refusing two that differ."""

    for binding in BINDINGS:
        first, second = target / binding.tree, target / "again" / binding.tree
        _generate_tree(bundle, binding, first, tools, run)
        _generate_tree(bundle, binding, second, tools, run)
        if differences := compare_trees(first, second):
            raise ContractError("\n".join(f"{binding.tree}: two generations differ: {line}" for line in differences))


def generate(directory: Path, *, project: Path = BINDINGS_PROJECT, tools: generator.Installed | None = None,
             run: Run = _run) -> Bundle:
    """Replace the committed bindings, once the bundle is valid and all are generated."""

    bundle = validate(directory)
    tools = tools or generator.installed()
    with tempfile.TemporaryDirectory(prefix="sdk-bindings-") as name:
        _generate_all(bundle, Path(name), tools, run)
        for binding in BINDINGS:
            shutil.rmtree(project / binding.tree, ignore_errors=True)
            shutil.copytree(Path(name) / binding.tree, project / binding.tree)
    return bundle


def check_bindings(directory: Path, *, project: Path = BINDINGS_PROJECT, tools: generator.Installed | None = None,
                   run: Run = _run) -> Bundle:
    """Refuse committed bindings that are not what the bundle generates."""

    bundle = validate(directory)
    tools = tools or generator.installed()
    with tempfile.TemporaryDirectory(prefix="sdk-bindings-") as name:
        _generate_all(bundle, Path(name), tools, run)
        differences = [f"{(project / binding.tree).name}: {line}" for binding in BINDINGS
                       for line in compare_trees(Path(name) / binding.tree, project / binding.tree)]
    if differences:
        raise ContractError("\n".join([*differences, "run `make generate-sdk-bindings` and commit the result"]))
    return bundle


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("validate", "refresh-manifest", "generate", "check-bindings"))
    parser.add_argument("--bundle", type=Path, default=BUNDLE, help="the bundle's directory (default: %(default)s)")
    args = parser.parse_args(argv)
    try:
        if args.command == "refresh-manifest":
            refresh_manifest(args.bundle)
        command = {"generate": generate, "check-bindings": check_bindings}.get(args.command, validate)
        bundle = command(args.bundle)
    except (ContractError, generator.InstallError) as exc:
        for line in str(exc).splitlines():
            print(f"ERROR: {line}", file=sys.stderr)
        return 1
    if args.command == "generate":
        print(f"OK: generated {len(BINDINGS)} bindings from the discovery contract {bundle.manifest['version']}.")
    elif args.command == "check-bindings":
        print(f"OK: the committed bindings are what the discovery contract {bundle.manifest['version']} generates.")
    else:
        print(f"OK: the discovery contract {bundle.manifest['version']} holds {len(bundle.operations())} "
              "declared operations and matches its manifest.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
