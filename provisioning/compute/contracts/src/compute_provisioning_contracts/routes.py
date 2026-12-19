"""The signed route contracts of the compute provisioning family.

Each contract names a route's method and path, the operation a request states,
the object it acts on where it has one, the caller roles it admits, and how an
exact retry of it is resolved. The provisioning service's request authentication
and every typed client bind requests from these, so the two cannot disagree. The
family's own routes are ``PROVISIONING_ROUTE_CONTRACTS``; a domain, an
implementation, or another capability served by the same service declares its
routes as plain data in its own package, and the service assembles every
declaration into one ``ProvisioningRouteTable``.

A route's operation has a target exactly when its contract binds a resource from
the path or the body; a request to an operation with none states no resource.
Every route declares ``exact_retry`` (:class:`market_identity.ExactRetry`), with no
default: ``rerun`` only where the domain recognises a repeat as applied, so a
re-run after any later write changes nothing, and ``recorded`` otherwise.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from market_identity import ExactRetry

_RERUN = ExactRetry.RERUN
_RECORDED = ExactRetry.RECORDED

#: The signed operation of ``POST /api/v1/system/time``, the time-setting
#: operation the service verifies without its request's freshness while its
#: source is injected.
PROVISIONING_TIME_OPERATION = "provisioning_system_time"


class ProvisioningRouteResolutionError(ValueError):
    """A request resolved to no route contract, naming the case that failed.

    Each case carries the status and headers of its answer: 404 for an unknown
    path, 405 naming the methods served at a known one, and 400 for a body that
    names no resource the route binds.
    """

    status_code: int = 400

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail

    @property
    def headers(self) -> dict[str, str]:
        return {}


class ProvisioningRouteNotFound(ProvisioningRouteResolutionError):
    """No contract names the request's path."""

    status_code = 404


class ProvisioningRouteMethodNotAllowed(ProvisioningRouteResolutionError):
    """A contract names the path, under other methods only."""

    status_code = 405

    def __init__(self, detail: str, *, allowed_methods: tuple[str, ...]) -> None:
        super().__init__(detail)
        self.allowed_methods = allowed_methods

    @property
    def headers(self) -> dict[str, str]:
        return {"Allow": ", ".join(self.allowed_methods)}


class ProvisioningRouteResourceUnbound(ProvisioningRouteResolutionError):
    """The route matches, but its body does not name the resource it binds."""

    status_code = 400

    def __init__(self, detail: str, *, field: str) -> None:
        super().__init__(detail)
        self.field = field


# A route pattern is a sequence of path segments, each a literal, a ``[^/]+``
# named capture, or a finite alternation of literals, optionally ended by
# ``/?``. Kept this small so two contracts can be compared for overlap segment
# by segment; a route that needs more is a reason to adopt an established
# path-template grammar and its matcher, not to widen this one.
_LITERAL = r"[A-Za-z0-9_~-]+"
_SEGMENT = re.compile(
    r"/(?:"
    r"(?P<capture>\(\?P<[A-Za-z_][A-Za-z0-9_]*>\[\^/\]\+\))"
    rf"|(?P<alternation>\((?:\?P<[A-Za-z_][A-Za-z0-9_]*>|\?:)"
    rf"(?P<options>{_LITERAL}(?:\|{_LITERAL})+)\))"
    rf"|(?P<literal>{_LITERAL})"
    r")"
)
_OPTIONAL_SLASH = "/?"
# A pattern compiled with a flag, such as ignoring case, matches paths its
# text does not say, so the comparison over that text would miss an overlap.
_DEFAULT_FLAGS = re.compile("").flags


@dataclass(frozen=True, slots=True)
class _Segment:
    """One path segment a pattern matches: its literals, or ``None`` for any
    non-empty value, as a ``[^/]+`` capture matches."""

    literals: frozenset[str] | None = None

    def meets(self, other: _Segment) -> bool:
        """Whether one value can match both segments."""
        mine, theirs = self.literals, other.literals
        if mine is None:
            return theirs is None or any(theirs)
        if theirs is None:
            return any(mine)
        return not mine.isdisjoint(theirs)


_TRAILING_SLASH = _Segment(frozenset({""}))


