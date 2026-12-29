#!/usr/bin/env python3
"""Refuse an incompatible difference in a service's specification that its version hides.

Each specification is compared with itself where the change left the branch it lands on,
and at the newest marketplace release that ships it, both read from Git. What a client
sends and reads is judged by the pinned oasdiff (`scripts/oasdiff-pins.toml`), kept in the
user's cache and verified each time it is unpacked. Who may call an operation, and how, is
judged here, since no such tool reads the two extensions.

Usage: `make compare-api-specifications [CHANGE_BASE=<branch>]`.
"""

from __future__ import annotations

import argparse
import http.client
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import install_openapi_generator as generator
from api_specifications import ROOT, SERVICES, Service
from change_diff import DEFAULT_BRANCH, BaseNotFound, file_at, merge_base
from pinned_artifacts import Artifact, Fetch, InstallError, download, kept_archive, platform_name

PINS_PATH = Path(__file__).resolve().with_name("oasdiff-pins.toml")
_RELEASE_TAG = re.compile(r"marketplace-v(\d+)\.(\d+)\.(\d+)")
_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")

#: The level from which oasdiff itself calls a change breaking, its warnings among them:
#: those are changes that break some callers.
_BREAKING_LEVEL = 2
#: What oasdiff only reports, and is incompatible here.
_ALSO_INCOMPATIBLE = frozenset({
    # A caller tells refusals apart by their status.
    "response-non-success-status-removed",
    # A caller may read what an answer need not hold.
    "optional-response-header-removed",
    "response-optional-property-became-write-only",
    "response-optional-property-removed",
})
#: The same of each kind of value a request leaves out: it now means something else.
_DEFAULT_CHANGED = re.compile(r"request-.*-default-value-.*")
#: What oasdiff takes for a request that admits more, or an answer that may hold less, and
#: is the opposite where a schema's whole union came or went.
_UNION_GREW = re.compile(r"request-.*(any|one)-of-added")
_UNION_SHRANK = re.compile(r"response-.*(any|one)-of-removed")
#: What says nothing of a schema's values.
_ANNOTATIONS = frozenset({"title", "description", "default", "examples"})
#: Judged here, by equality.
_JUDGED_HERE = ("api-operation-id-removed", "api-path-removed-", "api-removed-",
                "api-security-", "api-global-security-")
#: The marks by which oasdiff excuses a change: with them it says nothing of a removal past
#: its sunset, nor of anything in an operation that is `alpha`. A version excuses neither.
_MARKS = frozenset({"deprecated", "x-sunset", "x-stability-level"})
#: The media types of the bodies no request or answer has, given to oasdiff alone. It takes
#: the members of the first for JSON, and those of the second, as a header's value is, for
#: text.
_RESTATED_PARAMETERS, _RESTATED_HEADERS = "application/x-restated+json", "text/x-restated"

#: Each change from one document to another, as `oasdiff changelog --format json` lists it.
Changelog = Callable[[Mapping[str, Any], Mapping[str, Any]], Sequence[Mapping[str, Any]]]


class ComparisonError(Exception):
    """A specification that could not be compared."""


def read_pins(path: Path = PINS_PATH) -> dict[str, Artifact]:
    """oasdiff's archive for each platform."""

    archives = tomllib.loads(path.read_text("utf-8"))["oasdiff"]["archives"]
    return {name: Artifact(entry["url"], entry["sha256"]) for name, entry in archives.items()}


def unpack_oasdiff(into: Path, *, pins: Mapping[str, Artifact] | None = None, cache: Path | None = None,
                   fetch: Fetch = download, platform_: str | None = None) -> Path:
    """Unpack the pinned oasdiff into `into`, and give its program."""

    pins, name = read_pins() if pins is None else pins, platform_ or platform_name()
    if name not in pins:
        raise InstallError(f"scripts/oasdiff-pins.toml pins no oasdiff for {name}; it pins {', '.join(sorted(pins))}")
    archive = kept_archive(pins[name], cache or generator.default_cache().with_name("oasdiff"), fetch)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        tar.extractall(into, filter="data")
    return into / "oasdiff"


