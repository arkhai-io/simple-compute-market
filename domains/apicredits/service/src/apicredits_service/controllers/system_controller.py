"""The handlers of the service's health, version, status and time."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

import injected_time
from fastapi import Request
from fastapi.responses import JSONResponse
from injected_time import TimeRouteError, TimeRouteService

from apicredits_service.controllers.answers import answer
from apicredits_service.generated.models import Health, SystemStatus, TimeSource, Version

_DISTRIBUTION = "arkhai-apicredits-service"


def _service_version() -> str:
    try:
        return version(_DISTRIBUTION)
    except PackageNotFoundError:
        return "dev"


def check_health() -> JSONResponse:
    return answer(Health(status="ok"))


def get_system_health() -> JSONResponse:
    return answer(Health(status="ok"))


def get_system_version() -> JSONResponse:
    return answer(Version(service=_DISTRIBUTION, version=_service_version()))


def get_system_status() -> JSONResponse:
    """The administrator's status: the service's time source, in either mode."""

    return answer(SystemStatus(time=TimeSource(**TimeRouteService(injected_time.installed()).status())))


async def set_time(request: Request) -> JSONResponse:
    """Set the installed source to the instant the body carries. The kit's time route
    judges the body itself, so that every service refuses one in the same words."""

    try:
        return JSONResponse(TimeRouteService(injected_time.installed()).set_time(await request.body()))
    except TimeRouteError as error:
        return JSONResponse({"code": error.code, "detail": error.detail}, status_code=error.status_code)
