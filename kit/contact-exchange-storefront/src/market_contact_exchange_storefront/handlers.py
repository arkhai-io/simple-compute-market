"""The handlers a storefront answers its introduction operations with.

Each is named by the ``operationId`` a storefront's specification gives its operation,
which says everything else about its route. The storefront's admission core admits every
request before a handler sees it; the route service then names the principals this
introduction's request may come from, and any other is refused with 403.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from fastapi import HTTPException, Request
from market_contact_exchange import IntroductionEnd, IntroductionStart, ObligationRef
from market_identity import Identity

from .composition import ContactExchangeComposition
from .introduction_routes import (
    AuthorizedIntroductionRequest,
    IntroductionRouteError,
    IntroductionRouteService,
)

_DISABLED = "contact exchange is disabled"


def introduction_handlers(
    get_composition: Callable[[], ContactExchangeComposition | None],
    *,
    get_deletion: Callable[[], ContactExchangeComposition | None] | None = None,
) -> dict[str, Callable[..., Any]]:
    """The handler of each introduction operation, by its ``operationId``: the start, the
    read, the end, and the administrator's deletion of its contacts.

    ``get_composition`` is called per request, so a storefront may resolve it from its own
    container. Every operation is answered 404 where it gives ``None`` or the mechanism is
    disabled. ``get_deletion``, by default ``get_composition``, gives it for the deletion
    alone: a storefront that serves the introductions it accepted after it disables the
    mechanism refuses the deletion then.
    """

    deletion = get_deletion or get_composition

    def service() -> IntroductionRouteService:
        composition = get_composition()
        routes = composition.reveal_service(_admitted_party) if composition is not None else None
        if routes is None:
            raise HTTPException(status_code=404, detail=_DISABLED)
        return routes

    async def start_introduction(request: Request, body: IntroductionStart) -> Mapping[str, Any]:
        """Reveal each party's contact to the other."""
        return await _answered(service().start(request.state.authenticated_request, body))

    async def read_introduction(request: Request, obligation_ref: ObligationRef) -> Mapping[str, Any]:
        """The introduction as the calling party sees it."""
        return await _answered(service().read(request.state.authenticated_request, obligation_ref))

    async def end_introduction(
        request: Request, obligation_ref: ObligationRef, body: IntroductionEnd
    ) -> Mapping[str, Any]:
        """End both parties' access to the contacts."""
        return await _answered(service().end(request.state.authenticated_request, obligation_ref, body))

    async def delete_introduction_payloads(obligation_ref: ObligationRef) -> Mapping[str, Any]:
        """Delete the contacts now, whatever the retention window says. The deal and its
        obligation remain, and a repeat converges."""
        composition = deletion()
        deleted = await composition.delete_introduction(obligation_ref) if composition is not None else None
        if deleted is None:
            raise HTTPException(status_code=404, detail=_DISABLED)
        return deleted

    return {
        handler.__name__: handler
        for handler in (start_introduction, read_introduction, end_introduction, delete_introduction_payloads)
    }


async def _admitted_party(
    admitted: Any,
    operation: str,
    resource_id: str,
    allowed_principals: tuple[Identity, ...],
    body: Mapping[str, Any] | None,
) -> AuthorizedIntroductionRequest:
    if admitted.request.principal not in allowed_principals:
        raise IntroductionRouteError(403, "caller is not an introduction party")
    return AuthorizedIntroductionRequest(principal=admitted.request.principal)


async def _answered(answer: Awaitable[Mapping[str, Any]]) -> Mapping[str, Any]:
    try:
        return await answer
    except IntroductionRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


__all__ = ["introduction_handlers"]
