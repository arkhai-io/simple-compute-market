"""The handler of the registry's self-description, a public operation answered signed.

The descriptor is a trust bootstrap: a client adding a registry by its URL knows
no registry principal, so its request carries only a request identity, and the
registry answers it with a version 3 response signed over that identity, which
the client verifies against the principals the descriptor names. The read needs
no read key, whatever the registry's read gate.
"""

from __future__ import annotations

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from market_authenticated_requests import answer

from core_registry.generated.models import RegistryDescriptor


async def get_registry_descriptor(request: Request) -> JSONResponse:
    descriptor = getattr(request.app.state, "registry_descriptor", None)
    if descriptor is None:
        raise HTTPException(status_code=503, detail="Registry descriptor unavailable")
    return answer(RegistryDescriptor.model_validate(descriptor.to_wire()))
