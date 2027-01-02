"""What a caller makes of a publisher's principals: whom to trust as a listing's seller,
and the signed intent that rotates one principal to another."""

from __future__ import annotations

import uuid

import injected_time
from market_identity import Identity, RotationIntent, Signer, TrustedIdentitySet, sign_rotation

from registry_client.generated.models.listing import Listing
from registry_client.generated.models.rotation_request import RotationRequest


def publisher_trust(listing: Listing) -> TrustedIdentitySet | None:
    """The principals ``listing``'s publisher signs with, or ``None`` where the registry
    holds none."""

    if listing.publisher_principals is None:
        return None
    return TrustedIdentitySet(
        identities=tuple(
            Identity.model_validate(principal.to_dict()) for principal in listing.publisher_principals.identities
        )
    )


def signed_rotation(
    publisher_id: int,
    *,
    authority: str,
    current: Signer,
    replacement: Signer,
    nonce: str | None = None,
    overlap_seconds: int = 300,
    expires_at: int | None = None,
) -> RotationRequest:
    """The intent, signed by both principals, that rotates the publisher from ``current``
    to ``replacement`` at the registry whose authority is named ``authority``.

    Both schemes sign deterministically, so an exact retry gives the ``nonce`` and
    ``expires_at`` of the first attempt, which make the same signed intent.
    """

    rotation = sign_rotation(
        current_signer=current,
        replacement_signer=replacement,
        intent=RotationIntent(
            current=current.identity,
            replacement=replacement.identity,
            subject=f"publisher:{publisher_id}",
            authority=authority,
            nonce=nonce or uuid.uuid4().hex,
            overlap_seconds=overlap_seconds,
            expires_at=injected_time.now() + 300 if expires_at is None else expires_at,
        ),
    )
    request = RotationRequest.from_dict(rotation.model_dump(mode="json"))
    assert request is not None
    return request
