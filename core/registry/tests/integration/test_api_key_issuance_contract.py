"""The key issuance contract the registry package carries, held to the served
application over HTTP.

Application integration on SQLite and on PostgreSQL. For every contract version
``contract_data/api-key-issuance.served.json`` declares served, the OpenAPI the
application serves for that version's operations equals the committed document,
and every recorded case replays against the registry, each on databases of its
own. The requests are raw: the recorded requests are the contract a consumer
replays, and the registry has no typed client for its administrator routes.

The cases document's ``vocabulary`` states what a step says and which values the
replayer supplies; this replayer gives each registry an administrator key of its
own, as callers' registries have.

Every answer's generated values are checked by type and pattern, and no answer
but the minting one carries a secret.
"""

from __future__ import annotations

import json
import re
from importlib.resources import files
from string import Template
from typing import Any

import httpx
import jsonschema
import pytest
import pytest_asyncio
from fastapi import Depends
from sqlalchemy.orm import Session

from core_registry.api.key_issuance_routes import key_issuance, registry_authority
from core_registry.config import settings
from core_registry.db.database import get_issuance_db
from core_registry.key_issuance import KeyIssuance, LockWaitExpired
from core_registry.main import api, app
from tests.integration.conftest import signed_descriptor_principal

ADMIN_KEY = "admin-token"
OTHER_ADMIN_KEY = "other-admin-token"
CONTRACT_DATA = files("core_registry") / "contract_data"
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


def _read(name: str) -> dict:
    return json.loads((CONTRACT_DATA / name).read_text(encoding="utf-8"))


SERVED = _read("api-key-issuance.served.json")
VERSIONS = {entry["version"]: entry for entry in SERVED["versions"]}
CASES = [
    pytest.param(version, case, id=f"{version}-{case['name']}")
    for version, entry in VERSIONS.items()
    for case in _read(entry["cases"])["cases"]
]


@pytest.fixture(autouse=True)
def admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY)


@pytest_asyncio.fixture
async def client():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as made:
        yield made


def _references(node: Any):
    """The schema names ``node`` references, directly."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref":
                yield value.removeprefix("#/components/schemas/")
            else:
                yield from _references(value)
    elif isinstance(node, list):
        for value in node:
            yield from _references(value)


def _served_part(served: dict, operations: list[dict]) -> dict:
    """The served OpenAPI's part for ``operations``: the operations, every schema
    they reach, and the security schemes."""
    paths: dict[str, dict] = {}
    for operation in operations:
        method, path = operation["method"].lower(), operation["path"]
        found = served["paths"].get(path, {}).get(method)
        if found is not None:
            paths.setdefault(path, {})[method] = found
    reached: set[str] = set()
    pending = list(_references(paths))
    while pending:
        name = pending.pop()
        if name not in reached:
            reached.add(name)
            pending.extend(_references(served["components"]["schemas"][name]))
    return {
        "openapi": served["openapi"],
        "paths": paths,
        "components": {
            "schemas": {name: served["components"]["schemas"][name] for name in reached},
            "securitySchemes": served["components"].get("securitySchemes", {}),
        },
    }


def _differences(committed: Any, served: Any, where: str = "") -> list[str]:
    if isinstance(committed, dict) and isinstance(served, dict):
        found = []
        for key in sorted(committed.keys() | served.keys()):
            at = f"{where}/{key}"
            if key not in served:
                found.append(f"{at}: committed, not served")
            elif key not in committed:
                found.append(f"{at}: served, not committed")
            else:
                found.extend(_differences(committed[key], served[key], at))
        return found
    if committed != served:
        return [f"{where}: committed {committed!r}, served {served!r}"]
    return []


@pytest.mark.parametrize("version", VERSIONS)
async def test_the_served_openapi_is_the_committed_document(client, version):
    entry = VERSIONS[version]
    committed = _read(entry["openapi"])
    served = (await client.get("/openapi.json")).json()

    info = committed.pop("info")

    assert f"v{info['version']}" == version
    assert {
        (method.upper(), path)
        for path, operations in committed["paths"].items()
        for method in operations
    } == {(each["method"], each["path"]) for each in entry["operations"]}
    differences = _differences(committed, _served_part(served, entry["operations"]))
    assert not differences, "\n".join(differences)


def _declared(document: dict, method: str, path: str, status: int) -> dict:
    """The answer ``document`` declares for a request's operation and status."""
    for template, operations in document["paths"].items():
        if re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", template), path):
            operation = operations.get(method.lower())
            if operation is not None:
                return operation["responses"][str(status)]
    raise AssertionError(f"the document declares no operation {method} {path}")


