"""The buyer's introduction calls over the core storefront client, for a market whose buyer
has no generated storefront client."""

from __future__ import annotations

from typing import Any, Protocol

from market_signed_http import RefusalError
from storefront_client import StorefrontClientError

from .routes import (
    INTRODUCTION_END_OPERATION,
    INTRODUCTION_END_ROUTE,
    INTRODUCTION_READ_OPERATION,
    INTRODUCTION_ROUTE,
    INTRODUCTION_START_OPERATION,
    INTRODUCTION_START_ROUTE,
)


class _Client(Protocol):
    def authenticated_request(self, method: str, path: str, **kwargs: Any) -> Any: ...


class DirectIntroductionCalls:
    """``BuyerIntroductionCalls`` over ``client``, the core client's synchronous form."""

    def __init__(self, client: _Client) -> None:
        self._client = client

    def start_introduction(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._send(
            "POST", INTRODUCTION_START_ROUTE, INTRODUCTION_START_OPERATION, body["obligation_ref"], body=body
        )

    def read_introduction(self, obligation_ref: str) -> dict[str, Any]:
        return self._send("GET", INTRODUCTION_ROUTE, INTRODUCTION_READ_OPERATION, obligation_ref)

    def end_introduction(self, obligation_ref: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._send(
            "POST", INTRODUCTION_END_ROUTE, INTRODUCTION_END_OPERATION, obligation_ref, body=body
        )

    def _send(
        self, method: str, route: str, operation: str, obligation_ref: str, **request: Any
    ) -> dict[str, Any]:
        try:
            answer: dict[str, Any] = self._client.authenticated_request(
                method, route.format(obligation_ref=obligation_ref),
                role="buyer", operation=operation, resource=obligation_ref, **request,
            )
        except StorefrontClientError as error:
            # The core client keeps the body of a verified refusal alone.
            if error.status_code is None or error.body is None:
                raise
            raise RefusalError(
                f"{operation} was refused with HTTP {error.status_code}",
                operation_id=operation, status=error.status_code, body=error.body,
            ) from error
        return answer


__all__ = ["DirectIntroductionCalls"]
