"""Refusals of the discovery reads: the status each has, and its code.

A refusal the registry's client can be answered with is read through the client, which
holds the whole answer to the registry's specification. The rest are rejection tests, sent
raw because no client builds their requests: malformed, unsigned, altered, or signed for
another listing or authority. Those assert the status and the code alone.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import injected_time
import pytest
import pytest_asyncio
from market_identity import (
    Ed25519Signer,
    MarketRequest,
    TrustedIdentitySet,
    build_public_request,
    sign_market_request,
)
from market_signed_http.fixtures.answer_check import rejection_test
from registry_client import RefusalError, RegistryClient, request_identity

from tests.integration.conftest import DESCRIPTOR_OPERATION, DESCRIPTOR_PATH, ED25519_SECRET, RawClient, client_of


@pytest_asyncio.fixture
async def buyer(ed25519_signer, registry_authority) -> AsyncIterator[RegistryClient]:
    async with client_of(ed25519_signer, registry_authority, role="buyer") as client:
        yield client


@pytest.fixture
def signed(registry_authority):
    """Signs a request as asked, whatever its route would bind."""

    def headers(
        operation: str, *, resource: str | None = None, audience: Ed25519Signer = registry_authority
    ) -> dict[str, str]:
        now = injected_time.now()
        return dict(sign_market_request(
            signer=Ed25519Signer(ED25519_SECRET),
            request=MarketRequest(method="GET", role="buyer", operation=operation, resource=resource,
                                  request_id=uuid.uuid4().hex, origin=now),
            body=b"", created=now, audience=TrustedIdentitySet(identities=(audience.identity,)),
        ).headers)

    return headers


async def _rejected(raw: RawClient, url: str, status: int, code: str | None = None, **request) -> None:
    answer = await raw.request("GET", url, extensions=rejection_test(status, code), **request)

    assert answer.status_code == status


@pytest.mark.parametrize(("search", "status"), [
    ({"status": "unknown"}, 400),
    ({"filters": {"unknown_filter": "1"}}, 400),
    ({"filters": {"strict.unknown_filter": "true"}}, 400),
    ({"filter_spec_etag": "stale"}, 412),
    ({"filter_spec_etag": ""}, 412),
], ids=str)
async def test_a_search_refuses_an_input(buyer: RegistryClient, search: dict, status: int) -> None:
    with pytest.raises(RefusalError) as refused:
        await buyer.list_listings(**search)

    assert (refused.value.status, refused.value.unverified) == (status, None)


@pytest.mark.parametrize(("parameter", "value", "status"), [
    ("publisher_scheme", "ed25519", 400),
    ("limit", "0", 422),
    ("limit", "201", 422),
    ("offset", "-1", 422),
])
async def test_a_search_refuses_an_input_the_client_does_not_send(
    raw: RawClient, parameter: str, value: str, status: int
) -> None:
    await _rejected(raw, "/listings", status, params={parameter: value})


async def test_a_search_refuses_an_etag_sent_as_a_header(raw: RawClient) -> None:
    await _rejected(raw, "/listings", 400, headers={"If-Match": '"etag"'})


async def test_a_stale_etag_is_answered_with_the_current_one(buyer: RegistryClient) -> None:
    current = (await buyer.get_filter_spec()).etag

    with pytest.raises(RefusalError) as refused:
        await buyer.list_listings(filter_spec_etag="stale")

    assert refused.value.status == 412
    assert refused.value.body["detail"]["current_etag"] == current


async def test_a_detail_refuses_a_missing_listing(buyer: RegistryClient) -> None:
    with pytest.raises(RefusalError) as refused:
        await buyer.get_listing("absent")

    assert (refused.value.status, refused.value.unverified) == (404, None)


@pytest.mark.parametrize("path", ["/filter-spec", "/listings", "/listings/one"])
async def test_an_unsigned_read_is_refused_by_code(raw: RawClient, path: str) -> None:
    answer = await raw.unsigned("GET", path, extensions=rejection_test(400, "unsupported_protocol"))

    assert answer.status_code == 400


async def test_an_altered_signature_is_refused(raw: RawClient, signed) -> None:
    await _rejected(
        raw, "/listings", 401, headers=signed("listing.list") | {"Signature": f"market=:{'A' * 86}==:"}
    )


async def test_another_listing_s_signature_is_refused_by_code(raw: RawClient, signed) -> None:
    await _rejected(
        raw, "/listings/two", 400, "operation_mismatch", headers=signed("listing.get", resource="one")
    )


async def test_another_authority_s_audience_is_refused_by_code(raw: RawClient, signed) -> None:
    headers = signed("listing.list", audience=Ed25519Signer(bytes(range(3, 35))))

    await _rejected(raw, "/listings", 421, "audience_mismatch", headers=headers)


async def test_a_role_outside_the_read_roles_is_refused(ed25519_signer, registry_authority) -> None:
    async with client_of(ed25519_signer, registry_authority, role="admin") as administrator:
        with pytest.raises(RefusalError) as refused:
            await administrator.list_listings()

    assert (refused.value.status, refused.value.unverified) == (403, None)


async def test_a_request_id_used_for_another_request_is_refused_before_the_read_key(
    buyer: RegistryClient, monkeypatch
) -> None:
    identity = request_identity(request_id="a" * 32, origin=injected_time.now())
    await buyer.list_listings(_headers=identity)
    monkeypatch.setattr("core_registry.config.settings.require_read_api_key", True)

    with pytest.raises(RefusalError) as reused:
        await buyer.list_listings(limit=1, _headers=identity)
    with pytest.raises(RefusalError) as keyless:
        await buyer.list_listings()

    assert (reused.value.status, keyless.value.status) == (409, 401)


@pytest.mark.parametrize(("added", "code"), [
    ({"Content-Digest": "sha-256=:AA==:"}, None),
    ({"Market-Resource": "one"}, "operation_mismatch"),
])
async def test_the_public_descriptor_refuses_another_request_s_form(
    raw: RawClient, added: dict[str, str], code: str | None
) -> None:
    public = build_public_request(method="GET", operation=DESCRIPTOR_OPERATION)

    await _rejected(raw, DESCRIPTOR_PATH, 400, code, headers={**public.headers, **added})


async def test_the_public_descriptor_refuses_a_request_with_no_identity(raw: RawClient) -> None:
    answer = await raw.unsigned("GET", DESCRIPTOR_PATH, extensions=rejection_test(400))

    assert answer.status_code == 400
