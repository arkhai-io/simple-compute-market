"""The authority's wire models; each class docstring enters the served OpenAPI document."""

from __future__ import annotations

from functools import cache
import unicodedata
from typing import Annotated, Any, ClassVar, Literal
from urllib.parse import urlsplit

from market_identity import Identity
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StrictBool,
    StrictInt,
    StringConstraints,
    create_model,
    field_validator,
    model_serializer,
)

from arkhai_api.issuance import (
    ACCEPTED_TERMS_FIELDS,
    ADDRESS_FIELDS,
    DIGEST_PATTERN,
    RESULT_SCHEMA_PATTERN,
    RequestCharge,
    IssuanceRequest,
    IssuanceResult,
    KeyDisposition,
    issuance_request_model,
    issuance_result_model,
    omit_unset,
)
from arkhai_api.labels import IssuanceLabel

__all__ = [
    "AdjustRequest",
    "ConsumeBatchItem",
    "ConsumeBatchRequest",
    "ConsumeBatchResponse",
    "ConsumeOutcome",
    "ConsumeRefusal",
    "ConsumeRequest",
    "GrantListResponse",
    "IssuanceLabel",
    "IssuanceRequest",
    "IssuanceResponse",
    "IssuanceResult",
    "KeyDisposition",
    "KeyListResponse",
    "Route",
    "RouteCapacity",
    "RouteDefinitionProblem",
    "RouteDefinitionsDiff",
    "RouteDefinitionsExportResponse",
    "RouteDefinitionsImportRequest",
    "RouteDefinitionsImportResponse",
    "RouteDocument",
    "RouteEndpoint",
    "RouteListResponse",
    "RouteResource",
    "ServiceIdentity",
    "UsageListResponse",
    "VerifyRequest",
    "VerifyResponse",
    "issuance_request_model",
    "issuance_response_model",
    "issuance_result_model",
]


class IssuanceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema: str = Field(pattern=RESULT_SCHEMA_PATTERN)
    fulfillment_id: str
    grant_id: str
    negotiation_id: str
    owner: Identity
    service: str
    resource_id: str
    quantity: int
    key_mode: Literal["new", "existing"]
    key_id: str
    balance: int
    request_digest: str
    committed_at_unix: int
    capacity_reservation_id: str | None = None
    already_issued: bool = False
    secret: str | None = Field(default=None, repr=False)
    base_url: str | None = None

    # Unannotated: a return annotation would replace the published serialisation schema.
    @model_serializer(mode="wrap")
    def _omit_unset_address(self, handler: SerializerFunctionWrapHandler):
        return omit_unset(handler(self), ADDRESS_FIELDS)


@cache
def issuance_response_model(label: IssuanceLabel) -> type[IssuanceResponse]:
    schema = label.issuance_result_schema
    addressed = label.addressed_issuance_result_schema
    return create_model(
        "IssuanceResponse",
        __base__=IssuanceResponse,
        schema=(Literal[schema, addressed], schema),  # type: ignore[valid-type]
    )


# A caller's expected key scope, sent with verify, consume, and each batched
# consume; a request that names neither is the unscoped request and is
# answered as one.
_SCOPE_FIELDS = ("service", "resource_id")


class ConsumeRequest(BaseModel):
    """One consumption. Its idempotency key is required: the service recognises
    a repeat of the consumption by it and charges it once."""

    amount: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=255)
    service: str | None = Field(default=None, min_length=1, max_length=255)
    resource_id: str | None = Field(default=None, min_length=1, max_length=255)

    # Unannotated: a return annotation would replace the published serialisation schema.
    @model_serializer(mode="wrap")
    def _omit_unset_scope(self, handler: SerializerFunctionWrapHandler):
        return omit_unset(handler(self), _SCOPE_FIELDS)


class ConsumeBatchItem(BaseModel):
    key_id: str = Field(min_length=1)
    amount: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=255)
    service: str | None = Field(default=None, min_length=1, max_length=255)
    resource_id: str | None = Field(default=None, min_length=1, max_length=255)

    @model_serializer(mode="wrap")
    def _omit_unset_scope(self, handler: SerializerFunctionWrapHandler):
        return omit_unset(handler(self), _SCOPE_FIELDS)


class ConsumeBatchRequest(BaseModel):
    items: list[ConsumeBatchItem]


class ConsumeBatchResponse(BaseModel):
    results: list[dict[str, Any]]


