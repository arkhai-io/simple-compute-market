#!/usr/bin/env python3
"""Refuse a service's specification that its application's own routes disagree with.

A service whose routes are declared in its code is imported in its own project
environment, in each configuration that changes what it serves, and compared with its
specification: that each serves the other's operations, and for every operation its
access, signed name, roles, resource, retry rule and the condition it is served under. A
resource is code in the application and a template in the specification, so both are asked
for the resource of the same requests. The keys an operation asks for are not compared:
no declaration of a route names them.

`routes` is what the comparison runs in an application's environment: it prints that
application's routes, and what each declares for the requests given it, as JSON.

Usage: `make compare-service-routes SERVICE=<name>`; it needs the wheels `make dist` builds.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from market_authenticated_requests import (
    DOCUMENTATION_PATHS,
    BoundRequest,
    ContractAdmission,
    MatchedRequest,
    Operation,
    PublicAdmission,
    PublicBinding,
    ResourceUnbound,
    RouteAdmission,
    SpecificationError,
    read_specification,
)
from market_authenticated_requests.application import AuthenticatedApplication, served_routes
from market_identity import ResourceRefused, derive_resource

from api_specifications import ROOT, SERVICES, Service

WHEELHOUSE = ROOT / ".dist"
DEFAULT = "default"
#: What a developer's shell lends an application being imported, beside uv's own
#: variables; any other could carry a setting of a service and change what it mounts.
INHERITED = ("PATH", "HOME", "LANG", "TMPDIR", "SSL_CERT_FILE", "XDG_CACHE_HOME", "XDG_DATA_HOME")
IMPORT_WORKERS = 4
#: How deep a request body made from a schema goes.
_BODY_DEPTH = 6


class ComparisonError(Exception):
    """An application's routes could not be read, or it has no specification."""


@dataclass(frozen=True)
class Configuration:
    """A configuration an application may be started in.

    Its name is the condition of the specification's that holds in it alone; none holds
    in the default. `keyset_setting` names the setting of an encryption keyset the
    application refuses to be imported without.
    """

    name: str
    environment: Mapping[str, str]
    keyset_setting: str | None = None


@dataclass(frozen=True)
class Application:
    """A service's HTTP application, and how it is imported.

    `contracts` names, as `module:attribute`, the site contracts of an application that
    installs their table only where it has an identity, which an import here gives it not.
    """

    name: str
    project: str
    module: str
    time_setting: str
    environment: Mapping[str, str] = field(default_factory=dict)
    contracts: tuple[str, ...] = ()
    optional: tuple[Configuration, ...] = ()

    @property
    def configurations(self) -> tuple[Configuration, ...]:
        return (
            Configuration(DEFAULT, {}),
            Configuration("injected-time", {self.time_setting: "injected"}),
            *self.optional,
        )


APPLICATIONS = (
    Application(
        "registry", "core/registry", "core_registry.main", "TIME_SOURCE",
        optional=(Configuration("rfqs", {"REGISTRY_RFQS_ENABLED": "true"},
                                keyset_setting="REGISTRY_INTRODUCTION_CUSTODY_KEYSET"),),
    ),
    Application(
        "vm-storefront", "domains/vms/storefront", "market_storefront.server", "STOREFRONT_TIME__SOURCE",
        environment={
            "STOREFRONT_STOREFRONT_DOMAINS":
                '@json [{"contribution":"vms","offering_mode":"vm",'
                '"domain_identity":"compute.v1","contract_version":"1.0"}]',
        },
    ),
    Application(
        "bare-metal-storefront", "domains/bare_metal/storefront", "arkhai_bare_metal_storefront.server",
        "STOREFRONT_TIME__SOURCE",
    ),
    Application(
        "api-credits-storefront", "domains/apicredits/storefront", "apicredits_storefront.server",
        "APICREDITS_STOREFRONT_TIME__SOURCE",
    ),
    Application(
        "api-credits-service", "domains/apicredits/service", "apicredits_service.main", "APICREDITS_TIME__SOURCE",
        contracts=(
            "apicredits_service.middleware.route_contracts:CREDITS_ROUTE_CONTRACTS",
            "market_site.auth:CAPACITY_ROUTE_CONTRACTS",
        ),
    ),
    Application(
        "compute-provisioning", "provisioning/compute/service", "compute_provisioning_service.main",
        "PROVISIONING_TIME__SOURCE",
        optional=(Configuration("mock-profile", {"ACTIVE_PROFILES": "mock"}),),
    ),
)


