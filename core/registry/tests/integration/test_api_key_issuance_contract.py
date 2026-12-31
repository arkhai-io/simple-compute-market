"""The key issuance contract the registry package carries, held to the served
application over HTTP.

Application integration on SQLite and on PostgreSQL. Every case of every cases file the
package carries replays against the registry, each on databases of its own, and the test
connection holds each answer to the registry's specification. A recorded request is sent
raw, its method, path, headers and body as the file gives them: it is what a consumer of
any language sends, some are malformed, and the registry's client would write its own.
The other cases' requests are the client's, but for those its classes refuse to hold.

A cases file's ``vocabulary`` states what a step says and which values the
replayer supplies; this replayer gives each registry an administrator key of its
own, as callers' registries have.

Every answer's generated values are checked by type and pattern, and no answer
but the minting one carries a secret.
"""

from __future__ import annotations

import re
from string import Template
from typing import Any

import httpx
import jsonschema
import pytest
import pytest_asyncio
from fastapi import Depends
from market_signed_http.fixtures.answer_check import rejection_test
from market_signed_http.operations import Operations
from registry_client.generated.models.api_key_issuance_request import ApiKeyIssuanceRequest
from sqlalchemy.orm import Session

from core_registry.api.key_issuance_routes import key_issuance, registry_authority
from core_registry.config import settings
from core_registry.db.database import get_issuance_db
from core_registry.key_issuance import KeyIssuance, LockWaitExpired
from core_registry.main import app
from tests.integration.conftest import (
    SPECIFICATION,
    answered,
    client_of,
    served,
    signed_descriptor_principal,
)
from tests.recorded_cases import cases_files, undeclared_operations

ADMIN_KEY = "admin-token"
OTHER_ADMIN_KEY = "other-admin-token"
WRITE = ApiKeyIssuanceRequest(name="storefront-a", scope="write")
EXPECTATIONS = {
    "status",
    "schema",
    "empty",
    "body",
    "matches",
    "absent",
    "non_null",
    "same_key_as_step",
    "same_as_step",
    "capture",
}


CASES = [
    pytest.param(case, id=f"{name}-{case['name']}")
    for name, recorded in cases_files().items()
    for case in recorded["cases"]
]


@pytest.fixture(autouse=True)
def admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY)


@pytest_asyncio.fixture
async def replayer():
    """Sends a recorded request as it is recorded."""
    async with httpx.AsyncClient(
        transport=served(), base_url="http://test"
    ) as made:
        yield made


@pytest_asyncio.fixture
async def client(maker_signer, registry_authority):
    async with client_of(maker_signer, registry_authority, admin_key=ADMIN_KEY) as made:
        yield made


def _answered_schema(method: str, path: str, status: int) -> str:
    """The name of the schema the specification declares for a request's answer."""

    operation, _ = Operations(SPECIFICATION.document, "").of(httpx.Request(method, f"http://test{path}"))
    declared = operation.stated["responses"][str(status)]
    if "$ref" in declared:
        declared = SPECIFICATION.document["components"]["responses"][declared["$ref"].rpartition("/")[2]]
    return declared["content"]["application/json"]["schema"]["$ref"].rpartition("/")[2]


def _bind(value: Any, bindings: dict[str, str]) -> Any:
    if isinstance(value, str):
        return Template(value).substitute(bindings)
    if isinstance(value, dict):
        return {key: _bind(each, bindings) for key, each in value.items()}
    return value


def _key_id(body: dict) -> int:
    """The id of the key an answer names, a withdrawal naming it under ``key``."""
    return body["key"]["id"] if isinstance(body.get("key"), dict) else body["id"]


