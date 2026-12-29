"""Body-bound EIP-191 and Ed25519 registry mutation coverage, and how the
registry's admission resolves a replay, an exact retry, and a request no route
serves or that states another operation.

Application integration: the running registry through its client. The requests the
client cannot build are raw rejection tests, each signed by ``kit/identity``'s
profile.
"""

from __future__ import annotations

import json
from typing import Any

import injected_time
import pytest

from market_authenticated_requests import REPLAY_TABLE, ROUTE_FAILURE_DETAIL
from market_identity import MarketRequest, Signer, TrustedIdentitySet, sign_market_request
from market_signed_http.fixtures.answer_check import rejection_test
from registry_client import RefusalError, request_identity
from registry_client.generated.models.listing_update import ListingUpdate
from sqlalchemy import text
from core_registry.api import listing_routes
from core_registry.db.models import Listing, PublisherIdentity
from tests.integration.conftest import answered, client_of, publication, read_listing

pytestmark = pytest.mark.asyncio


def _encoded(document: dict[str, Any]) -> bytes:
    return json.dumps(document, separators=(",", ":")).encode()


def _signed(
    signer: Signer, registry: Signer, method: str, operation: str, *, body: bytes = b"", resource: str | None = None
) -> dict[str, str]:
    """The headers of a request signed as asked, whatever its route would bind."""

    now = injected_time.now()
    signed = sign_market_request(
        signer=signer,
        request=MarketRequest(
            method=method, role="seller", operation=operation, resource=resource, request_id="raw", origin=now
        ),
        body=body,
        created=now,
        audience=TrustedIdentitySet(identities=(registry.identity,)),
    )
    return {**signed.headers, "Content-Type": "application/json"}


def _replay_rows(db_session) -> list[tuple]:
    return [
        tuple(row)
        for row in db_session.execute(
            text(f"SELECT request_id, resolution, outcome_status FROM {REPLAY_TABLE} ORDER BY request_id")
        )
    ]


def _listing(listing_id: str, *, region: str = "us") -> dict[str, Any]:
    return publication(
        listing_id,
        storefront_url="http://seller.example/",
        listing_resource={"gpu_model": "H200", "region": region},
        accepted_escrows=[],
        settlement_options=[
            {
                "option_id": "a" * 64,
                "price": {
                    "asset": "usd",
                    "rates": [{"field": "amount", "per": "hour", "value": "100"}],
                },
                "settlement": {
                    "schema": "example.payment.v1",
                    **({"account_ref": "seller-account"} or {}),
                },
            }
        ],
        max_duration_seconds=3600,
    )


async def test_ed25519_lazily_publishes_updates_and_deletes(
    registry_client,
    ed25519_signer,
    db_session,
    registry_authority,
):
    async with client_of(ed25519_signer, registry_authority) as client:
        published = await client.publish_listing(_listing("ed-listing"))
        assert published.publisher_principals.to_dict() == {
            "identities": [ed25519_signer.identity.model_dump(mode="json")]
        }
        updated = await client.update_listing(
            "ed-listing",
            ListingUpdate(status="closed"),
        )
        assert updated.status == "closed"
        await client.delete_listing("ed-listing")

    binding = db_session.query(PublisherIdentity).one()
    assert binding.scheme == "ed25519"
    assert binding.identifier == ed25519_signer.identity.identifier
    assert db_session.query(Listing).count() == 0


async def test_eip191_publisher_remains_supported(registry_client, maker_signer):
    published = await registry_client.publish_listing(_listing("eip-listing"))
    assert published.publisher_principals.to_dict() == {
        "identities": [maker_signer.identity.model_dump(mode="json")]
    }


async def test_the_publish_route_refuses_a_retired_listing_shape(registry_client):
    """The mutation boundary: a correctly signed publisher is refused on its
    listing's shape, not on its authentication."""
    body = _listing("retired-at-publish")
    body["listing_resource"] = {
        "gpu_model": "H200",
        "region": "us-west",
        "virtualization_type": "vm",
    }
    with pytest.raises(RefusalError) as refused:
        await registry_client.publish_listing(body)

    assert refused.value.status == 422
    detail = refused.value.body["detail"]
    assert detail["error"] == "retired_listing_shape"
    assert detail["retired_fields"] == ["listing_resource.virtualization_type"]