def _path_forms(operation: str, pattern: str) -> tuple[tuple[_Segment, ...], ...]:
    """The segment sequences a pattern matches, refusing one outside the grammar.

    A pattern ending in ``/?`` matches two: without the slash, and with it as an
    empty last segment.
    """

    optional = pattern.endswith(_OPTIONAL_SLASH)
    body = pattern[: -len(_OPTIONAL_SLASH)] if optional else pattern
    segments: list[_Segment] = []
    position = 0
    while position < len(body):
        matched = _SEGMENT.match(body, position)
        if matched is None:
            raise ValueError(
                f"route {operation!r} pattern {pattern!r} is outside the route "
                "grammar: literal segments, [^/]+ named captures, finite "
                "alternations of literals, and a terminal /?"
            )
        if matched.group("capture") is not None:
            segments.append(_Segment())
        elif matched.group("alternation") is not None:
            segments.append(_Segment(frozenset(matched.group("options").split("|"))))
        else:
            segments.append(_Segment(frozenset({matched.group("literal")})))
        position = matched.end()
    if not segments:
        raise ValueError(f"route {operation!r} pattern {pattern!r} names no path")
    forms = (tuple(segments),)
    if optional:
        forms += (tuple(segments) + (_TRAILING_SLASH,),)
    return forms


def _overlap(
    first: ProvisioningRouteContract, second: ProvisioningRouteContract
) -> bool:
    """Whether one method and path can match both contracts."""

    if first.method != second.method:
        return False
    return any(
        len(left) == len(right)
        and all(a.meets(b) for a, b in zip(left, right))
        for left in _path_forms(first.operation, first.pattern.pattern)
        for right in _path_forms(second.operation, second.pattern.pattern)
    )


@dataclass(frozen=True, slots=True)
class ProvisioningRouteContract:
    method: str
    pattern: re.Pattern[str]
    operation: str
    body_resource: str | None = None
    path_resource: str | tuple[str, ...] | None = None
    # The caller roles the route admits, the required role first. Every
    # contract in a ``ProvisioningRouteTable`` carries them; a contract built
    # without them takes its roles from the family's operation sets.
    roles: tuple[str, ...] = ()
    # How an exact retry is resolved; required, so a route cannot be declared
    # without saying whether its domain recognises a repeat.
    exact_retry: ExactRetry = field(kw_only=True)

    def __post_init__(self) -> None:
        if not isinstance(self.exact_retry, ExactRetry):
            raise TypeError(
                f"route {self.operation!r} declares no exact-retry resolution: "
                f"exact_retry must be an ExactRetry, not {self.exact_retry!r}"
            )

    @property
    def has_target(self) -> bool:
        """Whether the route's operation acts on one object, which its requests
        state as their resource."""

        return self.body_resource is not None or self.path_resource is not None

    def matches(self, method: str, path: str) -> re.Match[str] | None:
        """The path's match when the method and the whole path are this route's."""

        if method.upper() != self.method:
            return None
        return self.pattern.fullmatch(path)

    def resource(self, matched: re.Match[str], body: Any) -> str | None:
        """The object a matched request acts on, or ``None`` for an operation with
        no target.

        Raises :class:`ProvisioningRouteResourceUnbound` when the route binds its
        resource from a body that does not name one.
        """

        if self.body_resource is not None:
            if not isinstance(body, dict):
                raise ProvisioningRouteResourceUnbound(
                    f"{self.operation} requires a JSON object request body "
                    f"naming body.{self.body_resource}",
                    field=self.body_resource,
                )
            resource = body.get(self.body_resource)
            if not isinstance(resource, str) or not resource:
                raise ProvisioningRouteResourceUnbound(
                    f"{self.operation} requires body.{self.body_resource}",
                    field=self.body_resource,
                )
            return resource
        if isinstance(self.path_resource, tuple):
            return "/".join(matched.group(name) for name in self.path_resource)
        if self.path_resource is not None:
            return matched.group(self.path_resource)
        return None

    def serves_template(self, method: str, path_template: str) -> bool:
        """Whether a route served at ``path_template`` -- an OpenAPI path, its
        parameters written ``{name}`` -- under ``method`` admits requests through
        this contract: some request could match both."""

        if method.upper() != self.method:
            return False
        template = _template_forms(path_template)
        return any(
            len(left) == len(right) and all(a.meets(b) for a, b in zip(left, right))
            for left in _path_forms(self.operation, self.pattern.pattern)
            for right in template
        )

    @property
    def required_role(self) -> str:
        return self.allowed_roles[0]

    @property
    def allowed_roles(self) -> tuple[str, ...]:
        return self.roles or _family_roles(self.operation)


