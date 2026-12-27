#!/usr/bin/env python3
"""Check the inventory of the market's public API, `sdk/contracts/coverage.json`.

The inventory has one row for each method and path an application serves, saying which
client bindings support it. `check` starts from the applications themselves: it imports
each one in its own project environment, in every optional configuration, reads the
routes it mounts, and refuses an inventory that disagrees with them or with the
discovery contract.

`routes` is what `check` runs in an application's environment: it prints that
application's mounted routes as JSON.

The inventory's fields and rules are `sdk/contracts/README.md`.

Usage: `make check-sdk-coverage`.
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
from collections.abc import Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "sdk" / "contracts" / "coverage.json"
DOCUMENT = ROOT / "sdk" / "contracts" / "discovery" / "openapi.json"
WHEELHOUSE = ROOT / ".dist"

DEFAULT = "default"
SUPPORTED, PENDING, EXCLUDED = "supported", "pending", "excluded"
STATUSES = (SUPPORTED, PENDING, EXCLUDED)
#: Every exclusion the inventory admits; `_is_internal` decides which routes are of it.
DOCUMENTATION, TEST_CONTROL = "documentation", "test-control"
EXCLUSIONS = (DOCUMENTATION, TEST_CONTROL)
DOCUMENTATION_PATHS = frozenset({"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"})
ROW_FIELDS = frozenset({"application", "method", "path", "signed_operations", "configuration", "consumers", "status"})
#: Who may call a route that admits no caller role.
UNSIGNED_CONSUMERS = (["admin"], ["anyone"])
#: What a developer's shell lends an application being imported, beside uv's own
#: variables; any other could carry a setting of a service and change what it mounts.
INHERITED = ("PATH", "HOME", "LANG", "TMPDIR", "SSL_CERT_FILE", "XDG_CACHE_HOME", "XDG_DATA_HOME")
ENUMERATION_WORKERS = 4


class CoverageError(Exception):
    """An application's routes could not be read, or the inventory is malformed."""


@dataclass(frozen=True)
class Configuration:
    """An optional configuration an application may be started in.

    `test_only` says that only tests and local stacks run it, so the routes only it
    mounts are controls for tests. `keyset_setting` names the setting of an encryption
    keyset the application refuses to be imported without.
    """

    name: str
    environment: Mapping[str, str]
    test_only: bool = False
    keyset_setting: str | None = None


