"""Typed dataclasses for Registry API requests and responses.

These are intentionally permissive — fields that the API may omit are
Optional so that responses from different environments (local, staging,
production) don't cause parse failures when non-critical fields are absent.

All models use dataclasses + a lightweight ``from_dict`` factory rather than
a heavy validation library, keeping the package dependency-light.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from market_identity import Identity, TrustedIdentitySet


# ---------------------------------------------------------------------------
# Shared / primitive models
# ---------------------------------------------------------------------------


@dataclass
class ValidationErrorDetail:
    loc: list[str | int]
    msg: str
    type: str

    @classmethod
    def from_dict(cls, d: dict) -> "ValidationErrorDetail":
        return cls(loc=d["loc"], msg=d["msg"], type=d["type"])


@dataclass
class HTTPValidationError:
    detail: list[ValidationErrorDetail]

    @classmethod
    def from_dict(cls, d: dict) -> "HTTPValidationError":
        return cls(
            detail=[ValidationErrorDetail.from_dict(e) for e in d.get("detail", [])]
        )


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


@dataclass
class HealthResponse:
    """Response body from GET /health."""

    status: str | None = None
    health_checks_enabled: bool | None = None
    # Preserve any extra fields the service may return
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict) -> "HealthResponse":
        known = {"status", "health_checks_enabled"}
        return cls(
            status=d.get("status"),
            health_checks_enabled=d.get("health_checks_enabled"),
            extra={k: v for k, v in d.items() if k not in known},
        )


@dataclass
class AdminStatusResponse:
    """Response body from GET /admin/status: the registry's time source,
    ``{"source": "wall"}`` or ``{"source": "injected", "now": <Unix seconds>}``,
    and each lifecycle loop's status by its name."""

    time: dict[str, Any]
    loops: dict[str, dict[str, Any]] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict) -> "AdminStatusResponse":
        return cls(
            time=dict(d["time"]),
            loops={name: dict(status) for name, status in d.get("loops", {}).items()},
        )


@dataclass
class IntroductionDeletionResponse:
    """Response body from DELETE /admin/introductions/{introduction_id}: whether
    the call deleted the contacts, and when they were deleted, by it or an
    earlier call; ``None`` for an introduction never revealed."""

    introduction_id: str
    redacted: bool
    redacted_at: str | None

    @classmethod
    def from_dict(cls, d: dict) -> "IntroductionDeletionResponse":
        return cls(
            introduction_id=d["introduction_id"],
            redacted=bool(d["redacted"]),
            redacted_at=d.get("redacted_at"),
        )


@dataclass
class TimeSettingResponse:
    """Response body from POST /admin/time: the instant the registry is set to."""

    source: str
    now: int

    @classmethod
    def from_dict(cls, d: dict) -> "TimeSettingResponse":
        return cls(source=d["source"], now=int(d["now"]))


# ---------------------------------------------------------------------------
# Publishers
# ---------------------------------------------------------------------------


@dataclass
class PublisherIdentity:
    """One lifecycle binding between a stable publisher and a principal."""

    principal: Identity
    status: str
    active_until: str | None = None
    retired_at: str | None = None
    disabled_at: str | None = None

    @classmethod
    def from_dict(cls, d: dict) -> "PublisherIdentity":
        return cls(
            principal=Identity.model_validate(d["principal"]),
            status=str(d["status"]),
            active_until=d.get("active_until"),
            retired_at=d.get("retired_at"),
            disabled_at=d.get("disabled_at"),
        )


@dataclass
class Publisher:
    """A stable listing owner with explicit principal lifecycle bindings."""

    publisher_id: int | None = None
    storefront_url: str | None = None
    identities: list[PublisherIdentity] = field(default_factory=list)
    created_at: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict) -> "Publisher":
        known = {"publisher_id", "storefront_url", "identities", "created_at"}
        return cls(
            publisher_id=d.get("publisher_id"),
            storefront_url=d.get("storefront_url"),
            identities=[
                PublisherIdentity.from_dict(i) for i in d.get("identities", [])
            ],
            created_at=d.get("created_at"),
            extra={k: v for k, v in d.items() if k not in known},
        )


