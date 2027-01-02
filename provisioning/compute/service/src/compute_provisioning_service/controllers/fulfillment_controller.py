"""The handlers of the fulfillment operations: scheduling, validation that changes
nothing, acceptance, teardown and reads."""

from __future__ import annotations

from typing import Any

import compute_provisioning_contracts as contracts
from compute_provisioning.endpoint_identity import EndpointIdentityRouteService
from compute_provisioning.route_errors import ProvisioningRouteError, require_composed
from compute_provisioning_contracts import (
    EndpointIdentity,
    EndpointIdentity,
    FulfillmentAcceptanceResponse,
    FulfillmentScheduleRequest,
    FulfillmentScheduleResponse,
    FulfillmentStatusResponse,
    FulfillmentValidationResponse,
)
from market_authenticated_requests import body_as
from market_core import VersionedEnvelope
from market_fulfillment import (
    CapacityReservationExpiredError,
    CredentialFetchFailedError,
    FulfillmentConflictError,
    FulfillmentOrchestrator,
    NoEligibleSettlementResourceError,
    PhysicalSettlementRequest,
    PhysicalSettlementScheduler,
    ProviderConfigInvalidError,
    ProviderNotFoundError,
    SettlementEntityNotFoundError,
    SettlementRequestMismatchError,
)

from compute_provisioning_service import container as _container_module
from compute_provisioning_service.generated.models import FulfillmentRequestBody


def _service() -> FulfillmentOrchestrator:
    return require_composed(lambda: _container_module.resolved_fulfillment_service, "fulfillment")


def _scheduler() -> PhysicalSettlementScheduler:
    return require_composed(
        lambda: _container_module.resolved_physical_settlement_scheduler, "the settlement scheduler"
    )


def _endpoint_identities() -> EndpointIdentityRouteService:
    return require_composed(
        lambda: _container_module.resolved_endpoint_identity_route_service, "endpoint identity"
    )


def _refused(status_code: int, code: str, message: str) -> ProvisioningRouteError:
    return ProvisioningRouteError(status_code, {"code": code, "message": message})


def schedule_resource(body: FulfillmentScheduleRequest) -> FulfillmentScheduleResponse:
    try:
        resource = _scheduler().schedule_resource(
            PhysicalSettlementRequest(
                capacity_reservation_id=body.capacity_reservation_id,
                market=body.market,
                requirements=body.requirements,
                resource_id=body.resource_id,
            )
        )
    except SettlementEntityNotFoundError as exc:
        raise _refused(
            404, "fulfillment_not_found", "The capacity reservation was not found."
        ) from exc
    except CapacityReservationExpiredError as exc:
        raise _refused(
            409, "fulfillment_conflict", "The capacity reservation has expired."
        ) from exc
    except NoEligibleSettlementResourceError as exc:
        raise _refused(
            422, "no_eligible_resource", "No eligible settlement resource satisfies the request."
        ) from exc
    except SettlementRequestMismatchError as exc:
        raise _refused(
            409, "fulfillment_conflict", "The request conflicts with the existing scheduled resource."
        ) from exc
    return FulfillmentScheduleResponse(
        settlement_resource_id=resource.settlement_resource_id,
        pool_id=resource.pool_id,
        resource_kind=resource.resource_kind,
        provider=resource.provider,
        host_id=resource.host_id,
        attributes=resource.attributes,
    )


def validate_fulfillment(body: FulfillmentRequestBody) -> FulfillmentValidationResponse:
    request = body_as(contracts.FulfillmentRequestBody, body)
    result = _service().validate_fulfillment(
        request.capacity_reservation_id,
        request.market,
        request.fulfillment_request,
    )
    return FulfillmentValidationResponse(
        valid=result.valid,
        issues=[issue.__dict__ for issue in result.issues],
    )


async def begin_fulfillment(body: FulfillmentRequestBody) -> FulfillmentAcceptanceResponse:
    request = body_as(contracts.FulfillmentRequestBody, body)
    try:
        result = await _service().begin_fulfillment(
            request.capacity_reservation_id,
            request.market,
            request.fulfillment_request,
        )
    except (SettlementEntityNotFoundError, LookupError) as exc:
        raise _refused(
            404, "fulfillment_not_found", "The scheduled fulfillment resource was not found."
        ) from exc
    except ProviderConfigInvalidError as exc:
        raise _refused(
            422, "provider_config_invalid", "The fulfillment provider configuration is invalid."
        ) from exc
    except (FulfillmentConflictError, ValueError) as exc:
        raise _refused(
            409, "fulfillment_conflict", "The request conflicts with the durable fulfillment state."
        ) from exc
    except ProviderNotFoundError as exc:
        raise _refused(
            500, "fulfillment_provider_unavailable", "The configured fulfillment provider is unavailable."
        ) from exc
    return FulfillmentAcceptanceResponse(**result.__dict__)


async def begin_fulfillment_teardown(fulfillment_id: str) -> FulfillmentAcceptanceResponse:
    try:
        result = await _service().begin_fulfillment_teardown(fulfillment_id)
    except SettlementEntityNotFoundError as exc:
        raise _refused(
            404, "fulfillment_not_found", "No fulfillment exists for this identifier."
        ) from exc
    except ProviderConfigInvalidError as exc:
        raise _refused(
            422, "provider_config_invalid", "The fulfillment provider configuration is invalid."
        ) from exc
    except (FulfillmentConflictError, LookupError, ValueError) as exc:
        raise _refused(
            409, "fulfillment_conflict", "The request conflicts with the durable fulfillment state."
        ) from exc
    except ProviderNotFoundError as exc:
        raise _refused(
            500, "fulfillment_provider_unavailable", "The configured fulfillment provider is unavailable."
        ) from exc
    return FulfillmentAcceptanceResponse(**result.__dict__)


def get_fulfillment_status(fulfillment_id: str) -> FulfillmentStatusResponse:
    try:
        result = _service().get_fulfillment_status(fulfillment_id)
    except SettlementEntityNotFoundError as exc:
        raise _refused(
            404, "fulfillment_not_found", "No fulfillment exists for this identifier."
        ) from exc
    return FulfillmentStatusResponse(**result.__dict__)


async def get_fulfillment_result(fulfillment_id: str) -> VersionedEnvelope[dict[str, Any]]:
    try:
        return await _service().get_fulfillment_result(fulfillment_id)
    except SettlementEntityNotFoundError as exc:
        raise _refused(
            404, "fulfillment_not_found", "No fulfillment exists for this identifier."
        ) from exc
    except CredentialFetchFailedError as exc:
        raise _refused(
            503, "credential_fetch_failed", "Credentials could not be fetched right now; retry the read."
        ) from exc


def get_fulfillment_endpoint_identity(fulfillment_id: str) -> VersionedEnvelope[EndpointIdentity]:
    """The host keys each endpoint of an active fulfillment presents."""
    return _endpoint_identities().get(fulfillment_id)
