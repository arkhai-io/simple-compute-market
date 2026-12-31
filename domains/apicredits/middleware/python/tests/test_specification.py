"""The client's requests, and the answers it reads, held to the credits service's
specification: each call of ``../conformance/calls.json``, and the scripted answers of
``session.json``.

Unit: the client over an in-memory transport. Beside each call, a copy of the
specification with one thing changed must be told apart from it.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

import httpx
import pytest
from jsonschema import Draft202012Validator, ValidationError
from market_signed_http.fixtures.answer_check import AnswerCheck

from apicredits_middleware.client import TokensClient
from conformance_runner import load_session

SPECIFICATION = json.loads(
    (Path(__file__).resolve().parents[3] / "service/src/apicredits_service/openapi.json").read_text(encoding="utf-8")
)
CALLS = load_session("calls.json")["calls"]


def _refuse_an_undeclared_request(document: dict[str, Any], operation_id: str, path: str, body: Any) -> None:
    ((template, stated),) = [
        (template, item["post"]["requestBody"]["content"]["application/json"]["schema"])
        for template, item in document["paths"].items()
        if "post" in item and item["post"]["operationId"] == operation_id
    ]
    assert re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", template), path), f"{path} is not {operation_id}'s {template}"
    Draft202012Validator({"allOf": [stated], "components": document["components"]}).validate(body)


async def _make(call: dict[str, Any], document: dict[str, Any]) -> Any:
    """What the client makes of ``call``, its request and answer held to ``document``."""

    def service(request: httpx.Request) -> httpx.Response:
        _refuse_an_undeclared_request(document, call["operation"], request.url.path, json.loads(request.content))
        return httpx.Response(call["answer"]["status"], json=call["answer"]["body"])

    transport = AnswerCheck(httpx.MockTransport(service), document)
    async with httpx.AsyncClient(transport=transport) as http:
        client = TokensClient(service_url="http://credits-service", admin_key="admin-key-fixture", http=http)
        if call["operation"] == "consume_batch":
            return [asdict(result) for result in await client.consume_batch(call["arguments"]["items"])]
        return asdict(await getattr(client, call["operation"])(**call["arguments"]))


@pytest.mark.parametrize("call", CALLS, ids=[call["name"] for call in CALLS])
async def test_a_call_and_its_answer_are_the_specifications(call: dict[str, Any]) -> None:
    assert await _make(call, SPECIFICATION) == call["result"]


def _session_answers() -> list[tuple[str, int, Any]]:
    """Each answer ``session.json`` scripts: its operation, status and body."""

    script = load_session()["service"]
    verifications = [("verify", 200, body) for scripted in script["verify"].values() for body in scripted]
    consumptions = [
        ("consume", answer["status"], answer["body"]) for scripted in script["consume"].values() for answer in scripted
    ]
    return verifications + consumptions


@pytest.mark.parametrize(("operation", "status", "body"), _session_answers())
async def test_an_answer_the_session_scripts_is_the_specifications(operation: str, status: int, body: Any) -> None:
    service = httpx.MockTransport(lambda _: httpx.Response(status, json=body))
    async with httpx.AsyncClient(transport=AnswerCheck(service, SPECIFICATION)) as http:
        await http.post(f"http://credits-service/api/v1/keys/key-1/{operation}")


def _another_path(document: dict[str, Any]) -> None:
    document["paths"] = {path.replace("/keys", "/api-keys"): stated for path, stated in document["paths"].items()}


def _another_body(document: dict[str, Any]) -> None:
    for name in ("VerifyRequest", "ConsumeRequest", "ConsumeBatchItem"):
        document["components"]["schemas"][name]["required"].append("purpose")


def _another_answer(document: dict[str, Any]) -> None:
    for name in ("KeyVerification", "Consumption", "ConsumeOutcome"):
        document["components"]["schemas"][name]["required"].append("remaining")


@pytest.mark.parametrize(
    ("change", "told"), [(_another_path, "is not"), (_another_body, "purpose"), (_another_answer, "remaining")]
)
@pytest.mark.parametrize("operation", ["verify", "consume", "consume_batch"])
async def test_a_changed_specification_is_told_apart(
    operation: str, change: Callable[[dict[str, Any]], None], told: str
) -> None:
    changed = copy.deepcopy(SPECIFICATION)
    change(changed)
    call = next(call for call in CALLS if call["operation"] == operation)

    with pytest.raises((AssertionError, ValidationError), match=told):
        await _make(call, changed)
