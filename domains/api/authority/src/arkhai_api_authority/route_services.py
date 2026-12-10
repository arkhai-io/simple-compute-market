"""Framework-free route services; a binding maps each refusal's status and body to a response."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from importlib.metadata import PackageNotFoundError, version as _distribution_version
from typing import Any

import injected_time
from arkhai_api.issuance import SUPPORTED_RESULT_VERSIONS
from arkhai_api_contracts.models import (
    IssuanceRequest,
    Route,
    RouteDefinitionsExportResponse,
    RouteDefinitionsImportRequest,
    RouteDefinitionsImportResponse,
    RouteDocument,
)
from arkhai_api_contracts.refusals import (
    RESULT_VERSION_UNSUPPORTED,
    ROUTE_NOT_REGISTERED,
    ROUTE_POOL_UNKNOWN,
    ROUTE_RESOURCE_INVALID,
    ROUTE_SERVICE_MISMATCH,
    ROUTE_UNAVAILABLE,
)
from injected_time import TimeRouteError, TimeRouteService
from pydantic import ValidationError

from arkhai_api_authority.keys_service import (
    CHARGE_MISMATCH,
    FULFILLMENT_CONFLICT,
    INSUFFICIENT_CREDITS,
    KEY_NOT_FOUND,
    KEY_NOT_OWNED,
    KEY_OUT_OF_SCOPE,
    KEY_REVOKED,
    QUOTA_EXHAUSTED,
    TERMS_DIGEST_MISMATCH,
    IssuanceError,
    KeysService,
)
from arkhai_api_authority.routes import RouteRegistrationError, RouteRegistry

logger = logging.getLogger(__name__)

# HTTP status per machine-readable refusal reason. The reason rides the body
# either way; clients dispatch on it, not the status.
_ISSUANCE_STATUS = {
    KEY_NOT_FOUND: 404,
    KEY_NOT_OWNED: 403,
    KEY_REVOKED: 409,
    QUOTA_EXHAUSTED: 409,
    FULFILLMENT_CONFLICT: 409,
    KEY_OUT_OF_SCOPE: 409,
    TERMS_DIGEST_MISMATCH: 422,
    RESULT_VERSION_UNSUPPORTED: 422,
    # A route awaiting its registration is retried; the selling library retries
    # a 5xx answer and fails any other.
    ROUTE_NOT_REGISTERED: 503,
    ROUTE_UNAVAILABLE: 409,
    ROUTE_SERVICE_MISMATCH: 409,
}
_CONSUME_STATUS = {
    KEY_NOT_FOUND: 404,
    KEY_REVOKED: 403,
    KEY_OUT_OF_SCOPE: 403,
    CHARGE_MISMATCH: 409,
    INSUFFICIENT_CREDITS: 402,
}
# A registration the request alone, or its pool, makes invalid; every other
# refusal is a conflict with what the authority holds.
_REGISTRATION_STATUS = {ROUTE_RESOURCE_INVALID: 422, ROUTE_POOL_UNKNOWN: 422}


class RouteRefusal(Exception):
    """A route refused; ``status_code`` and ``body`` are the response as served."""

    def __init__(self, status_code: int, body: Mapping[str, Any]) -> None:
        super().__init__(f"{status_code}: {dict(body)}")
        self.status_code = status_code
        self.body = dict(body)


def _issuance_refusal(error: IssuanceError) -> RouteRefusal:
    body: dict[str, Any] = {"error": error.reason, "detail": error.message}
    if error.reason == RESULT_VERSION_UNSUPPORTED:
        body["supported_result_versions"] = list(SUPPORTED_RESULT_VERSIONS)
    return RouteRefusal(_ISSUANCE_STATUS.get(error.reason, 409), body)


def _not_found(key_id: str) -> RouteRefusal:
    return RouteRefusal(404, {"detail": f"key {key_id!r} not found"})


class AuthorityRouteService:
    """Every authority route over the key service, one method per route."""

    def __init__(self, keys: KeysService) -> None:
        self._keys = keys

    def issue(self, request: IssuanceRequest) -> dict[str, Any]:
        try:
            result = self._keys.issue(
                fulfillment_id=request.fulfillment_id,
                negotiation_id=request.negotiation_id,
                owner_scheme=request.owner.scheme.value,
                owner_id=request.owner.identifier,
                service=request.service,
                resource_id=request.resource_id,
                quantity=request.quantity,
                key_mode=request.key.mode,
                key_id=request.key.key_id,
                request_digest=request.request_digest,
                capacity_reservation_id=request.capacity_reservation_id,
                accepted_terms=request.accepted_terms,
                terms_digest=request.terms_digest,
                request_charge=request.request_charge,
                result_versions=request.result_versions,
            )
        except IssuanceError as exc:
            logger.info("[ISSUANCE] refused fulfillment=%s: %s", request.fulfillment_id, exc.reason)
            raise _issuance_refusal(exc) from exc
        except ValueError as exc:
            raise RouteRefusal(422, {"detail": str(exc)}) from exc
        logger.info(
            "[ISSUANCE] fulfillment=%s key=%s quantity=%d replay=%s",
            request.fulfillment_id,
            result["key_id"],
            request.quantity,
            result["already_issued"],
        )
        return result

    def get_issuance(
        self, fulfillment_id: str, *, result_versions: Sequence[int] | None = None
    ) -> dict[str, Any]:
        try:
            result = self._keys.get_credit_issuance(fulfillment_id, result_versions=result_versions)
        except IssuanceError as exc:
            raise _issuance_refusal(exc) from exc
        if result is None:
            raise RouteRefusal(404, {"detail": "issuance not found"})
        return result

    def consume(
        self,
        key_id: str,
        *,
        amount: int,
        idempotency_key: str,
        service: str | None = None,
        resource_id: str | None = None,
    ) -> dict[str, Any]:
        try:
            outcome = self._keys.consume(
                key_id=key_id,
                amount=amount,
                idempotency_key=idempotency_key,
                service=service,
                resource_id=resource_id,
            )
        except ValueError as exc:
            raise RouteRefusal(422, {"detail": str(exc)}) from exc
        if outcome.get("ok"):
            return outcome
        reason = outcome.get("reason")
        raise RouteRefusal(
            _CONSUME_STATUS.get(reason, 402), {"error": reason, "balance": outcome.get("balance", 0)}
        )

    def consume_batch(self, items: list[Mapping[str, Any]]) -> dict[str, Any]:
        """Items are independent; a failed item is an outcome in order, not a refusal."""
        return {"results": self._keys.consume_batch(items)}

    def verify(
        self,
        key_id: str,
        *,
        secret: str,
        service: str | None = None,
        resource_id: str | None = None,
    ) -> dict[str, Any]:
        return self._keys.verify(
            key_id=key_id, secret=secret, service=service, resource_id=resource_id
        )

    def list_keys(self, *, status: str | None, owner_id: str | None) -> dict[str, Any]:
        keys = self._keys.list_keys(status=status, owner_id=owner_id)
        return {"keys": keys, "total": len(keys)}

    def get_key(self, key_id: str) -> dict[str, Any]:
        key = self._keys.get_key(key_id)
        if key is None:
            raise _not_found(key_id)
        return key

    def revoke(self, key_id: str) -> dict[str, Any]:
        key = self._keys.revoke(key_id)
        if key is None:
            raise _not_found(key_id)
        return key

    def adjust(self, key_id: str, *, delta: int, reason: str | None) -> dict[str, Any]:
        try:
            key = self._keys.adjust(key_id=key_id, delta=delta, reason=reason)
        except ValueError as exc:
            raise RouteRefusal(409, {"detail": str(exc)}) from exc
        if key is None:
            raise _not_found(key_id)
        return key

    def list_grants(self, key_id: str) -> dict[str, Any]:
        grants = self._keys.list_grants(key_id)
        return {"grants": grants, "total": len(grants)}

    def list_usage(self, key_id: str, *, after_id: int, limit: int) -> dict[str, Any]:
        events = self._keys.list_usage(key_id, after_id=after_id, limit=limit)
        return {"events": events, "total": len(events)}


class ProviderRouteService:
    """The routes that register and read the provider's routes."""

    def __init__(self, registry: RouteRegistry) -> None:
        self._registry = registry

    def register(self, route_id: str, document: RouteDocument) -> dict[str, Any]:
        try:
            route = Route(route_id=route_id, **document.model_dump())
        except ValidationError as exc:
            raise RouteRefusal(422, {"detail": str(exc)}) from exc
        try:
            change, registered = self._registry.register(route)
        except RouteRegistrationError as exc:
            logger.info("[ROUTES] refused route=%s: %s", route_id, exc.reason)
            raise RouteRefusal(
                _REGISTRATION_STATUS.get(exc.reason, 409), {"error": exc.reason, "detail": exc.message}
            ) from exc
        logger.info("[ROUTES] route=%s %s", route_id, change)
        return registered.model_dump(mode="json")

    def import_definitions(self, request: RouteDefinitionsImportRequest) -> dict[str, Any]:
        """Answer the changes and every problem; an applying request with a problem is refused 422."""
        outcome = self._registry.import_definitions(
            request.yaml_text, validate_only=request.validate_only
        )
        body = RouteDefinitionsImportResponse(
            applied=outcome.applied, diff=outcome.diff, problems=list(outcome.problems)
        ).model_dump(mode="json")
        if not outcome.valid and not request.validate_only:
            raise RouteRefusal(422, body)
        return body

    def export_definitions(self) -> dict[str, Any]:
        """Every registered route as a document an import applies unchanged."""
        return RouteDefinitionsExportResponse(yaml_text=self._registry.export_definitions()).model_dump(mode="json")

    def list_routes(self) -> dict[str, Any]:
        routes = [route.model_dump(mode="json") for route in self._registry.list_routes()]
        return {"routes": routes, "total": len(routes)}