def _template_forms(path_template: str) -> tuple[tuple[_Segment, ...], ...]:
    """The segment sequences an OpenAPI path template matches: a ``{name}``
    segment matches any value, a literal itself, and a trailing slash is an
    empty last segment."""

    segments = path_template.split("/")[1:]
    return (
        tuple(
            _Segment() if segment.startswith("{") and segment.endswith("}") else _Segment(frozenset({segment}))
            for segment in segments
        ),
    )


PROVISIONING_ROUTE_CONTRACTS = (
    ProvisioningRouteContract(
        "GET",
        re.compile(r"/api/v1/contract/leases"),
        "provisioning_lease_list",
        exact_retry=_RERUN,
    ),
    ProvisioningRouteContract(
        "GET",
        re.compile(r"/api/v1/contract/leases/(?P<reservation_id>[^/]+)"),
        "provisioning_lease_get",
        path_resource="reservation_id",
        exact_retry=_RERUN,
    ),
    ProvisioningRouteContract(
        "POST",
        re.compile(
            r"/api/v1/contract/leases/(?P<reservation_id>[^/]+)/release-oversight"
        ),
        "provisioning_lease_release_oversight",
        path_resource="reservation_id",
        exact_retry=_RERUN,
    ),
    ProvisioningRouteContract(
        "POST",
        re.compile(
            r"/api/v1/contract/leases/(?P<reservation_id>[^/]+)/terminate"
        ),
        "provisioning_lease_terminate",
        path_resource="reservation_id",
        exact_retry=_RERUN,
    ),
    ProvisioningRouteContract(
        "POST",
        re.compile(
            r"/api/v1/contract/leases/(?P<reservation_id>[^/]+)/retry-release"
        ),
        "provisioning_lease_retry_release",
        path_resource="reservation_id",
        exact_retry=_RECORDED,
    ),
    ProvisioningRouteContract(
        "POST",
        re.compile(
            r"/api/v1/contract/leases/(?P<reservation_id>[^/]+)/force-release"
        ),
        "provisioning_lease_force_release",
        path_resource="reservation_id",
        exact_retry=_RERUN,
    ),
    ProvisioningRouteContract(
        "POST",
        re.compile(r"/api/v1/fulfillment/schedule"),
        "provisioning_fulfillment_schedule",
        body_resource="capacity_reservation_id",
        exact_retry=_RERUN,
    ),
    ProvisioningRouteContract(
        "POST",
        re.compile(r"/api/v1/fulfillment/begin"),
        "provisioning_fulfillment_begin",
        body_resource="capacity_reservation_id",
        exact_retry=_RERUN,
    ),
    ProvisioningRouteContract(
        "POST",
        re.compile(
            r"/api/v1/fulfillment/(?P<fulfillment_id>[^/]+)/begin-teardown"
        ),
        "provisioning_fulfillment_teardown",
        path_resource="fulfillment_id",
        exact_retry=_RERUN,
    ),
    ProvisioningRouteContract(
        "GET",
        re.compile(r"/api/v1/fulfillment/(?P<fulfillment_id>[^/]+)/status"),
        "provisioning_fulfillment_status",
        path_resource="fulfillment_id",
        exact_retry=_RERUN,
    ),
    ProvisioningRouteContract(
        "GET",
        re.compile(r"/api/v1/fulfillment/(?P<fulfillment_id>[^/]+)/result"),
        "provisioning_fulfillment_result",
        path_resource="fulfillment_id",
        exact_retry=_RERUN,
    ),
    ProvisioningRouteContract(
        "GET",
        re.compile(r"/api/v1/fulfillment/(?P<fulfillment_id>[^/]+)/endpoint-identity"),
        "provisioning_fulfillment_endpoint_identity",
        path_resource="fulfillment_id",
        exact_retry=_RERUN,
    ),
    # System and job administration.
    ProvisioningRouteContract(
        "POST",
        re.compile(r"/api/v1/identity/rotations/(?P<trust_role>admin|seller)"),
        "provisioning_identity_rotate",
        path_resource="trust_role",
        exact_retry=_RERUN,
    ),
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/system/status"), "provisioning_system_status", exact_retry=_RERUN),
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/system/health"), "provisioning_system_health", exact_retry=_RERUN),
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/system/version"), "provisioning_system_version", exact_retry=_RERUN),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/system/check-leases"), "provisioning_check_leases", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/system/fulfillment-convergence/run-cycle"), "provisioning_fulfillment_convergence", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/system/fulfillment-convergence/advance-cycle"), "provisioning_fulfillment_convergence_advance", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/system/fulfillment-convergence/pause"), "provisioning_fulfillment_convergence_pause", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/system/fulfillment-convergence/resume"), "provisioning_fulfillment_convergence_resume", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/system/lease-watchdog/pause"), "provisioning_lease_watchdog_pause", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/system/lease-watchdog/resume"), "provisioning_lease_watchdog_resume", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/system/event-delivery/run-cycle"), "provisioning_event_delivery_cycle", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/system/event-delivery/pause"), "provisioning_event_delivery_pause", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/system/event-delivery/resume"), "provisioning_event_delivery_resume", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/system/capacity-reservation-watchdog/run-cycle"), "provisioning_capacity_reservation_watchdog_cycle", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/system/capacity-reservation-watchdog/pause"), "provisioning_capacity_reservation_watchdog_pause", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/system/capacity-reservation-watchdog/resume"), "provisioning_capacity_reservation_watchdog_resume", exact_retry=_RECORDED),
    # Operator events: the recorded events, their delivery state, and resuming
    # a parked destination.
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/events/?"), "provisioning_events_list", exact_retry=_RERUN),
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/events/deliveries"), "provisioning_event_deliveries", exact_retry=_RERUN),
    ProvisioningRouteContract(
        "POST",
        re.compile(r"/api/v1/events/destinations/(?P<destination>[^/]+)/resume"),
        "provisioning_event_destination_resume",
        path_resource="destination",
        exact_retry=_RECORDED,
    ),
    # Sets an injected service's time; a wall-time service mounts no such route.
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/system/time"), PROVISIONING_TIME_OPERATION, exact_retry=_RERUN),
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/jobs/?"), "provisioning_jobs_list", exact_retry=_RERUN),
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/jobs/(?P<job_id>[^/]+)"), "provisioning_job_status", path_resource="job_id", exact_retry=_RERUN),
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/jobs/(?P<job_id>[^/]+)/credentials"), "provisioning_job_credentials_admin", path_resource="job_id", exact_retry=_RERUN),
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/jobs/(?P<job_id>[^/]+)/logs"), "provisioning_job_logs", path_resource="job_id", exact_retry=_RERUN),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/jobs/(?P<job_id>[^/]+)/cancel"), "provisioning_job_cancel_admin", path_resource="job_id", exact_retry=_RERUN),
    # Host registry administration.
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/hosts/?"), "provisioning_hosts_list", exact_retry=_RERUN),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/hosts/?"), "provisioning_host_create", exact_retry=_RERUN),
    # Two segments below ``/hosts``, so no ``/hosts/{host}`` route matches
    # either and no host name is reserved by them.
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/hosts/definitions/export"), "provisioning_host_definitions_export", exact_retry=_RERUN),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/hosts/definitions/import"), "provisioning_host_definitions_import", exact_retry=_RECORDED),
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/hosts/(?P<host>[^/]+)"), "provisioning_host_get", path_resource="host", exact_retry=_RERUN),
    ProvisioningRouteContract("PUT", re.compile(r"/api/v1/hosts/(?P<host>[^/]+)"), "provisioning_host_update", path_resource="host", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/hosts/(?P<host>[^/]+)/enable"), "provisioning_host_enable", path_resource="host", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/hosts/(?P<host>[^/]+)/disable"), "provisioning_host_disable", path_resource="host", exact_retry=_RECORDED),
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/hosts/(?P<host>[^/]+)/connectivity"), "provisioning_host_connectivity", path_resource="host", exact_retry=_RERUN),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/hosts/(?P<host>[^/]+)/host-keys/capture"), "provisioning_host_key_capture", path_resource="host", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/fulfillment/validate"), "provisioning_fulfillment_validate", body_resource="capacity_reservation_id", exact_retry=_RERUN),
    # Relay administration. A pattern matches the whole path and a capture no
    # slash, so the bare relay id never matches a token, enable, disable,
    # leases, or grant-key path.
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/relays/?"), "provisioning_relays_list", exact_retry=_RERUN),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/relays/?"), "provisioning_relay_create", exact_retry=_RERUN),
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/relays/(?P<relay_id>[^/]+)"), "provisioning_relay_get", path_resource="relay_id", exact_retry=_RERUN),
    ProvisioningRouteContract("PATCH", re.compile(r"/api/v1/relays/(?P<relay_id>[^/]+)"), "provisioning_relay_update", path_resource="relay_id", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/relays/(?P<relay_id>[^/]+)/token"), "provisioning_relay_rotate_token", path_resource="relay_id", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/relays/(?P<relay_id>[^/]+)/enable"), "provisioning_relay_enable", path_resource="relay_id", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/relays/(?P<relay_id>[^/]+)/disable"), "provisioning_relay_disable", path_resource="relay_id", exact_retry=_RECORDED),
    ProvisioningRouteContract("GET", re.compile(r"/api/v1/relays/(?P<relay_id>[^/]+)/leases"), "provisioning_relay_leases", path_resource="relay_id", exact_retry=_RERUN),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/relays/(?P<relay_id>[^/]+)/grant-keys/stage"), "provisioning_relay_grant_key_stage", path_resource="relay_id", exact_retry=_RECORDED),
    ProvisioningRouteContract("POST", re.compile(r"/api/v1/relays/(?P<relay_id>[^/]+)/grant-keys/activate"), "provisioning_relay_grant_key_activate", path_resource="relay_id", exact_retry=_RERUN),
    # Shared mock-profile job controls remain authenticated when mounted.
    ProvisioningRouteContract("GET", re.compile(r"/test/jobs/summary"), "provisioning_test_jobs_summary", exact_retry=_RERUN),
    ProvisioningRouteContract("GET", re.compile(r"/test/jobs/drain"), "provisioning_test_jobs_drain", exact_retry=_RERUN),
    ProvisioningRouteContract("GET", re.compile(r"/test/jobs/(?P<job_id>[^/]+)/wait"), "provisioning_test_job_wait", path_resource="job_id", exact_retry=_RERUN),

)

