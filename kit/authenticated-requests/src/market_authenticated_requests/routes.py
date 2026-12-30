"""What the route a request reached declares to the admission core.

Every authenticated route binds an operation and, where the operation acts on one
object, that object's identifier as its resource; the route, not the request, says
whether its operation has a target. It admits a set of caller roles, and declares
how an exact retry is resolved, with no default (:class:`market_identity.ExactRetry`).
A public operation's route binds its operation alone (:class:`PublicBinding`): it
has no target, admits no role, and reserves nothing.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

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
    origin or content digest, and its answer is signed over that identity; nothing is
    reserved, since a public operation changes nothing and has nothing to replay.
    """

    operation: str

    def __post_init__(self) -> None:
        if not self.operation:
            raise ValueError("a public route binds its operation")


@dataclass(frozen=True)
class RouteNotServed:
    """No route serves the request's path, or none its method there: ``allowed_methods``
    are those the path is served under."""

    allowed_methods: tuple[str, ...] = ()

    @property
    def status_code(self) -> int:
        return 405 if self.allowed_methods else 404


class ResourceUnbound(Exception):
    """The route the request reached derives its resource from values the request lacks.

    ``operation`` is the route's.
    """

    def __init__(self, detail: str, *, operation: str) -> None:
        super().__init__(detail)
        self.detail = detail
        self.operation = operation


@dataclass(frozen=True)
class MatchedRequest:
    """A request beside the route the application matched it to.

    ``template`` is that route's path template and ``path_params`` the decoded values
    the match gave its parameters, whatever root path the request arrived under.
    ``query`` is the raw query suffix, ``?`` and the query as received or empty; ``body``
    is the exact body.
    """

    method: str
    template: str
    path_params: Mapping[str, str]
    query: str
    body: bytes


BindRequest = Callable[[MatchedRequest], RouteBinding | PublicBinding]
"""Gives the declaration of the route a request matched. Raises :class:`ResourceUnbound`."""