@dataclass
class PublisherListResponse:
    """Wrapper around the list returned by GET /publishers."""

    publishers: list[Publisher]
    count: int | None = None

    @classmethod
    def from_raw(cls, raw: list | dict) -> "PublisherListResponse":
        if isinstance(raw, list):
            return cls(publishers=[Publisher.from_dict(p) for p in raw])
        items = raw.get("items") or raw.get("publishers") or raw.get("data") or []
        return cls(
            publishers=[Publisher.from_dict(p) for p in items],
            count=raw.get("count"),
        )


# ---------------------------------------------------------------------------
# Listings
# ---------------------------------------------------------------------------


@dataclass
class ComputeResource:
    gpu_model: str
    quantity: int
    sla: float
    region: str

    def to_dict(self) -> dict:
        return {
            "gpu_model": self.gpu_model,
            "quantity": self.quantity,
            "sla": self.sla,
            "region": self.region,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ComputeResource":
        return cls(
            gpu_model=d["gpu_model"],
            quantity=d["quantity"],
            sla=d["sla"],
            region=d["region"],
        )


@dataclass
class TokenResource:
    token: str
    amount: float

    def to_dict(self) -> dict:
        return {"token": self.token, "amount": self.amount}

    @classmethod
    def from_dict(cls, d: dict) -> "TokenResource":
        return cls(token=d["token"], amount=d["amount"])


@dataclass
class ListingRequest:
    """Listing fields for POST /listings.

    ``storefront_url`` is the publisher's storefront URL (recorded on the
    publisher). The signing identity and signature are added by the client
    at publish time, not here.
    """

    listing_resource: dict[str, Any]
    accepted_escrows: list[dict[str, Any]]
    settlement_options: list[dict[str, Any]] = field(default_factory=list)
    demands: list[dict[str, Any]] = field(default_factory=list)
    max_duration_seconds: int | None = None
    listing_id: str = field(default_factory=lambda: __import__("uuid").uuid4().hex)
    storefront_url: str = ""

    # Domain-owned listing-level terms travel without registry-client vocabulary.
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        common = {
            "listing_id": self.listing_id,
            "listing_resource": self.listing_resource,
            "accepted_escrows": self.accepted_escrows,
            "settlement_options": self.settlement_options,
            "demands": self.demands,
            "max_duration_seconds": self.max_duration_seconds,
            "storefront_url": self.storefront_url,
        }
        collisions = set(common).intersection(self.extra)
        if collisions:
            raise ValueError(f"extra listing terms collide with common fields: {sorted(collisions)}")
        return {**common, **self.extra}


@dataclass
class ListingSummary:
    """Single listing record as returned by GET /listings or
    GET /listings/{id}. Captures common fields defensively.

    ``storefront_url`` is where a buyer negotiates: the URL the seller signed
    into the listing's publication, or, for a listing served without seller
    publication evidence (``publication`` null), the publisher record's URL.

    ``publication`` is the seller's signed publication as the registry kept it:
    its exact body as ``body_base64`` and the record of the seller's signed
    request as ``request``, which ``market_identity.verify_request_evidence``
    verifies with the listing's ``publisher_principals``; a publication the
    registry kept under version 2 holds its version 2 envelope there instead.
    ``updates`` maps each field a signed update changed to that update, in the
    same form.
    """

    id: str | int | None = None
    status: str | None = None
    publisher_id: int | None = None
    publisher_principals: TrustedIdentitySet | None = None
    storefront_url: str | None = None
    listing_resource: dict[str, Any] = field(default_factory=dict)
    accepted_escrows: list[dict[str, Any]] = field(default_factory=list)
    settlement_options: list[dict[str, Any]] = field(default_factory=list)
    demands: list[dict[str, Any]] = field(default_factory=list)
    max_duration_seconds: int | None = None
    created_at: str | int | None = None
    updated_at: str | int | None = None
    publication: dict[str, Any] | None = None
    updates: dict[str, Any] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict) -> "ListingSummary":
        known = {
            "publication",
            "updates",
            "listing_id",
            "publisher_id",
            "publisher_principals",
            "publisher_principal",
            "storefront_url",
            "listing_resource",
            "accepted_escrows",
            "settlement_options",
            "max_duration_seconds",
            "demands",
            "created_at",
            "updated_at",
            "status",
            "id",
            "maxDurationSeconds",
            "createdAt",
        }
        listing_id = d.get("listing_id") or d.get("id")
        listing_resource = d.get("listing_resource") or {}
        accepted_escrows = d.get("accepted_escrows") or []
        settlement_options = d.get("settlement_options") or []
        demands = d.get("demands") or []
        if d.get("publisher_principals") is None:
            raise ValueError("publisher_principals is required")
        return cls(
            id=listing_id,
            status=d.get("status"),
            publisher_id=d.get("publisher_id"),
            publisher_principals=TrustedIdentitySet(
                identities=tuple(
                    Identity.model_validate(identity)
                    for identity in d["publisher_principals"]["identities"]
                )
            ),
            storefront_url=d.get("storefront_url"),
            listing_resource=listing_resource,
            accepted_escrows=accepted_escrows,
            settlement_options=settlement_options,
            demands=demands,
            max_duration_seconds=d.get("max_duration_seconds")
            or d.get("maxDurationSeconds"),
            created_at=d.get("created_at") or d.get("createdAt"),
            updated_at=d.get("updated_at"),
            publication=d.get("publication"),
            updates=d.get("updates") or {},
            extra={k: v for k, v in d.items() if k not in known},
        )

    def to_dict(self) -> dict[str, Any]:
        data = dict(self.extra)
        data.update(
            {
                "listing_id": self.id,
                "publisher_id": self.publisher_id,
                "publisher_principals": (
                    self.publisher_principals.model_dump(mode="json")
                    if self.publisher_principals is not None
                    else None
                ),
                "storefront_url": self.storefront_url,
                "listing_resource": self.listing_resource,
                "accepted_escrows": self.accepted_escrows,
                "settlement_options": self.settlement_options,
                "demands": self.demands,
                "publication": self.publication,
                "updates": self.updates,
                "max_duration_seconds": self.max_duration_seconds,
                "status": self.status,
                "created_at": self.created_at,
                "updated_at": self.updated_at,
            }
        )
        return data