# Operations only the administrator may call. Every other family route admits
# the seller and the administrator: the administrator can do everything on this
# service. A storefront addresses its own leases by reservation id, so the lease
# list, which shows every storefront's leases, and the operator's release
# controls are the administrator's alone.
ADMIN_PROVISIONING_OPERATIONS = frozenset(
    {
        "provisioning_lease_list",
        "provisioning_lease_release_oversight",
        "provisioning_lease_retry_release",
        "provisioning_lease_force_release",
        "provisioning_system_status",
        "provisioning_system_health",
        "provisioning_system_version",
        "provisioning_check_leases",
        "provisioning_fulfillment_convergence",
        "provisioning_fulfillment_convergence_advance",
        "provisioning_fulfillment_convergence_pause",
        "provisioning_fulfillment_convergence_resume",
        "provisioning_lease_watchdog_pause",
        PROVISIONING_TIME_OPERATION,
        "provisioning_identity_rotate",
        "provisioning_lease_watchdog_resume",
        "provisioning_event_delivery_cycle",
        "provisioning_event_delivery_pause",
        "provisioning_event_delivery_resume",
        "provisioning_capacity_reservation_watchdog_cycle",
        "provisioning_capacity_reservation_watchdog_pause",
        "provisioning_capacity_reservation_watchdog_resume",
        # Events name every storefront's leases and the deployment's sinks.
        "provisioning_events_list",
        "provisioning_event_deliveries",
        "provisioning_event_destination_resume",
        "provisioning_jobs_list",
        "provisioning_job_status",
        "provisioning_job_credentials_admin",
        "provisioning_job_logs",
        "provisioning_job_cancel_admin",
        "provisioning_hosts_list",
        "provisioning_host_create",
        "provisioning_host_definitions_export",
        "provisioning_host_definitions_import",
        "provisioning_host_get",
        "provisioning_host_update",
        "provisioning_host_enable",
        "provisioning_host_disable",
        "provisioning_host_connectivity",
        "provisioning_host_key_capture",
        # Relays are operator infrastructure, and no storefront administers them.
        "provisioning_relays_list",
        "provisioning_relay_create",
        "provisioning_relay_get",
        "provisioning_relay_update",
        "provisioning_relay_rotate_token",
        "provisioning_relay_enable",
        "provisioning_relay_disable",
        "provisioning_relay_leases",
        "provisioning_relay_grant_key_stage",
        "provisioning_relay_grant_key_activate",
        "provisioning_test_jobs_summary",
        "provisioning_test_jobs_drain",
        "provisioning_test_job_wait",
    }
)

