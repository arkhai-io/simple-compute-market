"""The inference route resource: the served facts a route states, and its service identity."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from arkhai_inference.listings.models import INFERENCE_KIND
from arkhai_inference.routes import INFERENCE_ROUTE_KIND, InferenceRouteResource

BLOCK = {
    "kind": "inference.route.v1",
    "model_id": "meta-llama/llama-3.1-8b-instruct",
    "served_model_name": "llama-3.1-8b",
    "artifact_ref": "hf://meta-llama/Llama-3.1-8B-Instruct",
    "api_style": "openai.v1",
    "context_length": 131072,
    "max_completion_tokens": 8192,
    "quantization": "fp8",
    "architecture": {"modality": "text->text", "instruct_type": "chat"},
    "supported_parameters": ["max_tokens", "temperature", "stream"],
    "provenance": "self-hosted",
}


def test_a_block_names_its_served_model_as_its_service_identity():
    resource = InferenceRouteResource.model_validate(BLOCK, strict=True)

    assert resource.service_identity == "llama-3.1-8b"
    assert InferenceRouteResource.KIND == INFERENCE_ROUTE_KIND == resource.kind
    # The block's contract is its own, not the listing's.
    assert INFERENCE_ROUTE_KIND != INFERENCE_KIND
    assert resource.model_dump(mode="json", exclude_none=True) == BLOCK


def test_the_interface_style_defaults_and_the_optional_facts_may_be_omitted():
    stated = {k: v for k, v in BLOCK.items() if k not in {"api_style", "max_completion_tokens"}}

    resource = InferenceRouteResource.model_validate(stated, strict=True)

    assert (resource.api_style, resource.max_completion_tokens, resource.artifact_digest) == ("openai.v1", None, None)


@pytest.mark.parametrize(
    "overrides",
    [
        {"kind": "api_credits.route.v1"},
        {"kind": INFERENCE_KIND},
        {"served_model_name": ""},
        {"served_model_name": "m" * 256},
        {"model_id": "not a model id"},
        {"artifact_digest": "sha256:short"},
        {"api_style": "anthropic.v1"},
        {"context_length": 0},
        {"context_length": "131072"},
        {"quantization": "fp4"},
        {"provenance": "borrowed"},
        {"supported_parameters": ["max_tokens", " "]},
        {"architecture": {"modality": ""}},
        {"base_url": "https://models.provider.example/v1"},
        {"rate_card": {"request_credits": 1}},
    ],
)
def test_a_block_that_is_not_an_inference_resource_is_refused(overrides):
    with pytest.raises(ValidationError):
        InferenceRouteResource.model_validate({**BLOCK, **overrides}, strict=True)


@pytest.mark.parametrize("missing", sorted(set(BLOCK) - {"api_style", "max_completion_tokens"}))
def test_every_other_served_fact_is_required(missing):
    with pytest.raises(ValidationError):
        InferenceRouteResource.model_validate({k: v for k, v in BLOCK.items() if k != missing}, strict=True)