@pytest.mark.parametrize("case", CASES)
async def test_a_recorded_case_replays(replayer, registry_pair, monkeypatch, case):
    assert undeclared_operations(SPECIFICATION.document, [case]) == []
    (primary, other), serving = registry_pair
    bindings: dict[str, str] = {}
    for name, registry in (
        ("registry_authority", primary),
        ("other_registry_authority", other),
    ):
        with serving(registry):
            bindings[name] = await signed_descriptor_principal()
    answers: list[dict | None] = []
    secrets: list[str] = []

    for number, step in enumerate(case["steps"]):
        request = step["request"]
        registry, admin = (
            (other, OTHER_ADMIN_KEY)
            if step.get("registry") == "other"
            else (primary, ADMIN_KEY)
        )
        monkeypatch.setattr(settings, "admin_api_key", admin)
        bindings["admin_key"] = admin
        path = _bind(request["path"], bindings)
        sent = {"headers": _bind(request["headers"], bindings)}
        if "body" in request:
            sent["json"] = request["body"]
        with serving(registry):
            answer = await replayer.request(request["method"], path, **sent)
        said = f"step {number}: {answer.status_code} {answer.text}"
        body = answer.json() if answer.content else None
        answers.append(body)
        if answer.status_code == 201:
            secrets.append(body["key"])
        else:
            assert not isinstance((body or {}).get("key"), str), said
            assert not any(secret in answer.text for secret in secrets), said

        if step.get("response") == "lost":
            assert answer.is_success, said
            continue
        expect = step["expect"]
        assert set(expect) <= EXPECTATIONS, said
        assert answer.status_code == expect["status"], said
        if "schema" in expect:
            assert _answered_schema(request["method"], path, expect["status"]) == expect["schema"], said
        else:
            assert expect["empty"] is True and body is None, said
        for field, value in _bind(expect.get("body", {}), bindings).items():
            assert body[field] == value, said
        for field, pattern in expect.get("matches", {}).items():
            assert re.fullmatch(pattern, body[field]), said
        for field in expect.get("absent", []):
            assert field not in body, said
        for field in expect.get("non_null", []):
            assert body[field] is not None, said
        if "same_key_as_step" in expect:
            assert _key_id(body) == _key_id(answers[expect["same_key_as_step"]]), said
        for field, earlier in expect.get("same_as_step", {}).items():
            assert body[field] == answers[earlier][field], said
        for name, field in expect.get("capture", {}).items():
            bindings[name] = str(body[field])


def _operation(operation_id: str, target: str) -> tuple[str, str]:
    """The method and path of an operation of the specification on ``target``."""

    (operation,) = (each for each in SPECIFICATION.operations if each.operation_id == operation_id)
    return operation.method, re.sub(r"\{[^}]+\}", target, operation.path)


def _sent_by_client(client, operation: str, authority: str) -> Any:
    """The call of ``operation`` on a target its form admits, stating ``authority``."""

    return {
        "issue_api_key": lambda: client.issue_api_key_with_http_info("case-shape-01", authority, WRITE),
        "withdraw_api_key_issuance": lambda: client.withdraw_api_key_issuance_with_http_info(
            "case-shape-01", authority
        ),
        "revoke_api_key": lambda: client.revoke_api_key_with_http_info(1, authority),
    }[operation]()


@pytest.mark.parametrize("operation", ["issue_api_key", "withdraw_api_key_issuance", "revoke_api_key"])
async def test_a_request_wrong_in_every_way_is_refused_in_order(client, raw, operation):
    """401, then 422, then 412; a body sent as JSON that does not parse is
    refused 422 before the administrator key is checked. The requests of a malformed
    target or body are a rejection path, sent raw."""
    other = "ed25519:" + "A" * 43
    malformed = "not-a-key-id" if operation == "revoke_api_key" else "-case-shape-01"
    method, path = _operation(operation, malformed)
    body = {"json": WRITE.to_dict()} if operation == "issue_api_key" else {}

    for key, status in (("not-the-administrator-key", 401), (ADMIN_KEY, 422)):
        await raw.request(
            method,
            path,
            headers={"Authorization": f"Bearer {key}", "Expected-Registry-Authority": other},
            extensions=rejection_test(status),
            **body,
        )
    status, _ = await answered(_sent_by_client(client, operation, other))
    assert status == 412

    if operation == "issue_api_key":
        await raw.request(
            *_operation(operation, "case-shape-01"),
            content=b"{not json",
            headers={"content-type": "application/json"},
            extensions=rejection_test(422),
        )


