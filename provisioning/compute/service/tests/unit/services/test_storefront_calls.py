"""The service's four calls to its storefront, held to what each compute storefront's
specification declares: the requests as they are sent, and what the service reads of
their answers. Identities are public deterministic development fixtures, never for a
public network."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import bare_metal_storefront_client
import httpx
import injected_time
import pytest
import vm_storefront_client
from compute_provisioning_contracts import LeaseEndedEvent, sign_lease_end
from eventing import AbandonDelivery, Envelope
from jsonschema import Draft202012Validator
from market_identity import (
    Ed25519Signer,
    TrustedIdentitySet,
    canonical_json,
    derive_resource,
    sign_market_response,
    verify_market_request,
)
from market_signed_http import RefusalError, UnknownOperation
from market_signed_http.fixtures.answer_check import AnswerCheck, AnswerDisagrees
from market_signed_http.operations import Operations
from sqlalchemy.orm import Session

from compute_provisioning import JobExecutorTable
from compute_provisioning_service.identity import ProvisioningIdentityContext
from compute_provisioning_service.services.deal_event_sink import (
    CapacityReleasedDestination,
    StorefrontPeer,
)
from compute_provisioning_service.services.lease_end_reports import LeaseEndReportDestination
from compute_provisioning_service.services.system_status import SystemStatusService

URL = "https://storefront.example"
SERVICE, STOREFRONT = Ed25519Signer(b"\x11" * 32), Ed25519Signer(b"\x12" * 32)
RESERVATION = "reservation-1"
IDENTITY = ProvisioningIdentityContext(
    signer=SERVICE,
    storefront_principal=STOREFRONT.identity,
    admin_principal=Ed25519Signer(b"\x13" * 32).identity,
    storefront_site_id="site-west",
)
SPECIFICATIONS = {
    "VM": vm_storefront_client.specification(),
    "bare-metal": bare_metal_storefront_client.specification(),
}


class Storefront(httpx.AsyncBaseTransport):
    """Answers every request with ``status`` and ``body``, signed where the request is, and
    keeps the requests."""

    def __init__(self, body: Mapping[str, Any] | None = None, *, status: int = 200) -> None:
        self.received: list[httpx.Request] = []
        self._status, self._body = status, json.dumps(body or {}).encode()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.received.append(request)
        headers = {"content-type": "application/json"}
        if (signed := _signed(request)) is not None:
            headers |= sign_market_response(
                signer=STOREFRONT, status=self._status, body=self._body, request=signed,
                created=injected_time.now(),
            ).headers
        return httpx.Response(self._status, content=self._body, headers=headers)


def _signed(request: httpx.Request) -> Any:
    return verify_market_request(
        method=request.method, headers=request.headers, body=request.content, query="",
    ).request


def _peer(transport: httpx.AsyncBaseTransport) -> StorefrontPeer:
    trusted = TrustedIdentitySet(identities=(STOREFRONT.identity,))
    return StorefrontPeer(
        URL, IDENTITY, SimpleNamespace(active_principals=lambda role: trusted), transport=transport
    )


def _event(**details: str) -> Envelope:
    return MagicMock(
        spec=Envelope, details=details, occurred_at=datetime(2030, 1, 1, tzinfo=timezone.utc)
    )


def _release_capacity(transport: httpx.AsyncBaseTransport) -> None:
    CapacityReleasedDestination(_peer(transport)).deliver(_event(
        capacity_reservation_id=RESERVATION, site_id="site-west",
        released_at="2030-01-01T00:00:00+00:00",
    ))


def _report_lease_end(transport: httpx.AsyncBaseTransport) -> None:
    report = sign_lease_end(LeaseEndedEvent(
        event_id="end-1", capacity_reservation_id=RESERVATION, site_id="site-west",
        effective_at=1_893_456_000, cause="termination", source_state="leased",
        reason="operator request", caller=SERVICE.identity,
    ), SERVICE)
    session = MagicMock(spec=Session)
    session.__enter__.return_value.get.return_value = SimpleNamespace(
        report=canonical_json(report).decode(), capacity_reservation_id=RESERVATION
    )
    LeaseEndReportDestination(lambda: session, _peer(transport)).deliver(_event(event_id="end-1"))


async def _read_status(transport: httpx.AsyncBaseTransport) -> dict[str, str]:
    checks = (await SystemStatusService(
        settings=SimpleNamespace(storefront_url=URL),
        session_factory=MagicMock(),
        job_queue_provider=MagicMock(),
        lease_lifecycle=SimpleNamespace(is_paused=False),
        job_executors=JobExecutorTable(),
        components=(),
        identity_resolver=lambda: IDENTITY,
        event_delivery=SimpleNamespace(is_paused=False),
        capacity_reservation_watchdog=SimpleNamespace(is_paused=False),
        storefront_transport=transport,
    ).status()).checks
    return {name: checks[name] for name in ("storefront", "storefront_auth")}


async def _sent() -> dict[str, httpx.Request]:
    """The four requests as the service sends them, by the operation each is."""
    storefront = Storefront()
    _release_capacity(storefront)
    _report_lease_end(storefront)
    await _read_status(storefront)
    operations = ("report_capacity_released", "report_lease_ended", "get_health", "get_system_status")
    return dict(zip(operations, storefront.received, strict=True))


def _refused(document: Mapping[str, Any], operation_id: str, request: httpx.Request) -> str | None:
    """Why a storefront of ``document`` would not take ``request`` as ``operation_id``."""
    try:
        operation, path_values = Operations(document, URL).of(request)
    except UnknownOperation as unknown:
        return str(unknown)
    if operation.operation_id != operation_id:
        return f"it is {operation.operation_id}"
    declared, signed = operation.stated["x-scm-operation"], _signed(request)
    if not operation.signs_request:
        return None if signed is None else "it is signed"
    if signed is None:
        return "it is not signed"
    if signed.operation != operation.signed_operation:
        return f"it signs {signed.operation}, not {operation.signed_operation}"
    if signed.role not in declared["roles"]:
        return f"the role {signed.role} is not admitted"
    resource = operation.resource and derive_resource(
        operation.resource, path_params=path_values, query="", body=request.content
    )
    if signed.resource != resource:
        return f"it signs the resource {signed.resource}, not {resource}"
    if "requestBody" not in operation.stated:
        return "it has a body" if request.content else None
    schema = operation.stated["requestBody"]["content"]["application/json"]["schema"]
    validator = Draft202012Validator({"allOf": [schema], "components": document["components"]})
    return next((error.message for error in validator.iter_errors(json.loads(request.content))), None)


def _hold(specifications: Mapping[str, Mapping[str, Any]], sent: Mapping[str, httpx.Request]) -> None:
    refusals = [
        f"the {storefront} storefront refuses {operation_id}: {refused}"
        for storefront, document in specifications.items()
        for operation_id, request in sent.items()
        if (refused := _refused(document, operation_id, request)) is not None
    ]
    assert not refusals, "; ".join(refusals)


async def test_both_storefronts_admit_the_four_requests() -> None:
    _hold(SPECIFICATIONS, await _sent())


def _operation(document: dict[str, Any], operation_id: str) -> dict[str, Any]:
    return next(
        stated for path in document["paths"].values() for stated in path.values()
        if isinstance(stated, dict) and stated.get("operationId") == operation_id
    )


def _refusing_a_member(document: dict[str, Any]) -> None:
    del document["components"]["schemas"]["CapacityReleased"]["properties"]["released_at"]


def _signing_another_operation(document: dict[str, Any]) -> None:
    _operation(document, "report_lease_ended")["x-scm-operation"]["signed_operation"] = "lease_over"


def _served_elsewhere(document: dict[str, Any]) -> None:
    document["paths"]["/healthz"] = document["paths"].pop("/health")


def _for_administrators_alone(document: dict[str, Any]) -> None:
    _operation(document, "get_system_status")["x-scm-operation"]["roles"] = ["admin"]


@pytest.mark.parametrize(
    ("alter", "operation_id"),
    [
        (_refusing_a_member, "report_capacity_released"),
        (_signing_another_operation, "report_lease_ended"),
        (_served_elsewhere, "get_health"),
        (_for_administrators_alone, "get_system_status"),
    ],
)
async def test_a_storefront_that_refuses_a_request_is_named_with_the_operation(
    alter: Callable[[dict[str, Any]], None], operation_id: str
) -> None:
    altered = copy.deepcopy(dict(SPECIFICATIONS["bare-metal"]))
    alter(altered)
    sent = await _sent()

    with pytest.raises(AssertionError) as failed:
        _hold({**SPECIFICATIONS, "bare-metal": altered}, sent)

    assert str(failed.value).startswith(f"the bare-metal storefront refuses {operation_id}: ")
    assert ";" not in str(failed.value)


#: What each storefront answers a lease-ended report, of which the service reads ``status``.
REPORT_ANSWERS = {
    "VM": ({"progress": "end_recorded"}, {"status": "no_deal"}),
    "bare-metal": ({"status": "recorded"}, {"status": "no_deal"}),
}


def _report_to_each(specifications: Mapping[str, Mapping[str, Any]]) -> None:
    for storefront, document in specifications.items():
        for answer in REPORT_ANSWERS[storefront]:
            try:
                _report_lease_end(AnswerCheck(Storefront(answer), document, URL))
            except AnswerDisagrees as disagrees:
                raise AssertionError(f"the {storefront} storefront's {disagrees}") from disagrees


def test_a_report_either_storefront_takes_is_delivered() -> None:
    _report_to_each(SPECIFICATIONS)


def test_a_storefront_that_answers_a_report_otherwise_is_named_with_the_operation() -> None:
    altered = copy.deepcopy(dict(SPECIFICATIONS["bare-metal"]))
    altered["components"]["schemas"]["LeaseReportTaken"]["properties"]["status"] = {"const": "no_deal"}

    with pytest.raises(AssertionError, match="^the bare-metal storefront's operation report_lease_ended: "):
        _report_to_each({**SPECIFICATIONS, "bare-metal": altered})


@pytest.mark.parametrize("storefront", SPECIFICATIONS)
def test_either_storefront_s_answer_to_a_release_is_read_as_it_declares_it(storefront: str) -> None:
    def answering(body: dict[str, str], status: int) -> AnswerCheck:
        return AnswerCheck(Storefront(body, status=status), SPECIFICATIONS[storefront], URL)

    _release_capacity(answering({"capacity_reservation_id": RESERVATION, "state": "released"}, 200))
    with pytest.raises(AbandonDelivery, match="HTTP 404: no such reservation"):
        _release_capacity(answering({"detail": "no such reservation"}, 404))
    with pytest.raises(RefusalError):
        _release_capacity(answering({"detail": "still running", "code": "request_in_progress"}, 409))


@pytest.mark.parametrize("storefront", SPECIFICATIONS)
def test_the_reads_the_service_makes_answer_json(storefront: str) -> None:
    """The service reads that health and status answer 200, and nothing of their bodies."""
    for operation_id in ("get_health", "get_system_status"):
        answers = _operation(dict(SPECIFICATIONS[storefront]), operation_id)["responses"]
        assert "application/json" in answers["200"]["content"]


@pytest.mark.parametrize(
    ("status", "checks"),
    [
        (200, {"storefront": "ok", "storefront_auth": "ok"}),
        (503, {"storefront": "http_503", "storefront_auth": "http_503"}),
    ],
)
async def test_the_status_checks_say_what_the_storefront_answered(status: int, checks: dict[str, str]) -> None:
    assert await _read_status(Storefront(status=status)) == checks


async def test_a_200_that_is_not_json_is_no_storefront_s_health() -> None:
    page = httpx.MockTransport(lambda _request: httpx.Response(200, text="<html></html>"))

    checks = await _read_status(page)

    assert checks["storefront"] not in ("ok", "http_200")
    assert checks["storefront_auth"] != "ok"


@pytest.mark.parametrize(
    ("status", "check"), [(403, "unauthorized"), (503, "http_503")]
)
async def test_a_refused_status_read_leaves_the_storefront_reachable(status: int, check: str) -> None:
    class RefusingTheSignedRead(Storefront):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            self._status = 200 if request.url.path == "/health" else status
            return await super().handle_async_request(request)

    assert await _read_status(RefusingTheSignedRead()) == {
        "storefront": "ok", "storefront_auth": check,
    }