PROVISIONING_ROLES = frozenset({"seller", "admin"})


def _family_roles(operation: str) -> tuple[str, ...]:
    """The roles of one of the family's own routes, from its operation sets."""

    if operation in ADMIN_PROVISIONING_OPERATIONS:
        return ("admin",)
    return ("seller", "admin")


# The family's own routes, each carrying its roles as every contract in a
# table does. A compute domain declares the routes it mounts in its own package.
PROVISIONING_ROUTE_CONTRACTS = tuple(
    replace(contract, roles=_family_roles(contract.operation))
    for contract in PROVISIONING_ROUTE_CONTRACTS
)

_DECLARATION_KEYS = frozenset(
    {
        "method",
        "path",
        "operation",
        "roles",
        "exact_retry",
        "body_resource",
        "path_resource",
    }
)


def route_contract_from_declaration(
    declaration: ProvisioningRouteContract | Mapping[str, Any],
) -> ProvisioningRouteContract:
    """Build a route contract from a domain's plain-data declaration.

    A contribution declares its routes as mappings, so its package needs no
    more of this one than this function's input: ``method``, ``path``,
    ``operation``, ``roles``, ``exact_retry`` (``"rerun"`` or ``"recorded"``),
    and optionally ``path_resource`` (a group name, or a list of them joined
    with ``/``) or ``body_resource``, naming the object the operation acts on;
    a route naming neither has no target. ``path`` is matched against the whole
    path and is written in the route grammar: ``/``-separated literal segments,
    ``(?P<name>[^/]+)`` captures, finite alternations of literal segments such
    as ``(?P<name>admin|seller)``, and optionally a terminal ``/?``. A pattern
    outside it is refused, naming the route. A declaration must name its roles,
    because the family's operation sets know no domain's routes, and every route
    the provisioning service serves admits the administrator; and it must name
    its exact-retry resolution, which has no default.
    """

    if isinstance(declaration, ProvisioningRouteContract):
        contract = declaration
    else:
        unknown = sorted(set(declaration) - _DECLARATION_KEYS)
        if unknown:
            raise ValueError(f"route declaration has unknown keys: {unknown}")
        operation = str(declaration["operation"])
        try:
            exact_retry = ExactRetry(declaration["exact_retry"])
        except (KeyError, ValueError) as exc:
            raise ValueError(
                f"route {operation!r} must declare exact_retry as one of "
                f"{sorted(member.value for member in ExactRetry)}"
            ) from exc
        path_resource = declaration.get("path_resource")
        if isinstance(path_resource, (list, tuple)):
            path_resource = tuple(str(name) for name in path_resource)
        contract = ProvisioningRouteContract(
            str(declaration["method"]).upper(),
            re.compile(str(declaration["path"])),
            operation,
            body_resource=declaration.get("body_resource"),
            path_resource=path_resource,
            roles=tuple(declaration.get("roles") or ()),
            exact_retry=exact_retry,
        )
    if contract.pattern.flags != _DEFAULT_FLAGS:
        raise ValueError(
            f"route {contract.operation!r} pattern {contract.pattern.pattern!r} "
            "is outside the route grammar: it is compiled with flags"
        )
    _path_forms(contract.operation, contract.pattern.pattern)
    if contract.body_resource is not None and contract.path_resource is not None:
        raise ValueError(
            f"route {contract.operation!r} binds its resource from the path or the body, not both"
        )
    roles = contract.roles
    if (
        not roles
        or len(set(roles)) != len(roles)
        or not set(roles) <= PROVISIONING_ROLES
    ):
        raise ValueError(
            f"route {contract.operation!r} must name its roles from "
            f"{sorted(PROVISIONING_ROLES)} without repetition"
        )
    if "admin" not in roles:
        raise ValueError(
            f"route {contract.operation!r} must admit admin: every route the "
            "provisioning service serves admits the administrator"
        )
    return contract


