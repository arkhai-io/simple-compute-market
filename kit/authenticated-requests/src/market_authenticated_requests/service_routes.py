"""A service's routes, built from its specification.

A service gives the function that handles each operation, which :func:`handlers_named`
finds by the operation's name, and says which of its specification's conditions hold;
everything else about a route is the specification's. :class:`ServiceRoutes` holds the
two to one another, and :func:`install_service` gives an application exactly the routes
of the operations served, each admitted by the declaration of the route that serves the
request.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from inspect import isfunction
from types import ModuleType
from typing import Any

from fastapi import FastAPI
from market_identity import ResourceRefused, derive_resource
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import BaseRoute, Route

from market_authenticated_requests.application import AuthenticatedApplication, served_routes
from market_authenticated_requests.core import AdmissionCore
from market_authenticated_requests.routes import (
    DOCUMENTATION_PATHS,
    MatchedRequest,
    PublicBinding,
    ResourceUnbound,
    RouteBinding,
)
from market_authenticated_requests.specification import Access, Operation, PathSegment, Specification

#: Where a service answers its specification.
SPECIFICATION_PATH = "/openapi.json"

Handler = Callable[..., Any]


class ServiceRoutesError(ValueError):
    """A service whose handlers, conditions or routes are not its specification's."""


def handlers_named(specification: Specification, *modules: ModuleType) -> dict[str, Handler]:
    """The function each of ``modules`` defines under an operation's ``operationId``.

    A function a module only imports is not its handler. An operation none of them
    defines is left out, for :class:`ServiceRoutes` to refuse unless another
    contribution names its handler. Raises :class:`ServiceRoutesError` for an operation
    two modules define.
    """

    handlers: dict[str, Handler] = {}
    for operation in specification.operations:
        name = operation.operation_id
        defining = [
            module
            for module in modules
            if isfunction(found := vars(module).get(name)) and found.__module__ == module.__name__
        ]
        if len(defining) > 1:
            named = " and ".join(module.__name__ for module in defining)
            raise ServiceRoutesError(f"operation {name} is given two handlers, by {named}")
        for module in defining:
            handlers[name] = vars(module)[name]
    return handlers


class ServiceRoutes:
    """The routes a service serves, from its specification.

    ``handlers`` are the service's own mapping of ``operationId`` to handler and those
    of the components it composes; ``conditions`` says whether each condition the
    specification declares holds. An operation needs a handler whether or not its
    condition holds, so a configuration that turns it on cannot find it missing.
    Raises :class:`ServiceRoutesError` for any mismatch.
    """

    def __init__(
        self, specification: Specification, *handlers: Mapping[str, Handler], conditions: Mapping[str, bool]
    ) -> None:
        self.specification = specification
        self._handlers = _one_handler_each(specification, handlers)
        _refuse_unanswered(specification, conditions)
        _refuse_unordered(specification.operations)
        _refuse_uncovered(specification.operations)
        # Literal text sorts before a parameter at the first segment two paths differ
        # in, and no two paths one request could match differ in both directions, so
        # the more literal of any two is matched first.
        self.served = tuple(
            sorted(
                (
                    operation
                    for operation in specification.operations
                    if operation.served_when is None or conditions[operation.served_when]
                ),
                key=lambda operation: [segment.parameter for segment in operation.segments],
            )
        )
        self._served = {(operation.method, operation.path): operation for operation in self.served}

    def mount(self, app: FastAPI) -> None:
        """Give ``app`` the served operations' routes and the specification's own."""

        for operation in self.served:
            app.add_api_route(
                operation.path,
                self._handlers[operation.operation_id],
                methods=[operation.method],
                status_code=operation.success_status,
                operation_id=operation.operation_id,
                include_in_schema=False,
            )
        # A path has the one form its specification gives it, so another is answered as
        # unserved rather than redirected to it.
        app.router.redirect_slashes = False
        _answer_specification(app, self.specification)
        self._refuse_undeclared(app)

    def bind(self, request: MatchedRequest) -> RouteBinding | PublicBinding:
        """The declaration of the route serving ``request``, its resource derived."""

        operation = self._served[request.method, request.template]
        assert operation.signed_operation is not None
        if operation.access is Access.PUBLIC:
            return PublicBinding(operation.signed_operation)
        assert operation.exact_retry is not None
        resource = None
        if operation.resource is not None:
            try:
                resource = derive_resource(
                    operation.resource, path_params=request.path_params, query=request.query, body=request.body
                )
            except ResourceRefused as refused:
                raise ResourceUnbound(refused.detail, operation=operation.signed_operation) from refused
        return RouteBinding(operation.signed_operation, resource, operation.roles, operation.exact_retry)

    def unauthenticated(self, method: str, template: str) -> bool:
        """Whether a route is served as it is: an unsigned operation, or a page that
        only documents the API."""

        operation = self._served.get((method, template))
        return template in DOCUMENTATION_PATHS if operation is None else operation.access is Access.UNSIGNED

    def _refuse_undeclared(self, app: FastAPI) -> None:
        undeclared = [
            f"{method} {path}"
            for route in served_routes(app)
            if (path := str(getattr(route, "path", ""))) not in DOCUMENTATION_PATHS
            for method in sorted(getattr(route, "methods", None) or {"*"})
            if (method, path) not in self._served
        ]
        if undeclared:
            raise ServiceRoutesError(f"routes the specification does not declare: {', '.join(undeclared)}")