#: The framework's own validation shapes, which name only some of the fields its
#: 422 answers carry; every other schema is held to the fields it names.
OPEN_SCHEMAS = {"HTTPValidationError", "ValidationError"}


def _closed(components: dict) -> dict:
    schemas = {
        name: schema
        if name in OPEN_SCHEMAS
        else {**schema, "additionalProperties": False}
        for name, schema in components["schemas"].items()
    }
    return {**components, "schemas": schemas}


def _check_shape(document: dict, method: str, path: str, answer: httpx.Response) -> None:
    """``answer`` is one the document declares: its status, its body's schema,
    with no field the registry's schemas do not name at any depth, and its
    ``Retry-After``."""
    declared = _declared(document, method, path, answer.status_code)
    if "content" not in declared:
        assert answer.content == b""
        return
    reference = declared["content"]["application/json"]["schema"]
    jsonschema.Draft202012Validator(
        {**reference, "components": _closed(document["components"])}
    ).validate(answer.json())
    if "Retry-After" in declared.get("headers", {}):
        assert int(answer.headers["Retry-After"]) >= 0


def _bind(value: Any, bindings: dict[str, str]) -> Any:
    if isinstance(value, str):
        return Template(value).substitute(bindings)
    if isinstance(value, dict):
        return {key: _bind(each, bindings) for key, each in value.items()}
    return value


def _key_id(body: dict) -> int:
    """The id of the key an answer names, a withdrawal naming it under ``key``."""
    return body["key"]["id"] if isinstance(body.get("key"), dict) else body["id"]


@pytest.mark.parametrize("version, case", CASES)
async def test_a_recorded_case_replays(
    client, registry_pair, monkeypatch, version, case
):
    document = _read(VERSIONS[version]["openapi"])
    (primary, other), serving = registry_pair
    bindings: dict[str, str] = {}
    for name, registry in (
        ("registry_authority", primary),
        ("other_registry_authority", other),
    ):
        with serving(registry):
            bindings[name] = await signed_descriptor_principal()
    answered: list[dict | None] = []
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
            answer = await client.request(request["method"], path, **sent)
        said = f"step {number}: {answer.status_code} {answer.text}"
        body = answer.json() if answer.content else None
        answered.append(body)
        _check_shape(document, request["method"], path, answer)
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
            declared = _declared(document, request["method"], path, expect["status"])
            assert list(_references(declared["content"])) == [expect["schema"]], said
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
            assert _key_id(body) == _key_id(answered[expect["same_key_as_step"]]), said
        for field, earlier in expect.get("same_as_step", {}).items():
            assert body[field] == answered[earlier][field], said
        for name, field in expect.get("capture", {}).items():
            bindings[name] = str(body[field])


def _operation(version: str, operation: str, target: str) -> tuple[str, str]:
    """The method and path of ``operation`` on ``target``, as the served
    declaration names them for ``version``."""
    method, parameter = {
        "issue": ("PUT", "{issuance_id}"),
        "withdraw": ("DELETE", "{issuance_id}"),
        "revoke": ("DELETE", "{key_id}"),
    }[operation]
    (path,) = [
        each["path"]
        for each in VERSIONS[version]["operations"]
        if each["method"] == method and each["path"].endswith(parameter)
    ]
    return method, path.replace(parameter, target)