@dataclass(frozen=True)
class Probe:
    """A request both sides are asked the declaration of: a value for each parameter of
    its path, in order, its raw query, and its body. An `example` is one the
    specification gives; the others are made from its schemas."""

    path_values: tuple[str, ...]
    query: str
    body: str
    example: bool = False


@dataclass(frozen=True)
class Declared:
    """What one request is held to. `resource` is `None` where it has none, and `unbound`
    says why it names none though its operation has a target."""

    access: str
    operation: str | None = None
    roles: tuple[str, ...] = ()
    exact_retry: str | None = None
    resource: str | None = None
    unbound: str | None = None


@dataclass(frozen=True)
class Route:
    """A route an application serves, and what it declares for each request asked."""

    method: str
    path: str
    declared: tuple[Declared, ...]


#: A path's parameter, and its name before any converter.
_PARAMETER = re.compile(r"\{([^}:]*)[^}]*\}")


def template(path: str) -> str:
    """A path without its parameters' names, which the two sides may give differently."""

    return _PARAMETER.sub("{}", path)


# --- In the application's environment ----------------------------------------------------


def served(app: Any, contracts: Sequence[Any], probes: Mapping[str, Sequence[Probe]]) -> list[Route]:
    """The routes of `app`, and what each declares for the probes given it, by its method
    and path."""

    table = _table(app, contracts)
    routes = []
    for route in served_routes(app):
        if route.path in DOCUMENTATION_PATHS:
            continue
        admission = _admission(route.dependant) if hasattr(route, "dependant") else None
        # A page's route answers HEAD beside GET without declaring another operation.
        for method in sorted(set(route.methods or ()) - {"HEAD"}):
            asked = probes.get(f"{method} {template(route.path)}", ())
            routes.append(Route(method, route.path, tuple(
                _declared(admission, table, method, route.path, probe) for probe in asked)))
    return routes


@dataclass(frozen=True)
class _Table:
    """How an application that admits before its routes binds a request, and which of its
    routes, by method and path template, it marks as open."""

    bind: Callable[[MatchedRequest], Any]
    unauthenticated: Callable[[str, str], bool]


def _table(app: Any, contracts: Sequence[Any]) -> _Table | None:
    if contracts:
        from market_site.auth import SiteRouteTable  # Lazy: a service holding a site's ledger alone has it.

        site = SiteRouteTable(contracts)
        return _Table(lambda request: site.resolve(request.method, request.path, request.body),
                      lambda method, path: not site.declares(method, path))
    if not isinstance(app, AuthenticatedApplication) or app._bind is None:
        return None
    # What the admission core itself binds each request by, whichever table it is of.
    return _Table(app._bind, app._unauthenticated)


def _admission(dependant: Any) -> RouteAdmission | PublicAdmission | ContractAdmission | None:
    if isinstance(dependant.call, (RouteAdmission, PublicAdmission, ContractAdmission)):
        return dependant.call
    return next((found for child in dependant.dependencies if (found := _admission(child))), None)


