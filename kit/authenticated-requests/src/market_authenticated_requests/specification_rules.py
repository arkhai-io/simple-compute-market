"""What the marketplace asks of a service's specification beyond OpenAPI, and which changes
of it break a caller: the two functions the build's checks take from this module.

Each gives sentences naming the operation and the field. A repository whose services this
package admits names the module to the tool that checks its specifications, and the package
knows nothing of the tool."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from typing import Any

from market_authenticated_requests.specification import (
    METHODS,
    OPERATION_EXTENSION,
    SERVICE_EXTENSION,
    SpecificationError,
    read_specification,
    stated_paths,
)

_SERVERS = "servers is stated; a service adds its own from the request's root path"


def _operations(document: Mapping[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Each operation, by the name its clients give it."""

    for path, item in stated_paths(document):
        for method in METHODS:
            if method in item:
                yield str(item[method].get("operationId") or f"{method.upper()} {path}"), item[method]


def problems(document: Mapping[str, Any]) -> Iterator[str]:
    """What a service would refuse of its specification as it starts, and each address the
    specification states: a reader of an answered one takes it from the request."""

    try:
        read_specification(document)
    except SpecificationError as error:
        yield str(error)
    if "servers" in document:
        yield _SERVERS
    for path, item in stated_paths(document):
        if "servers" in item:
            yield f"path {path}: {_SERVERS}"
    for name, stated in _operations(document):
        if "servers" in stated:
            yield f"operation {name}: {_SERVERS}"


def _admission(stated: Mapping[str, Any]) -> dict[str, Any]:
    """What an operation's extension says, with what it may write in two ways written in
    one."""

    declared = dict(stated.get(OPERATION_EXTENSION, {}))
    if "roles" in declared:
        declared["roles"] = sorted(set(declared["roles"]))
    if isinstance(declared.get("resource"), dict):
        declared["resource"] = {"percent_encode": False, **declared["resource"]}
    return declared


def _changed_roles(old: list[str], new: list[str]) -> str:
    changes = (("adds", sorted(set(new) - set(old))), ("removes", sorted(set(old) - set(new))))
    return " and ".join(f"{verb} {', '.join(roles)}" for verb, roles in changes if roles)


def differences(old: Mapping[str, Any], new: Mapping[str, Any]) -> Iterator[str]:
    """Every change of how the service's messages are signed, or of who may call an operation
    and how, whether it admits more callers or fewer. An operation that came or went is not
    named here."""

    for field in ("version", "request_profile", "response_profile"):
        was, now = (document.get(SERVICE_EXTENSION, {}).get(field) for document in (old, new))
        if was != now:
            yield f"{SERVICE_EXTENSION}.{field} was {json.dumps(was)}, and is {json.dumps(now)}"
    after_by_name = dict(_operations(new))
    for name, stated in _operations(old):
        if name not in after_by_name:
            continue
        before, after = _admission(stated), _admission(after_by_name[name])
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