def install_service(app: FastAPI, routes: ServiceRoutes, *, admission: AdmissionCore | None) -> Any:
    """Serve ``routes`` on ``app`` through ``admission``, and give the application to run.

    ``None`` states that the service installs no admission core and authenticates its
    callers itself: the routes are the same, and no request is verified or answered
    signed. It has no default, so that no service leaves admission out by omission.
    """

    routes.mount(app)
    if admission is None:
        return app
    return AuthenticatedApplication(app, admission, bind=routes.bind, unauthenticated=routes.unauthenticated)


def _one_handler_each(
    specification: Specification, contributions: tuple[Mapping[str, Handler], ...]
) -> dict[str, Handler]:
    handlers: dict[str, Handler] = {}
    for contribution in contributions:
        for operation_id, handler in contribution.items():
            if operation_id in handlers:
                raise ServiceRoutesError(f"operation {operation_id} is given two handlers")
            handlers[operation_id] = handler
    declared = [operation.operation_id for operation in specification.operations]
    if missing := [operation_id for operation_id in declared if operation_id not in handlers]:
        raise ServiceRoutesError(f"operations with no handler: {', '.join(missing)}")
    if unknown := sorted(set(handlers) - set(declared)):
        raise ServiceRoutesError(f"handlers of operations the specification does not declare: {', '.join(unknown)}")
    return handlers


def _refuse_unanswered(specification: Specification, conditions: Mapping[str, bool]) -> None:
    if missing := sorted(set(specification.conditions) - set(conditions)):
        raise ServiceRoutesError(f"conditions the service does not state: {', '.join(missing)}")
    if unknown := sorted(set(conditions) - set(specification.conditions)):
        raise ServiceRoutesError(f"conditions the specification does not declare: {', '.join(unknown)}")
    for name, holds in conditions.items():
        if not isinstance(holds, bool):
            raise ServiceRoutesError(f"condition {name} is stated as {holds!r}, not true or false")


def _refuse_unordered(operations: tuple[Operation, ...]) -> None:
    for index, first in enumerate(operations):
        for second in operations[index + 1 :]:
            if first.method == second.method and _unordered(first.segments, second.segments):
                raise ServiceRoutesError(
                    f"{first.method} {first.path} and {second.path} could match one request, "
                    "and neither is the more literal"
                )


def _refuse_uncovered(operations: tuple[Operation, ...]) -> None:
    """Refuse a conditional path whose requests another operation would answer.

    With its condition unmet an operation has no route, so a less literal path that also
    matches would serve its requests, where they are owed the answer to one unserved.
    """

    for conditional in operations:
        for other in operations:
            if (
                conditional.served_when not in (None, other.served_when)
                and conditional.method == other.method
                and _more_literal(conditional.segments, other.segments)
            ):
                raise ServiceRoutesError(
                    f"{conditional.method} {conditional.path} is served when {conditional.served_when}, "
                    f"and {other.path} would answer its requests when it is not"
                )


def _overlap(first: tuple[PathSegment, ...], second: tuple[PathSegment, ...]) -> bool:
    """Whether one path could match both templates."""

    return len(first) == len(second) and all(
        a.parameter or b.parameter or a.text == b.text for a, b in zip(first, second)
    )


def _more_literal(first: tuple[PathSegment, ...], second: tuple[PathSegment, ...]) -> bool:
    """Whether both match one path, and ``first`` has text where ``second`` has a parameter."""

    return _overlap(first, second) and any(b.parameter and not a.parameter for a, b in zip(first, second))


def _unordered(first: tuple[PathSegment, ...], second: tuple[PathSegment, ...]) -> bool:
    """Whether one path could match both templates and neither is the more literal."""

    return _overlap(first, second) and _more_literal(first, second) == _more_literal(second, first)


def _answer_specification(app: FastAPI, specification: Specification) -> None:
    async def answer(request: Request) -> JSONResponse:
        root_path = str(request.scope.get("root_path", "")).rstrip("/")
        servers = {"servers": [{"url": root_path}]} if root_path else {}
        return JSONResponse({**specification.document, **servers})

    routes: list[BaseRoute] = app.router.routes
    own = Route(SPECIFICATION_PATH, answer, methods=["GET"], include_in_schema=False)
    # In place of the framework's route, which answers a document it derives from the
    # handlers and, in some releases, names the root path itself and in others does not.
    routes[:] = [own, *(route for route in routes if getattr(route, "path", None) != SPECIFICATION_PATH)]
