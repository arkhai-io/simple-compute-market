"""The credits service's compatibility baseline; fixtures are written once with ``--write``."""

from __future__ import annotations

import argparse
import asyncio
import difflib
import importlib
import json
import re
import sys
import tomllib
from importlib.metadata import version as installed_version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx
import pytest
from arkhai_api.issuance import KeyDisposition, issuance_request
from arkhai_api_authority import capacity_route_contracts, site_route_contracts
from market_identity import Identity, canonical_json
from starlette.routing import Route

from apicredits_service.config import ISSUANCE_LABEL
from tests.integration.composition import (
    GATED_SIGNER,
    IMPOSTOR_SIGNER,
    ROLES,
    STOREFRONT_SIGNER,
    compose,
    forget_modules,
    gated_client,
    send_signed,
    seller_client,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "baseline"
#: The surface the family's contracts declare, which its own tests also read.
CONTRACT_FIXTURES = (
    Path(__file__).resolve().parents[5] / "domains" / "api" / "contracts" / "tests" / "fixtures" / "baseline"
)
CONTRACT_RECORDS = frozenset({"routes", "openapi", "route_contracts", "refusals"})
SOURCE = Path(__file__).resolve().parents[2] / "src" / "apicredits_service"
DISTRIBUTION = "arkhai-apicredits-service"

# Deterministic development principals; never used on any network.
BUYER = Identity(scheme="eip191", identifier="0xabcdef0000000000000000000000000000000001")
STRANGER = Identity(scheme="eip191", identifier="0x9999000000000000000000000000000000000003")

RECORDS = ("routes", "openapi", "route_contracts", "refusals", "version", "configuration")



def _iter_routes(routes, prefix: str = "") -> list[tuple[str, Route]]:
    flattened: list[tuple[str, Route]] = []
    for route in routes:
        if isinstance(route, Route):
            flattened.append((prefix, route))
            continue
        original = getattr(route, "original_router", None)
        if original is None or not getattr(original, "routes", None):
            continue
        context = getattr(route, "include_context", None)
        child_prefix = prefix + (getattr(context, "prefix", "") or "")
        flattened.extend(_iter_routes(original.routes, child_prefix))
    return flattened


def capture_routes(app) -> list[dict[str, Any]]:
    surface = []
    for prefix, route in _iter_routes(app.routes):
        for method in sorted(route.methods or ()):
            if method in {"HEAD", "OPTIONS"}:
                continue
            surface.append({"method": method, "path": prefix + route.path, "name": route.name})
    return sorted(surface, key=lambda r: (r["path"], r["method"]))


async def capture_openapi(client: httpx.AsyncClient) -> dict[str, Any]:
    response = await client.get("/openapi.json")
    assert response.status_code == 200, response.text
    return response.json()



def capture_route_contracts(main) -> dict[str, Any]:
    def declare(contract) -> dict[str, Any]:
        return {
            "method": contract.method,
            "pattern": contract.pattern.pattern,
            "operation": contract.operation,
            "allowed_roles": sorted(contract.allowed_roles),
            "path_resource": contract.path_resource,
            "body_resource": contract.body_resource,
            "exact_retry": contract.exact_retry.value,
        }

    return {
        "unsigned_paths": sorted(main.UNAUTHENTICATED.paths),
        "credits": [declare(c) for c in site_route_contracts()],
        "capacity": [declare(c) for c in capacity_route_contracts()],
    }



def _normalize_body(body: Any) -> Any:
    # A 422 echoes the input and a documentation URL; neither is the refusal.
    if isinstance(body, dict) and isinstance(body.get("detail"), list):
        return {
            "detail": [
                {key: error[key] for key in ("type", "loc", "msg") if key in error}
                for error in body["detail"]
            ]
        }
    return body


def _recorded(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        body = response.text
    return {"status": response.status_code, "body": _normalize_body(body)}


_seller_client = seller_client
_gated_client = gated_client


def _issuance(negotiation_id: str, quantity: int, *, owner=BUYER, existing_key=None):
    key = (
        KeyDisposition(mode="existing", key_id=existing_key)
        if existing_key
        else KeyDisposition(mode="new")
    )
    return issuance_request(
        ISSUANCE_LABEL,
        negotiation_id=negotiation_id,
        owner=owner,
        service="weather-api",
        resource_id="weather-quota",
        quantity=quantity,
        key=key,
    )


async def capture_refusals(app, client: httpx.AsyncClient) -> dict[str, Any]:
    # Rejection paths, each signed by the profile over the exact bytes it carries.
    refusals: dict[str, Any] = {}
    sent = iter(range(1_000_000))

    async def signed(method, path, operation, resource, *, signer, role, body=None, request_id=None, forged=False):
        answer = await send_signed(
            app, method=method, path=path, operation=operation, resource=resource, signer=signer, role=role,
            body=b"" if body is None else canonical_json(body),
            request_id=request_id or f"baseline-{next(sent)}", forged=forged,
        )
        return answer.response

    async def seller(method, path, operation, resource, body=None, request_id=None, forged=False):
        return await signed(
            method, path, operation, resource, signer=STOREFRONT_SIGNER, role="seller", body=body,
            request_id=request_id, forged=forged,
        )

    async def gated(method, path, operation, resource, body=None):
        return await signed(method, path, operation, resource, signer=GATED_SIGNER, role="service", body=body)

    refusals["unauthenticated"] = _recorded(await client.get("/api/v1/keys"))
    refusals["unknown_route"] = _recorded(await client.get("/api/v1/no-such-route"))
    refusals["signed_unknown_route"] = _recorded(
        await seller("GET", "/api/v1/no-such-route", "credits_no_such_route", None)
    )
    refusals["invalid_signature"] = _recorded(
        await seller("GET", "/api/v1/keys", "credits_keys_list", None, forged=True)
    )
    refusals["role_not_authorized"] = _recorded(
        await gated("POST", "/api/v1/issuance", "credits_issue", "f-1", {"fulfillment_id": "f-1"})
    )
    refusals["no_trusted_principal_for_role"] = _recorded(
        await signed("GET", "/api/v1/keys", "credits_keys_list", None, signer=IMPOSTOR_SIGNER, role="admin")
    )
    refusals["untrusted_principal"] = _recorded(
        await signed("GET", "/api/v1/keys", "credits_keys_list", None, signer=IMPOSTOR_SIGNER, role="seller")
    )
    reused = "baseline-reused-request-id"
    assert (await seller("GET", "/api/v1/keys", "credits_keys_list", None, request_id=reused)).status_code == 200
    refusals["changed_reuse"] = _recorded(
        await seller("GET", "/api/v1/keys/ak_missing", "credits_key_get", "ak_missing", request_id=reused)
    )

    # The baseline trusts no operator, who alone declares capacity, so its quota
    # is declared through the composed ledger.
    importlib.import_module("apicredits_service.container").resolved_capacity_ledger_service.register_resource(
        resource_id="weather-quota",
        total_units=10,
        resource_type="api.credits",
        attributes={"service": "weather-api"},
        pool_id="default",
    )
    issued = await _seller_client(app).submit_issuance(_issuance("neg-baseline-1", 3))
    tampered = {**_issuance("neg-baseline-2", 1).model_dump(mode="json"), "quantity": 2}
    refusals["issuance_invalid"] = _recorded(
        await seller("POST", "/api/v1/issuance", "credits_issue", tampered["fulfillment_id"], tampered)
    )

    async def issue(request):
        payload = request.model_dump(mode="json", exclude_none=True)
        return await seller("POST", "/api/v1/issuance", "credits_issue", payload["fulfillment_id"], payload)

    refusals["issuance_key_not_found"] = _recorded(
        await issue(_issuance("neg-baseline-3", 1, existing_key="ak_missing"))
    )
    refusals["issuance_key_not_owned"] = _recorded(
        await issue(_issuance("neg-baseline-4", 1, owner=STRANGER, existing_key=issued.key_id))
    )
    refusals["issuance_fulfillment_conflict"] = _recorded(
        await issue(_issuance("neg-baseline-1", 4))
    )
    refusals["issuance_quota_exhausted"] = _recorded(
        await issue(_issuance("neg-baseline-5", 100))
    )
    refusals["issuance_not_found"] = _recorded(
        await seller("GET", "/api/v1/issuance/no-such-fulfillment", "credits_issuance_get", "no-such-fulfillment")
    )

    refusals["key_not_found"] = _recorded(
        await seller("GET", "/api/v1/keys/ak_missing", "credits_key_get", "ak_missing")
    )
    refusals["revoke_key_not_found"] = _recorded(
        await seller("POST", "/api/v1/keys/ak_missing/revoke", "credits_key_revoke", "ak_missing")
    )
    below_zero = {"delta": -999, "reason": "baseline"}
    refusals["adjust_below_zero"] = _recorded(
        await seller("POST", f"/api/v1/keys/{issued.key_id}/adjust", "credits_key_adjust", issued.key_id, below_zero)
    )
    adjust = {"delta": 1, "reason": "baseline"}
    retried = "baseline-retried-adjust"
    path = f"/api/v1/keys/{issued.key_id}/adjust"
    first = await seller("POST", path, "credits_key_adjust", issued.key_id, adjust, request_id=retried)
    # Adjust is recorded, so its exact retry is answered with the first outcome
    # rather than refused.
    retry = await seller("POST", path, "credits_key_adjust", issued.key_id, adjust, request_id=retried)
    assert (first.status_code, retry.status_code, retry.json()) == (200, 200, first.json())
    refusals["consume_key_not_found"] = _recorded(
        await gated(
            "POST", "/api/v1/keys/ak_missing/consume", "credits_key_consume", "ak_missing",
            {"amount": 1, "idempotency_key": "baseline-consume-1"},
        )
    )
    spent = await _gated_client(app).consume(key_id=issued.key_id, amount=4, idempotency_key="baseline-spend")
    assert spent.ok is True, spent
    refusals["consume_insufficient_credits"] = _recorded(
        await gated(
            "POST", f"/api/v1/keys/{issued.key_id}/consume", "credits_key_consume", issued.key_id,
            {"amount": 1, "idempotency_key": "baseline-consume-2"},
        )
    )
    await _seller_client(app).revoke_key(issued.key_id)
    refusals["consume_key_revoked"] = _recorded(
        await gated(
            "POST", f"/api/v1/keys/{issued.key_id}/consume", "credits_key_consume", issued.key_id,
            {"amount": 1, "idempotency_key": "baseline-consume-3"},
        )
    )
    return refusals



async def capture_version(client: httpx.AsyncClient) -> dict[str, Any]:
    response = await client.get("/api/v1/system/version")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["version"] == installed_version(DISTRIBUTION)
    return {**body, "version": "<installed distribution version>"}


def _flatten(table: dict[str, Any], prefix: str = "") -> list[str]:
    keys: list[str] = []
    for name, value in table.items():
        key = f"{prefix}{name}"
        if isinstance(value, dict):
            keys.append(key)
            keys.extend(_flatten(value, key + "."))
        else:
            keys.append(key)
    return keys


_SETTINGS_GET = re.compile(r'settings\.get\(\s*"([A-Za-z_][A-Za-z0-9_.]*)"')
_SETTINGS_ATTR = re.compile(r"settings\.([a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)*)")
_ENVIRON = re.compile(r'environ(?:\.get)?\(\s*"([A-Z_][A-Z0-9_]*)"|environ\["([A-Z_][A-Z0-9_]*)"\]')
_SETTINGS_METHODS = {
    "get", "set", "unset", "toml", "is_sqlite", "configured_time_source", "resolved_route_definitions_path",
}


def capture_configuration() -> dict[str, Any]:
    declared = _flatten(tomllib.loads((SOURCE / "settings.toml").read_text(encoding="utf-8")))
    read: set[str] = set()
    environment: set[str] = set()
    for module in sorted(SOURCE.rglob("*.py")):
        text = module.read_text(encoding="utf-8")
        read.update(_SETTINGS_GET.findall(text))
        for attribute in _SETTINGS_ATTR.findall(text):
            head = attribute.split(".")[0]
            if head not in _SETTINGS_METHODS:
                read.add(head)
        for first, second in _ENVIRON.findall(text):
            environment.add(first or second)
    keys = sorted(set(declared) | read)
    return {
        "envvar_prefix": "APICREDITS",
        "envvar_separator": "__",
        "settings_keys": keys,
        "environment_variables": sorted(
            {f"APICREDITS_{key.upper().replace('.', '__')}" for key in keys} | environment
        ),
    }



async def capture_all(main) -> dict[str, Any]:
    app = main.app
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://credits-service"
    ) as client:
        return {
            "routes": capture_routes(main.api),
            "openapi": await capture_openapi(client),
            "route_contracts": capture_route_contracts(main),
            "refusals": await capture_refusals(app, client),
            "version": await capture_version(client),
            "configuration": capture_configuration(),
        }


def fixture_path(name: str) -> Path:
    return (CONTRACT_FIXTURES if name in CONTRACT_RECORDS else FIXTURES) / f"{name}.json"


def load_record(name: str) -> Any:
    path = fixture_path(name)
    if not path.exists():
        raise AssertionError(
            f"{path} is missing; the baseline is written once by "
            "`python -m tests.integration.test_compat_baseline --write`"
        )
    return json.loads(path.read_text(encoding="utf-8"))


#: The baseline's composition trusts no operator, so a principal signing as
#: `admin` is one no trust set names.
BASELINE_ROLES = {role: principals for role, principals in ROLES.items() if role != "admin"}


def load_signed_main(directory: Path, monkeypatch: pytest.MonkeyPatch):
    return compose(directory, monkeypatch, roles=BASELINE_ROLES)


@pytest.fixture
async def captured(tmp_path: Path, monkeypatch):
    main = load_signed_main(tmp_path, monkeypatch)
    try:
        yield await capture_all(main)
    finally:
        forget_modules()


@pytest.mark.parametrize("record", RECORDS)
async def test_the_baseline_diffs_to_zero(captured, record):
    expected = load_record(record)
    actual = captured[record]
    assert actual == expected, _diff(record, expected, actual)


def _diff(record: str, expected: Any, actual: Any) -> str:
    before = json.dumps(expected, indent=2, sort_keys=True).splitlines()
    after = json.dumps(actual, indent=2, sort_keys=True).splitlines()

    return f"{record} changed:\n" + "\n".join(
        difflib.unified_diff(before, after, "recorded", "served", lineterm="", n=2)
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="write the fixtures; refuses to overwrite")
    args = parser.parse_args(argv)
    if not args.write:
        parser.error("nothing to do without --write")
    existing = [name for name in RECORDS if fixture_path(name).exists()]
    if existing:
        print(f"the baseline already holds {existing}; fixtures are never rewritten", file=sys.stderr)
        return 1
    monkeypatch = pytest.MonkeyPatch()
    with TemporaryDirectory() as directory:
        main = load_signed_main(Path(directory), monkeypatch)
        try:
            records = asyncio.run(capture_all(main))
        finally:
            forget_modules()
            monkeypatch.undo()
    for name, value in records.items():
        path = fixture_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