async def test_the_publish_route_refuses_the_retired_shape_key(registry_client):
    """`offer_resource` at the top level, same boundary."""
    body = _listing("retired-shape-at-publish")
    body["offer_resource"] = body["listing_resource"]
    with pytest.raises(RefusalError) as refused:
        await registry_client.publish_listing(body)

    assert refused.value.status == 422
    assert refused.value.body["detail"]["retired_fields"] == ["offer_resource"]


async def test_body_mutation_after_signing_is_rejected(raw, ed25519_signer, registry_authority, db_session):
    """Rejection test: a body changed after signing is refused before anything
    is written."""
    headers = _signed(
        ed25519_signer, registry_authority, "POST", "listing.publish", body=_encoded(_listing("mutated-listing"))
    )
    answer = await raw.request(
        "POST",
        "/listings",
        content=_encoded(_listing("mutated-listing", region="eu")),
        headers=headers,
        extensions=rejection_test(401),
    )
    assert answer.status_code == 401
    assert db_session.execute(text("SELECT COUNT(*) FROM listings")).scalar() == 0


async def test_an_exact_retry_of_a_publication_is_answered_with_its_recorded_outcome(
    registry_client,
    db_session,
):
    origin = injected_time.now()
    first = await registry_client.publish_listing(
        _listing("replay-listing"), _headers=request_identity(request_id="same-request", origin=origin)
    )
    second = await registry_client.publish_listing(
        _listing("replay-listing"), _headers=request_identity(request_id="same-request", origin=origin)
    )

    assert second == first
    assert db_session.execute(text("SELECT COUNT(*) FROM listings")).scalar() == 1
    assert _replay_rows(db_session) == [("same-request", "recorded", 201)]


async def test_a_delayed_publication_retry_after_a_later_update_keeps_the_update(registry_client, db_session):
    """registry-discovery "Completed publication is retried": the retry is
    answered with the publication's recorded outcome and runs nothing, so the
    update made since stands."""
    origin = injected_time.now()
    published = await registry_client.publish_listing(
        _listing("later-update"), _headers=request_identity(request_id="publish-1", origin=origin)
    )
    await registry_client.update_listing("later-update", ListingUpdate(status="closed"))

    retried = await registry_client.publish_listing(
        _listing("later-update"), _headers=request_identity(request_id="publish-1", origin=origin)
    )

    assert retried == published
    assert (await read_listing(registry_client, "later-update"))["status"] == "closed"


async def test_a_deletion_retried_after_a_republication_keeps_the_republished_listing(registry_client, db_session):
    """registry-discovery "A deletion is retried after the listing was
    republished"."""
    await registry_client.publish_listing(_listing("republished"))
    origin = injected_time.now()
    await registry_client.delete_listing("republished", _headers=request_identity(request_id="delete-1", origin=origin))
    await registry_client.publish_listing(_listing("republished", region="eu"))

    await registry_client.delete_listing("republished", _headers=request_identity(request_id="delete-1", origin=origin))

    republished = await read_listing(registry_client, "republished")
    assert republished["listing_resource"]["region"] == "eu"
    assert ("delete-1", "recorded", 204) in _replay_rows(db_session)


async def test_changed_reuse_of_request_id_is_rejected(registry_client):
    origin = injected_time.now()
    await registry_client.publish_listing(
        _listing("changed-a", region="us"), _headers=request_identity(request_id="changed-request", origin=origin)
    )
    with pytest.raises(RefusalError) as exc_info:
        await registry_client.publish_listing(
            _listing("changed-b", region="eu"), _headers=request_identity(request_id="changed-request", origin=origin)
        )
    assert exc_info.value.status == 409