class ProvisioningRouteTable:
    """The route contracts one provisioning service authenticates.

    Assembled from the family's routes and each contribution's declarations. Every
    operation and every ``(method, path)`` route appears once. Within one
    contribution the first matching contract decides, as its owner ordered
    them. Two contracts of different contributions that one method and path
    could both match are refused when the table is composed, before the
    service accepts traffic, because neither owner can say which operation
    such a request means; so no request is claimed by two contributions.
    """

    def __init__(
        self,
        *contributions: Iterable[ProvisioningRouteContract | Mapping[str, Any]],
    ) -> None:
        groups: list[tuple[ProvisioningRouteContract, ...]] = []
        operations: set[str] = set()
        routes: set[tuple[str, str]] = set()
        for contribution in contributions:
            group = tuple(route_contract_from_declaration(item) for item in contribution)
            for contract in group:
                if contract.operation in operations:
                    raise ValueError(f"duplicate route operation {contract.operation!r}")
                route = (contract.method, contract.pattern.pattern)
                if route in routes:
                    raise ValueError(f"duplicate route {route[0]} {route[1]}")
                operations.add(contract.operation)
                routes.add(route)
            for earlier in groups:
                for contract in group:
                    for claimed in earlier:
                        if _overlap(contract, claimed):
                            raise ValueError(
                                f"routes {claimed.operation!r} and "
                                f"{contract.operation!r} of different "
                                f"contributions both match {contract.method} "
                                f"{claimed.pattern.pattern} and "
                                f"{contract.pattern.pattern}"
                            )
            groups.append(group)
        self._contracts = tuple(contract for group in groups for contract in group)

    @property
    def contracts(self) -> tuple[ProvisioningRouteContract, ...]:
        return self._contracts

    def contract(self, method: str, path: str) -> ProvisioningRouteContract:
        """The contract serving a method and path, binding no body.

        Raises :class:`ProvisioningRouteNotFound` or
        :class:`ProvisioningRouteMethodNotAllowed`.
        """

        allowed: set[str] = set()
        for contract in self.contracts:
            if contract.matches(method, path) is not None:
                return contract
            if contract.pattern.fullmatch(path) is not None:
                allowed.add(contract.method)
        if allowed:
            raise ProvisioningRouteMethodNotAllowed(
                f"{method.upper()} is not served at {path}",
                allowed_methods=tuple(sorted(allowed)),
            )
        raise ProvisioningRouteNotFound(
            f"no authenticated provisioning contract for {method} {path}"
        )

    def resolve(
        self, method: str, path: str, body: Any = None
    ) -> tuple[ProvisioningRouteContract, str | None]:
        """The contract serving a request and the object it acts on, ``None``
        for an operation with no target.

        ``body`` is the request's decoded JSON body, read only by a route that
        binds its resource from the body. Raises the
        :class:`ProvisioningRouteResolutionError` naming why a request resolves
        to no contract: an unknown path, a path served only under other
        methods, or a body that does not name the route's resource.
        """

        contract = self.contract(method, path)
        matched = contract.matches(method, path)
        assert matched is not None
        return contract, contract.resource(matched, body)

    def declares(self, method: str, path_template: str) -> bool:
        """Whether a route served at an OpenAPI ``path_template`` under ``method``
        admits its requests through a contract of this table."""

        return any(contract.serves_template(method, path_template) for contract in self.contracts)


