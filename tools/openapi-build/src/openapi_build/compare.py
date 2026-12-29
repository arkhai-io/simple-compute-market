"""Refuses an incompatible difference in a specification that its version hides.

Each specification is compared with itself where the checkout left the branch it lands on,
and at the newest release that holds it, both read from Git. What a client sends and reads
is judged by the pinned oasdiff. What the callers' code names, and what oasdiff leaves out,
is judged here."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from openapi_build import documents, history, programs
from openapi_build.documents import Unreadable
from openapi_build.errors import Refused
from openapi_build.programs import Artifact, Fetch
from openapi_build.report import Report, specifications
from openapi_build.rules import Rules
from openapi_build.settings import Service, Settings

PINS_FILE = programs.PINS / "oasdiff.toml"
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


def read_pins() -> dict[str, Artifact]:
    """oasdiff's archive for each platform."""

    archives = programs.read_pins(PINS_FILE)["oasdiff"]["archives"]
    return {name: Artifact(entry["url"], entry["sha256"]) for name, entry in archives.items()}


def unpack_oasdiff(into: Path, *, pins: Mapping[str, Artifact] | None = None, cache: Path | None = None,
                   fetch: Fetch = programs.download, platform: str | None = None) -> Path:
    """Unpack the pinned oasdiff into `into`, and give its program."""

    pin = programs.for_platform("oasdiff", read_pins() if pins is None else pins, platform or programs.platform_name())
    programs.unpack(programs.kept_archive(pin, cache or programs.cache_folder() / "oasdiff", fetch), into)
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
            raise Refused(f"oasdiff failed with exit {done.returncode}: {done.stderr.strip()}")
        changes: Sequence[Mapping[str, Any]] = json.loads(done.stdout)
        return changes

    return changelog


def _comparable(document: Mapping[str, Any], stated: Any) -> Any:
    """`stated`, a part of `document`, without the marks that excuse a change, and with each
    value that may be null written as one schema: oasdiff compares no limit inside a
    parameter's union."""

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
    value: Any = next((branch for branch in union if branch != {"type": "null"}), {})
    if isinstance(value, bool):
        return schema
    if "$ref" in value:
        named = documents.resolved(document, value)
        # An object or a list is left by its name, whose members oasdiff does compare.
        if isinstance(named, bool) or named.get("type") in ("object", "array"):
            return schema
        value = named
    beside = {name: each for name, each in schema.items() if name != "anyOf"}
    if not isinstance(value.get("type"), str) or beside.keys() - _ANNOTATIONS:
        return schema
    if "const" in value:
        value = {**{name: each for name, each in value.items() if name != "const"}, "enum": [value["const"]]}
    values = {"enum": [*value["enum"], None]} if "enum" in value else {}
    return {**value, **beside, **values, "type": [value["type"], "null"]}


def _may_be_a_list(document: Mapping[str, Any], schema: Mapping[str, Any] | bool) -> bool:
    # A schema of true or false admits everything or nothing, and names no list.
    if isinstance(schema, bool) or isinstance(schema := documents.resolved(document, schema), bool):
        return False
    stated = schema.get("type", ())
    return ("items" in schema or stated == "array" or (isinstance(stated, list) and "array" in stated)
            or any(_may_be_a_list(document, branch)
                   for union in ("anyOf", "oneOf", "allOf") for branch in schema.get(union, ())))


#: A parameter's or an answer header's place: its operation, the answer's status or none, and
#: its name.
_Place = tuple[str, str | None, str]


def _schema(stated: Mapping[str, Any]) -> Any:
    """The schema of a parameter or a header, which states one or its one media type's."""

    (media_type,) = stated.get("content", {"": stated}).values()
    return media_type.get("schema", {})