@dataclass(frozen=True)
class Application:
    """An HTTP application of the runtime service map, and how it is imported.

    `contracts` names, as `module:attribute`, the route contracts of an application
    whose routes do not each declare their own operation.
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
            Configuration("injected-time", {self.time_setting: "injected"}, test_only=True),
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
        contracts=("compute_provisioning_service.main:provisioning_route_table",),
        optional=(Configuration("mock-profile", {"ACTIVE_PROFILES": "mock"}, test_only=True),),
    ),
)


@dataclass(frozen=True, order=True)
class Route:
    """A mounted route: its method and path, the operations it declares, and the caller
    roles it admits. A public route declares an operation and admits no role; one
    outside the request signature has neither."""

    method: str
    path: str
    signed_operations: tuple[str, ...] = ()
    roles: tuple[str, ...] = ()


#: The routes of each application, by its name and the configuration's.
Mounted = Mapping[str, Mapping[str, Sequence[Route]]]


def _new_keyset() -> str:
    """A fresh keyset, which encrypts nothing: a setting holding one is validated on import."""

    from tink import aead, json_proto_keyset_format, secret_key_access  # Lazy: the registry's environment has it.
    from tink.testing import keyset_builder  # Lazy: the registry's environment has it.

    aead.register()
    builder = keyset_builder.new_keyset_builder()
    builder.set_primary_key(builder.add_new_key(aead.aead_key_templates.AES256_GCM))
    return json_proto_keyset_format.serialize(builder.keyset_handle(), secret_key_access.TOKEN)


def mounted_routes(application: Application, configuration: Configuration) -> list[Route]:
    """The routes `application` mounts, imported in this process, which
    `enumerate_routes` started with the configuration's environment.

    Only the application's own environment has the packages imported here.
    """

    from market_authenticated_requests import application as served  # Lazy: that environment alone has it.
    from market_authenticated_requests import dependency  # Lazy: that environment alone has it.

    if configuration.keyset_setting:
        os.environ[configuration.keyset_setting] = _new_keyset()
    module = importlib.import_module(application.module)
    contracts = [contract for name in application.contracts for contract in _contracts(name)]

    def admission(dependant: Any) -> Any:
        kinds = (dependency.RouteAdmission, dependency.PublicAdmission, dependency.ContractAdmission)
        if isinstance(dependant.call, kinds):
            return dependant.call
        return next((found for child in dependant.dependencies if (found := admission(child))), None)

    routes = []
    for route in served.served_routes(module.app):
        declared = admission(route.dependant) if hasattr(route, "dependant") else None
        # A page's route answers HEAD beside GET without declaring another operation.
        for method in sorted(set(route.methods or ()) - {"HEAD"}):
            if isinstance(declared, dependency.PublicAdmission):
                found = [(declared.binding.operation, ())]
            elif isinstance(declared, dependency.RouteAdmission):
                found = [(declared.operation, declared.roles)]
            elif declared is not None:
                found = _pool_override_operations(method, route.path)
            else:
                found = [(contract.operation, contract.roles or contract.allowed_roles)
                         for contract in _deciding(contracts, method, route.path)]
            routes.append(Route(
                method, route.path,
                tuple(sorted({operation for operation, _ in found})),
                tuple(sorted({role for _, roles in found for role in roles})),
            ))
    return sorted(routes)


def _contracts(name: str) -> Sequence[Any]:
    module, attribute = name.split(":")
    contracts = getattr(importlib.import_module(module), attribute)
    return getattr(contracts, "contracts", contracts)


def _deciding(contracts: Sequence[Any], method: str, path: str) -> Sequence[Any]:
    """The contract that decides the route's requests, or none.

    A contract serves a template when some request could match both, so one for a
    literal path also serves a parameter's template beside it. An ordinary value in each
    parameter tells them apart, and the first contract matching a request decides it.
    """

    serving = [contract for contract in contracts if contract.serves_template(method, path)]
    if len(serving) > 1:
        request = re.sub(r"\{[^}]*\}", "value", path)
        serving = [contract for contract in serving if contract.pattern.fullmatch(request)]
        if not serving:
            raise CoverageError(f"{method} {path} is served by several contracts, and which decides it cannot be told")
    return serving[:1]


def _pool_override_operations(method: str, path: str) -> list[tuple[str, frozenset[str]]]:
    """The operations of a pool-override route, which its query tells apart."""

    import market_pool_overrides  # Lazy: only a storefront's environment has it.

    if path != market_pool_overrides.POOL_OVERRIDES_PATH:
        raise CoverageError(f"{method} {path} binds its operation from the request, by a contract this check cannot read")
    return [(route.operation, route.roles) for route in market_pool_overrides.POOL_OVERRIDE_ROUTES.values()
            if route.method == method]


def enumerate_routes(application: Application, configuration: Configuration) -> list[Route]:
    """The routes `application` mounts in `configuration`, read in its own environment."""

    environment = {name: os.environ[name] for name in os.environ
                   if name in INHERITED or name.startswith("UV_")}
    command = ["uv", "run", "--project", str(ROOT / application.project), "--frozen", "--find-links", str(WHEELHOUSE),
               "python", str(Path(__file__).resolve()), "routes", application.name, configuration.name]
    # A service reads configuration files from its working directory and the user's
    # configuration directory; an empty one keeps a developer's own out of the check.
    with tempfile.TemporaryDirectory(prefix="sdk-coverage-") as empty:
        done = subprocess.run(
            command, cwd=empty, capture_output=True, text=True,
            env={**environment, "XDG_CONFIG_HOME": empty, **application.environment, **configuration.environment},
        )
    if done.returncode != 0:
        raise CoverageError(
            f"{application.name} could not be imported in its {configuration.name} configuration:\n"
            f"{done.stderr.strip()}")
    # Importing an application may print; its routes are the last line.
    routes = json.loads(done.stdout.splitlines()[-1])
    return [Route(r["method"], r["path"], tuple(r["signed_operations"]), tuple(r["roles"])) for r in routes]


def _refresh_environment(application: Application) -> None:
    """Install the wheelhouse's current wheels, since a rebuilt one keeps its version."""

    done = subprocess.run(["make", "-C", str(ROOT / application.project), "reinit"], capture_output=True, text=True)
    if done.returncode != 0:
        raise CoverageError(f"{application.name}'s environment could not be built; run `make dist` first:\n"
                            f"{done.stderr.strip()}")