def oasdiff_changelog(program: Path) -> Changelog:
    def changelog(old: Mapping[str, Any], new: Mapping[str, Any]) -> Sequence[Mapping[str, Any]]:
        # oasdiff takes its configuration from its working directory or its environment,
        # so it runs in an empty directory, without the variable.
        environment = {name: value for name, value in os.environ.items() if name != "OASDIFF_CONFIG"}
        with tempfile.TemporaryDirectory(prefix="oasdiff-") as directory:
            for name, document in (("old", old), ("new", new)):
                (Path(directory) / f"{name}.json").write_text(json.dumps(document), encoding="utf-8")
            done = subprocess.run(
                [str(program), "changelog", "old.json", "new.json", "--format", "json",
                 "--allow-external-refs=false"],
                cwd=directory, env=environment, capture_output=True, text=True)
        if done.returncode != 0:
            raise ComparisonError(f"oasdiff failed with exit {done.returncode}: {done.stderr.strip()}")
        return json.loads(done.stdout)

    return changelog


def _comparable(document: Mapping[str, Any], stated: Any) -> Any:
    """`stated`, a part of `document`, without the marks that excuse a change, and with each value that may be null
    written as one schema: oasdiff compares no limit inside a parameter's union."""

    if isinstance(stated, list):
        return [_comparable(document, each) for each in stated]
    if not isinstance(stated, dict):
        return stated
    # A member by a mark's name that holds an object is a property's schema, not a mark.
    schema = {name: _comparable(document, value) for name, value in stated.items()
              if name not in _MARKS or isinstance(value, dict)}
    union = schema.get("anyOf")
    if not (isinstance(union, list) and len(union) == 2 and {"type": "null"} in union):
        return schema
    value = next((branch for branch in union if branch != {"type": "null"}), {})
    if isinstance(value, bool):
        return schema
    schemas = "#/components/schemas/"
    if value.get("$ref", "").startswith(schemas):
        named = document["components"]["schemas"][value["$ref"].removeprefix(schemas)]
        # An object or a list is left by its name, whose members oasdiff does compare.
        value = value if named.get("type") in ("object", "array") else named
    beside = {name: each for name, each in schema.items() if name != "anyOf"}
    if not isinstance(value.get("type"), str) or "const" in value or beside.keys() - _ANNOTATIONS:
        return schema
    values = {"enum": [*value["enum"], None]} if "enum" in value else {}
    return {**value, **beside, **values, "type": [value["type"], "null"]}


def _resolved(document: Mapping[str, Any], stated: Mapping[str, Any]) -> Mapping[str, Any]:
    """`stated`, or the part of `document` it refers to, through as many references as there
    are."""

    while isinstance(stated, dict) and "$ref" in stated:
        found: Any = document
        for name in stated["$ref"].removeprefix("#/").split("/"):
            found = found[name.replace("~1", "/").replace("~0", "~")]
        stated = found
    return stated


def _may_be_a_list(document: Mapping[str, Any], schema: Mapping[str, Any] | bool) -> bool:
    # A schema of true or false admits everything or nothing, and names no list.
    if isinstance(schema, bool) or isinstance(schema := _resolved(document, schema), bool):
        return False
    stated = schema.get("type", ())
    return ("items" in schema or stated == "array" or (isinstance(stated, list) and "array" in stated)
            or any(_may_be_a_list(document, branch)
                   for union in ("anyOf", "oneOf", "allOf") for branch in schema.get(union, ())))


#: A parameter's or an answer header's place: its operation, the answer's status or none, and
#: its name.
_Place = tuple[str, str | None, str]


def _values(document: Mapping[str, Any]) -> dict[_Place, Mapping[str, Any]]:
    """The schema of each parameter and of each answer's header."""

    values = {}
    for operation, stated in _operations(document).items():
        for name, parameter in _parameters(document, stated).items():
            values[operation, None, name] = parameter.get("schema", {})
        for status, answer in stated.get("responses", {}).items():
            for name, header in _resolved(document, answer).get("headers", {}).items():
                values[operation, status, f"header {name}"] = _resolved(document, header).get("schema", {})
    return values