@dataclass
class ListingListResponse:
    """Wrapper around GET /listings response (list or paginated envelope)."""

    listings: list[ListingSummary]
    total: int | None = None
    limit: int | None = None
    offset: int | None = None

    @classmethod
    def from_raw(cls, raw: list | dict) -> "ListingListResponse":
        if isinstance(raw, list):
            return cls(listings=[ListingSummary.from_dict(o) for o in raw])
        # Registry returns {"items": [...]} — also handle "listings" / "data"
        items = raw.get("items") or raw.get("listings") or raw.get("data") or []
        return cls(
            listings=[ListingSummary.from_dict(o) for o in items],
            total=raw.get("total"),
            limit=raw.get("limit"),
            offset=raw.get("offset"),
        )


# ---------------------------------------------------------------------------
# Listing update (request)
# ---------------------------------------------------------------------------


@dataclass
class UpdateListingRequest:
    """Body fields for an authenticated PUT /listings/{listing_id}."""

    updates: dict[str, Any]

    def to_dict(self) -> dict:
        return dict(self.updates)


# ---------------------------------------------------------------------------
# System diagnostics  (GET /api/v1/system/stats)
# ---------------------------------------------------------------------------


@dataclass
class SystemStatsResponse:
    """Response from GET /api/v1/system/stats."""

    publisher_count: int = 0
    order_count: int = 0
    orders_by_status: dict[str, int] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict) -> "SystemStatsResponse":
        obs_raw = d.get("orders_by_status", {})
        obs = (
            {k: int(v) for k, v in obs_raw.items()} if isinstance(obs_raw, dict) else {}
        )
        known = {"publisher_count", "order_count", "orders_by_status"}
        return cls(
            publisher_count=int(d.get("publisher_count", 0)),
            order_count=int(d.get("order_count", 0)),
            orders_by_status=obs,
            extra={k: v for k, v in d.items() if k not in known},
        )


