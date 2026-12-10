"""The provider's routes: registration, the route-definitions document, and the read.

A route is two records written in one transaction: a capacity declaration in
the site ledger — the route's identity as the resource, the profile's offering
mode as its type, its units, pool and enablement, and the domain's resource
block as the single attribute ``api_resource`` — and an endpoint record holding
the address, which enters neither the declaration nor any projection. A
declaration with no endpoint record is no route.

Every registration runs under the key service's mutation lock and then the
ledger's serialization, the order issuance takes them in, so the grants and the
declarations a registration is judged against cannot change before it commits.
The site's own capacity declaration, which would replace a route's declaration
whole, is refused for a route by the ledger a root composes
(``arkhai_api_authority.route_ledger``).

A route-definitions document names routes under a top-level ``routes`` list,
each entry a route with its ``route_id``::

    routes:
      - route_id: weather
        pool_id: default
        capacity: {units: 50000}
        enabled: true                 # optional, default true
        endpoint: {base_url: "https://api.provider.example"}
        resource: {kind: example.v1, service: weather}

An entry replaces the route it names whole, a route the document does not name
is kept, and one refused entry leaves the whole document unapplied. One enabled
route per service identity is judged of the routes as the whole document
leaves them, so the order of its entries does not matter. A startup
applies a document only when its digest differs from the one last applied, so
a route changed by request survives a restart against an unchanged document.
An export is every registered route as such a document, which applies
unchanged; a declaration with no endpoint record is no route, so it is not
exported.
"""

from __future__ import annotations

import hashlib
import logging
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from arkhai_api_contracts.models import (
    Route,
    RouteCapacity,
    RouteDefinitionProblem,
    RouteDefinitionsDiff,
    RouteEndpoint,
    RouteResource,
)
from arkhai_api_contracts.refusals import (
    ROUTE_DECLARATION_CONFLICT,
    ROUTE_POOL_UNKNOWN,
    ROUTE_RESOURCE_INVALID,
    ROUTE_SERVICE_CHANGED,
    ROUTE_SERVICE_TAKEN,
    ROUTE_SERVICE_UNRECORDED,
)
from market_site.declarations import CapacityDeclaration
from market_site.ledger import CapacityConflictError, CapacityLedgerService, UnknownPoolError
from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker

from arkhai_api_authority.keys_service import (
    API_RESOURCE_ATTRIBUTE,
    MUTATION_LOCK,
    stored_service_identity,
)
from arkhai_api_authority.models import CreditGrant, DefinitionDocumentImport, RouteEndpointRecord
from arkhai_api_authority.profile import AuthorityConfig

logger = logging.getLogger(__name__)

ROUTE_DOCUMENT_KIND = "routes"

_UNITS = "units"
_ROOT_FIELDS = frozenset({"routes"})
_PROBLEM_CODES = {
    "missing": "required_field",
    "string_too_short": "required_field",
    "extra_forbidden": "unknown_field",
    "value_error": "invalid_value",
}