class SystemRouteService:
    """The version, status and time routes of the composing distribution.

    The status and the time setting read the process's installed time source at
    each call; the status reads the key service's grants too.
    """

    def __init__(self, distribution: str, keys: KeysService) -> None:
        self._distribution = distribution
        self._keys = keys

    def version(self) -> dict[str, str]:
        try:
            installed = _distribution_version(self._distribution)
        except PackageNotFoundError:
            installed = "dev"
        return {"service": self._distribution, "version": installed}

    def status(self) -> dict[str, Any]:
        """The administrator's status: the time source, in either mode, and when
        the last issuance answered with no address was granted, or None."""
        return {
            "time": TimeRouteService(injected_time.installed()).status(),
            "last_unaddressed_issuance_at": self._keys.last_unaddressed_issuance_at(),
        }

    def set_time(self, body: bytes) -> dict[str, Any]:
        """Set the injected source to the instant ``body`` carries, and answer it.

        A body other than ``{"now": <Unix seconds>}`` is refused 422
        ``invalid_time`` and an earlier instant 409 ``time_moves_forward``. A
        root binds this only while its source is injected.
        """
        try:
            return TimeRouteService(injected_time.installed()).set_time(body)
        except TimeRouteError as error:
            raise RouteRefusal(
                error.status_code, {"code": error.code, "detail": error.detail}
            ) from error
