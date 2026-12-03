"""Shared marketplace identity OpenAPI customization for storefront applications."""

from __future__ import annotations

from typing import Any

from market_identity.wire import (
    CONTENT_DIGEST,
    MARKET_AUDIENCE,
    MARKET_OPERATION,
    MARKET_REQUEST_ID,
    MARKET_REQUEST_ORIGIN,
    MARKET_RESOURCE,
    MARKET_ROLE,
    REQUEST_PROFILE,
    SIGNATURE,
    SIGNATURE_INPUT,
)


def install_marketplace_identity_openapi(app: Any, root_path: str = "") -> None:
    """Document the version 3 request signature's header fields and the gateway root path."""
    from fastapi.openapi.utils import get_openapi

    def _custom_openapi() -> dict[str, Any]:
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )
        schema.setdefault("components", {})
        # ``Market-Resource`` is sent only for an operation acting on one object.
        identity_headers = {
            "MarketplaceRole": MARKET_ROLE,
            "MarketplaceOperation": MARKET_OPERATION,
            "MarketplaceResource": MARKET_RESOURCE,
            "MarketplaceAudience": MARKET_AUDIENCE,
            "MarketplaceRequestId": MARKET_REQUEST_ID,
            "MarketplaceRequestOrigin": MARKET_REQUEST_ORIGIN,
            "MarketplaceContentDigest": CONTENT_DIGEST,
            "MarketplaceSignatureInput": SIGNATURE_INPUT,
            "MarketplaceSignature": SIGNATURE,
        }
        security_schemes = schema["components"].setdefault("securitySchemes", {})
        for name, header in identity_headers.items():
            security_schemes[name] = {
                "type": "apiKey",
                "in": "header",
                "name": header,
                "description": f"Part of the {REQUEST_PROFILE} HTTP message signature.",
            }
        signature_requirement = {name: [] for name in identity_headers if name != "MarketplaceResource"}
        service_callbacks = {
            "/api/v1/admin/fulfillment/events/capacity-released",
        }
        for path, path_item in schema.get("paths", {}).items():
            if not isinstance(path_item, dict):
                continue
            if path.startswith("/api/v1/admin/") or path in {
                "/api/v1/system/events",
            } or (
                path.startswith("/api/v1/listings/")
                and (
                    path.endswith("/pause")
                    or path.endswith("/resume")
                    or "/negotiations" in path
                )
            ):
                required_role = "service" if path in service_callbacks else "admin"
                for operation in path_item.values():
                    if not isinstance(operation, dict) or "responses" not in operation:
                        continue
                    operation["security"] = [dict(signature_requirement)]
                    operation["x-market-role"] = required_role
                    operation["description"] = (
                        (operation.get("description") or "")
                        + f"\\n\\nRequires the {REQUEST_PROFILE} signature with "
                        + f"`{MARKET_ROLE}: {required_role}`."
                    ).strip()
        # The gateway prefix as the OpenAPI server URL so Swagger UI builds
        # correct "try it out" requests. The app's root_path drives the docs
        # page's OpenAPI URL; this servers block drives the call targets.
        if root_path:
            schema["servers"] = [{"url": root_path}]
        app.openapi_schema = schema
        return schema

    app.openapi = _custom_openapi