@dataclass
class ValidatePublishRequest:
    """Request body for POST /api/v1/listings/validate-publish."""

    listing_id: str
    listing_resource: dict
    accepted_escrows: list[dict]
    settlement_options: list[dict] = field(default_factory=list)
    max_duration_seconds: int | None = None
    storefront_url: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        d: dict = {
            "listing_id": self.listing_id,
            "storefront_url": self.storefront_url,
            "listing_resource": self.listing_resource,
            "accepted_escrows": self.accepted_escrows,
            "settlement_options": self.settlement_options,
        }
        if self.max_duration_seconds is not None:
            d["max_duration_seconds"] = self.max_duration_seconds
        collisions = set(d).intersection(self.extra)
        if collisions:
            raise ValueError(f"extra listing terms collide with common fields: {sorted(collisions)}")
        return {**d, **self.extra}


@dataclass
class FilterSpecResponse:
    """Response from GET /filter-spec — what the registry advertises.

    ``etag`` is a stable hash over ``{version, listing_shape, filters}``.
    Buyers should cache by URL+etag and send ``If-Match: <etag>`` on
    every ``list_listings`` call so a spec rotation surfaces as a 412
    instead of a silent shape change.
    """

    version: int
    etag: str
    listing_shape: dict
    filters: list[dict]
    #: Declared schema identity (``schema.id``/``schema.version`` in the
    #: spec). None on pre-identity registries — buyers treat those as
    #: matching any schema plugin.
    schema_id: str | None = None
    schema_version: int | None = None

    @classmethod
    def from_dict(cls, d: dict) -> "FilterSpecResponse":
        schema = d.get("schema") or {}
        if not isinstance(schema, dict):
            schema = {}
        raw_id = schema.get("id")
        raw_version = schema.get("version")
        return cls(
            version=int(d.get("version", 0)),
            etag=str(d.get("etag", "")),
            listing_shape=dict(d.get("listing_shape") or {}),
            filters=list(d.get("filters") or []),
            schema_id=str(raw_id) if raw_id else None,
            schema_version=int(raw_version) if raw_version is not None else None,
        )


@dataclass(frozen=True)
class ListingSchemaReference:
    """The listing schema an RFQ declaration was derived from: its ``id``, the
    filter specification's ``version``, and that specification's ``etag``."""

    id: str
    version: int
    etag: str


@dataclass
class RfqDeclarationResponse:
    """Response from GET /rfqs/filter-spec: the registry's RFQ declaration.

    ``rfq_shape`` is the JSON Schema of an RFQ body, so a client validates one
    before sending it; ``filters`` is the vocabulary of RFQ search; and ``etag``
    is a stable hash of the declaration.
    """

    version: int
    etag: str
    derived_from: ListingSchemaReference
    rfq_shape: dict
    filters: list[dict]

    @classmethod
    def from_dict(cls, d: dict) -> "RfqDeclarationResponse":
        derived_from = d["derived_from"]
        return cls(
            version=int(d["version"]),
            etag=str(d["etag"]),
            derived_from=ListingSchemaReference(
                id=str(derived_from["id"]),
                version=int(derived_from["version"]),
                etag=str(derived_from["etag"]),
            ),
            rfq_shape=dict(d["rfq_shape"]),
            filters=list(d["filters"]),
        )


#: The fields the registry lays over an RFQ's published request in what it serves.
_RFQ_SUMMARY_FIELDS = frozenset({"rfq_id", "state", "created_at"})
_RFQ_DETAIL_FIELDS = _RFQ_SUMMARY_FIELDS | {
    "registry",
    "version",
    "latest_respond_by",
    "buyer_reference",
    "replacement",
    "note",
    "responses",
}


