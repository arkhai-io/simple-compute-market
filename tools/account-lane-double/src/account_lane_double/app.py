"""The account service's HTTP API and the double's control routes, over the service.

The routes are thin: each asks the rule book whether a scenario refused it,
parses its request — a query, or a form body (``application/x-www-form-urlencoded``,
RFC 6749 §3.2) — hands it to ``AccountService``, and answers its result or its
OAuth error. Token responses and the writeback answer carry ``Cache-Control:
no-store``, as both deliver secrets. Beside the API the double serves the lane
doubles' control routes under ``/test/``, authenticated by the fixture's control
token. The transport-fault middleware wraps the whole app and leaves the control
and health routes alone.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import parse_qs, urlencode

import injected_time
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from injected_time import TimeSource
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from lane_double_controls import routes as controls
from lane_double_controls.middleware import TransportFaultMiddleware
from lane_double_controls.models import AccountProgram, ControlError, Rule, Status
from lane_double_controls.time_control import TimeControl

from account_lane_double.fixture import ServiceFixture
from account_lane_double.rules import RuleBook
from account_lane_double.service import AccountService, OAuthError, WritebackRefused

_NO_STORE = {"Cache-Control": "no-store"}
_BEARER_ERRORS = frozenset({"invalid_request", "invalid_token", "insufficient_scope"})


class _Refused(Exception):
    """A scenario's programmed refusal of an endpoint."""

    def __init__(self, route: str, status: int, code: str) -> None:
        super().__init__(f"{status} {code}")
        self.route = route
        self.status = status
        self.code = code


async def _control_body(request: Request, model: type[BaseModel]) -> Any:
    try:
        return model.model_validate(json.loads(await request.body()))
    except ValueError as error:
        # A ValidationError is a ValueError, so a body the model refuses lands here too.
        raise ControlError(422, "invalid_request", str(error)) from None


async def _form(request: Request) -> dict[str, list[str]]:
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/x-www-form-urlencoded":
        raise OAuthError(400, "invalid_request", "the body must be form-encoded")
    try:
        return parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True)
    except UnicodeDecodeError:
        raise OAuthError(400, "invalid_request", "the body is not UTF-8") from None


