"""The registry's refusals of the discovery reads satisfy the discovery contract.

Each request is raw, those the typed client could send included: the malformed ones no
client builds, and the rest so that each answer's whole body is held to the schema the
OpenAPI document in ``sdk/contracts/discovery/`` declares for its operation and status.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import injected_time
import pytest
import pytest_asyncio
from jsonschema import Draft202012Validator
from market_identity import (
    Ed25519Signer,
    MarketRequest,
    TrustedIdentitySet,
    build_public_request,
    sign_market_request,
)

from core_registry.api.descriptor_routes import DESCRIPTOR_OPERATION
from core_registry.main import app
from tests.integration.conftest import DESCRIPTOR_PATH, ED25519_SECRET

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[4] / "sdk" / "contracts" / "discovery" / "openapi.json").read_text("utf-8")
)
DETAIL_PATH = "/listings/{listing_id}"


@pytest_asyncio.fixture
async def raw() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.fixture
def signed(registry_authority):
    """Signs a request as asked, whatever its route would bind."""

    def headers(operation: str, *, role: str = "buyer", resource: str | None = None, query: str = "",
                audience: Ed25519Signer = registry_authority, request_id: str | None = None) -> dict[str, str]:
        now = injected_time.now()
        return dict(sign_market_request(
            signer=Ed25519Signer(ED25519_SECRET),
            request=MarketRequest(method="GET", role=role, operation=operation, resource=resource,
                                  request_id=request_id or uuid.uuid4().hex, origin=now),
            body=b"", created=now, query=query, audience=TrustedIdentitySet(identities=(audience.identity,)),
        ).headers)

    return headers


def _refused(answer: httpx.Response, path: str, status: int) -> dict[str, Any]:
    """The refusal's body, once its status is the expected one and its body satisfies
    the schema the contract declares for it."""

    assert answer.status_code == status, answer.text
    response = CONTRACT["paths"][path]["get"]["responses"][str(status)]
    if "$ref" in response:
        response = CONTRACT["components"]["responses"][response["$ref"].rsplit("/", 1)[1]]
    schema = response["content"]["application/json"]["schema"]
    Draft202012Validator({**schema, "components": CONTRACT["components"]}).validate(answer.json())
    return answer.json()


@pytest.mark.parametrize(("parameter", "value", "status"), [
    ("publisher_scheme", "ed25519", 400),
    ("status", "unknown", 400),
    ("unknown_filter", "1", 400),
    ("strict.unknown_filter", "true", 400),
    ("filter_spec_etag", "stale", 412),
    ("filter_spec_etag", "", 412),
    ("limit", "0", 422),
    ("limit", "201", 422),
    ("offset", "-1", 422),
])
async def test_a_search_refuses_an_input(raw: httpx.AsyncClient, parameter: str, value: str, status: int) -> None:
    _refused(await raw.get("/listings", params={parameter: value}), "/listings", status)


async def test_a_search_refuses_an_etag_sent_as_a_header(raw: httpx.AsyncClient) -> None:
    refusal = _refused(await raw.get("/listings", headers={"If-Match": '"etag"'}), "/listings", 400)

    assert "filter_spec_etag" in refusal["detail"]


async def test_a_stale_etag_is_answered_with_the_current_one(raw: httpx.AsyncClient) -> None:
    current = (await raw.get("/filter-spec")).json()["etag"]

    refusal = _refused(await raw.get("/listings", params={"filter_spec_etag": "stale"}), "/listings", 412)

    assert refusal["detail"]["current_etag"] == current


async def test_a_detail_refuses_a_missing_listing(raw: httpx.AsyncClient) -> None:
    _refused(await raw.get("/listings/absent"), DETAIL_PATH, 404)


@pytest.mark.parametrize("path", ["/filter-spec", "/listings", DETAIL_PATH])
async def test_an_unsigned_read_is_refused_by_code(raw: httpx.AsyncClient, path: str) -> None:
    answer = await raw.get(path.replace("{listing_id}", "one"), headers={"X-Test-Unsigned": "1"})

    assert _refused(answer, path, 400)["code"] == "unsupported_protocol"


async def test_an_altered_signature_is_refused(raw: httpx.AsyncClient, signed) -> None:
    headers = signed("listing.list") | {"Signature": f"market=:{'A' * 86}==:"}

    assert "code" not in _refused(await raw.get("/listings", headers=headers), "/listings", 401)


async def test_another_listing_s_signature_is_refused_by_code(raw: httpx.AsyncClient, signed) -> None:
    answer = await raw.get("/listings/two", headers=signed("listing.get", resource="one"))

    refusal = _refused(answer, DETAIL_PATH, 400)
    assert refusal["code"] == "operation_mismatch"
    assert (refusal["stated"]["resource"], refusal["bound"]["resource"]) == ("one", "two")


async def test_another_authority_s_audience_is_refused_by_code(raw: httpx.AsyncClient, signed) -> None:
    headers = signed("listing.list", audience=Ed25519Signer(bytes(range(3, 35))))

    assert _refused(await raw.get("/listings", headers=headers), "/listings", 421)["code"] == "audience_mismatch"


async def test_a_role_outside_the_read_roles_is_refused(raw: httpx.AsyncClient, signed) -> None:
    _refused(await raw.get("/listings", headers=signed("listing.list", role="admin")), "/listings", 403)


async def test_a_request_id_used_for_another_request_is_refused_before_the_read_key(
    raw: httpx.AsyncClient, signed, monkeypatch
) -> None:
    first = signed("listing.list", request_id="a" * 32)
    assert (await raw.get("/listings", headers=first)).status_code == 200
    monkeypatch.setattr("core_registry.config.settings.require_read_api_key", True)

    changed = signed("listing.list", request_id="a" * 32, query="?limit=1")
    _refused(await raw.get("/listings?limit=1", headers=changed), "/listings", 409)
    _refused(await raw.get("/listings"), "/listings", 401)


@pytest.mark.parametrize(("added", "code"), [
    ({"Content-Digest": "sha-256=:AA==:"}, None),
    ({"Market-Resource": "one"}, "operation_mismatch"),
])
async def test_the_public_descriptor_refuses_another_request_s_form(
    raw: httpx.AsyncClient, added: dict[str, str], code: str | None
) -> None:
    public = build_public_request(method="GET", operation=DESCRIPTOR_OPERATION)

    refusal = _refused(await raw.get(DESCRIPTOR_PATH, headers={**public.headers, **added}), DESCRIPTOR_PATH, 400)

    assert refusal.get("code") == code


async def test_the_public_descriptor_refuses_a_request_with_no_identity(raw: httpx.AsyncClient) -> None:
    _refused(await raw.get(DESCRIPTOR_PATH, headers={"X-Test-Unsigned": "1"}), DESCRIPTOR_PATH, 400)
