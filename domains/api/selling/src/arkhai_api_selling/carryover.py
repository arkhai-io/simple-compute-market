"""Carrying a seller's close or pause from listings bound before routes to the listing that succeeds them.

A listing bound before routes is never reopened, and the listing derived from
its route has another identity, so a seller's close or pause of the earlier
listing would not reach it. A route's predecessors are the earlier listings of
its resource whose recorded service name is the route's service identity. Their
state is carried only as the successor is first bound, at the head of each
derivation cycle and before any of them is closed, so it is read as the seller
left it:

- every predecessor closed by its seller binds the successor closed by its
  seller and unpublished;
- any open, paused predecessor binds it paused and unpublished; where none
  is open, any paused predecessor its seller did not close does.

A successor that exists is never altered, so one its seller resumed stays open.
An earlier listing with no enabled route for its resource, another service name,
or no offer carries nothing.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from core_storefront.sqlite_client import store_timestamp
from market_core import MarketDomainContract
from market_identity import Identity

from arkhai_api_selling.contributions import SellingContributions
from arkhai_api_selling.issuance import decode_stored
from arkhai_api_selling.publication import all_listings
from arkhai_api_selling.quota_listing import (
    QuotaPool,
    listing_source,
    prepare_route_listing_binding,
)

logger = logging.getLogger(__name__)

#: The earlier listing's site holds no generation of its projection, so its route is unknown.
AUTHORITY_UNREAD = "authority_unread"


@dataclass(frozen=True)
class EarlierListing:
    """One listing bound before routes, as its durable record and stored row state it."""

    listing_id: str
    site_id: str
    resource_id: str
    service_name: str | None
    status: str
    closed_by: str | None
    paused: bool


@dataclass(frozen=True)
class Successor:
    """The derived listing an earlier listing's route and offer yield."""

    pool: QuotaPool
    service_identity: str
    listing_resource: Mapping[str, Any]
    derivation_key: str


@dataclass(frozen=True)
class NoSuccessor:
    """Why an earlier listing has no successor; ``held`` while that is not yet known."""

    reason: str
    held: bool = False


Resolve = Callable[[EarlierListing], Successor | NoSuccessor]


@dataclass
class CarryOverReport:
    """Which earlier listings have a successor, which carry nothing, and which wait, each with its reason."""

    successors: dict[str, str] = field(default_factory=dict)
    not_carried: dict[str, str] = field(default_factory=dict)
    held: dict[str, str] = field(default_factory=dict)
    #: Every earlier listing read, by its identity.
    earlier: dict[str, EarlierListing] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "successors": dict(sorted(self.successors.items())),
            "not_carried": dict(sorted(self.not_carried.items())),
            "held": dict(sorted(self.held.items())),
        }


async def earlier_listings(contributions: SellingContributions, db: Any) -> list[EarlierListing]:
    """Every listing bound before routes, open or closed."""
    earlier: list[EarlierListing] = []
    for status in ("open", "closed"):
        for row in await all_listings(db, status=status):
            listing_id = str(row.get("listing_id") or "")
            source = await listing_source(db, listing_id)
            if source is None or source.derived_from_route:
                continue
            earlier.append(
                EarlierListing(
                    listing_id=listing_id,
                    site_id=source.binding.site_id,
                    resource_id=source.binding.source_id,
                    service_name=recorded_service_name(contributions, row),
                    status=status,
                    closed_by=row.get("closed_by"),
                    paused=bool(row.get("paused")),
                )
            )
    return earlier


def recorded_service_name(
    contributions: SellingContributions, row: Mapping[str, Any]
) -> str | None:
    """The service a stored listing names, or None where its resource cannot be read."""
    resource = decode_stored(row.get("listing_resource"))
    if not isinstance(resource, Mapping):
        return None
    try:
        return contributions.issuance_projection(resource).service or None
    except Exception:  # noqa: BLE001 - a resource its domain cannot project names no service
        return None


def carried_state(predecessors: Sequence[EarlierListing]) -> tuple[bool, bool]:
    """Whether a successor is bound closed by its seller, and whether it is bound paused."""
    seller_closed = bool(predecessors) and all(
        listing.status == "closed" and listing.closed_by == "seller" for listing in predecessors
    )
    # An open predecessor's pause decides. Where none is open, the pause a
    # listing keeps when reconciliation closes it does.
    still_open = [listing for listing in predecessors if listing.status == "open"]
    paused = any(
        listing.paused for listing in still_open or predecessors if listing.closed_by != "seller"
    )
    return seller_closed, paused


async def carry_over_seller_state(
    contributions: SellingContributions,
    db: Any,
    *,
    domain: MarketDomainContract,
    resolve: Resolve,
    loaded_sites: Collection[str],
    seller_principal: Identity,
    storefront_url: str,
) -> CarryOverReport:
    """Bind each successor that carries seller state, and report every earlier listing's outcome.

    A successor carrying no state is left for publication to bind. One bound
    here is unpublished and records no settlement terms; the derivation that
    follows writes them.
    """
    report = CarryOverReport()
    groups: dict[str, tuple[Successor, list[EarlierListing]]] = {}
    for listing in await earlier_listings(contributions, db):
        report.earlier[listing.listing_id] = listing
        if listing.site_id not in loaded_sites:
            report.held[listing.listing_id] = AUTHORITY_UNREAD
            continue
        outcome = resolve(listing)
        if isinstance(outcome, NoSuccessor):
            (report.held if outcome.held else report.not_carried)[listing.listing_id] = outcome.reason
            continue
        groups.setdefault(outcome.derivation_key, (outcome, []))[1].append(listing)
    for key, (successor, predecessors) in groups.items():
        existing = await db.load_listing_binding_by_derivation(derivation_key=key)
        if existing is not None:
            for listing in predecessors:
                report.successors[listing.listing_id] = existing.listing_id
            continue
        seller_closed, paused = carried_state(predecessors)
        if not (seller_closed or paused):
            continue
        site_id = predecessors[0].site_id
        listing_id = str(uuid.uuid4())
        now = store_timestamp()
        await db.upsert_listing_with_binding(
            binding=prepare_route_listing_binding(
                contributions,
                listing_id=listing_id,
                site_id=site_id,
                pool=successor.pool,
                resource_id=predecessors[0].resource_id,
                service_identity=successor.service_identity,
                domain=domain,
            ),
            status="closed" if seller_closed else "open",
            closed_by="seller" if seller_closed else None,
            paused=paused,
            created_at=now,
            updated_at=now,
            listing_resource=dict(successor.listing_resource),
            accepted_escrows=[],
            settlement_options=[],
            demands=[],
            fulfillment_resource=None,
            max_duration_seconds=None,
            storefront_url=storefront_url,
            seller_principal=seller_principal,
        )
        for listing in predecessors:
            report.successors[listing.listing_id] = listing_id
        logger.info(
            "[CARRY-OVER] bound listing %s %s for route %s from %d earlier listing(s)",
            listing_id,
            "closed by its seller" if seller_closed else "paused",
            predecessors[0].resource_id,
            len(predecessors),
        )
    return report


__all__ = [
    "AUTHORITY_UNREAD",
    "CarryOverReport",
    "EarlierListing",
    "NoSuccessor",
    "Successor",
    "carried_state",
    "carry_over_seller_state",
    "earlier_listings",
    "recorded_service_name",
]
