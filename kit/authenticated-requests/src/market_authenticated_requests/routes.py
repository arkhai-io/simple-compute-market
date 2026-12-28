"""What a route declares to the admission core, in either form.

Every authenticated route binds an operation and, where the operation acts on one
object, that object's identifier as its resource; the route, not the request, says
whether its operation has a target. It admits a set of caller roles, and declares
how an exact retry is resolved, with no default (:class:`market_identity.ExactRetry`).
A public operation's route binds its operation alone (:class:`PublicBinding`): it
has no target, admits no role, and reserves nothing. A route that admits through a
contract table, or by the declaration its service's specification gives it, before the
application runs is in the middleware form; one that admits inside the application, through its
:class:`~market_authenticated_requests.dependency.RouteAdmission`, or a public
operation's :class:`~market_authenticated_requests.dependency.PublicAdmission`, is in
the dependency form.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from market_identity import ExactRetry

#: Where an application documents its API: the pages FastAPI adds, and the document
#: they show, which FastAPI or the service's own route answers.
DOCUMENTATION_PATHS = ("/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc")


@dataclass(frozen=True)
class RouteBinding:
    """What one admitted route binds and declares.

    ``resource`` is ``None`` for an operation with no target object, such as a
    publication or a collection read: a request to it states no resource.
    """

    operation: str
    resource: str | None
    roles: frozenset[str]
    exact_retry: ExactRetry

    def __post_init__(self) -> None:
        if self.resource == "":
            raise ValueError(
                f"route {self.operation} binds an empty resource; an operation with no target binds None"
            )
        if not isinstance(self.exact_retry, ExactRetry):
            raise TypeError(
                f"route {self.operation} declares no exact-retry resolution: "
                f"exact_retry must be an ExactRetry, not {self.exact_retry!r}"
            )
        if not self.roles:
            raise ValueError(f"route {self.operation} admits no role")


@dataclass(frozen=True)
class PublicBinding:
    """A public operation's route: its operation, which acts on no target.

    Its request states a request identity and carries no signature, audience,
    origin or content digest, and its answer is signed over that identity; nothing is reserved, since a public operation
    changes nothing and has nothing to replay.
    """

    operation: str

    def __post_init__(self) -> None:
        if not self.operation:
            raise ValueError("a public route binds its operation")


class RouteNotServed(Exception):
    """No route serves the request's path, or none its method there."""

    def __init__(self, *, allowed_methods: Iterable[str] = ()) -> None:
        super().__init__("no route serves the request")
        self.allowed_methods = tuple(sorted(allowed_methods))

    @property
    def status_code(self) -> int:
        return 405 if self.allowed_methods else 404


class ResourceUnbound(Exception):
    """The route the request reached derives its resource from values the request lacks.

    ``operation`` is the route's, where the route binding the request knows it.
    """

    def __init__(self, detail: str, *, operation: str | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        self.operation = operation


@dataclass(frozen=True)
class MatchedRequest:
    """A request beside the route the application matched it to.

    ``template`` is that route's path template and ``path_params`` the decoded values
    the match gave its parameters, whatever root path the request arrived under.
    ``path`` is the path as it arrived, root path included; ``query`` is the raw query
    suffix, ``?`` and the query as received or empty; ``body`` is the exact body.
    """

    method: str
    template: str
    path_params: Mapping[str, str]
    path: str
    query: str
    body: bytes


BindRequest = Callable[[MatchedRequest], RouteBinding | PublicBinding]
"""How an application admitted before it runs binds a matched request. Raises
:class:`RouteNotServed` or :class:`ResourceUnbound`."""


class RouteTable(Protocol):
    """The middleware form's routes: how a request is bound, and what is declared."""

    def resolve(self, method: str, path: str, body: bytes) -> RouteBinding | PublicBinding:
        """The binding of the route serving the request, a public operation's
        included.

        Raises :class:`RouteNotServed` or :class:`ResourceUnbound`.
        """
        ...

    def declares(self, method: str, path_template: str) -> bool:
        """Whether a route of the application, by its method and path template,
        is one this table binds, as a declared or a public route."""
        ...


@dataclass(frozen=True)
class Unauthenticated:
    """The routes an authority serves without authentication, by path.

    Health and the OpenAPI document everywhere, and an injected time route only
    where its authority does not sign it. A time-setting route the authority
    signs carries a declaration instead.
    """

    paths: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def of(cls, *paths: str, documentation: bool = True) -> Unauthenticated:
        return cls(frozenset(paths) | (frozenset(DOCUMENTATION_PATHS) if documentation else frozenset()))

    def marks(self, path_template: str) -> bool:
        return path_template in self.paths


ResourceOf = Callable[[dict[str, str], bytes], str]
"""How a dependency-form route whose operation has a target derives that target's
identifier: from its path parameters and the request body."""


def path_resource(name: str) -> ResourceOf:
    """A resource that is the path parameter ``name``."""

    def resource(path_params: dict[str, str], body: bytes) -> str:
        return str(path_params[name])

    return resource


def body_resource(*keys: str) -> ResourceOf:
    """A resource that is the JSON body's member at ``keys``, a non-empty string;
    a body naming none is :class:`ResourceUnbound`, refused signed with 400."""

    if not keys:
        raise ValueError("a body resource names the member it is read from")

    def resource(path_params: dict[str, str], body: bytes) -> str:
        try:
            value: Any = json.loads(body)
            for key in keys:
                value = value[key]
        except (ValueError, KeyError, TypeError, IndexError):
            value = None
        if not isinstance(value, str) or not value:
            raise ResourceUnbound(f"the request body names no {'.'.join(keys)}")
        return value

    return resource


def fixed_resource(value: str) -> ResourceOf:
    """A resource that is the same for every request to the route."""

    if not value:
        raise ValueError("a fixed resource names its object; an operation with no target takes none")

    def resource(path_params: dict[str, str], body: bytes) -> str:
        return value

    return resource