def _declared(admission: Any, table: _Table | None, method: str, path: str, probe: Probe) -> Declared:
    """What the route's own declaration says of the request, in any of the forms one takes:
    a route's, a public operation's, a contract's for each request, or a table's."""

    if isinstance(admission, PublicAdmission):
        return Declared("public", admission.binding.operation)
    if admission is None and (table is None or table.unauthenticated(method, path)):
        return Declared("unsigned")
    names = _PARAMETER.findall(path)
    params = dict(zip(names, probe.path_values, strict=True))
    body = probe.body.encode()
    try:
        if isinstance(admission, RouteAdmission):
            binding = admission._binding(BoundRequest(method, params, probe.query, body))
        elif isinstance(admission, ContractAdmission):
            binding = admission._bind(BoundRequest(method, params, probe.query, body))
        else:
            assert table is not None
            requested = _PARAMETER.sub(lambda name: params[name[1]], path)
            binding = table.bind(MatchedRequest(method, path, params, requested, probe.query, body))
    except Exception as refused:  # An application's own code, which may fail on a request it is not given.
        reason = refused.detail if isinstance(refused, ResourceUnbound) else f"{type(refused).__name__}: {refused}"
        if isinstance(admission, RouteAdmission):
            return Declared("signed", admission.operation, tuple(sorted(admission.roles)),
                            admission.exact_retry.value, unbound=reason)
        return Declared("signed", unbound=reason)
    if isinstance(binding, PublicBinding):
        return Declared("public", binding.operation)
    return Declared("signed", binding.operation, tuple(sorted(binding.roles)), binding.exact_retry.value,
                    binding.resource)


def _new_keyset() -> str:
    """A fresh keyset, which encrypts nothing: a setting holding one is validated on import."""

    from tink import aead, json_proto_keyset_format, secret_key_access  # Lazy: the registry's environment has it.
    from tink.testing import keyset_builder  # Lazy: the registry's environment has it.

    aead.register()
    builder = keyset_builder.new_keyset_builder()
    builder.set_primary_key(builder.add_new_key(aead.aead_key_templates.AES256_GCM))
    return json_proto_keyset_format.serialize(builder.keyset_handle(), secret_key_access.TOKEN)


def print_routes(application: Application, configuration: Configuration, probes: Mapping[str, Any]) -> None:
    """Import `application` in this process, which `read_routes` started with the
    configuration's environment, and print what it serves."""

    if configuration.keyset_setting:
        os.environ[configuration.keyset_setting] = _new_keyset()
    app = importlib.import_module(application.module).app
    contracts = [contract for name in application.contracts for contract in _named(name)]
    asked = {route: [Probe(**{**probe, "path_values": tuple(probe["path_values"])}) for probe in stated]
             for route, stated in probes.items()}
    print(json.dumps([asdict(route) for route in served(app, contracts, asked)]))


def _named(name: str) -> Any:
    module, attribute = name.split(":")
    return getattr(importlib.import_module(module), attribute)


# --- Starting the applications -----------------------------------------------------------


def read_routes(application: Application, configuration: Configuration,
                probes: Mapping[str, Sequence[Probe]]) -> list[Route]:
    """The routes `application` serves in `configuration`, read in its own environment."""

    environment = {name: os.environ[name] for name in os.environ
                   if name in INHERITED or name.startswith("UV_")}
    # A service reads configuration files from its working directory and the user's
    # configuration directory; an empty one keeps a developer's own out of the comparison.
    with tempfile.TemporaryDirectory(prefix="service-routes-") as empty, \
            tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8") as asked:
        json.dump({route: [asdict(probe) for probe in stated] for route, stated in probes.items()}, asked)
        asked.flush()
        done = subprocess.run(
            ["uv", "run", "--project", str(ROOT / application.project), "--frozen", "--find-links", str(WHEELHOUSE),
             "python", str(Path(__file__).resolve()), "routes", application.name, configuration.name, asked.name],
            cwd=empty, capture_output=True, text=True,
            env={**environment, "XDG_CONFIG_HOME": empty, **application.environment, **configuration.environment},
        )
    if done.returncode != 0:
        raise ComparisonError(
            f"{application.name} could not be imported in its {configuration.name} configuration:\n"
            f"{done.stderr.strip()}")
    # Importing an application may print; its routes are the last line.
    return [Route(route["method"], route["path"], tuple(
        Declared(**{**declared, "roles": tuple(declared["roles"])}) for declared in route["declared"]))
        for route in json.loads(done.stdout.splitlines()[-1])]


