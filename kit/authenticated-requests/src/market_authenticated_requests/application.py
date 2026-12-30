"""The application the core wraps.

The wrapper reads every request's whole body, which the signature's digest covers, and
hands the application the same bytes. It finds the route the application will dispatch the
request to, and admits the request by that route's declaration before the application
runs; it holds the handler's response until it is recorded and signed. A request that
states a request identity and that no route serves is answered with a signed refusal, and
a route served without authentication is left to the application.

A request is verified against the raw query string it arrived with
(:func:`received_query`), never one the framework decoded and re-encoded.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from market_identity import RequestBinding, carries_signature_fields, stated_request_binding
from request_replay.asgi import (
    CapturedResponse,
    Receive,
    Scope,
    Send,
    capture,
    read_body,
    replayed_receive,
    send_response,
)
from starlette.datastructures import Headers
from starlette.routing import Match

try:
    # A FastAPI release that includes a router lazily, as one route with no path
    # whose own routes are reached only through it, offers this walk of every
    # route the application serves; one that includes eagerly has none, and its
    # routes are the application's own.
    from fastapi.routing import iter_route_contexts
except ImportError:  # pragma: no cover - depends on the installed framework
    iter_route_contexts = None

from market_authenticated_requests.core import Admitted, AdmissionCore, Answer, Verified
from market_authenticated_requests.routes import (
    BindRequest,
    MatchedRequest,
    PublicBinding,
    ResourceUnbound,
    RouteNotServed,
)

logger = logging.getLogger(__name__)

#: Where a handler finds its admitted request, in the request's state.
ADMITTED_KEY = "authenticated_request"


def served_routes(app: Any) -> list[Any]:
    """Every route ``app`` serves, one level each, in the order it matches them.

    Each carries its ``path``, ``methods`` and ``matches``. A router the framework
    includes lazily is one route of the application with no path, so its routes are
    walked through the framework's own route contexts, each with the prefix its
    inclusion gives it; a mounted application stays one route, by its mount's path.
    """

    routes = list(getattr(app, "routes", ()))
    if iter_route_contexts is None:
        return routes
    return list(iter_route_contexts(routes))


def received_query(scope: Scope) -> str:
    """The query suffix a request arrived with, as the profile verifies it: ``?``
    and the ASGI ``query_string`` exactly as received, or empty where it is empty.

    The bytes are decoded one character each, so a byte no URL query may hold
    reaches verification as it came and fails it as malformed.
    """

    raw: bytes = scope.get("query_string", b"")
    return "?" + raw.decode("latin-1") if raw else ""


class AuthenticatedApplication:
    """An application whose authenticated requests the core admits and answers.

    Built by :func:`~market_authenticated_requests.service_routes.install_service`, which
    checks the application's routes first. ``bind`` gives the declaration of the route a
    request matched. ``unauthenticated`` says whether a route, by its method and path
    template, is served without authentication.
    """

    def __init__(
        self,
        app: Any,
        core: AdmissionCore,
        *,
        bind: BindRequest,
        unauthenticated: Callable[[str, str], bool],
    ) -> None:
        self._app = app
        self._core = core
        self._bind = bind
        self._unauthenticated = unauthenticated

    @property
    def wrapped(self) -> Any:
        """The application the core wraps."""

        return self._app

    def __getattr__(self, name: str) -> Any:
        # Everything but serving a request is the wrapped application's -- its
        # state, routes, dependency overrides and lifespan -- so a composition
        # root hands out the wrapper in place of its application.
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._app, name)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        try:
            body = await read_body(receive)
        except ConnectionError:
            # The caller left before its request was whole: no one is waiting for
            # an answer, and nothing was admitted.
            return
        downstream = replayed_receive(body, receive)
        method = str(scope["method"])
        headers = Headers(scope=scope)

        matched = _match(self._app, scope, body)
        if isinstance(matched, RouteNotServed):
            stated = stated_request_binding(method=method, headers=headers)
            if stated is None:
                await self._app(scope, downstream, send)
                return
            await self._send(send, self._refuse_unserved(scope, stated, headers, body, matched))
            return

        if self._unauthenticated(method, matched.template):
            await self._app(scope, downstream, send)
            return
        await self._send(send, await self._admit(matched, scope, downstream, headers))

    async def _admit(self, matched: MatchedRequest, scope: Scope, receive: Receive, headers: Headers) -> Answer:
        method, query, body = matched.method, matched.query, matched.body
        try:
            binding = self._bind(matched)
        except ResourceUnbound as unbound:
            verified = self._core.verify(method, headers, body, query=query)
            if isinstance(verified, Answer):
                return verified
            return self._core.refuse_unbound(verified, unbound)
        if isinstance(binding, PublicBinding):
            return await self._public(scope, receive, method, headers, binding)
        verified = self._core.verify(method, headers, body, query=query, route=binding)
        if isinstance(verified, Answer):
            return verified
        try:
            admitted = self._core.admit(verified, binding)
        except Exception as error:
            # The authority's own trust or signer failed: nothing was dispatched.
            return self._core.fail_unadmitted(method, headers, error)
        if isinstance(admitted, Answer):
            return admitted
        scope.setdefault("state", {})[ADMITTED_KEY] = admitted
        return await self._run(admitted, scope, receive)

    async def _run(self, admitted: Admitted, scope: Scope, receive: Receive) -> Answer:
        try:
            captured: CapturedResponse = await capture(self._app, scope, receive)
        except Exception as error:
            return await self._core.fail(admitted, error)
        except BaseException:
            _abandon(admitted)
            raise
        return await self._core.finish(admitted, captured.status, captured.headers, captured.body)

    async def _public(
        self, scope: Scope, receive: Receive, method: str, headers: Headers, binding: PublicBinding
    ) -> Answer:
        admitted = self._core.admit_public(method, headers, binding)
        if isinstance(admitted, Answer):
            return admitted
        scope.setdefault("state", {})[ADMITTED_KEY] = admitted
        try:
            captured = await capture(self._app, scope, receive)
        except Exception as error:
            return self._core.fail_public(admitted, error)
        return self._core.finish_public(admitted, captured.status, captured.headers, captured.body)

    def _refuse_unserved(
        self, scope: Scope, stated: RequestBinding, headers: Headers, body: bytes, not_served: RouteNotServed
    ) -> Answer:
        # A request stating an identity and carrying no signature field has no
        # signature to verify, so it is refused over the identity it states,
        # whatever else it carries; a request carrying signature fields is verified
        # first, so that an unknown profile is still answered as one and a forged
        # signature as invalid.
        if not carries_signature_fields(headers):
            return self._core.refuse_unserved_public(stated, not_served)
        verified = self._core.verify(stated.method, headers, body, query=received_query(scope))
        if isinstance(verified, Verified):
            return self._core.refuse_unserved(verified, not_served)
        return verified

    async def _send(self, send: Send, answer: Answer) -> None:
        await self._core.capture(answer)
        await send_response(send, answer.status, answer.headers, answer.body)


def _match(app: Any, scope: Scope, body: bytes) -> MatchedRequest | RouteNotServed:
    """The request beside the route ``app`` will dispatch it to, by the application's
    own matching, or that no route serves it.

    A path some route serves under other methods is answered 405 naming them.
    """

    # The framework replaces the server's root path with the application's own, where
    # it has one, as it dispatches; matched without it, a request could be judged by
    # another route than the one that serves it.
    if root_path := getattr(app, "root_path", ""):
        scope = {**scope, "root_path": root_path}
    allowed: set[str] = set()
    for route in served_routes(app):
        match, matched_scope = route.matches(scope)
        if match is Match.FULL:
            return MatchedRequest(
                method=str(scope["method"]),
                template=str(getattr(route, "path", scope["path"])),
                path_params=dict(matched_scope.get("path_params", {})),
                query=received_query(scope),
                body=body,
            )
        if match is Match.PARTIAL:
            allowed.update(getattr(route, "methods", None) or ())
    return RouteNotServed(tuple(sorted(allowed)))


def _abandon(admitted: Admitted) -> None:
    """Stop renewing an attempt whose handler was cancelled.

    Its lease then ends, and an exact retry of a recorded route is told the
    outcome is unknown rather than in progress for as long as the process runs.
    """

    if admitted.renewal is not None:
        admitted.renewal.cancel()