PROVISIONING_ROUTE_TABLE = ProvisioningRouteTable(PROVISIONING_ROUTE_CONTRACTS)


def assemble_provisioning_route_table(
    *declarations: Iterable[ProvisioningRouteContract | Mapping[str, Any]],
) -> ProvisioningRouteTable:
    """The family's routes plus each contribution's declared routes."""

    return ProvisioningRouteTable(PROVISIONING_ROUTE_CONTRACTS, *declarations)


def resolve_provisioning_route_contract(
    method: str,
    path: str,
    body: Any = None,
    *,
    table: ProvisioningRouteTable | None = None,
) -> tuple[ProvisioningRouteContract, str | None]:
    """Return the exact authenticated route contract and bound resource.

    ``table`` defaults to the family's own routes; a caller reaching another
    owner's routes passes a table assembled with that owner's declarations.
    """

    return (table or PROVISIONING_ROUTE_TABLE).resolve(method, path, body)


def resolve_provisioning_route(
    method: str,
    path: str,
    body: Any = None,
    *,
    table: ProvisioningRouteTable | None = None,
) -> tuple[str, str | None]:
    """Return the authority-owned semantic operation and resource."""

    contract, resource = resolve_provisioning_route_contract(
        method, path, body, table=table
    )
    return contract.operation, resource
