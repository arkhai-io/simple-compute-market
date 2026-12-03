"""This service's admission core, built from the authority's over this service's
identity and settings, and the replay store its lifespan resolves."""

from __future__ import annotations

from arkhai_api_authority import admission_core

import inference_service.container as _container_module
from inference_service.config import settings
from inference_service.identity import require_signer, trust

inference_core = admission_core(
    signer=require_signer,
    trust=trust,
    resolve_store=lambda: _container_module.resolved_replay_store,
    settings=settings.authenticated_requests,
    max_skew_seconds=int(settings.get("max_timestamp_skew", 300)),
)
