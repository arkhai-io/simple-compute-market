"""The VM storefront's system status response.

Extends the common status read's model with what only this storefront reports. The
status route builds its response from the service's status dict, and a key the
response model does not declare never reaches a caller, so every VM-specific
status key is declared here.
"""

from __future__ import annotations

from typing import Any

from core_storefront.models.system_models import SystemStatusResponse


class VmSystemStatusResponse(SystemStatusResponse):
    """``GET /api/v1/system/status`` for the VM storefront."""

    #: `[capacity].publication_approval` in force: `automatic` or `operator`.
    publication_approval: str | None = None
    #: Which listings bound before shapes carried a seller's close or pause,
    #: and to which shape-bearing successor.
    listing_identity_carryover: dict[str, Any] | None = None
    #: Every stored storefront pool override and the one state it is in:
    #: ``applied``, ``orphaned``, ``unknown``, or ``site_unconfigured``.
    pool_overrides: list[dict[str, Any]] | None = None
    #: Each open deal the configuration composes no adapter for, with the
    #: configuration that would.
    unserviceable_deals: list[dict[str, str]] | None = None
    #: Introduction custody's live status while contact exchange is composed:
    #: ``retention`` (``window_seconds``, ``oldest_overdue_seconds``) and
    #: ``rekey`` (``primary_key_id``, and ``keys``, each key's held contacts).
    introduction_custody: dict[str, Any] | None = None