@pytest.mark.parametrize("version", VERSIONS)
@pytest.mark.parametrize("operation", ["issue", "withdraw", "revoke"])
async def test_a_request_wrong_in_every_way_is_refused_in_order_in_the_committed_shapes(
    client, version, operation
):
    """401, then 422, then 412; a body sent as JSON that does not parse is
    refused 422 before the administrator key is checked."""
    document = _read(VERSIONS[version]["openapi"])
    malformed, admitted = {
        "issue": ("-case-shape-01", "case-shape-01"),
        "withdraw": ("-case-shape-01", "case-shape-01"),
        "revoke": ("not-a-key-id", "1"),
    }[operation]
    method, malformed_path = _operation(version, operation, malformed)
    _, admitted_path = _operation(version, operation, admitted)
    other = "ed25519:" + "A" * 43
    body = {"json": {"name": "storefront-a", "scope": "write"}} if operation == "issue" else {}

    for path, key, status in (
        (malformed_path, "not-the-administrator-key", 401),
        (malformed_path, ADMIN_KEY, 422),
        (admitted_path, ADMIN_KEY, 412),
    ):
        answer = await client.request(
            method,
            path,
            headers={"Authorization": f"Bearer {key}", "Expected-Registry-Authority": other},
            **body,
        )
        assert answer.status_code == status, answer.text
        _check_shape(document, method, path, answer)

    if operation == "issue":
        unparsable = await client.put(
            admitted_path,
            content=b"{not json",
            headers={"content-type": "application/json"},
        )
        assert unparsable.status_code == 422, unparsable.text
        _check_shape(document, method, admitted_path, unparsable)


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

    api.dependency_overrides[key_issuance] = provide
    yield
    api.dependency_overrides.pop(key_issuance, None)


@pytest.mark.parametrize("version", VERSIONS)
async def test_a_busy_answer_has_the_committed_shape(client, every_lock_wait_expired, version):
    """The wait itself is proven against a held lock by the races' tests; here
    only the answer's shape is held to the document."""
    document = _read(VERSIONS[version]["openapi"])
    with_authority = {
        "Authorization": f"Bearer {ADMIN_KEY}",
        "Expected-Registry-Authority": await signed_descriptor_principal(),
    }

    for operation, target, body in (
        ("issue", "case-busy-01", {"name": "storefront-a", "scope": "write"}),
        ("withdraw", "case-busy-01", None),
        ("revoke", "1", None),
    ):
        method, path = _operation(version, operation, target)
        answer = await client.request(
            method, path, headers=with_authority, **({"json": body} if body else {})
        )
        assert answer.status_code == 503, answer.text
        _check_shape(document, method, path, answer)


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


@pytest.mark.parametrize("version", VERSIONS)
async def test_the_committed_request_schema_admits_the_names_the_registry_admits(
    client, version
):
    document = _read(VERSIONS[version]["openapi"])
    schema = jsonschema.Draft202012Validator(
        {
            "$ref": "#/components/schemas/ApiKeyIssuanceRequest",
            "components": document["components"],
        }
    )
    headers = {
        "Authorization": f"Bearer {ADMIN_KEY}",
        "Expected-Registry-Authority": await signed_descriptor_principal(),
    }

    for number, (name, admitted) in enumerate(_names()):
        body = {"name": name, "scope": "write"}
        method, path = _operation(version, "issue", f"case-name-{number}")
        answer = await client.request(method, path, headers=headers, json=body)
        assert answer.status_code == (201 if admitted else 422), ascii(name)
        assert schema.is_valid(body) is admitted, ascii(name)
        if admitted:
            stripped = name.strip("".join(STRIPPED))
            assert answer.json()["name"] == stripped, ascii(name)