async def test_cross_scheme_owner_cannot_mutate_listing(
    registry_client,
    ed25519_signer,
    registry_authority,
):
    await registry_client.publish_listing(_listing("owned-by-eip"))
    async with client_of(ed25519_signer, registry_authority) as other:
        with pytest.raises(RefusalError) as exc_info:
            await other.update_listing(
                "owned-by-eip",
                ListingUpdate(status="closed"),
            )
    assert exc_info.value.status == 403


async def test_an_unsigned_request_cannot_delete(raw, registry_client):
    """Rejection test: the client signs every request."""
    await registry_client.publish_listing(_listing("unsigned-delete"))
    answer = await raw.unsigned(
        "DELETE",
        "/listings/unsigned-delete",
        params={"signature": "0x" + "00" * 65},
        extensions=rejection_test(400, "unsupported_protocol"),
    )
    assert answer.status_code == 400
    assert (await read_listing(registry_client, "unsigned-delete"))["listing_id"] == "unsigned-delete"


async def test_a_version_2_request_is_refused(raw):
    """Rejection test: a version 2 request carries none of the version 3 fields."""
    answer = await raw.unsigned(
        "POST",
        "/listings",
        json=_listing("old-version"),
        headers={
            "X-Market-Signature-Version": "arkhai.market-request-signature.v2",
            "X-Market-Request-ID": "v2-request",
        },
        extensions=rejection_test(400, "unsupported_protocol"),
    )
    assert answer.status_code == 400


async def test_a_refused_update_is_recorded_for_its_exact_retry(registry_client, db_session):
    identity = request_identity(request_id="cached-not-found", origin=injected_time.now())
    outcomes = [
        await answered(
            registry_client.update_listing_with_http_info(
                "missing-listing", ListingUpdate(status="closed"), _headers=identity
            )
        )
        for _ in range(2)
    ]
    assert outcomes[0] == outcomes[1]
    assert outcomes[0][0] == 404
    assert _replay_rows(db_session) == [("cached-not-found", "recorded", 404)]


async def test_a_publication_raising_after_admission_is_a_recorded_signed_500(
    registry_client,
    db_session,
    monkeypatch,
):
    """A recorded route that raises is answered with a signed 500 whose effect
    is unknown, recorded, so its exact retry is answered the same and never
    dispatched again."""
    dispatches = []

    def crash(*_args, **_kwargs):
        dispatches.append("publish")
        raise RuntimeError("simulated failure after admission")

    monkeypatch.setattr(listing_routes, "ensure_publisher_for_identity", crash)
    identity = request_identity(request_id="crash", origin=injected_time.now())
    answers = [
        await answered(registry_client.publish_listing_with_http_info(_listing("crashed"), _headers=identity))
        for _ in range(2)
    ]

    assert answers == [(500, {"detail": ROUTE_FAILURE_DETAIL})] * 2
    assert dispatches == ["publish"]
    assert _replay_rows(db_session) == [("crash", "recorded", 500)]


async def test_a_path_no_route_serves_is_refused_by_code(raw, registry_authority, maker_signer):
    """Rejection test: the client has no method for an unknown path."""
    answer = await raw.request(
        "GET",
        "/listingz",
        headers=_signed(maker_signer, registry_authority, "GET", "listing.search"),
        extensions=rejection_test(404, "operation_not_served"),
    )

    assert answer.status_code == 404


async def test_a_publication_stating_a_resource_is_an_operation_mismatch(
    raw, registry_authority, maker_signer, db_session
):
    """Rejection test: publication has no target, and the client names none. A
    request naming one is refused before dispatch."""
    body = _encoded(_listing("stated-resource"))
    headers = _signed(
        maker_signer, registry_authority, "POST", "listing.publish", body=body, resource="listings"
    )
    answer = await raw.request(
        "POST", "/listings", content=body, headers=headers, extensions=rejection_test(400, "operation_mismatch")
    )

    assert answer.status_code == 400
    assert db_session.execute(text("SELECT COUNT(*) FROM listings")).scalar() == 0