@dataclass(frozen=True)
class RfqResponseView:
    """A response to an RFQ as its parties see it, which never carries a contact.

    ``respondent_reference`` is opaque and scoped to the response: the owner
    names it to dismiss or select the response, its respondent to withdraw it.
    ``state`` is ``pending``, ``withdrawn``, ``dismissed``, ``selected``,
    ``closed`` or ``expired``; ``introduction_id`` names the introduction a
    selection made, ``None`` before one.
    """

    response_id: str
    rfq_id: str
    respondent_reference: str
    state: str
    node_count: int | None
    created_at: str
    introduction_id: str | None

    @classmethod
    def from_dict(cls, d: dict) -> "RfqResponseView":
        return cls(
            response_id=str(d["response_id"]),
            rfq_id=str(d["rfq_id"]),
            respondent_reference=str(d["respondent_reference"]),
            state=str(d["state"]),
            node_count=None if d["node_count"] is None else int(d["node_count"]),
            created_at=str(d["created_at"]),
            introduction_id=None if d["introduction_id"] is None else str(d["introduction_id"]),
        )


@dataclass(frozen=True)
class RfqSummary:
    """An RFQ as search finds it: the published request, which carries no note
    and no party reference, beside its id, state and creation time.

    ``request`` is the published request's own fields -- ``requirements``,
    ``node_count``, ``regions`` and so on, as the RFQ states them -- with
    ``respond_by``, which the registry sets when the RFQ states none.
    """

    rfq_id: str
    state: str
    created_at: str
    respond_by: str
    request: dict[str, Any]

    @classmethod
    def from_dict(cls, d: dict) -> "RfqSummary":
        return cls(
            rfq_id=str(d["rfq_id"]),
            state=str(d["state"]),
            created_at=str(d["created_at"]),
            respond_by=str(d["respond_by"]),
            request={key: value for key, value in d.items() if key not in _RFQ_SUMMARY_FIELDS},
        )


@dataclass(frozen=True)
class RfqDetail:
    """An RFQ as its detail serves it, which always carries ``note``, ``None``
    when the RFQ has none.

    ``buyer_reference`` is opaque and scoped to this RFQ; ``replacement`` is the
    RFQ its owner named on closing it, for a closed RFQ alone; ``version`` is what
    a deadline move names. ``responses`` are those its reader may see: every
    response to the owner, its own to a respondent, none to anyone else.
    """

    rfq_id: str
    registry: str
    state: str
    version: int
    created_at: str
    respond_by: str
    latest_respond_by: str
    buyer_reference: str
    replacement: str | None
    note: str | None
    responses: list[RfqResponseView]
    request: dict[str, Any]

    @classmethod
    def from_dict(cls, d: dict) -> "RfqDetail":
        return cls(
            rfq_id=str(d["rfq_id"]),
            registry=str(d["registry"]),
            state=str(d["state"]),
            version=int(d["version"]),
            created_at=str(d["created_at"]),
            respond_by=str(d["respond_by"]),
            latest_respond_by=str(d["latest_respond_by"]),
            buyer_reference=str(d["buyer_reference"]),
            replacement=None if d["replacement"] is None else str(d["replacement"]),
            note=None if d["note"] is None else str(d["note"]),
            responses=[RfqResponseView.from_dict(item) for item in d["responses"]],
            request={key: value for key, value in d.items() if key not in _RFQ_DETAIL_FIELDS},
        )


@dataclass(frozen=True)
class RfqSearchResponse:
    """Response from GET /rfqs: one page of open RFQs, and ``count``, how many
    pass the search's filters in all."""

    items: list[RfqSummary]
    count: int

    @classmethod
    def from_dict(cls, d: dict) -> "RfqSearchResponse":
        return cls(items=[RfqSummary.from_dict(item) for item in d["items"]], count=int(d["count"]))


