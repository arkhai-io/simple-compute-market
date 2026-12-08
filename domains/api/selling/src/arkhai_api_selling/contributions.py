"""What a storefront hands the selling library: one frozen bundle of its domain's contributions.

The library discovers or imports no domain.
"""

from __future__ import annotations

import enum
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from arkhai_api.issuance import IssuanceResult
from arkhai_api.labels import IssuanceLabel
from market_negotiation_runtime import Acceptance
from pydantic import BaseModel

_KIND = re.compile(r"^([a-z][a-z0-9_]*)\.v1$")
_TABLE_PREFIX = re.compile(r"^[a-z][a-z0-9_]*$")


def family_table(table_prefix: str, name: str) -> str:
    """A family table's name under a domain's prefix."""
    if not _TABLE_PREFIX.fullmatch(table_prefix):
        raise ValueError("table_prefix must be a lowercase SQL identifier")
    return f"{table_prefix}_{name}"


@dataclass(frozen=True)
class IssuanceSubject:
    """What a listing sells, as the authority's issuance command names it.

    ``endpoint`` is delivery metadata returned beside the key and never digested.
    ``accepted_terms``, ``terms_digest``, and ``request_charge`` are the accepted
    listing's terms for the authority to pin on the key; unset, nothing is pinned.
    """

    service: str
    resource_id: str | None
    endpoint: str | None = None
    accepted_terms: Mapping[str, Any] | None = None
    terms_digest: str | None = None
    request_charge: int | None = None


@dataclass(frozen=True)
class DeliveryContext:
    """The settlement a delivery issues from: the agreed mechanism and its stage's reference."""

    mechanism: str
    settlement_ref: str | None


@dataclass(frozen=True)
class QuotaSource:
    """The trusted quota resource a listing is created over."""

    site_id: str
    resource_id: str
    offering_mode: str


IssuanceProjection = Callable[[Mapping[str, Any]], IssuanceSubject]
"""Maps a listing's ``listing_resource`` to its issuance subject."""

PublicationMapping = Callable[[Mapping[str, Any], QuotaSource], Mapping[str, Any]]
"""Maps an operator's publication request and its quota source to a ``listing_resource``."""


@dataclass(frozen=True)
class RouteSource:
    """The projected route a listing is derived from."""

    site_id: str
    pool_id: str
    resource_id: str
    offering_mode: str


RouteListingMapping = Callable[[Mapping[str, Any], Mapping[str, Any], RouteSource], Mapping[str, Any]]
"""Maps a route's publication view, an offer's terms, and the route to a ``listing_resource``."""


@dataclass(frozen=True)
class RoutePublication:
    """How a domain's listings derive from its authority's routes.

    ``view_kind`` is the key the authority publishes a route's served facts
    under. ``identity_field`` names the service identity in that view and in an
    offer. ``served_facts`` are the view's other fields, which an offer may not
    state.
    """

    view_kind: str
    identity_field: str
    served_facts: frozenset[str]
    listing_resource: RouteListingMapping

    def __post_init__(self) -> None:
        if not self.view_kind.strip() or not self.identity_field.strip():
            raise ValueError("view_kind and identity_field must be non-empty")
        if self.identity_field in self.served_facts:
            raise ValueError("the identity field keys an offer and is no served fact")


PublicationGuard = Callable[[Mapping[str, Any]], str | None]
"""Returns why a ``listing_resource`` may not be published, or ``None``."""

AcceptanceHook = Callable[[Any, Acceptance], Awaitable[None]]
"""Runs with the storefront's repository before an acceptance is recorded."""

PublicResultExtension = Callable[
    [Mapping[str, Any], IssuanceResult, DeliveryContext], Mapping[str, Any]
]
"""Public fields a delivery carries beside its connection payload; never the secret."""


class ConsumptionRule(enum.Enum):
    """How the domain's gate charges an admitted request."""

    FIXED_PER_REQUEST = "fixed_per_request"


@dataclass(frozen=True)
class SellingContributions:
    """One domain's contributions to the selling library.

    ``kind`` is ``<schema>.v1``, from whose stem the envelope kinds and the
    opening guard's name are spelled; ``table_prefix`` names the domain's
    tables, its credentials reference, and the one refusal code that names it;
    ``refusal_noun`` is how refusal messages name what is sold.
    """

    label: IssuanceLabel
    kind: str
    offering_mode: str
    contribution_id: str
    table_prefix: str
    listing_schema: type[BaseModel]
    publication_mapping: PublicationMapping
    issuance_projection: IssuanceProjection
    consumption_rule: ConsumptionRule
    publication_guards: tuple[PublicationGuard, ...] = ()
    acceptance_hook: AcceptanceHook | None = None
    public_result_extension: PublicResultExtension | None = None
    refusal_noun: str = "credit"
    # Unset, the storefront derives no listing from a route, and every bound
    # listing is reconciled as its quota resource alone supports it.
    route_publication: RoutePublication | None = None

    def __post_init__(self) -> None:
        if not _KIND.fullmatch(self.kind):
            raise ValueError("kind must be a lowercase schema name followed by '.v1'")
        if not _TABLE_PREFIX.fullmatch(self.table_prefix):
            raise ValueError("table_prefix must be a lowercase SQL identifier")
        if not self.offering_mode.strip() or not self.contribution_id.strip():
            raise ValueError("offering_mode and contribution_id must be non-empty")
        if "listing_resource" not in self.listing_schema.model_fields:
            raise ValueError("listing_schema must carry a listing_resource field")

    @property
    def schema_name(self) -> str:
        match = _KIND.fullmatch(self.kind)
        assert match is not None
        return match.group(1)

    @property
    def settlement_evidence_kind(self) -> str:
        return f"{self.schema_name}.settlement-evidence.v1"

    @property
    def listing_source_kind(self) -> str:
        return f"{self.schema_name}.quota-listing.v1"

    @property
    def credentials_ref_prefix(self) -> str:
        return f"{self.table_prefix.replace('_', '-')}-credential.v1"

    def table(self, name: str) -> str:
        return family_table(self.table_prefix, name)
