"""Two-proof publisher principal rotation integration coverage.

Rotation and retirement re-run an exact retry, so each is proven by a
double-dispatch case: the request, a later rotation, the intent's expiry, then
the request's exact retry, which must change nothing and answer what the
rotation read answers now. A completeness test fails on any re-run mutation of
the registry's no case proves.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import injected_time
import pytest
from injected_time import InjectedTime
from market_identity import ExactRetry, Signer
from market_signed_http.fixtures.answer_check import rejection_test
from request_replay.harness import DoubleDispatchCase, assert_complete, run_double_dispatch

from registry_client import RefusalError, RegistryClient, request_identity, signed_rotation
from registry_client.generated.models.listing_candidate import ListingCandidate
from registry_client.generated.models.listing_update import ListingUpdate
from registry_client.generated.models.publisher_rotation import PublisherRotation
from tests.integration.conftest import SPECIFICATION, client_of, database_snapshot, publication
from tests.integration.test_rfq_responses import _end_case, _select_case

pytestmark = pytest.mark.asyncio


def _listing(listing_id: str) -> dict[str, Any]:
    return publication(
        listing_id,
        storefront_url="http://seller.example/",
        listing_resource={"gpu_model": "A100", "region": "us"},
        accepted_escrows=[],
        settlement_options=[{
            "option_id": "a" * 64,
            "settlement": {"schema": "example.payment.v1"},
        }],
    )


async def _rotate(
    client: RegistryClient,
    publisher_id: int,
    current: Signer,
    replacement: Signer,
    *,
    headers: dict[str, str] | None = None,
    **intent: Any,
) -> PublisherRotation:
    """``client`` rotating the publisher from ``current`` to ``replacement``."""

    rotation = signed_rotation(
        publisher_id, authority="test-registry", current=current, replacement=replacement, **intent
    )
    return await client.rotate_publisher_identity(publisher_id, rotation, _headers=headers)


async def test_rotation_is_idempotent_and_retire_last_preserves_owner(
    registry_client,
    maker_signer,
    ed25519_signer,
    registry_authority,
    taker_signer,
):
    published = await registry_client.publish_listing(_listing("rotation-listing"))
    publisher_id = published.publisher_id
    nonce = "rotation-once"
    expires_at = int(time.time()) + 300

    first = await _rotate(
        registry_client,
        publisher_id,
        maker_signer,
        ed25519_signer,
        nonce=nonce,
        overlap_seconds=300,
        expires_at=expires_at,
    )
    second = await _rotate(
        registry_client,
        publisher_id,
        maker_signer,
        ed25519_signer,
        nonce=nonce,
        overlap_seconds=300,
        expires_at=expires_at,
    )
    assert second == first
    assert first.status == "overlap"
    with pytest.raises(RefusalError) as overlap_exc:
        await _rotate(
            registry_client,
            publisher_id,
            maker_signer,
            taker_signer,
            nonce="blocked-overlap",
            overlap_seconds=30,
        )
    assert overlap_exc.value.status == 409

    await registry_client.update_listing(
        "rotation-listing",
        ListingUpdate(status="closed"),
    )
    async with client_of(ed25519_signer, registry_authority) as replacement:
        reopened = await replacement.update_listing(
            "rotation-listing",
            ListingUpdate(status="open"),
        )
        assert reopened.status == "open"
        retired = await replacement.retire_publisher_identity(publisher_id, nonce)
        assert retired.status == "retired"
        status = await replacement.get_publisher_rotation(publisher_id, nonce)
        next_rotation = await _rotate(
            replacement,
            publisher_id,
            ed25519_signer,
            taker_signer,
            nonce="after-retirement",
            overlap_seconds=0,
        )
        assert next_rotation.status == "retired"
        assert status.status == "retired"

    with pytest.raises(RefusalError) as exc_info:
        await registry_client.update_listing(
            "rotation-listing",
            ListingUpdate(status="closed"),
        )
    assert exc_info.value.status == 403


async def test_rotation_without_replacement_proof_is_rejected(
    raw,
    registry_client,
    maker_signer,
    ed25519_signer,
):
    """Rejection test: the client's own rotation holds both proofs."""
    published = await registry_client.publish_listing(_listing("rotation-proof"))
    publisher_id = published.publisher_id
    body = {
        "intent": {
            "protocol": "arkhai.market-identity-rotation.v1",
            "current": maker_signer.identity.model_dump(mode="json"),
            "replacement": ed25519_signer.identity.model_dump(mode="json"),
            "subject": f"publisher:{publisher_id}",
            "authority": "test-registry",
            "nonce": "missing-proof",
            "overlap_seconds": 60,
            "expires_at": int(time.time()) + 300,
        },
        "current_proof": {
            "scheme": "eip191",
            "value": "0x" + "00" * 65,
        },
    }
    answer = await raw.request(
        "POST", f"/publishers/{publisher_id}/identity-rotations", json=body, extensions=rejection_test(400)
    )
    assert answer.status_code == 400


@pytest.fixture
def held_time() -> Iterator[InjectedTime]:
    """The process source, held at the wall clock's instant for the test to move."""

    before = injected_time.installed()
    source = injected_time.install(InjectedTime(int(time.time())))
    yield source
    injected_time.install(before)


