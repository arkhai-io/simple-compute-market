"""Accepted introduction deals on the VM full-app harness, through typed clients.

The publication loop publishes a pool an operator offers by introduction, the
buyer's storefront client negotiates the listing's introduction option to
acceptance, reveals its contact for the seller's, and reads it again.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from market_settlement_runtime import derive_obligation_ref
from vm_storefront_client import RefusalError, VmStorefrontClient
from vm_storefront_client.generated import Introduction, Listing

from tests.admission import open_negotiation, run_cycle
from tests.fixtures.publication_cycle import validate_cycle_report
from tests.publication_app import contact_clause

CONTACT_MECHANISM = "contact-exchange.v1"
BUYER_CONTACT = {"email": "buyer@example.invalid"}
# Contact exchange settles by revealing contacts, so unbacked supply may offer it.
CONTACT_PUBLISHABLE = {"alkahest.v1": True, "arkhai.payments.v1": True, CONTACT_MECHANISM: False}


def vm_provision(duration_seconds: int = 3600) -> dict:
    # An introduction provisions nothing, so it carries no access key.
    return {
        "kind": "compute.v1",
        "version": 1,
        "payload": {"duration_seconds": duration_seconds, "ssh_public_key": ""},
    }


def listing_row(listing: Listing) -> dict[str, Any]:
    row = listing.to_dict()
    resource = row.get("listing_resource")
    if isinstance(resource, str):
        row["listing_resource"] = json.loads(resource)
    return row


async def offer_introduction(world, site: str, pool_id: str) -> None:
    """Offer the pool by introduction alone, as an operator's override does."""
    await world.client.put_pool_override(
        {
            "site_id": site,
            "pool_id": pool_id,
            "offering_mode": "vm",
            "settlements": [contact_clause()],
        }
    )


async def publish(world) -> dict[str, dict]:
    """Poll the sites, then one publication cycle; the open listings keyed by
    the pool they come from."""
    await run_cycle(world.client, "site-projections")
    report = await run_cycle(world.client, "publication")
    validate_cycle_report(report)
    page = await world.client.list_listings(status="open", limit=200)
    by_pool = {}
    for row in map(listing_row, page.listings):
        by_pool[row["listing_resource"]["pool_id"]] = row
    return by_pool


async def reveal(
    buyer: VmStorefrontClient,
    negotiation_id: str,
    obligation_ref: str,
    *,
    contact: Mapping[str, str] = BUYER_CONTACT,
    headers: dict[str, str] | None = None,
) -> Introduction:
    """Give the seller ``contact`` for its own, as ``buyer``."""
    return await buyer.start_introduction(
        {
            "negotiation_id": negotiation_id,
            "obligation_ref": obligation_ref,
            "contact_payload": dict(contact),
        },
        _headers=headers,
    )


def deleted_at(refused: RefusalError) -> str:
    """When the contacts a refusal says are deleted were deleted."""
    assert refused.status == 410, refused
    detail = refused.body["detail"]
    assert detail == {
        "code": "introduction_payloads_deleted",
        "payloads_deleted_at": detail["payloads_deleted_at"],
    }
    return detail["payloads_deleted_at"]


async def accept_introduction(world, listing: dict) -> tuple[str, str]:
    """Negotiate the listing's one introduction option to acceptance."""
    (option,) = listing["settlement_options"]
    assert option["settlement"]["schema"] == CONTACT_MECHANISM
    # Under the storefront's default policy chain; an unpriced option needs no
    # policy override to be accepted.
    payload = await open_negotiation(
        world.buyer,
        listing_id=listing["listing_id"],
        provision_terms=vm_provision(),
        settlement_selection={
            "option_id": option["option_id"],
            "settlement": {"schema": CONTACT_MECHANISM},
            "expiration_unix": 1_900_000_000,
        },
    )
    assert payload["action"] == "accept", payload
    negotiation_id = payload["negotiation_id"]
    obligation_ref = derive_obligation_ref(
        negotiation_id, 0, payload["settlement_plan"]["obligations"][0]
    )
    return negotiation_id, obligation_ref
