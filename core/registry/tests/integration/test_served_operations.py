"""The registry's application as its specification says it is served: the keys each
operation asks for, the operations a condition leaves out, and the document answered at
``/openapi.json``.

Application integration on SQLite and on PostgreSQL, over the in-process application. The
requests are raw where a case sends every operation, or one its handler would refuse; the
rest go through the typed client.
"""

from __future__ import annotations

import json
import uuid

import httpx
import injected_time
import pytest
from market_authenticated_requests import Access, Operation, ServiceRoutesError
from market_identity import Ed25519Signer, MarketRequest, TrustedIdentitySet, derive_resource, sign_market_request
from registry_client import RegistryClient, RegistryClientError

from core_registry.config import settings
from core_registry.main import HANDLERS, create_application
from tests.integration.conftest import ED25519_SECRET, SPECIFICATION, full_app, served

NO_CONDITION = {"rfqs": False, "injected-time": False}
CALLER = Ed25519Signer(ED25519_SECRET)


def _served_operation(operation_id: str) -> Operation:
    (operation,) = (each for each in SPECIFICATION.operations if each.operation_id == operation_id)
    return operation


async def _send(operation: Operation, authority: Ed25519Signer, *, query: str = "", key: str | None = None) -> httpx.Response:
    """A request for ``operation``, signed if it is a signed one, every value of its path ``1``."""

    values = {segment.text: "1" for segment in operation.segments if segment.parameter}
    path = operation.path.format(**values)
    has_body = "requestBody" in SPECIFICATION.document["paths"][operation.path][operation.method.lower()]
    body = b"{}" if has_body else b""
    headers = {"Content-Type": "application/json"} if has_body else {}
    if key is not None:
        headers["Authorization"] = f"Bearer {key}"
    if operation.access is Access.SIGNED:
        now = injected_time.now()
        resource = None
        if operation.resource is not None:
            resource = derive_resource(operation.resource, path_params=values, query=query, body=body)
        signed = sign_market_request(
            signer=CALLER,
            request=MarketRequest(
                method=operation.method,
                role=min(operation.roles),
                operation=operation.signed_operation,
                resource=resource,
                request_id=uuid.uuid4().hex,
                origin=now,
            ),
            body=body,
            created=now,
            query=query,
            audience=TrustedIdentitySet(identities=(authority.identity,)),
        )
        headers.update(signed.headers)
    async with httpx.AsyncClient(transport=served(full_app), base_url="http://test") as http:
        return await http.request(operation.method, f"{path}{query}", headers=headers, content=body)


@pytest.fixture
def admin_key(monkeypatch) -> str:
    monkeypatch.setattr(settings, "admin_api_key", "admin-token")
    return "admin-token"


@pytest.fixture
def gated(monkeypatch, admin_key):
    """Both key gates on, and the administrator's key set."""

    monkeypatch.setattr(settings, "require_read_api_key", True)
    monkeypatch.setattr(settings, "require_write_api_key", True)


async def _key(scheme: str | None, admin_key: str) -> str | None:
    """A key of the kind ``scheme`` names, minted as an operator mints it."""

    if scheme in (None, "admin_key"):
        return admin_key if scheme else None
    async with httpx.AsyncClient(transport=served(full_app), base_url="http://test") as http:
        minted = await http.post(
            "/admin/api-keys",
            headers={"Authorization": f"Bearer {admin_key}"},
            json={"name": scheme, "scope": scheme.removesuffix("_key")},
        )
    return minted.json()["key"]


#: The scheme of the specification each grant names that a refused write lists as accepted.
GRANTS = {"write_key": "write_key", "account": "account_certificate"}


def _refused_for_its_key(answer: httpx.Response) -> bool:
    # A write's 403 for a key of the read scope carries no code; the caller of these requests
    # owns no listing or publisher, so no operation answers it a 403 of its own.
    return answer.status_code in (401, 403)


# The two tests below send every operation one form of request, raw because the typed client has
# no method for some and builds a whole body for the rest. Each request names something that
# does not exist and sends an empty body, so where its key is accepted, an operation refuses it
# for that or, needing neither, answers it.
@pytest.mark.parametrize("scheme", [None, "admin_key", "read_key", "write_key"])
@pytest.mark.parametrize("operation", SPECIFICATION.operations, ids=lambda operation: operation.operation_id)
async def test_an_operation_accepts_the_keys_its_specification_names_and_no_other(
    gated, rfqs_offered, registry_authority, admin_key, operation, scheme
) -> None:
    named = frozenset().union(*operation.security)

    answer = await _send(operation, registry_authority, key=await _key(scheme, admin_key))

    assert _refused_for_its_key(answer) is (bool(named) and scheme not in named)
    assert answer.status_code < 500
    if answer.status_code == 403 and scheme is None:
        refusal = answer.json()
        assert refusal["code"] == "admission_required"
        assert {GRANTS[grant] for grant in refusal["accepts"]} == named


@pytest.mark.parametrize("operation", SPECIFICATION.operations, ids=lambda operation: operation.operation_id)
async def test_an_operation_needs_no_key_with_the_gates_off_where_its_specification_says_so(
    monkeypatch, rfqs_offered, registry_authority, admin_key, operation
) -> None:
    monkeypatch.setattr(settings, "require_read_api_key", False)
    monkeypatch.setattr(settings, "require_write_api_key", False)

    answer = await _send(operation, registry_authority)

    keyless = not operation.security or frozenset() in operation.security
    assert _refused_for_its_key(answer) is not keyless
    assert answer.status_code < 500


async def test_a_read_is_asked_for_its_key_before_its_inputs_are_judged(
    monkeypatch, gated, registry_authority
) -> None:
    listings = _served_operation("list_listings")

    keyless = await _send(listings, registry_authority, query="?limit=0")
    monkeypatch.setattr(settings, "require_read_api_key", False)
    judged = await _send(listings, registry_authority, query="?limit=0")

    assert keyless.status_code == 401
    assert judged.status_code == 422


async def test_an_rfq_sent_to_a_registry_not_offering_them_is_answered_a_signed_404(registry_authority) -> None:
    """The typed client verifies the answer's signature before it reports the refusal."""

    async with RegistryClient(
        "http://test",
        transport=served(),
        signer=CALLER,
        caller_role="buyer",
        expected_registries=TrustedIdentitySet(identities=(registry_authority.identity,)),
        registry_authority="test-registry",
    ) as buyer:
        with pytest.raises(RegistryClientError) as refused:
            await buyer.create_rfq({})

    assert refused.value.status_code == 404
    assert json.loads(refused.value.body) == {"code": "operation_not_served", "operation": "rfq.create"}


@pytest.mark.parametrize("operation_id", ["get_listing", "create_rfq"])
def test_an_operation_left_without_a_handler_refuses_startup(monkeypatch, operation_id) -> None:
    """One whose condition does not hold is refused too."""

    monkeypatch.delitem(HANDLERS, operation_id)

    with pytest.raises(ServiceRoutesError, match=f"operations with no handler: {operation_id}$"):
        create_application(NO_CONDITION)


@pytest.mark.parametrize(
    ("root_path", "servers"), [("", {}), ("/registry", {"servers": [{"url": "/registry"}]})], ids=["none", "gateway"]
)
async def test_the_whole_specification_is_answered_naming_the_gateways_prefix(monkeypatch, root_path, servers) -> None:
    monkeypatch.setattr(settings, "root_path", root_path)
    transport = httpx.ASGITransport(app=create_application(NO_CONDITION))

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        answer = await http.get("/openapi.json")

    assert answer.json() == {**SPECIFICATION.document, **servers}
