"""A job-backed fulfillment's endpoint identity, as the provisioning service serves it.

The identity is assembled from what the fulfillment's create job recorded in its
transition to ``succeeded``: the endpoints, each bound to the host keys it presents
and their source, and a gated fulfillment's gate key, with that transition's
instant as when it was recorded. The create job is the one the fulfillment's
reservation records as its create, the job its access delivery is read from, so
the identity and the delivery describe one create. It is served only for an
``active`` fulfillment, whose access delivery it accompanies. A fulfillment that is
not active, or whose create's row holds no identity, has none, never an empty or
inferred one, and a reader requiring it fails closed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from compute_provisioning_contracts import (
    ENDPOINT_IDENTITY_KIND,
    ENDPOINT_IDENTITY_SCHEMA_VERSION,
    EndpointIdentity,
    EndpointIdentityReport,
)
from market_core import VersionedEnvelope
from market_fulfillment import (
    FulfillmentStatus,
    SettlementEntityNotFoundError,
    SettlementRecordState,
)

from compute_provisioning.route_errors import ProvisioningRouteError


class FulfillmentStates(Protocol):
    """The fulfillment authority's read of one fulfillment's state."""

    def get_fulfillment_status(self, fulfillment_id: str) -> FulfillmentStatus: ...


class Reservations(Protocol):
    """The site authority's read of a capacity reservation."""

    def get_reservation(self, capacity_reservation_id: str) -> dict[str, Any] | None: ...


class RecordedIdentities(Protocol):
    """The job authority's read of the endpoint identity a create job recorded."""

    def recorded_endpoint_identity(
        self, job_id: str
    ) -> tuple[EndpointIdentityReport, datetime] | None: ...


def _not_recorded() -> ProvisioningRouteError:
    return ProvisioningRouteError(
        404,
        {
            "code": "endpoint_identity_not_recorded",
            "message": "No endpoint identity is recorded for this fulfillment.",
        },
    )


class EndpointIdentityRouteService:
    """Serve a fulfillment's endpoint identity over the authorities that hold it."""

    def __init__(
        self,
        *,
        fulfillments: FulfillmentStates,
        reservations: Reservations,
        identities: RecordedIdentities,
    ) -> None:
        self._fulfillments = fulfillments
        self._reservations = reservations
        self._identities = identities

    def get(self, fulfillment_id: str) -> VersionedEnvelope[EndpointIdentity]:
        """The ``compute.endpoint-identity`` envelope of an active fulfillment.

        Refused 404 ``fulfillment_not_found`` for an unknown fulfillment, and 404
        ``endpoint_identity_not_recorded`` for one that is not active or whose
        create recorded none.
        """
        try:
            status = self._fulfillments.get_fulfillment_status(fulfillment_id)
        except SettlementEntityNotFoundError as exc:
            raise ProvisioningRouteError(
                404,
                {
                    "code": "fulfillment_not_found",
                    "message": "No fulfillment exists for this identifier.",
                },
            ) from exc
        if status.state != SettlementRecordState.active.value:
            raise _not_recorded()
        reservation = self._reservations.get_reservation(status.capacity_reservation_id)
        create_job_id = None if reservation is None else reservation.get("create_job_id")
        recorded = (
            None if not create_job_id else self._identities.recorded_endpoint_identity(create_job_id)
        )
        if recorded is None:
            raise _not_recorded()
        report, recorded_at = recorded
        return VersionedEnvelope(
            kind=ENDPOINT_IDENTITY_KIND,
            schema_version=ENDPOINT_IDENTITY_SCHEMA_VERSION,
            payload=EndpointIdentity(
                fulfillment_id=status.fulfillment_id,
                capacity_reservation_id=status.capacity_reservation_id,
                endpoints=report.endpoints,
                recorded_at=recorded_at,
                gate_public_key=report.gate_public_key,
            ),
        )


__all__ = [
    "EndpointIdentityRouteService",
    "FulfillmentStates",
    "RecordedIdentities",
    "Reservations",
]
