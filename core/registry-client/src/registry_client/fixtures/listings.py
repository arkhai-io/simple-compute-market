"""Listings as a registry serves them, in the classes its client reads them into, which
hold them to the registry's specification."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from market_identity import Identity, TrustedIdentitySet

from registry_client.generated.models.listing import Listing
from registry_client.generated.models.listing_detail import ListingDetail
from registry_client.generated.models.listing_page import ListingPage
from registry_client.generated.models.listing_published import ListingPublished
from registry_client.generated.models.listing_updated import ListingUpdated

#: The principal a listing is published under where a test names none: a fixed example, no
#: one's key.
PUBLISHER = Identity.model_validate({"scheme": "eip191", "identifier": "0x" + "ab" * 20})


def build_listing(
    listing_id: str = "listing-1",
    *,
    publisher: Identity | TrustedIdentitySet | None = PUBLISHER,
    **stated: Any,
) -> Listing:
    """A listing published under ``publisher``, or whose registry holds no principal of its
    publisher's for ``None``. ``stated`` is what its publisher published, and any field of
    the registry's own to state otherwise."""

    if isinstance(publisher, Identity):
        publisher = TrustedIdentitySet(identities=(publisher,))
    return Listing(
        **{
            "listing_id": listing_id,
            "status": "open",
            "publisher_id": 1,
            "publisher_principals": None if publisher is None else publisher.model_dump(mode="json"),
            "publication": None,
            "updates": {},
            "created_at": "2027-01-01T00:00:00",
            "updated_at": "2027-01-01T00:00:00",
            **{name: value for name, value in stated.items() if name in Listing.model_fields},
        },
        additional_properties={name: value for name, value in stated.items() if name not in Listing.model_fields},
    )


def build_listing_detail(listing: Listing) -> ListingDetail:
    """The answer to a read of ``listing``."""

    return ListingDetail(listing=listing)


def build_listing_published(listing_id: str = "listing-1") -> ListingPublished:
    """The answer to a publication."""

    listing = build_listing(listing_id).to_dict()
    published = ListingPublished.from_dict({name: listing[name] for name in ListingPublished.model_fields if name in listing})
    assert published is not None
    return published


def build_listing_updated(listing_id: str = "listing-1", *, status: str = "open") -> ListingUpdated:
    """The answer to an update."""

    return ListingUpdated(listing_id=listing_id, status=status, updated_at="2027-01-01T00:00:00")


def build_listing_page(listings: Iterable[Listing], *, total: int | None = None) -> ListingPage:
    """A search's page of ``listings``, of ``total`` that match, or of no others."""

    items = list(listings)
    return ListingPage(items=items, count=len(items), total_after_filter=len(items) if total is None else total)