def _restated(document: Mapping[str, Any], places: Collection[_Place]) -> dict[str, Any]:
    """`document` with the values at `places` stated as the members of a body instead."""

    values = _values(document)

    def moved(operation: str, status: str | None, media_type: str, stated: Mapping[str, Any]) -> dict[str, Any]:
        members = {place[2]: schema for place, schema in values.items()
                   if place in places and place[:2] == (operation, status)}
        body = {"schema": {"type": "object", "properties": members}}
        return {**stated, "content": {**stated.get("content", {}), media_type: body}}

    def emptied(place: _Place, stated: Mapping[str, Any]) -> dict[str, Any]:
        return {**stated, "schema": {}} if place in places else dict(stated)

    def restated(item: Mapping[str, Any], stated: Mapping[str, Any]) -> dict[str, Any]:
        operation = stated["operationId"]
        parameters = _parameters(document, {"parameters": [*item.get("parameters", ()), *stated.get("parameters", ())]})
        answers = {}
        for status, answer in stated.get("responses", {}).items():
            answer = _resolved(document, answer)
            headers = {name: emptied((operation, status, f"header {name}"), _resolved(document, header))
                       for name, header in answer.get("headers", {}).items()}
            answers[status] = moved(operation, status, _RESTATED_HEADERS, {**answer, "headers": headers})
        return {
            **stated,
            "parameters": [emptied((operation, None, name), parameter) for name, parameter in parameters.items()],
            "requestBody": moved(operation, None, _RESTATED_PARAMETERS, _resolved(document, stated.get("requestBody", {}))),
            "responses": answers,
        }

    return {**document, "paths": {
        path: {method: restated(item, stated) if isinstance(stated, dict) else stated for method, stated in item.items()}
        for path, item in document["paths"].items()}}