def enumerate_all(applications: Sequence[Application] = APPLICATIONS) -> Mounted:
    for application in applications:
        _refresh_environment(application)
    pairs = [(application, configuration) for application in applications
             for configuration in application.configurations]
    with ThreadPoolExecutor(ENUMERATION_WORKERS) as pool:
        found = list(pool.map(lambda pair: enumerate_routes(*pair), pairs))
    mounted: dict[str, dict[str, Sequence[Route]]] = {}
    for (application, configuration), routes in zip(pairs, found):
        mounted.setdefault(application.name, {})[configuration.name] = routes
    return mounted


@dataclass(frozen=True)
class _Served:
    route: Route
    #: The optional configuration that alone mounts the route, or None for one the
    #: default configuration mounts.
    configuration: str | None


def _served(configurations: Mapping[str, Sequence[Route]]) -> dict[tuple[str, str], _Served]:
    served = {(r.method, r.path): _Served(r, None) for r in configurations.get(DEFAULT, ())}
    for name, routes in configurations.items():
        for route in routes:
            served.setdefault((route.method, route.path), _Served(route, name))
    return served


def _is_internal(exclusion: str, path: str, configuration: str | None, test_only: frozenset[str]) -> bool:
    if exclusion == DOCUMENTATION:
        return path in DOCUMENTATION_PATHS
    return exclusion == TEST_CONTROL and configuration in test_only


def _malformed(row: Any, languages: Sequence[str]) -> str | None:
    if not isinstance(row, dict) or not ROW_FIELDS <= set(row) <= ROW_FIELDS | {"exclusion"}:
        return f"does not have exactly the fields {', '.join(sorted(ROW_FIELDS))}, and exclusion where excluded"
    status = row["status"]
    if not isinstance(status, dict) or set(status) != set(languages):
        return f"does not give a status for each binding: {', '.join(languages)}"
    if unknown := sorted(set(status.values()) - set(STATUSES)):
        return f"has the unknown status {unknown[0]!r}"
    if not row["consumers"] and "exclusion" not in row:
        return "names no consumer"
    excluded = EXCLUDED in status.values()
    if excluded and set(status.values()) != {EXCLUDED}:
        return "is excluded for one binding and not for another"
    if excluded != ("exclusion" in row):
        return "gives an exclusion reason exactly when it is excluded"
    return None