def read_every_configuration(application: Application, probes: Mapping[str, Sequence[Probe]]) -> dict[str, list[Route]]:
    """The routes of `application` in each of its configurations, by its name."""

    # A rebuilt wheel keeps its version, so the wheelhouse's current ones are installed anew.
    done = subprocess.run(["make", "-C", str(ROOT / application.project), "reinit"], capture_output=True, text=True)
    if done.returncode != 0:
        raise ComparisonError(f"{application.name}'s environment could not be built; run `make dist` first:\n"
                              f"{done.stderr.strip()}")
    configurations = application.configurations
    with ThreadPoolExecutor(IMPORT_WORKERS) as pool:
        found = pool.map(lambda configuration: read_routes(application, configuration, probes), configurations)
        return {configuration.name: routes for configuration, routes in zip(configurations, found)}


# --- The specification's side ------------------------------------------------------------


def _resolved(document: Mapping[str, Any], stated: Any) -> Any:
    while isinstance(stated, dict) and "$ref" in stated:
        reference, stated = stated["$ref"], document
        for step in reference.removeprefix("#/").split("/"):
            stated = stated[step.replace("~1", "/").replace("~0", "~")]
    return stated


def _sample(document: Mapping[str, Any], schema: Any, name: str, *, required_only: bool = False, end: str = "",
            depth: int = 0) -> Any:
    """A value of `schema`, its text naming where it stands and closed with `end`, so that a
    resource read from another member is another resource."""

    def sample(part: Any, where: str = name) -> Any:
        return _sample(document, part, where, required_only=required_only, end=end, depth=depth + 1)

    schema = _resolved(document, schema)
    if not isinstance(schema, dict) or depth > _BODY_DEPTH:
        return name + end
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    # What a union or a composition gives, beside the members the schema states itself.
    parts = [sample(part) for part in schema.get("allOf", ())]
    for union in ("anyOf", "oneOf"):
        parts += [sample(branch) for branch in schema.get(union, ()) if branch != {"type": "null"}][:1]
    if parts and not all(isinstance(part, dict) for part in parts):
        return parts[0]
    stated = schema.get("type", "object" if parts or schema.keys() & {"properties", "required"} else "string")
    kind = next((each for each in stated if each != "null"), "null") if isinstance(stated, list) else stated
    if kind == "object":
        own = {key: sample(member, f"{name}.{key}") for key, member in schema.get("properties", {}).items()
               if not required_only or key in schema.get("required", ())}
        return {key: value for part in (*parts, own) for key, value in part.items()}
    if kind == "array":
        return [sample(schema.get("items"), f"{name}.item")]
    return {"integer": 1, "number": 1.5, "boolean": True, "null": None}.get(kind, name + end)


#: What closes a value in the request that shows how a resource encodes: a separator, a
#: space and a percent sign, and in a value no path holds, a slash.
_ODD_IN_PATH, _ODD = ":1 %", ":1 /%"


def _examples(document: Mapping[str, Any], stated: Mapping[str, Any]) -> list[Any]:
    """The examples a parameter or a body gives, in order."""

    named = [_resolved(document, example) for example in stated.get("examples", {}).values()]
    # One given by its address alone, `externalValue`, is not read.
    return [example["value"] for example in named if "value" in example] + ([stated["example"]] if "example" in stated else [])


