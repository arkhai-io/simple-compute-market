"""Mechanism-neutral records; financial and dispute authority references are opaque.

Instants are nonnegative Unix seconds. Exact signed bodies travel as base64,
not parsed JSON, so exporting evidence never reconstructs signed bytes.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Annotated, Literal

from market_identity import AuthenticatedRequest, AuthenticatedResponse, Identity, RequestRecord, ResponseRecord
from pydantic import Base64Bytes, BaseModel, ConfigDict, Field, JsonValue, model_validator

Reference = Annotated[str, Field(min_length=1)]
Instant = Annotated[int, Field(strict=True, ge=0)]
Amount = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]*)$")]
CommandKind = Literal["start", "stop", "notice", "reverse", "dispute", "delivery_end", "append"]
PaymentEventKind = Literal["start", "stop", "stop_request", "collect", "reverse", "award", "return", "extend", "lift"]
DisputeEventKind = Literal["filed", "appended", "ruled", "closed"]
LifecycleState = Literal["unstarted", "running", "ending", "ended", "repair_required"]
# Why a deal with a recorded end is still ending rather than ended.
EndingCode = Literal["release_pending", "payment_running", "case_open", "case_unobserved", "filing_unanswered"]

#: Each ending code's text. Every reader renders these words, so a code added
#: to ``EndingCode`` arrives with its text and no client interprets codes itself.
ENDING_TEXT: Mapping[EndingCode, str] = MappingProxyType({
    "release_pending": "The resource is not yet proven released.",
    "payment_running": "A payment part has no verified stop or end at the payment authority.",
    "case_open": "A case is open at the dispute authority.",
    "case_unobserved": "The dispute authority has not yet been observed, so no case is verified closed.",
    "filing_unanswered": "A filing of the deal's own has no answer from the dispute authority.",
})


class WireModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LifecycleCommand(WireModel):
    negotiation_id: Reference
    kind: CommandKind
    operation_key: Reference
    at: Instant | None = None
    payload: dict[str, JsonValue] = Field(default_factory=dict)


class EvidenceItem(WireModel):
    evidence_id: Reference
    kind: Reference
    classification: Literal["seller_assertion", "buyer_observation", "independent"]
    recorded_at: Instant
    body: Base64Bytes
    headers: dict[str, str] = Field(default_factory=dict)
    context: dict[str, JsonValue] = Field(default_factory=dict)


class PaymentEvent(WireModel):
    negotiation_id: Reference
    commitment_ref: Reference
    part: Reference
    kind: PaymentEventKind
    actor: Reference
    at: Instant
    amount: Amount | None = None
    cause: str
    case_ref: Reference | None = None
    extension_ref: Reference | None = None
    sequence: Annotated[int, Field(strict=True, ge=0)]
    authority_record_ref: Reference
    settles_through: Literal["started_period", "last_boundary", "stop"] | None = None

    @model_validator(mode="after")
    def required_effect_fields(self) -> PaymentEvent:
        if self.kind in {"extend", "lift"} and (self.extension_ref is None or self.case_ref is None):
            raise ValueError("extend and lift require extension_ref and case_ref")
        if self.kind in {"collect", "reverse", "award", "return"} and self.amount is None:
            raise ValueError("money movement requires an amount")
        return self


class PartEffect(WireModel):
    effect_id: Reference
    kind: Literal["reverse", "award", "stop"]
    part: Reference
    amount: Amount | None = None
    at: Instant | None = None
    settles_through: Literal["started_period", "last_boundary", "stop"] | None = None
    applied: bool

    @model_validator(mode="after")
    def required_effect_fields(self) -> PartEffect:
        if self.kind == "stop" and (self.at is None or self.settles_through is None):
            raise ValueError("a stop effect requires its instant and treatment")
        if self.kind in {"reverse", "award"} and self.amount is None:
            raise ValueError("a money effect requires an amount")
        return self


class DeliveryEndEffect(WireModel):
    effect_id: Reference
    kind: Literal["delivery_end"]
    at: Instant
    applied: bool


Effect = Annotated[PartEffect | DeliveryEndEffect, Field(discriminator="kind")]


class DisputeEvent(WireModel):
    negotiation_id: Reference
    commitment_ref: Reference
    case_ref: Reference
    kind: DisputeEventKind
    actor: Reference
    at: Instant
    items: list[EvidenceItem] = Field(default_factory=list)
    outcome: list[Effect] = Field(default_factory=list)
    sequence: Annotated[int, Field(strict=True, ge=0)]
    record_ref: Reference


class PartHold(WireModel):
    part: Reference
    status: Literal["held", "not_held"]
    reason: str
    extension_ref: Reference | None = None

    @model_validator(mode="after")
    def held_has_extension(self) -> PartHold:
        if self.status == "held" and self.extension_ref is None:
            raise ValueError("a held part requires its extension reference")
        return self


class FilingAnswer(WireModel):
    case_ref: Reference
    parts: list[PartHold]
    record_ref: Reference


class CasePayload(WireModel):
    negotiation_id: Reference
    commitment_ref: Reference
    agreement: Base64Bytes
    items: list[EvidenceItem]
    request: dict[str, JsonValue]


class CaseRecord(WireModel):
    case_ref: Reference
    state: DisputeEventKind
    record_ref: Reference
    outcome: list[Effect] = Field(default_factory=list)


class Accepted(WireModel):
    status: Literal["accepted"] = "accepted"
    records: list[PaymentEvent | DisputeEvent] = Field(default_factory=list)
    filing: FilingAnswer | None = None


class Rejected(WireModel):
    status: Literal["rejected"] = "rejected"
    reason: Reference


class Pending(WireModel):
    status: Literal["pending"] = "pending"
    reason: Reference


class Unknown(WireModel):
    status: Literal["unknown"] = "unknown"
    reason: Reference


LifecycleOutcome = Annotated[Accepted | Rejected | Pending | Unknown, Field(discriminator="status")]


class FilingProgress(WireModel):
    intent_ref: Reference
    outcome: LifecycleOutcome


class CommitMessage(WireModel):
    kind: Literal["commit"] = "commit"
    negotiation_id: Reference
    operation_key: Reference
    commitment_ref: Reference
    payload: dict[str, JsonValue] = Field(default_factory=dict)


class HintMessage(WireModel):
    kind: Literal["hint"] = "hint"
    negotiation_id: Reference
    operation_key: Reference
    payload: dict[str, JsonValue] = Field(default_factory=dict)


class EndDeliveryMessage(WireModel):
    """Surrender at durable receipt, never at a buyer-supplied instant."""

    kind: Literal["end_delivery"] = "end_delivery"
    negotiation_id: Reference
    operation_key: Reference


PeerMessage = Annotated[CommitMessage | HintMessage | EndDeliveryMessage, Field(discriminator="kind")]


class OpenExtension(WireModel):
    part: Reference
    extension_ref: Reference
    case_ref: Reference
    until: Instant | None


class PaymentPartObservation(WireModel):
    """Verified payment bounds, with requests distinct from controlling ends."""

    part: Reference
    started_at: Instant | None = None
    end_at: Instant | None = None
    funded_through: Instant | None = None
    initial_reservation: bool | None = None
    pending_stop: PaymentEvent | None = None
    final_stop: PaymentEvent | None = None
    release_at: Instant | None = None
    evidence_ref: Reference


class AuthorityView(WireModel):
    outcome: LifecycleOutcome
    # None means the adapter cannot supply a complete payout observation.
    # Completed parts use their first verified completion observation, not a forecast.
    payouts: dict[str, Instant | None] | None = None
    state: LifecycleState | None = None
    events: list[PaymentEvent] = Field(default_factory=list)
    parts: list[PaymentPartObservation] = Field(default_factory=list)
    disputes: list[DisputeEvent] = Field(default_factory=list)
    cases: list[CaseRecord] = Field(default_factory=list)
    extensions: list[OpenExtension] = Field(default_factory=list)
    deadline: Instant | None = None


class RecordedEnd(WireModel):
    ended_at: Instant
    actor: Identity
    cause: Reference
    source: Reference
    evidence_refs: list[str] = Field(default_factory=list)


class DeliveryView(WireModel):
    recorded_end: RecordedEnd | None = None
    progress: Literal["unstarted", "active", "end_recorded", "tearing_down", "released", "repair_required"]
    site_reports: list[EvidenceItem] = Field(default_factory=list)


class DeliveryAvailability(WireModel):
    """Whether delivery was first recorded available, and when.

    ``none_recorded`` states only that no availability was recorded; the
    recorded end and the authority's outcome remain the deal's outcome.
    """

    state: Literal["recorded", "none_recorded"]
    available_at: Instant | None = None
    opened_at: Instant | None = None

    @model_validator(mode="after")
    def instants_only_when_recorded(self) -> DeliveryAvailability:
        if (self.state == "recorded") != (self.available_at is not None):
            raise ValueError("recorded availability, and only it, states its instant")
        if self.opened_at is not None and self.state != "recorded":
            raise ValueError("an opening is stated only with recorded availability")
        return self


class PaidTermWindow(WireModel):
    start: Instant
    end: Instant

    @model_validator(mode="after")
    def ordered(self) -> PaidTermWindow:
        if self.end < self.start:
            raise ValueError("a paid term ends before it starts")
        return self


class LifecycleDeliveryRead(WireModel):
    """The buyer's signed read of its deal's delivery record.

    It carries no credential, endpoint, port or tenant user: the evidence items
    state those only as digests in their bodies, and carry no headers or context.
    """

    negotiation_id: Reference
    commitment_ref: Reference
    agreement_digest: Reference
    rule: Literal["existing", "paid_term.v1"]
    paid_term_start: Literal["verified_delivery", "start_utc"] | None = None
    availability: DeliveryAvailability
    paid_term: PaidTermWindow | None = None
    arming: EvidenceItem | None = None
    verification: EvidenceItem | None = None
    recorded_end: RecordedEnd | None = None

    @model_validator(mode="after")
    def coherent_rule(self) -> LifecycleDeliveryRead:
        if (self.rule == "paid_term.v1") != (self.paid_term_start is not None):
            raise ValueError("a paid-term mode belongs to the paid-term rule alone")
        if self.paid_term is not None and (
            self.rule != "paid_term.v1" or self.availability.state != "recorded"
        ):
            raise ValueError("a paid term exists only for a paid-term deal recorded available")
        if self.availability.opened_at is not None and self.paid_term_start != "start_utc":
            raise ValueError("only a scheduled deal is opened")
        for item, kind in ((self.arming, "delivery_arming"), (self.verification, "delivery_verification")):
            if item is not None and (item.kind != kind or item.headers or item.context):
                raise ValueError(f"a {kind} item states its body alone")
        return self


class EndDeliveryAcknowledgement(WireModel):
    negotiation_id: Reference
    operation_key: Reference
    receipt_at: Instant
    selected_end: RecordedEnd
    delivery: DeliveryView
    # The selected dispute adapter owns validation and the claim's canonical frame.
    signed_delivery_end_claim: dict[str, JsonValue] | None = None

    @model_validator(mode="after")
    def selected_end_matches_delivery(self) -> EndDeliveryAcknowledgement:
        if self.delivery.recorded_end != self.selected_end:
            raise ValueError("acknowledgement must return its selected end in the delivery view")
        if self.selected_end.ended_at > self.receipt_at:
            raise ValueError("selected end cannot be later than surrender receipt")
        return self


#: A signed end-delivery request as kept: a version 3 record of its signed values,
#: or a version 2 envelope as a receipt kept before version 3 holds it. Each is
#: told apart by its ``protocol``.
ReceiptRequest = Annotated[RequestRecord | AuthenticatedRequest, Field(discriminator="protocol")]
#: The seller's signed acknowledgement as kept, a record or a version 2 envelope.
ReceiptResponse = Annotated[ResponseRecord | AuthenticatedResponse, Field(discriminator="protocol")]


class SignedEndDeliveryReceipt(WireModel):
    """The buyer's signed surrender and the seller's signed acknowledgement, each
    with its exact body, which together verify offline against the Agreement."""

    request: ReceiptRequest
    request_body: Base64Bytes
    response: ReceiptResponse
    response_body: Base64Bytes


class LifecycleRead(WireModel):
    negotiation_id: Reference
    commitment_ref: Reference | None = None
    authority: AuthorityView
    delivery: DeliveryView
    filings: list[FilingProgress] = Field(default_factory=list)


class DealSummary(WireModel):
    negotiation_id: Reference
    commitment_ref: Reference
    domain: Reference
    mechanism: Reference
    entitlements: dict[str, JsonValue]
    state: LifecycleState
    # Each condition still outstanding while the deal is ending.
    ending: list[EndingCode] = Field(default_factory=list)
    deadline: Instant | None = None
    parts: list[PaymentPartObservation] = Field(default_factory=list)
    has_open_extension: bool
    open_cases: list[Reference]
    filings: list[FilingProgress] = Field(default_factory=list)

    @model_validator(mode="after")
    def ending_only_while_ending(self) -> DealSummary:
        if self.ending and self.state != "ending":
            raise ValueError("ending codes are listed only while the deal is ending")
        if len(set(self.ending)) != len(self.ending):
            raise ValueError("an ending code is listed once")
        return self

    @property
    def ending_reasons(self) -> list[tuple[EndingCode, str]]:
        """Each outstanding code with the text every reader renders for it."""
        return [(code, ENDING_TEXT[code]) for code in self.ending]


class DealPage(WireModel):
    deals: list[DealSummary]
    continuation: str | None = None


class ListDealsRequest(WireModel):
    limit: Annotated[int, Field(strict=True, ge=1, le=100)] = 50
    continuation: str | None = None


class SubmitResponse(WireModel):
    outcome: LifecycleOutcome