def problems(
    inventory: Mapping[str, Any],
    mounted: Mounted,
    contract: Mapping[str, tuple[str, str, str]],
    test_only: Mapping[str, frozenset[str]],
) -> Iterator[str]:
    """Why the inventory is refused, each naming its application, method and path.

    `contract` is each signed operation of the discovery contract with the application,
    method and path it describes; `test_only` is each application's configurations that
    no deployment runs.
    """

    languages = inventory["bindings"]
    rows: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in inventory["routes"]:
        name = " ".join(str(row.get(key)) for key in ("application", "method", "path")) if isinstance(row, dict) else str(row)
        if problem := _malformed(row, languages):
            yield f"{name}: the row {problem}"
            continue
        key = (row["application"], row["method"], row["path"])
        if key in rows:
            yield f"{name}: has two rows"
        rows[key] = row

    remaining = dict(rows)
    for application, configurations in mounted.items():
        for (method, path), served in _served(configurations).items():
            name = f"{application} {method} {path}"
            row = remaining.pop((application, method, path), None)
            if row is None:
                where = f" in its {served.configuration} configuration" if served.configuration else ""
                yield f"{name}: is mounted{where} and has no row"
                continue
            if row["configuration"] != served.configuration:
                yield (f"{name}: is mounted by the {served.configuration or DEFAULT} configuration, "
                       f"not {row['configuration'] or DEFAULT}")
            if row["signed_operations"] != list(served.route.signed_operations):
                yield (f"{name}: is served for {json.dumps(list(served.route.signed_operations))}, "
                       f"not {json.dumps(row['signed_operations'])}")
            if served.route.roles and row["consumers"] != list(served.route.roles):
                yield f"{name}: admits {json.dumps(list(served.route.roles))}, not {json.dumps(row['consumers'])}"
            if not served.route.roles and "exclusion" not in row and row["consumers"] not in UNSIGNED_CONSUMERS:
                yield f"{name}: admits no caller role, so its consumers are admin or anyone, not {json.dumps(row['consumers'])}"
            if "exclusion" in row and not _is_internal(
                    row["exclusion"], path, served.configuration, test_only.get(application, frozenset())):
                yield f"{name}: is a public route, and {row['exclusion']!r} does not exclude it"
    for key in remaining:
        yield f"{' '.join(key)}: has a row and is not mounted in any configuration"

    described = {(application, method, path): operation for operation, (application, method, path) in contract.items()}
    for key, operation in described.items():
        row = rows.get(key)
        for language in languages:
            status = row["status"][language] if row else "without a row"
            if status != SUPPORTED:
                yield (f"{' '.join(key)}: {operation} is in the discovery contract, which generates its {language} "
                       f"binding, and is {status}")
    for key, row in rows.items():
        if key not in described and SUPPORTED in row["status"].values():
            yield f"{' '.join(key)}: is supported, and no contract describes it"


def contract_operations(document: Mapping[str, Any]) -> dict[str, tuple[str, str, str]]:
    """Each operation the discovery contract describes, all of them the registry's."""

    return {
        item["x-scm-operation"]["signed_operation"]: ("registry", method.upper(), path)
        for path, methods in document["paths"].items() for method, item in methods.items()
    }


def _check(inventory_path: Path, document_path: Path) -> list[str]:
    inventory = json.loads(inventory_path.read_text("utf-8"))
    document = json.loads(document_path.read_text("utf-8"))
    test_only = {application.name: frozenset(c.name for c in application.configurations if c.test_only)
                 for application in APPLICATIONS}
    return list(problems(inventory, enumerate_all(), contract_operations(document), test_only))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="hold the inventory to the applications")
    routes = commands.add_parser("routes", help="print one application's mounted routes")
    routes.add_argument("application", choices=[application.name for application in APPLICATIONS])
    routes.add_argument("configuration")
    args = parser.parse_args(argv)
    if args.command == "routes":
        application = next(a for a in APPLICATIONS if a.name == args.application)
        configuration = next(c for c in application.configurations if c.name == args.configuration)
        print(json.dumps([vars(route) for route in mounted_routes(application, configuration)]))
        return 0
    try:
        found = _check(INVENTORY, DOCUMENT)
    except (CoverageError, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if found:
        for problem in found:
            print(f"ERROR: {problem}", file=sys.stderr)
        return 1
    print("OK: every route the applications mount has one row in the SDK coverage inventory.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
