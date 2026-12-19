"""Bare-metal-owned HTTP carriers that must not imply VM fulfillment."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from arkhai_bare_metal import (
    BareMetalResult,
    BareMetalReceipt,
)
from core_storefront.models.system_models import (
    IdentityReportStatus,
    LoopStatus,
    ProjectionFamilyStatus,
)
from market_identity import Identity
from pydantic import AliasChoices, BaseModel, ConfigDict, Field

PhysicalState = Literal[
    "accepted",
    "funded",
    "capacity_reserved",
    "capacity_committed",
    "scheduled",
    "fulfillment_pending",
    "access_ready",
    "evidence_published",
    "physical_failed",
]
FinancialState = Literal[
    "pending",
    "collection_unknown",
    "collected",
    "collection_blocked",
    "reclaimed",
    "manual_review",
]
RecoveryState = Literal[
    "none",
    "funding_returned",
    "reclaim_pending",
    "reclaimed",
    "loss_manual",
    "manual_review",
]
TeardownState = Literal[
    "not_started",
    "pending",
    "tearing_down",
    "failed",
    "torn_down",
    "released",
]


class BareMetalHealthResponse(BaseModel):
    """Public-safe readiness and identity projection for this storefront."""

    status: str
    checks: dict[str, str] = Field(default_factory=dict)
    paused: bool | None = None
    principal: Identity
    sites: list[dict[str, object]] = Field(default_factory=list)
    # The process's time source: ``{"source": "injected", "now": <Unix seconds>}``
    # or ``{"source": "wall"}``; system status only.
    time: dict[str, object] | None = None
    # Reported per site and outside ``checks``: one site's projection being
    # unavailable is not a storefront-wide degradation.
    site_projections: dict[str, dict[str, ProjectionFamilyStatus]] | None = None
    # Each stored pool override's address and state; administrator status only.
    pool_overrides: list[dict[str, str]] | None = None
    # Storefront policies disclosed to anyone before they commit data, keyed by
    # policy. ``introduction_retention`` is present only while contact exchange
    # is enabled.
    disclosures: dict[str, dict[str, object]] = Field(default_factory=dict)
    # Settlement obligations waiting for an operator, each counted once;
    # administrator status only.
    settlement_manual_required: int | None = None
    # The storefront-to-provisioning contract version this storefront speaks,
    # from its installed contract wheel; on the status an administrator or a
    # configured site's authority reads.
    provisioning_contract_version: str | None = None
    # Every lifecycle loop by name, its controller state and the outcome of its
    # last cycle, whether its timer or an operator's step ran it; on status.
    lifecycle: dict[str, LoopStatus] | None = None
    # Each configured site's holds, refusals, and reports, each with its reason,
    # from the latest publication cycle that derived it; on status, and a site
    # no cycle has derived since start is absent.
    publication_derivation: dict[str, dict[str, list[dict[str, object]]]] | None = None
    # Each composed settlement mechanism's readiness as its registration
    # projects it, each blocker with its kind; on status.
    settlement: list[dict[str, object]] | None = None
    # Each open deal the configuration composes no adapter for, with the
    # configuration that would; on status.
    unserviceable_deals: list[dict[str, str]] | None = None
    # Introduction custody's live status while contact exchange is enabled:
    # ``retention`` (``window_seconds``, ``oldest_overdue_seconds``) and
    # ``rekey`` (``primary_key_id``, and ``keys``, each key's held contacts);
    # administrator status only.
    introduction_custody: dict[str, object] | None = None


class BareMetalSystemStatusResponse(BareMetalHealthResponse):
    """``GET /api/v1/system/status``, the signed status read.

    ``identity`` is required here and absent from the liveness probes, which are
    unauthenticated: it lists each configured service-peer principal durable
    state does not hold as active, an empty list when there is none.
    """

    identity: IdentityReportStatus
    #: The id of the storefront connection the storefront loaded from its
    #: ``[StorefrontConnection.installed]`` marker, ``None`` when it loaded none.
    storefront_connection: str | None = None


class BareMetalFulfillmentResponse(BaseModel):
    negotiation_id: str
    escrow_uid: str
    site_id: str
    capacity_reservation_id: str | None = None
    settlement_resource_id: str | None = None
    fulfillment_id: str | None = None
    state: str
    failure_reason: str | None = None
    # The digest of the deal's lease-ready evidence once it is stored, which
    # is what an Alkahest delivery publishes on chain; the buyer resolves the
    # evidence by it through the evidence route.
    evidence_digest: str | None = Field(
        default=None,
        validation_alias=AliasChoices("evidence_digest", "lease_ready_evidence_digest"),
    )
    # The on-chain attestation that published the digest, once settlement has
    # recorded it as the escrow's fulfillment; never reported before the chain
    # accepted the submission.
    evidence_attestation_uid: str | None = None


class BareMetalFulfillmentResultResponse(BaseModel):
    negotiation_id: str
    receipt: BareMetalReceipt
    result: BareMetalResult


class BareMetalAccessDeliveryResponse(BaseModel):
    """Transient buyer-authorized SSH coordinates; never durable market state."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    negotiation_id: str = Field(min_length=1)
    method: Literal["ssh"] = "ssh"
    host: str = Field(min_length=1)
    port: int = Field(ge=1, le=65535)
    username: str = Field(min_length=1)
    expires_at: datetime | None = None


class BareMetalSettleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    negotiation_id: str
    buyer_principal: Identity
    buyer_evm_address: str | None = None


class BareMetalSettleResponse(BaseModel):
    escrow_uid: str
    negotiation_id: str
    buyer_principal: Identity
    seller_principal: Identity
    obligation_ref: str | None = None
    status: Literal["settlement_verified"] = "settlement_verified"
    fulfillment_available: Literal[True] = True


class BareMetalSettleStatusResponse(BaseModel):
    escrow_uid: str
    negotiation_id: str
    status: str
    buyer_principal: Identity
    seller_principal: Identity
    obligation_ref: str | None = None
    fulfillment_available: bool = True


class BareMetalVerifyEscrowRequest(BaseModel):
    """An administrator's dry-run check of an escrow against the plan the
    accepted negotiation it names committed."""

    model_config = ConfigDict(extra="forbid")

    negotiation_id: str = Field(min_length=1)


class BareMetalVerifyEscrowResponse(BaseModel):
    escrow_uid: str
    valid: bool
    reason: str | None = None


class BareMetalEvaluateSettleRequest(BaseModel):
    """An administrator's preview of the fulfillment settlement would start."""

    model_config = ConfigDict(extra="forbid")

    listing_id: str = Field(min_length=1)
    ssh_public_key: str = ""
    duration_seconds: int = Field(default=3600, gt=0)
    negotiation_id: str | None = None


class BareMetalEvaluateSettleResponse(BaseModel):
    escrow_uid: str
    would_submit: bool
    reason: str | None = None
    host_id: str | None = None
    site_id: str | None = None
    physical_resource_id: str | None = None
    required_attributes: dict[str, object] | None = None
    duration_seconds: int | None = None


class BareMetalSettleWaitResponse(BaseModel):
    """A settle wait's answer. ``last_error`` is the error of its last status
    read when that read failed and the wait ended unready."""

    ready: bool
    status: str
    elapsed_ms: int
    fulfillment_state: str | None = None
    last_error: str | None = None


class BareMetalReserveCapacityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required_attributes: dict[str, object] = Field(default_factory=dict)
    listing_id: str | None = None
    escrow_uid: str | None = None


class BareMetalCapacityReleasedEvent(BaseModel):
    """A site's report that a reservation's capacity is free again."""

    model_config = ConfigDict(extra="forbid")

    capacity_reservation_id: str = Field(min_length=1)
    site_id: str = Field(min_length=1)
    resource_id: str | None = None
    provider_lease_id: str | None = None
    released_at: str | None = None


class BareMetalCapacityEventResponse(BaseModel):
    capacity_reservation_id: str
    state: str


class BareMetalInterruptDealRequest(BaseModel):
    """An administrator's interruption of a committed payments deal.

    It takes the canonical storefront client's interrupt body. The end is the
    storefront's receipt time, so a caller-supplied ``interrupted_at_utc`` is
    refused; the operation key, when omitted, is derived from the request.
    """

    model_config = ConfigDict(extra="forbid")

    reason: str | None = None
    interruption_kind: Literal["preemption", "failure"] | None = None
    operation_key: str | None = Field(default=None, min_length=1)
    interrupted_at_utc: str | None = None
    dry_run: bool = False


class BareMetalInterruptDealResponse(BaseModel):
    escrow_uid: str
    listing_id: str
    status: str
    interrupted_at_utc: str
    settlement_action: Literal["notice_stop", "delivery_end_filing"]
    lifecycle_outcome: dict[str, object]
    delivery: dict[str, object]
