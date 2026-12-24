"""Reading the access an active fulfillment's result delivers.

The result is a versioned envelope naming its fulfillment, reservation and state,
around the compute family's ``AccessDelivery``. It is read only where every one of
them is what the deal expects; a result in any other shape is refused rather than
read for whatever fields it happens to share.
"""

from __future__ import annotations

from typing import Any

from compute_provisioning_contracts import (
    ACCESS_DELIVERY_KIND,
    ACCESS_DELIVERY_SCHEMA_VERSION,
    AccessDelivery,
)
from market_core import VersionedEnvelope
from pydantic import ValidationError

_FULFILLMENT_RESULT_KIND = "fulfillment.result.v1"
_FULFILLMENT_RESULT_SCHEMA_VERSION = 1


def active_access_delivery(
    result: VersionedEnvelope[Any], *, fulfillment_id: str, capacity_reservation_id: str,
) -> AccessDelivery:
    """The delivery the active result of this fulfillment and reservation carries.

    Raises ``ValueError`` for a result of another kind or version, one that is not
    active or names another fulfillment or reservation, or whose delivery is not
    the family's access delivery.
    """
    payload = result.payload
    if (
        result.kind != _FULFILLMENT_RESULT_KIND
        or result.schema_version != _FULFILLMENT_RESULT_SCHEMA_VERSION
        or not isinstance(payload, dict)
        or payload.get("state") != "active"
    ):
        raise ValueError("provisioning returned no active fulfillment result")
    if (payload.get("fulfillment_id"), payload.get("capacity_reservation_id")) != (
        fulfillment_id, capacity_reservation_id,
    ):
        raise ValueError("the fulfillment result names another fulfillment or reservation")
    try:
        domain = VersionedEnvelope.model_validate(payload.get("domain_result"))
    except ValidationError as exc:
        raise ValueError("the active fulfillment carries no delivery") from exc
    if domain.kind != ACCESS_DELIVERY_KIND or domain.schema_version != ACCESS_DELIVERY_SCHEMA_VERSION:
        raise ValueError(
            f"provisioning returned an unsupported delivery {domain.kind!r} "
            f"v{domain.schema_version}"
        )
    try:
        return AccessDelivery.model_validate(domain.payload)
    except ValidationError as exc:
        raise ValueError(f"provisioning returned an invalid delivery: {exc}") from exc


__all__ = ["active_access_delivery"]
