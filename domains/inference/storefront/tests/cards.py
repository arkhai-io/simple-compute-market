"""Model cards, route views and offers the storefront tests use. Every address is a deterministic development value."""

from __future__ import annotations

from typing import Any

from arkhai_inference.routes import INFERENCE_ROUTE_KIND

ASSET = "0x" + "01" * 20

#: The fields a route's view serves, as the inference authority projects them.
_SERVED = (
    "model_id",
    "artifact_ref",
    "provenance",
    "served_model_name",
    "context_length",
    "quantization",
    "architecture",
    "supported_parameters",
    "api_style",
)


def rate_card(request_credits: int = 3) -> dict[str, Any]:
    return {
        "asset": ASSET,
        "prompt_credits_per_million": 0,
        "completion_credits_per_million": 0,
        "request_credits": request_credits,
    }


def model_card(**fields: Any) -> dict[str, Any]:
    """A card's served facts and terms, before its route's resource binds it."""
    card: dict[str, Any] = {
        "model_id": "arkhai/stub-instruct",
        "artifact_ref": "dev://arkhai/stub-instruct",
        "provenance": "self-hosted",
        "served_model_name": "stub-instruct",
        "context_length": 8192,
        "quantization": "none",
        "architecture": {"modality": "text->text"},
        "supported_parameters": ["max_tokens", "stream"],
        "api_style": "openai.v1",
        "rate_card": rate_card(),
    }
    card.update(fields)
    return card


def route_view(served_model_name: str = "stub-instruct", **fields: Any) -> dict[str, Any]:
    """The publication view a registered route carries under ``inference.route.v1``."""
    card = model_card(served_model_name=served_model_name, **fields)
    return {"kind": INFERENCE_ROUTE_KIND, **{key: card[key] for key in _SERVED}}


def bound_card(*, resource_id: str = "svc-quota", site_id: str = "tokens", **fields: Any) -> dict[str, Any]:
    """A card bound to its route's resource, as a published listing carries it."""
    return {
        **model_card(**fields),
        "kind": "inference.v1",
        "resource_id": resource_id,
        "capacity_site_id": site_id,
        "offering_mode": "inference",
    }