def _both_restated(old: Mapping[str, Any], new: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Both documents, each parameter that was a list and each answer's header stated as a
    member of a body. Where they stand, oasdiff compares a list's type, enum and length and a
    header's type and bounds, and is silent on the rest, which in a body it does compare. One
    that comes or goes is left there, where oasdiff reports it."""

    before = _values(old)
    places = {place for place in before.keys() & _values(new).keys()
              if place[1] is not None or _may_be_a_list(old, before[place])}
    return _restated(old, places), _restated(new, places)


def _operations(document: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Each operation by its `operationId`, which every specification states, with its
    method, its path and the parameters it shares with its path."""

    return {
        stated["operationId"]: {**stated, "method": method.upper(), "path": path, "parameters": [
            *item.get("parameters", ()), *stated.get("parameters", ())]}
        for path, item in document["paths"].items() for method, stated in item.items()
        # A path's own members, such as its parameters, are lists and text.
        if isinstance(stated, dict)
    }


def _calling(document: Mapping[str, Any], stated: Mapping[str, Any]) -> dict[str, Any]:
    """Who may call an operation and how: its extension's fields, the keys it asks for, and
    its method and path, whose parameters' names are the clients' arguments."""

    schemes = document.get("components", {}).get("securitySchemes", {})
    declared = {**stated["x-scm-operation"], "method": stated["method"], "path": stated["path"]}
    if "roles" in declared:
        declared["roles"] = sorted(set(declared["roles"]))
    if isinstance(declared.get("resource"), dict):
        declared["resource"] = {"percent_encode": False, **declared["resource"]}
    declared["security"] = sorted(
        ({name: {**{key: value for key, value in schemes[name].items() if key != "description"}, "scopes": scopes}
          for name, scopes in alternative.items()}
         for alternative in stated.get("security", document.get("security", []))),
        key=lambda alternative: json.dumps(alternative, sort_keys=True))
    return declared


def _parameters(document: Mapping[str, Any], stated: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    """An operation's parameters, each by where it is sent and its name."""

    parameters = (_resolved(document, parameter) for parameter in stated["parameters"])
    return {f"{parameter['in']} parameter {parameter['name']}": parameter for parameter in parameters}


def _writing(document: Mapping[str, Any], stated: Mapping[str, Any]) -> dict[str, str]:
    """How each parameter's value is written in the request, which oasdiff does not compare."""

    written = {}
    for name, parameter in _parameters(document, stated).items():
        style = parameter.get("style", "form" if parameter["in"] in ("query", "cookie") else "simple")
        explode = parameter.get("explode", style == "form")
        written[name] = (
            f"written in the style {style}, {'exploded' if explode else 'joined'}")
    return written


def _gains_a_union(old: Any, new: Any) -> bool:
    """Whether a schema with no union takes one that has no branch for what it stated, so
    that the union does not only add to it."""

    if isinstance(old, list) and isinstance(new, list):
        return any(map(_gains_a_union, old, new))
    if not (isinstance(old, dict) and isinstance(new, dict)):
        return False

    def bare(schema: Any) -> Any:
        return {name: value for name, value in schema.items() if name not in _ANNOTATIONS}

    return (any(isinstance(new.get(union), list) and union not in old and bare(old) not in map(bare, new[union])
                for union in ("anyOf", "oneOf"))
            or any(_gains_a_union(old[name], new[name]) for name in old.keys() & new.keys()))


def _changed_roles(old: Sequence[str], new: Sequence[str]) -> str:
    changes = (("adds", sorted(set(new) - set(old))), ("removes", sorted(set(old) - set(new))))
    return " and ".join(f"{verb} {', '.join(roles)}" for verb, roles in changes if roles)


def _calling_differences(old: Mapping[str, Any], new: Mapping[str, Any]) -> Iterator[str]:
    """Every change of who may call the service and how, or of how its messages are signed."""

    for field in ("version", "request_profile", "response_profile"):
        before, after = (document["x-scm-service"].get(field) for document in (old, new))
        if before != after:
            yield f"x-scm-service.{field} was {json.dumps(before)}, and is {json.dumps(after)}"
    after_by_id = _operations(new)
    for name, stated in _operations(old).items():
        if name not in after_by_id:
            yield f"operation {name}: removed, or given another operationId, which names the clients' method"
            continue
        before, after = _calling(old, stated), _calling(new, after_by_id[name])
        for field in sorted(before.keys() | after.keys()):
            # A resource of null, an operation with no target, is stated; an absent one is not.
            was, now = (json.dumps(side[field], sort_keys=True) if field in side else "absent"
                        for side in (before, after))
            if was == now:
                continue
            if field == "roles" and "absent" not in (was, now):
                yield f"operation {name}: roles {_changed_roles(before[field], after[field])}"
            else:
                yield f"operation {name}: {field} was {was}, and is {now}"
        written = _writing(new, after_by_id[name])
        for parameter, was in _writing(old, stated).items():
            if parameter in written and written[parameter] != was:
                yield f"operation {name}: {parameter} was {was}, and is {written[parameter]}"


def _incompatible(identifier: str, level: int) -> bool:
    return level >= _BREAKING_LEVEL or identifier in _ALSO_INCOMPATIBLE or bool(_DEFAULT_CHANGED.fullmatch(identifier))


def differences(old: Mapping[str, Any], new: Mapping[str, Any], changelog: Changelog) -> list[str]:
    """The incompatible differences of `new` from `old`, each naming its operation."""

    old, new = _comparable(old, old), _comparable(new, new)
    # A changelog names no schema, so where one union came or went, each of that kind counts.
    unions = [kind for kind, changed in ((_UNION_GREW, _gains_a_union(old, new)),
                                         (_UNION_SHRANK, _gains_a_union(new, old))) if changed]
    found = []
    for change in changelog(*_both_restated(old, new)):
        identifier = change["id"]
        if identifier.startswith(_JUDGED_HERE):
            continue
        if _incompatible(identifier, change["level"]) or any(kind.fullmatch(identifier) for kind in unions):
            operation = change.get("operationId") or f"{change.get('operation', '')} {change.get('path', '')}".strip()
            found.append(f"operation {operation}: {change['text']}" if operation else change["text"])
    return found + list(_calling_differences(old, new))


def _version(document: Mapping[str, Any]) -> tuple[int, int, int]:
    stated = document["info"]["version"]
    if not (match := _VERSION.fullmatch(stated)):
        raise ComparisonError(f"info.version is {stated!r}, not a MAJOR.MINOR.PATCH version")
    major, minor, patch = map(int, match.groups())
    return major, minor, patch


def admits_a_break(old: tuple[int, int, int], new: tuple[int, int, int]) -> bool:
    """Whether `new` is a version an incompatible difference from `old` may take."""

    return new[0] > old[0] or (old[0] == new[0] == 0 and new[1] > old[1])


def _next_breaking(version: tuple[int, int, int]) -> str:
    major, minor, _ = version
    return f"0.{minor + 1}.0" if major == 0 else f"{major + 1}.0.0"


def release_tags(root: Path) -> list[str]:
    """The marketplace's release tags, newest first."""

    listed = subprocess.run(["git", "tag", "--list", "marketplace-v*"], cwd=root,
                            capture_output=True, text=True, check=True).stdout.split()
    versions = {tag: tuple(map(int, match.groups())) for tag in listed if (match := _RELEASE_TAG.fullmatch(tag))}
    return sorted(versions, key=lambda tag: versions[tag], reverse=True)


def compare(root: Path, service: Service, branch: str, changelog: Changelog) -> tuple[list[str], list[str]]:
    """What is wrong with one service's specification, and a line on each comparison."""

    path = service.specification
    new = json.loads((root / path).read_text("utf-8"))
    released = next(((tag, text) for tag in release_tags(root) if (text := file_at(root, tag, path))), None)
    earlier = []
    notes = []
    if (landing := file_at(root, merge_base(root, branch), path)) is None:
        notes.append(f"{service.name}: {branch} holds no {path}, so there is none to compare with there")
    else:
        earlier.append((branch, landing))
    if released is None:
        notes.append(f"{service.name}: no release holds {path}, so there is none to compare with there")
    else:
        earlier.append(released)
    problems = []
    for where, text in earlier:
        old = json.loads(text)
        try:
            before, after = _version(old), _version(new)
            found = differences(old, new, changelog)
        except (AttributeError, KeyError, TypeError) as exc:
            raise ComparisonError(f"{path}, here or in {where}, is not a specification "
                                  f"`make check-api-specifications` accepts: {exc!r}") from exc
        notes.append(f"{service.name}: compared with {where}, which holds {old['info']['version']}: "
                     f"{len(found)} incompatible difference(s)")
        if found and not admits_a_break(before, after):
            problems += [f"{service.name}: {problem}" for problem in found]
            problems.append(
                f"{service.name}: an incompatible difference from {where}'s {old['info']['version']} takes "
                f"{_next_breaking(before)} or later, and info.version is {new['info']['version']}")
    return problems, notes


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT, services: Sequence[Service] = SERVICES,
         changelog: Changelog | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default=DEFAULT_BRANCH,
                        help="the branch the change lands on (default: %(default)s)")
    args = parser.parse_args(argv)
    problems: list[str] = []
    try:
        with tempfile.TemporaryDirectory(prefix="oasdiff-") as directory:
            if changelog is None and services:
                changelog = oasdiff_changelog(unpack_oasdiff(Path(directory)))
            for service in services:
                found, notes = compare(root, service, args.base, changelog)
                print("\n".join(notes))
                problems += found
    except (BaseNotFound, ComparisonError, InstallError, OSError, ValueError, http.client.HTTPException,
            tarfile.TarError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if problems:
        print("\n".join(problems))
        return 1
    print(f"OK: {len(services)} specifications take the version their differences from {args.base} "
          "and from the newest release need.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