def _values(document: Mapping[str, Any]) -> dict[_Place, Any]:
    """The schema of each parameter and of each answer's header."""

    values: dict[_Place, Any] = {}
    for operation, stated in _operations(document).items():
        for name, parameter in _parameters(document, stated).items():
            values[operation, None, name] = _schema(parameter)
        for status, answer in stated.get("responses", {}).items():
            for name, header in documents.resolved(document, answer).get("headers", {}).items():
                values[operation, status, f"header {name}"] = _schema(documents.resolved(document, header))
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
        beside = {name: each for name, each in stated.items() if name != "content"}
        return {**beside, "schema": {}} if place in places else dict(stated)

    def restated(item: Mapping[str, Any], stated: Mapping[str, Any]) -> dict[str, Any]:
        operation = stated["operationId"]
        parameters = _parameters(document, {"parameters": [*item.get("parameters", ()), *stated.get("parameters", ())]})
        answers = {}
        for status, answer in stated.get("responses", {}).items():
            answer = documents.resolved(document, answer)
            headers = {name: emptied((operation, status, f"header {name}"), documents.resolved(document, header))
                       for name, header in answer.get("headers", {}).items()}
            answers[status] = moved(operation, status, _RESTATED_HEADERS, {**answer, "headers": headers})
        return {
            **stated,
            "parameters": [emptied((operation, None, name), parameter) for name, parameter in parameters.items()],
            "requestBody": moved(operation, None, _RESTATED_PARAMETERS, documents.resolved(document, stated.get("requestBody", {}))),
            "responses": answers,
        }

    return {**document, "paths": {
        path: {member: restated(item, stated) if member in documents.METHODS else stated
               for member, stated in item.items()}
        for path, item in documents.path_items(document)}}