class RouteRegistrationError(Exception):
    """A registration refused; ``reason`` is the machine-readable code."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message


class RouteDefinitionsRejected(ValueError):
    """A route-definitions document with problems; nothing was applied."""

    def __init__(self, problems: Sequence[RouteDefinitionProblem]) -> None:
        self.problems = tuple(problems)
        super().__init__(
            "route definitions refused: "
            + "; ".join(f"{p.path} ({p.code}): {p.message}" for p in self.problems)
        )


@dataclass(frozen=True)
class RouteDefinitionsOutcome:
    """What reconciling one document found, and whether it was applied."""

    diff: RouteDefinitionsDiff
    problems: tuple[RouteDefinitionProblem, ...]
    applied: bool = False

    @property
    def valid(self) -> bool:
        return not self.problems


@dataclass(frozen=True)
class _Declaration:
    """A stored declaration as a registration is judged against it."""

    pool_id: str | None
    enabled: bool
    block: Any


def _problem(path: str, code: str, message: str) -> RouteDefinitionProblem:
    return RouteDefinitionProblem(path=path, code=code, message=message)


def _validation_problems(base: str, error: ValidationError, code: str | None = None) -> list[RouteDefinitionProblem]:
    return [
        _problem(
            base + "".join(f".{part}" for part in item["loc"]),
            code or _PROBLEM_CODES.get(item["type"], "invalid_type"),
            item["msg"],
        )
        for item in error.errors()
    ]


def parse_route_definitions(
    yaml_text: str,
) -> tuple[tuple[Route, ...], tuple[RouteDefinitionProblem, ...]]:
    """A document's routes and every structural problem, read without stored state.

    Validation is strict, so a quoted number or boolean is the wrong type. Any
    problem makes the document unappliable.
    """
    try:
        parsed = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        return (), (_problem("$", "invalid_yaml", f"invalid YAML: {exc}"),)
    if not isinstance(parsed, dict):
        return (), (_problem("$", "invalid_type", "YAML root must be a mapping"),)
    problems = [
        _problem(str(name), "unknown_field", f"unknown top-level field '{name}'")
        for name in sorted(set(parsed) - _ROOT_FIELDS, key=str)
    ]
    entries = parsed.get("routes")
    if not isinstance(entries, list):
        problems.append(_problem("routes", "invalid_type", "YAML must have a top-level 'routes' list"))
        return (), tuple(problems)
    routes: list[Route] = []
    first_seen: dict[str, str] = {}
    for index, raw in enumerate(entries):
        base = f"routes[{index}]"
        try:
            route = Route.model_validate(raw, strict=True)
        except ValidationError as exc:
            problems.extend(_validation_problems(base, exc))
            continue
        if route.route_id in first_seen:
            problems.append(
                _problem(
                    f"{base}.route_id",
                    "duplicate_route_id",
                    f"route '{route.route_id}' is also named at {first_seen[route.route_id]}",
                )
            )
            continue
        first_seen[route.route_id] = base
        routes.append(route)
    return tuple(routes), tuple(problems)


def dump_route_definitions(routes: Sequence[Route]) -> str:
    """``routes`` as a route-definitions document that parses back to them.

    Each entry names its ``route_id`` first, then the rest in the model's
    order. Every character beyond printable ASCII is escaped and no line is
    folded, so an identity holding a line separator, or surrounding
    whitespace, survives the round trip.
    """
    entries = []
    for route in routes:
        fields = route.model_dump(mode="json")
        entries.append({"route_id": fields.pop("route_id"), **fields})
    document = {"routes": entries}
    return yaml.safe_dump(document, sort_keys=False, allow_unicode=False, width=2**31 - 1)


class RouteRegistry:
    """The routes an authority holds, over its database and the site ledger it hosts."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        capacity_ledger: CapacityLedgerService,
        *,
        config: AuthorityConfig,
    ) -> None:
        self._session_factory = session_factory
        self._ledger = capacity_ledger
        self._offering_mode = config.profile.offering_mode
        self._resource = config.profile.route_resource
        self._lock = MUTATION_LOCK

    def register(self, route: Route) -> tuple[str, Route]:
        """Register one route whole; answers ``created``, ``updated`` or
        ``unchanged``, and the route as stored.

        Refused with nothing written: a block the domain refuses, a service
        identity another enabled route in the pool has, one other than the
        stored declaration states, and, where that declaration states none, one
        no issuance grant on the resource names.
        """
        with self._lock, self._ledger.serialized():
            stored = self._stored_declarations()
            with self._session_factory() as db:
                change = self._register_in_session(db, stored, route)
                db.commit()
        return change, route.model_copy(update={"resource": stored[route.route_id].block})

    def import_definitions(self, yaml_text: str, *, validate_only: bool) -> RouteDefinitionsOutcome:
        """Reconcile a submitted document, or only report what applying it would do.

        Applied only when no entry is refused and the request asks for it; a
        submitted document reconciles whatever digest a startup recorded, and
        records none.
        """
        with self._lock, self._ledger.serialized():
            stored = self._stored_declarations()
            with self._session_factory() as db:
                outcome = self._reconcile_in_session(db, stored, yaml_text)
                if outcome.valid and not validate_only:
                    db.commit()
                    return RouteDefinitionsOutcome(outcome.diff, outcome.problems, applied=True)
                db.rollback()
        return outcome

    def apply_definitions_document(self, path: Path | None) -> str:
        """Apply the mounted document at startup, once per document digest.

        The digest is recorded in the apply's transaction. A document that
        cannot be applied raises, recording nothing, so the start stops and the
        next one retries.
        """
        if path is None:
            logger.info("Route-definitions import: no path configured — skipped")
            return "not configured"
        if not path.exists():
            raise FileNotFoundError(f"Configured route-definitions file does not exist: {path}")
        yaml_text = path.read_text(encoding="utf-8")
        digest = hashlib.sha256(yaml_text.encode("utf-8")).hexdigest()
        with self._lock, self._ledger.serialized():
            stored = self._stored_declarations()
            with self._session_factory() as db, db.begin():
                recorded = db.get(DefinitionDocumentImport, ROUTE_DOCUMENT_KIND)
                if recorded is not None and recorded.digest == digest:
                    logger.info(
                        "Route-definitions import from %s: unchanged since the last "
                        "reconciliation — not reapplied, so routes changed by request are kept",
                        path,
                    )
                    return "unchanged"
                outcome = self._reconcile_in_session(db, stored, yaml_text)
                if not outcome.valid:
                    raise RouteDefinitionsRejected(outcome.problems)
                if recorded is None:
                    db.add(DefinitionDocumentImport(document_kind=ROUTE_DOCUMENT_KIND, digest=digest))
                else:
                    recorded.digest = digest
        diff = outcome.diff
        detail = f"created={len(diff.created)} updated={len(diff.updated)} unchanged={len(diff.unchanged)}"
        logger.info("Route-definitions import from %s: %s", path, detail)
        return detail

    def list_routes(self) -> list[Route]:
        """Every registered route with its address, by route identity."""
        # A registration holds the ledger's serialization through its commit,
        # so the declarations and the endpoint records are read together.
        with self._ledger.serialized():
            resources = self._ledger.list_resources()
            with self._session_factory() as db:
                addresses = {row.route_id: row.base_url for row in db.query(RouteEndpointRecord)}
        return [
            Route(
                route_id=resource["resource_id"],
                pool_id=resource["pool_id"],
                capacity=RouteCapacity(units=int(resource["capacity"].get(_UNITS, 0))),
                enabled=bool(resource["enabled"]),
                endpoint=RouteEndpoint(base_url=addresses[resource["resource_id"]]),
                resource=dict(resource["attributes"].get(API_RESOURCE_ATTRIBUTE) or {}),
            )
            for resource in sorted(resources, key=lambda item: item["resource_id"])
            if resource["resource_id"] in addresses
        ]

    def export_definitions(self) -> str:
        """Every registered route as a route-definitions document."""
        return dump_route_definitions(self.list_routes())

    def _stored_declarations(self) -> dict[str, _Declaration]:
        return {
            resource["resource_id"]: _Declaration(
                pool_id=resource["pool_id"],
                enabled=bool(resource["enabled"]),
                block=resource["attributes"].get(API_RESOURCE_ATTRIBUTE),
            )
            for resource in self._ledger.list_resources()
        }

    def _service_identity(self, block: Any) -> str | None:
        return stored_service_identity(self._resource, block)

    def _reconcile_in_session(
        self, db: Session, stored: dict[str, _Declaration], yaml_text: str
    ) -> RouteDefinitionsOutcome:
        """Register every entry into the caller's transaction, reporting each refusal.

        Stored state is consulted only for a structurally valid document. Each
        refusal precedes its entry's writes, so the session holds exactly the
        accepted entries, and the caller commits only a valid outcome. One
        enabled route per service identity is judged once every entry is
        written, of the routes as the document leaves them.
        """
        routes, structural = parse_route_definitions(yaml_text)
        if structural:
            return RouteDefinitionsOutcome(RouteDefinitionsDiff(), structural)
        diff = RouteDefinitionsDiff()
        problems: list[RouteDefinitionProblem] = []
        for index, route in enumerate(routes):
            try:
                change = self._register_in_session(db, stored, route, judge_identity=False)
            except RouteRegistrationError as exc:
                problems.append(_problem(f"routes[{index}]", exc.reason, exc.message))
                continue
            getattr(diff, change).append(route.route_id)
        problems.extend(self._shared_identities(db, stored, routes))
        return RouteDefinitionsOutcome(diff, tuple(problems))

    def _shared_identities(
        self, db: Session, stored: dict[str, _Declaration], routes: Sequence[Route]
    ) -> list[RouteDefinitionProblem]:
        """Each entry the document leaves sharing a service identity with another enabled route of its pool.

        A collision among routes the document does not name is not the
        document's, and is not reported.
        """
        registered = {route_id for (route_id,) in db.query(RouteEndpointRecord.route_id)}
        holders: dict[tuple[str | None, str], list[str]] = {}
        for route_id, declaration in stored.items():
            identity = self._service_identity(declaration.block)
            if declaration.enabled and route_id in registered and identity is not None:
                holders.setdefault((declaration.pool_id, identity), []).append(route_id)
        problems: list[RouteDefinitionProblem] = []
        for index, route in enumerate(routes):
            declaration = stored.get(route.route_id)
            if declaration is None or not declaration.enabled:
                continue
            identity = self._service_identity(declaration.block)
            others = sorted(set(holders.get((declaration.pool_id, identity), [])) - {route.route_id})
            if others:
                problems.append(
                    _problem(
                        f"routes[{index}]",
                        ROUTE_SERVICE_TAKEN,
                        f"route {route.route_id!r} would serve {identity!r} in pool "
                        f"{declaration.pool_id!r} beside {', '.join(repr(other) for other in others)}",
                    )
                )
        return problems

    def _register_in_session(
        self, db: Session, stored: dict[str, _Declaration], route: Route, *, judge_identity: bool = True
    ) -> str:
        """Judge and write one route; ``stored`` follows what the session has written.

        A document's entries leave ``judge_identity`` to the judgement of the
        whole document.
        """
        try:
            resource: RouteResource = self._resource.model_validate(route.resource, strict=True)
        except ValidationError as exc:
            raise RouteRegistrationError(
                ROUTE_RESOURCE_INVALID,
                "; ".join(f"{p.path}: {p.message}" for p in _validation_problems("resource", exc)),
            ) from exc
        identity = resource.service_identity
        existing = stored.get(route.route_id)
        stated = None if existing is None else self._service_identity(existing.block)
        if stated is not None:
            if stated != identity:
                raise RouteRegistrationError(
                    ROUTE_SERVICE_CHANGED,
                    f"route {route.route_id!r} serves {stated!r}, and a route's service "
                    f"identity does not change; register {identity!r} under another route",
                )
        else:
            recorded = sorted(
                {
                    service
                    for (service,) in db.query(CreditGrant.service).filter(
                        CreditGrant.resource_id == route.route_id,
                        CreditGrant.fulfillment_id.isnot(None),
                    )
                    if service
                }
            )
            if recorded and identity not in recorded:
                raise RouteRegistrationError(
                    ROUTE_SERVICE_UNRECORDED,
                    f"resource {route.route_id!r} was sold as {', '.join(repr(s) for s in recorded)}, "
                    f"and no issuance grant on it names {identity!r}",
                )
            # A recorded identity is admitted as it was sold; a new one is held to the stricter form.
            if not recorded and (
                identity != identity.strip()
                or any(unicodedata.category(character) == "Cc" for character in identity)
            ):
                raise RouteRegistrationError(
                    ROUTE_RESOURCE_INVALID,
                    f"service identity {identity!r} must have no surrounding whitespace and no control character",
                )
        addresses = {row.route_id: row for row in db.query(RouteEndpointRecord)}
        if route.enabled and judge_identity:
            for other_id, other in stored.items():
                if (
                    other_id != route.route_id
                    and other.enabled
                    and other.pool_id == route.pool_id
                    and other_id in addresses
                    and self._service_identity(other.block) == identity
                ):
                    raise RouteRegistrationError(
                        ROUTE_SERVICE_TAKEN,
                        f"route {other_id!r} in pool {route.pool_id!r} already serves {identity!r}",
                    )
        block = resource.model_dump(mode="json", exclude_none=True)
        declaration = CapacityDeclaration(
            resource_id=route.route_id,
            pool_id=route.pool_id,
            resource_type=self._offering_mode,
            capacity={_UNITS: route.capacity.units},
            attributes={API_RESOURCE_ATTRIBUTE: block},
            enabled=route.enabled,
        )
        try:
            declared = self._ledger.declaration_change_in_session(db, declaration)
            if declared != "unchanged":
                self._ledger.register_declaration_in_session(db, declaration)
        except UnknownPoolError as exc:
            raise RouteRegistrationError(ROUTE_POOL_UNKNOWN, str(exc)) from exc
        except CapacityConflictError as exc:
            raise RouteRegistrationError(ROUTE_DECLARATION_CONFLICT, str(exc)) from exc
        address = addresses.get(route.route_id)
        if address is None:
            db.add(RouteEndpointRecord(route_id=route.route_id, base_url=route.endpoint.base_url))
            change = "created"
        elif address.base_url != route.endpoint.base_url or declared != "unchanged":
            address.base_url = route.endpoint.base_url
            change = "updated"
        else:
            change = "unchanged"
        db.flush()
        stored[route.route_id] = _Declaration(pool_id=route.pool_id, enabled=route.enabled, block=block)
        return change