def create_app(fixture: ServiceFixture, *, source: TimeSource | None = None) -> FastAPI:
    """The double's ASGI app over fresh state.

    ``source`` is the time the double reads, the process's installed source unless
    given; the time route is served only when it is injected.
    """

    time_control = TimeControl(source or injected_time.installed())
    rules = RuleBook()
    service = AccountService(fixture, clock=time_control.source.now)
    app = FastAPI(title="account lane double", docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.state.service = service
    app.state.time_control = time_control
    app.add_middleware(TransportFaultMiddleware, classify=rules.fault_for)

    def check(route: str) -> None:
        refusal = rules.refusal_for(route)
        if refusal is not None:
            raise _Refused(route, refusal.status, refusal.code)

    @app.exception_handler(_Refused)
    async def refused(_: Request, exc: _Refused) -> JSONResponse:
        # Only a bearer token error is a challenge (RFC 6750 §3.1).
        headers = ({"WWW-Authenticate": f'Bearer error="{exc.code}"'}
                   if exc.route == "writeback" and exc.code in _BEARER_ERRORS else {})
        return JSONResponse({"error": exc.code, "error_description": "refused as programmed"},
                            status_code=exc.status, headers=headers | _NO_STORE)

    @app.exception_handler(OAuthError)
    async def oauth_error(_: Request, exc: OAuthError) -> Response:
        if exc.redirect is not None:
            answer = {"error": exc.error, "error_description": exc.description}
            if exc.state is not None:
                answer["state"] = exc.state
            separator = "&" if "?" in exc.redirect else "?"
            return RedirectResponse(f"{exc.redirect}{separator}{urlencode(answer)}", status_code=302)
        return JSONResponse(exc.body(), status_code=exc.status, headers=_NO_STORE)

    @app.exception_handler(WritebackRefused)
    async def writeback_refused(_: Request, exc: WritebackRefused) -> JSONResponse:
        # A request with no credentials names no error (RFC 6750 §3.1).
        body = ({"error": exc.error} if exc.error else {}) | {"error_description": exc.description}
        headers = {"WWW-Authenticate": exc.challenge()} if exc.status in (401, 403) else {}
        return JSONResponse(body, status_code=exc.status, headers=headers | _NO_STORE)

    @app.exception_handler(ControlError)
    async def control_error(_: Request, exc: ControlError) -> JSONResponse:
        return JSONResponse(exc.body(), status_code=exc.status)

    @app.exception_handler(StarletteHTTPException)
    async def unmatched(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        # An unknown path or method still answers with its surface's error body.
        if controls.is_control_path(request.url.path):
            return await control_error(request, ControlError(
                exc.status_code, "invalid_request", "no such control route"))
        return JSONResponse({"error": "invalid_request"}, status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse({"error": "server_error"}, status_code=500)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/.well-known/oauth-authorization-server")
    async def metadata() -> Any:
        check("metadata")
        return service.metadata()

    @app.get("/authorize")
    async def authorize(request: Request) -> Response:
        check("authorize")
        params = parse_qs(request.url.query, keep_blank_values=True)
        return RedirectResponse(service.authorize(params), status_code=302)

    @app.post("/device_authorization")
    async def device_authorization(request: Request) -> Any:
        check("device_authorization")
        return JSONResponse(service.device_authorization(await _form(request)), headers=_NO_STORE)

    @app.post("/token")
    async def token(request: Request) -> Any:
        check("token")
        return JSONResponse(service.token(await _form(request)), headers=_NO_STORE)

    @app.get("/writeback")
    async def writeback(request: Request) -> Any:
        check("writeback")
        answer = service.writeback(request.headers.get("authorization"),
                                   query=request.scope.get("query_string", b""),
                                   body=await request.body())
        return JSONResponse(answer, headers=_NO_STORE)

    @app.post("/revoke")
    async def revoke(request: Request) -> Response:
        check("revocation")
        service.revoke(await _form(request))
        return Response(status_code=200)

    _add_controls(app, fixture, service, time_control, rules)
    return app


def _add_controls(app: FastAPI, fixture: ServiceFixture, service: AccountService,
                  time_control: TimeControl, rules: RuleBook) -> None:
    """Register a handler for each control route the account double serves."""

    async def install(request: Request) -> Response:
        view = rules.install(await _control_body(request, Rule))
        return JSONResponse(view.model_dump(mode="json", exclude_none=True), status_code=201)

    async def listing(request: Request) -> Any:
        return rules.listing().model_dump(mode="json", exclude_none=True)

    async def delete(request: Request) -> Response:
        rules.delete(request.path_params["rule_id"])
        return Response(status_code=204)

    async def set_time(request: Request) -> Any:
        answer = time_control.set_time(await request.body())
        return answer.model_dump(mode="json", exclude_none=True)

    async def status(request: Request) -> Any:
        # The double installs no contract resource: it mirrors the contract the
        # identity kit publishes, which it does not import.
        return Status(time=time_control.view(), contracts={}).model_dump(
            mode="json", exclude_none=True)

    async def program(request: Request) -> Any:
        view = service.program_account(await _control_body(request, AccountProgram))
        return view.model_dump(mode="json")

    async def approve(request: Request) -> Any:
        return service.approve_device(request.path_params["user_code"]).model_dump(mode="json")

    async def expire(request: Request) -> Any:
        return service.end_refresh_tokens(request.path_params["subject"],
                                          revoke=False).model_dump(mode="json")

    async def revoke(request: Request) -> Any:
        return service.end_refresh_tokens(request.path_params["subject"],
                                          revoke=True).model_dump(mode="json")

    handlers: dict[controls.ControlRoute, Callable[[Request], Awaitable[Any]]] = {
        controls.RULES: install, controls.RULE_LIST: listing, controls.RULE_DELETE: delete,
        controls.STATUS: status, controls.ACCOUNT_PROGRAM: program,
        controls.DEVICE_APPROVE: approve, controls.REFRESH_EXPIRE: expire,
        controls.REFRESH_REVOKE: revoke,
    }
    if time_control.settable:
        handlers[controls.TIME] = set_time
    # Every control route the contract gives the account double has its handler,
    # so a route the contract adds cannot go unserved.
    if set(handlers) != set(controls.routes_for("account", time_settable=time_control.settable)):
        raise RuntimeError("the account double serves a different set of control routes "
                           "than the control contract gives it")

    def authorized(handler: Callable[[Request], Awaitable[Any]]
                   ) -> Callable[[Request], Awaitable[Any]]:
        async def endpoint(request: Request) -> Any:
            controls.authorize(request.headers.get("authorization"), fixture.control_token)
            return await handler(request)
        return endpoint

    for route, handler in handlers.items():
        app.add_api_route(route.path, authorized(handler), methods=[route.method])


__all__ = ["create_app"]