def _both_restated(old: Mapping[str, Any], new: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Both documents, each parameter's value and each answer's header stated as a member of
    a body. Where they stand, oasdiff compares a few limits of a plain value and is silent on
    the rest, such as a constant or what a list holds, which in a body it does compare. One
    that comes or goes is left there, where oasdiff reports it, and so is a parameter whose one
    value became a list, which a caller writes as it did."""

    before, after = _values(old), _values(new)
    places = {place for place in before.keys() & after.keys()
              if place[1] is not None or _may_be_a_list(old, before[place]) or not _may_be_a_list(new, after[place])}
    return _restated(old, places), _restated(new, places)


def _operations(document: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Each operation by its `operationId`, with its method, its path and the parameters it
    shares with its path."""

    return {
        stated["operationId"]: {**stated, "method": method.upper(), "path": path, "parameters": [
            *item.get("parameters", ()), *stated.get("parameters", ())]}
        for path, method, item, stated in documents.operations(document)
    }


def _calling(document: Mapping[str, Any], stated: Mapping[str, Any]) -> dict[str, Any]:
    """How an operation is called: its method, its path, whose parameters' names are the
    clients' arguments, and the keys it asks for."""

    schemes = document.get("components", {}).get("securitySchemes", {})
    security = sorted(
        ({name: {**{key: value for key, value in schemes.get(name, {}).items() if key != "description"}, "scopes": scopes}
          for name, scopes in alternative.items()}
         for alternative in stated.get("security", document.get("security", []))),
        key=lambda alternative: json.dumps(alternative, sort_keys=True))
    return {"method": stated["method"], "path": stated["path"], "security": security}


def _parameters(document: Mapping[str, Any], stated: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    """An operation's parameters, each by where it is sent and its name."""

    parameters = (documents.resolved(document, parameter) for parameter in stated["parameters"])
    return {f"{parameter['in']} parameter {parameter['name']}": parameter for parameter in parameters}


def _writing(document: Mapping[str, Any], stated: Mapping[str, Any]) -> dict[str, str]:
    """How each parameter's value is written in the request, which oasdiff does not compare."""

    written = {}
    for name, parameter in _parameters(document, stated).items():
        if "content" in parameter:
            written[name] = f"written as {', '.join(parameter['content'])}"
            continue
        style = parameter.get("style", "form" if parameter["in"] in ("query", "cookie") else "simple")
        explode = parameter.get("explode", style == "form")
        written[name] = f"written in the style {style}, {'exploded' if explode else 'joined'}"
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


def _calling_differences(old: Mapping[str, Any], new: Mapping[str, Any]) -> Iterator[str]:
    """Every change of how an operation is called."""

    after_by_id = _operations(new)
    for name, stated in _operations(old).items():
        if name not in after_by_id:
            yield f"operation {name}: removed, or given another operationId, which names the clients' method"
            continue
        before, after = _calling(old, stated), _calling(new, after_by_id[name])
        for field, value in before.items():
            if value != after[field]:
                was, now = (json.dumps(side, sort_keys=True) for side in (value, after[field]))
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
        raise Unreadable(f"info.version is {stated!r}, not a MAJOR.MINOR.PATCH version")
    major, minor, patch = map(int, match.groups())
    return major, minor, patch


def admits_a_break(old: tuple[int, int, int], new: tuple[int, int, int]) -> bool:
    """Whether `new` is a version an incompatible difference from `old` may take."""

    return new[0] > old[0] or (old[0] == new[0] == 0 and new[1] > old[1])


def _next_breaking(version: tuple[int, int, int]) -> str:
    major, minor, _ = version
    return f"0.{minor + 1}.0" if major == 0 else f"{major + 1}.0.0"


def _earlier(settings: Settings, service: Service, branch: str, left: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Where the specification is held to compare with, each with its text, and a note on
    where it is not. `left` is the commit where the checkout left the branch."""

    root, path = settings.root, service.specification
    earlier, notes = [], []
    if (landing := history.file_at(root, left, path)) is None:
        notes.append(f"{service.label}: {branch} does not hold it, so there is none to compare with there")
    else:
        earlier.append((branch, landing))
    for tag in history.release_tags(root, settings.release_tags):
        if (released := history.file_at(root, tag, path)) is not None:
            earlier.append((tag, released))
            break
    else:
        notes.append(f"{service.label}: no release holds it, so there is none to compare with there")
    return earlier, notes


def _readable(document: Mapping[str, Any]) -> tuple[int, int, int]:
    """The version of a document, refused where the comparison cannot read it through."""

    with documents.reading():
        differences(document, document, lambda old, new: ())
        return _version(document)


def compare_service(settings: Settings, service: Service, branch: str, left: str, rules: Rules | None,
                    changelog: Changelog) -> tuple[list[str], list[str]]:
    """What is refused of one service's specification, and a note on each comparison."""

    try:
        new = documents.read(settings.root / service.specification)
        after = _readable(new)
    except Unreadable as exc:
        return [f"{service.label}: {exc}"], []
    earlier, notes = _earlier(settings, service, branch, left)
    refusals = []
    for where, text in earlier:
        try:
            old = documents.parse(text)
            before = _readable(old)
        except Unreadable as exc:
            # No edit of the checkout's file could mend what is there.
            notes.append(f"{service.label}: not compared with what {where} holds: {exc}")
            continue
        found: list[str] = []
        try:
            found += differences(old, new, changelog)
            found += rules.differences(old, new) if rules else ()
        except Refused as exc:
            refusals.append(f"{service.label}: compared with {where}: {exc}")
        notes.append(f"{service.label}: compared with {where}, which holds {old['info']['version']}: "
                     f"{len(found)} incompatible difference(s)")
        if found and not admits_a_break(before, after):
            refusals += [f"{service.label}: {difference}" for difference in found]
            refusals.append(
                f"{service.label}: an incompatible difference from {where}'s {old['info']['version']} takes "
                f"{_next_breaking(before)} or later, and info.version is {new['info']['version']}")
    return refusals, notes


def compare(settings: Settings, branch: str, rules: Rules | None, changelog: Changelog | None = None) -> Report:
    """Compare every service's specification with the branch's and the newest release's."""

    refusals: list[str] = []
    notes: list[str] = []
    left = history.merge_base(settings.root, branch)
    with tempfile.TemporaryDirectory(prefix="oasdiff-") as directory:
        changelog = changelog or oasdiff_changelog(unpack_oasdiff(Path(directory)))
        for service in settings.services:
            refused, noted = compare_service(settings, service, branch, left, rules, changelog)
            refusals += refused
            notes += noted
    return Report(
        done=f"{specifications(len(settings.services))} compared with {branch} and the newest release: "
             "each version is one its differences may take.",
        refusals=refusals, notes=notes)