def probes_of(document: Mapping[str, Any], operation: Operation) -> tuple[Probe, ...]:
    """The requests both sides are asked: with each example the operation's parameters and
    body give, with every member and with the required alone, with values a resource may
    encode, and, where it takes a body, with an empty one."""

    item = document["paths"][operation.path]
    stated = item[operation.method.lower()]
    names = tuple(segment.text for segment in operation.segments if segment.parameter)
    parameters = [_resolved(document, each) for each in (*item.get("parameters", ()), *stated.get("parameters", ()))]
    in_path = {each["name"]: each for each in parameters if each["in"] == "path"}
    in_query = {each["name"]: each for each in parameters if each["in"] == "query"}
    media = (_resolved(document, stated.get("requestBody")) or {}).get("content", {}).get("application/json")

    def value(parameter: Mapping[str, Any], name: str, *, end: str = "", example: int | None = None) -> Any:
        if example is not None and (given := _examples(document, parameter)):
            return given[min(example, len(given) - 1)]
        return _sample(document, parameter.get("schema"), name, end=end)

    def path(**how: Any) -> tuple[str, ...]:
        return tuple(str(value(in_path.get(name, {}), name, **how)) for name in names)

    def query(*, required_only: bool = False, **how: Any) -> str:
        values = {name: value(each, name, **how) for name, each in in_query.items()
                  if each.get("required") or not required_only}
        return "?" + urlencode(values, doseq=True) if values else ""

    def body(*, required_only: bool = False, end: str = "", example: int | None = None) -> str:
        if media is None:
            return ""
        if example is not None and (given := _examples(document, media)):
            return json.dumps(given[min(example, len(given) - 1)])
        return json.dumps(_sample(document, media.get("schema"), "body", required_only=required_only, end=end))

    given = max(len(_examples(document, each)) for each in ({}, media or {}, *in_path.values(), *in_query.values()))
    return tuple(dict.fromkeys((
        *(Probe(path(example=i), query(example=i), body(example=i), example=True) for i in range(given)),
        Probe(path(), query(), body()),
        Probe(path(end=_ODD_IN_PATH), query(end=_ODD), body(end=_ODD)),
        Probe(path(), query(required_only=True), body(required_only=True)),
        *([] if media is None else [Probe(path(), query(), "{}")]),
    )))


def _stated(operation: Operation, probe: Probe) -> Declared:
    """What the specification says of the request."""

    resource = unbound = None
    if operation.resource is not None:
        names = [segment.text for segment in operation.segments if segment.parameter]
        try:
            resource = derive_resource(operation.resource, path_params=dict(zip(names, probe.path_values, strict=True)),
                                       query=probe.query, body=probe.body.encode())
        except ResourceRefused as refused:
            unbound = refused.detail
    return Declared(
        operation.access.value, operation.signed_operation, tuple(sorted(operation.roles)),
        operation.exact_retry.value if operation.exact_retry else None, resource, unbound)


# --- The comparison ----------------------------------------------------------------------


def _key(method: str, path: str) -> str:
    return f"{method} {template(path)}"


def differences(document: Mapping[str, Any], serving: Mapping[str, Sequence[Route]]) -> list[str]:
    """Where the specification and the routes served in each configuration disagree, each
    naming its operation, or the route no operation declares."""

    specification = read_specification(document)
    found = [f"condition {condition}: no configuration the application is read in is named for it"
             for condition in specification.conditions if condition not in serving]
    served_in: dict[str, dict[str, Route]] = {}
    for configuration, routes in serving.items():
        for route in routes:
            # The first of two routes for one path is the one that answers.
            served_in.setdefault(_key(route.method, route.path), {}).setdefault(configuration, route)
    for operation in specification.operations:
        routes = served_in.pop(_key(operation.method, operation.path), {})
        name = f"operation {operation.operation_id}"
        if not routes:
            found.append(f"{name}: the application serves no {operation.method} {operation.path}")
            continue
        expected = list(serving) if operation.served_when is None else [operation.served_when]
        if list(routes) != expected:
            found.append(f"{name}: served_when is {operation.served_when or 'absent'}, "
                         f"and the application serves it in: {', '.join(routes)}")
        asked = probes_of(document, operation)
        found += dict.fromkeys(
            f"{name}: {problem}" for route in routes.values() for problem in _declaration_problems(operation, asked, route))
    for routes in served_in.values():
        route = next(iter(routes.values()))
        found.append(f"the application serves {route.method} {route.path}, which no operation declares, "
                     f"in: {', '.join(routes)}")
    return found


