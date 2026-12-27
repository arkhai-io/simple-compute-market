"""The route contract for the publication approval routes.

Two operations share one path, told apart by method: a ``POST`` records one
approval of one derivation key at one terms digest, and its signed resource is
that key, percent-encoded with no safe characters; a ``GET`` lists approvals and
the candidates awaiting one and acts on no one key, so it states no resource.
The storefront's binding and the kit's client both bind requests here, so the
two cannot disagree byte for byte.

An approval is an idempotent insert within the withdrawal epoch it names, and a
delayed retry arriving after a later withdrawal would be refused though its
request had been recorded, so the approve operation's outcome is recorded and an
exact retry answered with it; the list re-runs.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal
from urllib.parse import quote

from market_identity import EMPTY_BODY, ExactRetry
from pydantic import BaseModel, ConfigDict, Field

PUBLICATION_APPROVALS_PATH = "/api/v1/admin/publication-approvals"

APPROVE_OPERATION = "admin_approve_publication"
LIST_OPERATION = "admin_list_publication_approvals"

#: The role both operations admit.
ADMIN_ROLE = "admin"

#: The approve route's refusal codes.
CANDIDATE_UNKNOWN = "candidate_unknown"
CANDIDATE_UNAVAILABLE = "candidate_unavailable"
TERMS_DIGEST_MALFORMED = "terms_digest_malformed"
TERMS_DIGEST_STALE = "terms_digest_stale"

#: Why ``candidate_unavailable``: the key's offers were withdrawn after the
#: approved terms were previewed, or a listing holds a key its derived site
#: yields no candidate for.
WITHDRAWN_DURING_APPROVAL = "withdrawn_during_approval"
NO_CANDIDATE_DERIVED = "no_candidate_derived"

#: Each refusal code's HTTP status: an unavailable candidate is retryable.
REFUSAL_STATUS: Mapping[str, int] = MappingProxyType({
    CANDIDATE_UNKNOWN: 404,
    CANDIDATE_UNAVAILABLE: 503,
    TERMS_DIGEST_MALFORMED: 422,
    TERMS_DIGEST_STALE: 409,
})


@dataclass(frozen=True)
class PublicationApprovalRoute:
    """One operation's declaration, which a storefront's binding admits its
    requests under."""

    operation: str
    method: str
    roles: frozenset[str]
    exact_retry: ExactRetry
    has_target: bool


#: Every publication approval operation's declaration, by operation.
PUBLICATION_APPROVAL_ROUTES: Mapping[str, PublicationApprovalRoute] = MappingProxyType({
    route.operation: route
    for route in (
        PublicationApprovalRoute(
            APPROVE_OPERATION, "POST", frozenset({ADMIN_ROLE}), ExactRetry.RECORDED, True
        ),
        PublicationApprovalRoute(
            LIST_OPERATION, "GET", frozenset({ADMIN_ROLE}), ExactRetry.RERUN, False
        ),
    )
})


class PublicationApprovalContractError(ValueError):
    """A request that cannot be bound to one operation and resource."""


@dataclass(frozen=True)
class PublicationApprovalContract:
    """A request bound to its operation and resource: ``resource`` is the
    approved derivation key, or ``None`` for the list."""

    operation: str
    resource: str | None
    body: Any

    @property
    def route(self) -> PublicationApprovalRoute:
        return PUBLICATION_APPROVAL_ROUTES[self.operation]


def approval_resource(derivation_key: Any) -> str:
    """The resource an approve request signs: its derivation key."""
    if not isinstance(derivation_key, str) or not derivation_key:
        raise PublicationApprovalContractError(
            "a publication approval names a non-empty derivation_key"
        )
    return quote(derivation_key, safe="")


def publication_approval_contract(
    method: str, query: str, body: Any
) -> PublicationApprovalContract:
    """Bind one request to its operation, resource, and signed body. Neither
    operation takes a query."""
    method = method.upper()
    if query.removeprefix("?"):
        raise PublicationApprovalContractError("publication approval routes take no query")
    if method == "POST":
        if not isinstance(body, dict):
            raise PublicationApprovalContractError("an approval body must be an object")
        return PublicationApprovalContract(
            APPROVE_OPERATION, approval_resource(body.get("derivation_key")), body
        )
    if method == "GET":
        return PublicationApprovalContract(LIST_OPERATION, None, EMPTY_BODY)
    raise PublicationApprovalContractError(f"unsupported publication approval method {method}")


# -- the wire models ---------------------------------------------------------


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ApproveRequest(_Model):
    """An approval of one derivation key at one terms digest, in the withdrawal
    epoch its operator was shown. The digest's form is the route's to check, so
    a malformed one is refused with its own code. The epoch has no default and
    takes no other kind of value: a request naming none is never read as naming
    the current one."""

    derivation_key: str = Field(min_length=1)
    terms_digest: str
    epoch: int = Field(ge=0, strict=True)


class ApprovalRecord(_Model):
    derivation_key: str
    terms_digest: str
    epoch: int
    approved_by: str
    approved_at: str


class ApproveResponse(ApprovalRecord):
    """The approval of the key's current epoch; ``recorded`` is false when an
    earlier request already recorded it."""

    recorded: bool
    site_id: str | None = None


class FailedSite(_Model):
    site_id: str
    reason: str


class ApprovalRefusal(_Model):
    """Why an approval was refused: its stable ``code``, and what it names --
    the current digest of a stale one, the hold of an unavailable candidate,
    or every site whose derivation failed for an unmatched key."""

    code: Literal[
        "candidate_unknown", "candidate_unavailable", "terms_digest_malformed", "terms_digest_stale"
    ]
    message: str
    retryable: bool = False
    current_digest: str | None = None
    reason: str | None = None
    site_id: str | None = None
    failed_sites: list[FailedSite] = Field(default_factory=list)


class SiteApprovals(_Model):
    """One site's approvals, its candidates awaiting one, and those held.

    ``status`` is ``failed``, with its ``reason``, when the site's derivation
    failed: its lists are then what could not be derived, never an empty
    answer.
    """

    site_id: str
    status: Literal["derived", "failed"]
    reason: str | None = None
    approvals: list[ApprovalRecord] = Field(default_factory=list)
    awaiting: list[dict[str, Any]] = Field(default_factory=list)
    held: list[dict[str, Any]] = Field(default_factory=list)


class ApprovalListResponse(_Model):
    """Every configured site's approvals and candidates, and the approvals no
    derived candidate or listing of any site matches."""

    mode: Literal["automatic", "operator"]
    sites: list[SiteApprovals]
    unmatched_approvals: list[ApprovalRecord] = Field(default_factory=list)


__all__ = [
    "ADMIN_ROLE",
    "APPROVE_OPERATION",
    "CANDIDATE_UNAVAILABLE",
    "CANDIDATE_UNKNOWN",
    "LIST_OPERATION",
    "NO_CANDIDATE_DERIVED",
    "PUBLICATION_APPROVALS_PATH",
    "PUBLICATION_APPROVAL_ROUTES",
    "REFUSAL_STATUS",
    "TERMS_DIGEST_MALFORMED",
    "TERMS_DIGEST_STALE",
    "WITHDRAWN_DURING_APPROVAL",
    "ApprovalListResponse",
    "ApprovalRecord",
    "ApprovalRefusal",
    "ApproveRequest",
    "ApproveResponse",
    "FailedSite",
    "PublicationApprovalContract",
    "PublicationApprovalContractError",
    "PublicationApprovalRoute",
    "SiteApprovals",
    "approval_resource",
    "publication_approval_contract",
]