class _ExpiredLockWait(KeyIssuance):
    """The service, each of its writes finding its lock wait expired."""

    def _mint(self, *args, **kwargs):
        raise LockWaitExpired()

    def _record_withdrawal(self, *args, **kwargs):
        raise LockWaitExpired()

    def _revoke(self, *args, **kwargs):
        raise LockWaitExpired()


@pytest.fixture
def every_lock_wait_expired():
    def provide(db: Session = Depends(get_issuance_db)):
        return _ExpiredLockWait(db, registry_authority=registry_authority())

    app.dependency_overrides[key_issuance] = provide
    yield
    app.dependency_overrides.pop(key_issuance, None)


async def test_a_busy_answer_is_the_one_the_specification_declares(client, every_lock_wait_expired):
    """The wait itself is proven against a held lock by the races' tests; here the test
    connection holds each operation's busy answer to the specification, which requires a
    ``Retry-After``; the races' tests read its value."""
    authority = await signed_descriptor_principal()

    for operation in ("issue_api_key", "withdraw_api_key_issuance", "revoke_api_key"):
        status, refusal = await answered(_sent_by_client(client, operation, authority))
        assert status == 503, refusal


#: The code points a name is stripped of, and near ones it keeps.
STRIPPED = [
    *map(chr, range(0x09, 0x0E)),
    *map(chr, range(0x2000, 0x200B)),
    *" \x85\xa0\u1680\u2028\u2029\u202f\u205f\u3000",
]
KEPT = ["\x1c", "\x1f", "\u180e", "\u200b", "\u2060", "\ufeff"]
ASTRAL = "\U0001f511"


def _names() -> list[tuple[str, bool]]:
    """Names at the edges of what an issuance admits, each with whether it does."""
    longest = "n" * 128
    names = [
        ("n", True),
        (longest, True),
        (longest + "n", False),
        ("", False),
        ("a" + " " * 126 + "b", True),
        ("a" + " " * 127 + "b", False),
        ("first line\nsecond", True),
        ("s\u00e9ance", True),
        (ASTRAL * 128, True),
        (ASTRAL * 129, False),
        ("".join(STRIPPED) + longest + "".join(STRIPPED), True),
        ("".join(STRIPPED), False),
    ]
    for space in STRIPPED:
        names += [(space + longest + space, True), (space, False)]
    for kept in KEPT:
        names += [(kept, True), (kept + longest, False)]
    return names


async def test_the_specification_admits_the_names_the_registry_admits(client, raw):
    """A name the specification refuses is a rejection path, sent raw: the client's
    request class holds the specification's pattern."""
    schema = jsonschema.Draft202012Validator(
        {
            "$ref": "#/components/schemas/ApiKeyIssuanceRequest",
            "components": SPECIFICATION.document["components"],
        }
    )
    authority = await signed_descriptor_principal()

    for number, (name, admitted) in enumerate(_names()):
        body = {"name": name, "scope": "write"}
        issuance_id = f"case-name-{number}"
        assert schema.is_valid(body) is admitted, ascii(name)
        if admitted:
            status, minted = await answered(
                client.issue_api_key_with_http_info(issuance_id, authority, ApiKeyIssuanceRequest(**body))
            )
            assert status == 201, ascii(name)
            assert minted["name"] == name.strip("".join(STRIPPED)), ascii(name)
        else:
            answer = await raw.request(
                *_operation("issue_api_key", issuance_id),
                headers={"Authorization": f"Bearer {ADMIN_KEY}", "Expected-Registry-Authority": authority},
                json=body,
                extensions=rejection_test(422),
            )
            assert answer.status_code == 422, ascii(name)