@dataclass(frozen=True)
class RfqOwnEntry:
    """One of the caller's own RFQs: ``request_id`` is the ``Market-Request-ID``
    of the create that made it, so a caller whose create went unanswered finds
    whether it applied."""

    rfq_id: str
    state: str
    respond_by: str
    version: int
    created_at: str
    request_id: str

    @classmethod
    def from_dict(cls, d: dict) -> "RfqOwnEntry":
        return cls(
            rfq_id=str(d["rfq_id"]),
            state=str(d["state"]),
            respond_by=str(d["respond_by"]),
            version=int(d["version"]),
            created_at=str(d["created_at"]),
            request_id=str(d["request_id"]),
        )


@dataclass(frozen=True)
class RfqOwnList:
    """Response from GET /rfqs/own: one page of the caller's RFQs in every state,
    and ``count``, how many it holds in all."""

    items: list[RfqOwnEntry]
    count: int

    @classmethod
    def from_dict(cls, d: dict) -> "RfqOwnList":
        return cls(items=[RfqOwnEntry.from_dict(item) for item in d["items"]], count=int(d["count"]))


@dataclass(frozen=True)
class RfqResponseOwnEntry:
    """One of the caller's own responses: ``request_id`` is the
    ``Market-Request-ID`` of the response that made it, so a respondent whose
    response went unanswered finds whether it applied."""

    response: RfqResponseView
    request_id: str

    @classmethod
    def from_dict(cls, d: dict) -> "RfqResponseOwnEntry":
        return cls(response=RfqResponseView.from_dict(d), request_id=str(d["request_id"]))


@dataclass(frozen=True)
class RfqResponseOwnList:
    """Response from GET /rfqs/responses/own: one page of the caller's responses
    in every state, and ``count``, how many it holds in all."""

    items: list[RfqResponseOwnEntry]
    count: int

    @classmethod
    def from_dict(cls, d: dict) -> "RfqResponseOwnList":
        return cls(items=[RfqResponseOwnEntry.from_dict(item) for item in d["items"]], count=int(d["count"]))


@dataclass(frozen=True)
class RfqIntroduction:
    """An RFQ introduction as one of its pair reads it: the other party's
    contact, and the retention disclosure under which the registry keeps both."""

    introduction_id: str
    rfq_id: str
    respondent_reference: str
    counterparty_contact: dict[str, str]
    revealed_at: str
    retention: dict[str, Any]

    @classmethod
    def from_dict(cls, d: dict) -> "RfqIntroduction":
        return cls(
            introduction_id=str(d["introduction_id"]),
            rfq_id=str(d["rfq_id"]),
            respondent_reference=str(d["respondent_reference"]),
            counterparty_contact={str(key): str(value) for key, value in d["counterparty_contact"].items()},
            revealed_at=str(d["revealed_at"]),
            retention=dict(d["retention"]),
        )


@dataclass(frozen=True)
class RfqIntroductionEnded:
    """An ended RFQ introduction: when its contacts were deleted, for both of its
    pair. A read of it then is refused 410 with the same ``code``."""

    code: str
    introduction_id: str
    payloads_deleted_at: str

    @classmethod
    def from_dict(cls, d: dict) -> "RfqIntroductionEnded":
        return cls(
            code=str(d["code"]),
            introduction_id=str(d["introduction_id"]),
            payloads_deleted_at=str(d["payloads_deleted_at"]),
        )


@dataclass(frozen=True)
class RfqConsentRecordView:
    """The registry's record of a consenting response or selection, as its
    administrator reads it: who signed, the request, the counterparty named and
    the disclosure echoed. It holds no contact."""

    kind: str
    principal: str
    account_issuer: str | None
    account_subject: str | None
    request_id: str
    signed_at: int
    counterparty: str
    disclosed: dict[str, Any]
    consent: bool

    @classmethod
    def from_dict(cls, d: dict) -> "RfqConsentRecordView":
        return cls(
            kind=str(d["kind"]),
            principal=str(d["principal"]),
            account_issuer=d.get("account_issuer"),
            account_subject=d.get("account_subject"),
            request_id=str(d["request_id"]),
            signed_at=int(d["signed_at"]),
            counterparty=str(d["counterparty"]),
            disclosed=dict(d["disclosed"]),
            consent=bool(d["consent"]),
        )


