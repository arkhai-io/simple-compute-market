"""The resource-pool projection's inventory, with each route's served facts as a publication view.

A service root supplies this as the site router's resource-inventory hook. It
is built from the ledger's offered read, as every site projection is, and
leaves each row's ``enabled`` as that read gives it. A declaration with an endpoint
record is a route: its ``api_resource`` block is withheld from the row's
attributes and published as the row's publication view under the block's kind.
A declaration with none is projected as the ledger gives it, with no view, so
a storefront derives nothing from a resource no route registered. No row
carries an address.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from arkhai_api_contracts.models import RouteResource
from market_site.ledger import CapacityLedgerService
from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker

from arkhai_api_authority.keys_service import API_RESOURCE_ATTRIBUTE
from arkhai_api_authority.models import RouteEndpointRecord
from arkhai_api_authority.profile import CapacityProfile


def route_resource_inventory(
    session_factory: sessionmaker[Session],
    capacity_ledger: CapacityLedgerService,
    profile: CapacityProfile,
) -> list[dict[str, Any]]:
    """Every offered declaration, a route's carrying its domain's publication view."""
    # One read under the ledger's serialization, which a registration holds
    # through its commit, so a row and its endpoint record are read together.
    with capacity_ledger.serialized():
        resources = capacity_ledger.list_offered_resources()
        with session_factory() as db:
            routes = {route_id for (route_id,) in db.query(RouteEndpointRecord.route_id)}
    return [
        _route_row(resource, profile.route_resource) if resource["resource_id"] in routes else resource
        for resource in resources
    ]


def _route_row(resource: Mapping[str, Any], model: type[RouteResource]) -> dict[str, Any]:
    """A route's row; a block its domain cannot read is reported as the view's problem."""
    row = dict(resource)
    attributes = dict(resource["attributes"])
    block = attributes.pop(API_RESOURCE_ATTRIBUTE, None)
    row["attributes"] = attributes
    try:
        view = model.model_validate(block).model_dump(mode="json", exclude_none=True)
    except ValidationError as exc:
        row["publication_view_problems"] = {
            model.KIND: [
                f"{'.'.join(str(part) for part in error['loc']) or API_RESOURCE_ATTRIBUTE}: {error['msg']}"
                for error in exc.errors()
            ]
        }
    else:
        row["publication_views"] = {view["kind"]: view}
    return row
