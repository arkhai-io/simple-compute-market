"""What a registry client adds to its generated class: its keys, its timeout, and the
inputs it refuses before it signs."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from market_identity import verify_market_request
from market_identity.fixtures.messages import development_signer
from tests.support import AUTHORITY, BASE_URL, EMPTY_PAGE, Registry

from registry_client import PathValueRefused, RefusalError, Unverified, request_identity, signed_client

_STATUS = {"time": {"source": "injected", "now": 1}, "loops": {}}


def test_each_kind_of_key_is_sent_to_the_operations_that_take_it() -> None:
    registry = Registry([(200, _STATUS), (200, EMPTY_PAGE)])
    with registry.client(api_key="read-key", admin_key="administrator-key") as client:
        client.get_admin_status_sync()
        client.list_listings_sync()

    administrators, reader = registry.sent
    assert administrators.headers["Authorization"] == "Bearer administrator-key"
    assert "Signature" not in administrators.headers
    assert reader.headers["Authorization"] == "Bearer read-key"
    assert "Signature" in reader.headers


def test_a_read_key_is_never_sent_as_the_administrators() -> None:
    registry = Registry([(401, {"detail": "Administrator key required"})])
    with registry.client(api_key="read-key") as client, pytest.raises(RefusalError):
        client.get_admin_status_sync()

    assert "Authorization" not in registry.sent[0].headers


def test_a_call_waits_as_long_as_its_client_is_told_or_as_it_says_itself() -> None:
    registry = Registry([(200, EMPTY_PAGE)])
    with registry.client(timeout=2.5) as client:
        client.list_listings_sync()
        client.list_listings_sync(_request_timeout=1.0)

    assert [request.extensions["timeout"]["read"] for request in registry.sent] == [2.5, 1.0]


@pytest.mark.parametrize(
    "publisher", [{"publisher_scheme": "ed25519"}, {"publisher_identifier": "A" * 43}], ids=["scheme", "identifier"]
)
def test_half_a_publisher_signs_and_sends_nothing(publisher: dict[str, str]) -> None:
    registry = Registry([(200, EMPTY_PAGE)])
    with registry.client() as client:
        with pytest.raises(ValueError, match="publisher_scheme and publisher_identifier"):
            client.list_listings_sync(**publisher)
        with pytest.raises(ValueError, match="publisher_scheme and publisher_identifier"):
            asyncio.run(client.list_listings(**publisher))

    assert registry.sent == []


@pytest.mark.parametrize("listing_id", ["", ".", "..", "a/b"])
def test_a_listing_id_that_is_not_one_path_segment_signs_and_sends_nothing(listing_id: str) -> None:
    registry = Registry([(200, EMPTY_PAGE)])
    with registry.client() as client, pytest.raises(PathValueRefused, match="listing_id must be one path segment"):
        client.get_listing_sync(listing_id)

    assert registry.sent == []


def test_a_publication_is_signed_as_its_operation_and_an_exact_retry_repeats_its_identity() -> None:
    published = {
        "listing_id": "listing-1", "publisher_id": 1, "status": "open",
        "publisher_principals": {"identities": [AUTHORITY.identity.model_dump(mode="json")]},
        "created_at": "2027-01-01T00:00:00", "updated_at": "2027-01-01T00:00:00",
    }
    registry = Registry([(201, published)])
    with registry.client() as client:
        client.publish_listing_sync(
            {"listing_id": "listing-1"}, _headers=request_identity(request_id="request-one", origin=123)
        )

    (request,) = registry.sent
    assert (request.method, str(request.url)) == ("POST", f"{BASE_URL}/listings")
    assert json.loads(request.content) == {"listing_id": "listing-1"}
    signed = verify_market_request(method="POST", headers=request.headers, body=request.content, query="").request
    assert signed is not None
    assert (signed.operation, signed.resource, signed.role) == ("listing.publish", None, "buyer")
    assert signed.principal == development_signer("ed25519").identity
    assert signed.audience == (AUTHORITY.identity,)
    assert (signed.request_id, signed.origin) == ("request-one", 123)


def test_an_answer_signed_by_another_principal_is_refused_in_both_forms() -> None:
    registry = Registry([(200, EMPTY_PAGE)], signer=development_signer("ed25519", index=7))

    async def asynchronous() -> None:
        async with registry.client() as client:
            await client.list_listings()

    with registry.client() as client, pytest.raises(RefusalError) as refused:
        client.list_listings_sync()
    assert refused.value.unverified is Unverified.PROOF_FAILED
    with pytest.raises(RefusalError) as refused:
        asyncio.run(asynchronous())
    assert refused.value.unverified is Unverified.PROOF_FAILED


def test_a_client_is_built_only_with_a_signer_a_role_and_whom_to_trust() -> None:
    with pytest.raises(TypeError):
        signed_client(BASE_URL, transport=httpx.MockTransport(Registry([(200, {})])))  # type: ignore[call-arg]