class ConsumeOutcome(BaseModel):
    """One consumption's outcome: an accepted charge, a duplicate of one, or a refusal's reason."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    balance: int
    consumed: int = 0
    duplicate: bool = False
    reason: str | None = None


class ConsumeRefusal(BaseModel):
    """The body of a refused consume.

    ``error`` is one of `CONSUME_REFUSALS`, the refusals of a key or its
    credit, or `CHARGE_MISMATCH`, an amount other than the key's pinned charge.
    """

    model_config = ConfigDict(extra="forbid")

    error: str
    balance: int


class VerifyRequest(BaseModel):
    secret: str = Field(min_length=1)
    service: str | None = Field(default=None, min_length=1, max_length=255)
    resource_id: str | None = Field(default=None, min_length=1, max_length=255)

    @model_serializer(mode="wrap")
    def _omit_unset_scope(self, handler: SerializerFunctionWrapHandler):
        return omit_unset(handler(self), _SCOPE_FIELDS)


class VerifyResponse(BaseModel):
    """A key's verification; a pinned key's accepted terms, digest, and charge, omitted when unpinned."""

    model_config = ConfigDict(extra="forbid")

    valid: bool
    status: str | None
    balance: int
    accepted_terms: dict[str, Any] | None = None
    terms_digest: str | None = Field(default=None, pattern=DIGEST_PATTERN)
    request_charge: RequestCharge | None = None

    @model_serializer(mode="wrap")
    def _omit_unset_terms(self, handler: SerializerFunctionWrapHandler):
        return omit_unset(handler(self), ACCEPTED_TERMS_FIELDS)


class AdjustRequest(BaseModel):
    delta: int
    reason: str | None = None


class KeyListResponse(BaseModel):
    keys: list[dict[str, Any]]
    total: int


class GrantListResponse(BaseModel):
    grants: list[dict[str, Any]]
    total: int


class UsageListResponse(BaseModel):
    events: list[dict[str, Any]]
    total: int


# A block's service identity, bounded as an issuance's service is. Whether it
# may carry surrounding whitespace is the authority's to judge, against the
# grants a resource already records.
ServiceIdentity = Annotated[str, StringConstraints(min_length=1, max_length=255)]


class RouteResource(BaseModel):
    """What a route serves, as its domain states it.

    A domain binds ``kind`` to the literal naming this block's own contract,
    names it as ``KIND``, and answers its service identity, a
    `ServiceIdentity` field: the one fact a grant names and a pool holds once
    among its enabled routes.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    KIND: ClassVar[str]

    kind: str

    @property
    def service_identity(self) -> str:
        raise NotImplementedError


class RouteCapacity(BaseModel):
    """The credits a route may sell."""

    model_config = ConfigDict(extra="forbid")

    units: StrictInt = Field(ge=0)


class RouteEndpoint(BaseModel):
    """The address buyers call, kept as given and never probed.

    An absolute ``http`` or ``https`` URL with a host, holding no whitespace or
    control character, no credentials, no query and no fragment, and any port
    it states in range.
    """

    model_config = ConfigDict(extra="forbid")

    base_url: str = Field(min_length=1, max_length=2048)

    @field_validator("base_url")
    @classmethod
    def _absolute_http_url(cls, value: str) -> str:
        if any(character.isspace() or unicodedata.category(character) == "Cc" for character in value):
            raise ValueError("base_url must hold no whitespace or control character")
        try:
            parts = urlsplit(value)
            host = parts.hostname
            # Reading the port refuses one that is not a number in range.
            port = parts.port
        except ValueError as exc:
            raise ValueError("base_url must be an absolute http or https URL with a port in range") from exc
        if parts.scheme not in {"http", "https"} or not host:
            raise ValueError("base_url must be an absolute http or https URL")
        if port == 0 or parts.netloc.endswith(":"):
            raise ValueError("base_url must state a port in range")
        if "@" in parts.netloc:
            raise ValueError("base_url must carry no credentials")
        if "?" in value or "#" in value:
            raise ValueError("base_url must carry no query and no fragment")
        return value


class RouteDocument(BaseModel):
    """One route, registered whole: an omitted ``enabled`` enables it.

    ``resource`` is the domain's block, which the authority validates by its
    ``kind``.
    """

    model_config = ConfigDict(extra="forbid")

    pool_id: str = Field(min_length=1, max_length=255)
    capacity: RouteCapacity
    enabled: StrictBool = True
    endpoint: RouteEndpoint
    resource: dict[str, Any]


class Route(RouteDocument):
    """A registered route, and one entry of a route-definitions document."""

    # Any identity a release could have declared a resource under: one path segment.
    route_id: str = Field(min_length=1, max_length=255, pattern=r"^[^/]+$")

    @field_validator("route_id")
    @classmethod
    def _addressable(cls, value: str) -> str:
        if value in {".", ".."}:
            raise ValueError("route_id must not be '.' or '..'")
        if any(ord(character) < 0x20 or ord(character) == 0x7F for character in value):
            raise ValueError("route_id must hold no ASCII control character")
        return value


class RouteListResponse(BaseModel):
    routes: list[Route]
    total: int


class RouteDefinitionProblem(BaseModel):
    """One problem found in a route-definitions document."""

    path: str
    code: str
    message: str


class RouteDefinitionsDiff(BaseModel):
    """What applying a document changes, by route. A route the document does
    not name is kept, so there is no removed list."""

    created: list[str] = Field(default_factory=list)
    updated: list[str] = Field(default_factory=list)
    unchanged: list[str] = Field(default_factory=list)


class RouteDefinitionsImportRequest(BaseModel):
    yaml_text: str = Field(description="Route-definitions YAML with a top-level 'routes' list.")
    validate_only: bool = Field(
        default=False,
        description="Report the problems and the planned changes without applying either.",
    )


class RouteDefinitionsExportResponse(BaseModel):
    yaml_text: str = Field(
        description="Every registered route as a route-definitions document, which applies unchanged."
    )


class RouteDefinitionsImportResponse(BaseModel):
    applied: bool
    diff: RouteDefinitionsDiff
    problems: list[RouteDefinitionProblem] = Field(default_factory=list)