def _rotation_case(
    publisher: RegistryClient, replacement: RegistryClient, signers: tuple[Signer, Signer, Signer],
    publisher_id: int, source: InjectedTime,
) -> DoubleDispatchCase:
    """registry-discovery "A rotation is retried after its intent expired".
    ``signers`` are the first, its replacement, and the replacement's successor."""

    first_signer, replacement_signer, successor = signers
    origin, expires_at = source.now(), source.now() + 300

    async def rotate():
        return await _rotate(
            publisher, publisher_id, first_signer, replacement_signer, nonce="first-rotation", overlap_seconds=0,
            expires_at=expires_at, headers=request_identity(request_id="rotate-1", origin=origin),
        )

    async def later_write():
        await _rotate(
            replacement, publisher_id, replacement_signer, successor, nonce="later-rotation", overlap_seconds=0
        )
        source.set(source.now() + 301)

    async def current_answer():
        return await publisher.get_publisher_rotation(publisher_id, "first-rotation")

    return DoubleDispatchCase("publisher.identity.rotate", rotate, later_write, rotate, current_answer)


def _retirement_case(
    replacement: RegistryClient, signers: tuple[Signer, Signer], publisher_id: int, source: InjectedTime
) -> DoubleDispatchCase:
    """registry-discovery "A retirement is retried after a later rotation".
    ``signers`` are the replacement and its successor."""

    replacement_signer, successor = signers
    origin = source.now()

    async def retire():
        return await replacement.retire_publisher_identity(
            publisher_id, "overlapping", _headers=request_identity(request_id="retire-1", origin=origin)
        )

    async def later_write():
        await _rotate(
            replacement, publisher_id, replacement_signer, successor, nonce="after-retirement", overlap_seconds=0
        )
        source.set(source.now() + 301)

    async def current_answer():
        return await replacement.get_publisher_rotation(publisher_id, "overlapping")

    return DoubleDispatchCase("publisher.identity.retire", retire, later_write, retire, current_answer)


def _validation_case(publisher) -> DoubleDispatchCase:
    """Validation writes nothing, so its retry after a publication changes nothing."""

    candidate = ListingCandidate(**_listing("validated"))

    async def validate():
        return await publisher.validate_publish_listing(candidate)

    async def later_write():
        await publisher.publish_listing(_listing("validated"))

    return DoubleDispatchCase("listing.validate", validate, later_write, validate, validate)


async def _published(client: RegistryClient, listing_id: str) -> int:
    return (await client.publish_listing(_listing(listing_id))).publisher_id


async def test_a_rotation_retried_after_its_intent_expired_and_a_later_rotation_changes_nothing(
    maker_signer, ed25519_signer, taker_signer, registry_authority, registry_database, held_time
):
    async with (
        client_of(maker_signer, registry_authority) as publisher,
        client_of(ed25519_signer, registry_authority) as replacement,
    ):
        publisher_id = await _published(publisher, "rotated-then-retried")
        case = _rotation_case(
            publisher, replacement, (maker_signer, ed25519_signer, taker_signer), publisher_id, held_time
        )

        await run_double_dispatch(case, snapshot=database_snapshot(registry_database))


async def test_a_retirement_retried_after_a_later_rotation_changes_nothing(
    maker_signer, ed25519_signer, taker_signer, registry_authority, registry_database, held_time
):
    async with (
        client_of(maker_signer, registry_authority) as publisher,
        client_of(ed25519_signer, registry_authority) as replacement,
    ):
        publisher_id = await _published(publisher, "retired-then-retried")
        await _rotate(
            publisher, publisher_id, maker_signer, ed25519_signer, nonce="overlapping", overlap_seconds=300
        )
        case = _retirement_case(replacement, (ed25519_signer, taker_signer), publisher_id, held_time)

        await run_double_dispatch(case, snapshot=database_snapshot(registry_database))


async def test_a_validation_retried_after_a_publication_changes_nothing(
    maker_signer, registry_authority, registry_database
):
    async with client_of(maker_signer, registry_authority) as publisher:
        await run_double_dispatch(_validation_case(publisher), snapshot=database_snapshot(registry_database))


def _rerun_mutations() -> set[str]:
    """Every operation of the registry's that re-runs an exact retry and is not a read."""

    return {
        operation.signed_operation
        for operation in SPECIFICATION.operations
        if operation.exact_retry is ExactRetry.RERUN and operation.method != "GET"
    }


async def test_every_rerun_mutation_has_a_double_dispatch_case(
    maker_signer, ed25519_signer, taker_signer, registry_authority
) -> None:
    """The RFQ operations' cases are ``test_rfq_responses``' own."""

    async with (
        client_of(maker_signer, registry_authority) as publisher,
        client_of(ed25519_signer, registry_authority) as replacement,
    ):
        source = InjectedTime(0)
        cases = [
            _rotation_case(publisher, replacement, (maker_signer, ed25519_signer, taker_signer), 1, source),
            _retirement_case(replacement, (ed25519_signer, taker_signer), 1, source),
            _validation_case(publisher),
            _select_case(publisher, replacement, {}),
            _end_case(publisher, replacement, {}),
        ]

    assert _rerun_mutations() == {
        "publisher.identity.rotate",
        "publisher.identity.retire",
        "listing.validate",
        "rfq.select",
        "rfq.introduction.end",
    }
    assert_complete(_rerun_mutations(), cases)