def _declaration_problems(operation: Operation, asked: Sequence[Probe], route: Route) -> Iterator[str]:
    """Each field whose value differs, once, by the first request that shows it."""

    if all(actual.operation is None and actual.unbound is not None for actual in route.declared):
        yield (f"the application refuses every request asked ({route.declared[0].unbound}), so what it declares is "
               "not known; give the operation an example it takes")
        return
    answers = [(probe, _stated(operation, probe), actual)
               for probe, actual in zip(asked, route.declared, strict=True)]
    if operation.resource is not None and all(stated.unbound is not None for _, stated, _ in answers):
        yield "no request asked names the resource it states, so that is not compared; give the operation an example"
    seen = set()
    for probe, stated, actual in answers:
        compared: list[tuple[str, Any, Any]] = [("access", stated.access, actual.access)]
        if stated.access == actual.access:
            # A contract that cannot bind a request says nothing else of it.
            if actual.operation is not None or actual.unbound is None:
                compared += [
                    ("signed_operation", stated.operation, actual.operation),
                    ("roles", ", ".join(stated.roles), ", ".join(actual.roles)),
                    ("exact_retry", stated.exact_retry, actual.exact_retry),
                ]
            # An application's own code may ask more of a value than its schema says, which
            # is no difference where the specification gives a request it takes.
            made_up = actual.unbound is not None and not probe.example and any(each.example for each in asked)
            if (stated.unbound is None or actual.unbound is None) and not made_up:
                compared.append(("resource", _resource_text(stated), _resource_text(actual)))
        for field_, before, after in compared:
            if before != after and field_ not in seen:
                seen.add(field_)
                request = f", for {_probe_text(operation, probe)}" if field_ == "resource" else ""
                yield f"{field_} is {before} in the specification, and {after} in the application{request}"


def _resource_text(declared: Declared) -> str:
    if declared.unbound is not None:
        return f"refused ({declared.unbound})"
    return "null" if declared.resource is None else repr(declared.resource)


def _probe_text(operation: Operation, probe: Probe) -> str:
    values = iter(probe.path_values)
    path = _PARAMETER.sub(lambda _: next(values), operation.path)
    return f"{operation.method} {path}{probe.query}" + (f" with the body {probe.body}" if probe.body else "")


def _compare(name: str, services: Sequence[Service]) -> list[str]:
    service = next((each for each in services if each.name == name), None)
    application = next((each for each in APPLICATIONS if each.name == name), None)
    if service is None or application is None:
        missing = "SERVICES (scripts/api_specifications.py)" if service is None else "APPLICATIONS (scripts/compare_service_routes.py)"
        raise ComparisonError(f"{name!r} is not in {missing}")
    document = json.loads((ROOT / service.specification).read_text("utf-8"))
    probes = {_key(operation.method, operation.path): probes_of(document, operation)
              for operation in read_specification(document).operations}
    return differences(document, read_every_configuration(application, probes))


def main(argv: Sequence[str] | None = None, *, services: Sequence[Service] = SERVICES) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    compared = commands.add_parser("compare", help="hold a service's specification to its application")
    compared.add_argument("service")
    routes = commands.add_parser("routes", help="print what one application serves, in its environment")
    routes.add_argument("application")
    routes.add_argument("configuration")
    routes.add_argument("probes", type=Path)
    args = parser.parse_args(argv)
    if args.command == "routes":
        application = next(each for each in APPLICATIONS if each.name == args.application)
        configuration = next(each for each in application.configurations if each.name == args.configuration)
        print_routes(application, configuration, json.loads(args.probes.read_text("utf-8")))
        return 0
    try:
        found = _compare(args.service, services)
    except (ComparisonError, SpecificationError, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if found:
        print("\n".join(found))
        return 1
    print(f"OK: {args.service}'s specification says what its application serves, in every configuration.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