@dataclass(frozen=True)
class RfqAdministratorResponse:
    """A response to an RFQ as its administrator reads it: its respondent's
    principal beside its reference, its state, and its consent records."""

    response_id: str
    respondent_principal: str
    respondent_reference: str
    state: str
    node_count: int | None
    created_at: str
    settled_at: str | None
    introduction_id: str | None
    consents: list[RfqConsentRecordView]

    @classmethod
    def from_dict(cls, d: dict) -> "RfqAdministratorResponse":
        return cls(
            response_id=str(d["response_id"]),
            respondent_principal=str(d["respondent_principal"]),
            respondent_reference=str(d["respondent_reference"]),
            state=str(d["state"]),
            node_count=d.get("node_count"),
            created_at=str(d["created_at"]),
            settled_at=d.get("settled_at"),
            introduction_id=d.get("introduction_id"),
            consents=[RfqConsentRecordView.from_dict(consent) for consent in d["consents"]],
        )


@dataclass(frozen=True)
class RfqAdministratorView:
    """``GET /admin/rfqs/{rfq_id}`` and a takedown's answer: the RFQ, its stored
    body, the create's request record, which verifies against that body offline,
    and each response with its consent records; never a contact."""

    rfq_id: str
    state: str
    version: int
    owner_principal: str
    buyer_reference: str
    created_at: str
    respond_by: str
    latest_respond_by: str
    closed_at: str | None
    taken_down_at: str | None
    ended_at: str | None
    replacement: str | None
    body: str
    request: dict[str, Any]
    create_record: dict[str, Any] | None
    responses: list[RfqAdministratorResponse]

    @classmethod
    def from_dict(cls, d: dict) -> "RfqAdministratorView":
        return cls(
            rfq_id=str(d["rfq_id"]),
            state=str(d["state"]),
            version=int(d["version"]),
            owner_principal=str(d["owner_principal"]),
            buyer_reference=str(d["buyer_reference"]),
            created_at=str(d["created_at"]),
            respond_by=str(d["respond_by"]),
            latest_respond_by=str(d["latest_respond_by"]),
            closed_at=d.get("closed_at"),
            taken_down_at=d.get("taken_down_at"),
            ended_at=d.get("ended_at"),
            replacement=d.get("replacement"),
            body=str(d["body"]),
            request=dict(d["request"]),
            create_record=d.get("create_record"),
            responses=[RfqAdministratorResponse.from_dict(response) for response in d["responses"]],
        )


@dataclass
class WriteAccessCheckResponse:
    """Response from POST /api/v1/write-access/check: the presented key grants a
    write. A key that grants none is refused, so a response is only ever
    ``granted``; ``write_key_required`` states whether the registry requires a
    write key for its writes, which the check judges the key regardless of."""

    granted: bool
    scope: str
    key_id: int
    write_key_required: bool

    @classmethod
    def from_dict(cls, d: dict) -> "WriteAccessCheckResponse":
        # Never read by truthiness: the text "false" would read as true.
        for name in ("granted", "write_key_required"):
            if not isinstance(d[name], bool):
                raise ValueError(f"{name} must be a boolean")
        return cls(
            granted=d["granted"],
            scope=str(d["scope"]),
            key_id=int(d["key_id"]),
            write_key_required=d["write_key_required"],
        )


@dataclass
class ValidatePublishResponse:
    """Response from POST /api/v1/listings/validate-publish."""

    valid: bool
    listing_id: str
    accepted_escrows_count: int = 0
    settlement_options_count: int = 0
    errors: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict) -> "ValidatePublishResponse":
        known = {
            "valid",
            "listing_id",
            "accepted_escrows_count",
            "settlement_options_count",
            "errors",
        }
        return cls(
            valid=bool(d.get("valid", False)),
            listing_id=d.get("listing_id", ""),
            accepted_escrows_count=int(d.get("accepted_escrows_count", 0)),
            settlement_options_count=int(d.get("settlement_options_count", 0)),
            errors=list(d.get("errors", [])),
            extra={k: v for k, v in d.items() if k not in known},
        )
