"""The handler of the administrator's rotation of a caller principal the service trusts."""

from __future__ import annotations

import market_identity
from compute_provisioning.route_errors import ProvisioningRouteError
from compute_provisioning_contracts import PrincipalRotationResponse
from fastapi import Request

from compute_provisioning_service.admission import admitted_principal
from compute_provisioning_service.container import container
from compute_provisioning_service.controllers.bodies import body_as
from compute_provisioning_service.generated.models import Role, RotationRequest
from compute_provisioning_service.services.principal_authority import PrincipalRotationError


async def rotate_trusted_principal(
    role: Role, body: RotationRequest, request: Request
) -> PrincipalRotationResponse:
    rotation = body_as(market_identity.RotationRequest, body)
    try:
        return PrincipalRotationResponse.model_validate(
            container.principal_authority().rotate(
                role.value, rotation, actor=admitted_principal(request)
            )
        )
    except PrincipalRotationError as exc:
        raise ProvisioningRouteError(400, str(exc)) from exc
