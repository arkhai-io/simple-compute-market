"""The lease-ready evidence a storefront answers: its wire model, the service that serves it,
and its reader's check.

A storefront serves a deal's lease-ready evidence by its digest, signed with the
storefront's own proof, to the deal's parties only, each under its own role: the
buyer as ``buyer``, the claimant as ``seller``, the seller's administrator as
``admin``. An Alkahest deal publishes the digest on a public chain
and the evidence names the deal's parties, which is why the body is not public.

The service is framework-free; the storefront's handler supplies its collaborators.
"""

from __future__ import annotations

import base64
import re
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from .evidence import (
    BareMetalLeaseReadyEvidenceDocument,
    CanonicalPrincipal,
    canonical_bare_metal_json,
)

# -- wire model ---------------------------------------------------------------

EVIDENCE_SIGNATURE_PROTOCOL = "arkhai.bare-metal-evidence-signature.v1"


class BareMetalSignedLeaseReadyEvidence(BaseModel):
    """The evidence, the storefront that holds it, and its proof over the body."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    protocol: Literal["arkhai.bare-metal-evidence-signature.v1"] = (
        EVIDENCE_SIGNATURE_PROTOCOL
    )
    seller_principal: CanonicalPrincipal
    evidence: BareMetalLeaseReadyEvidenceDocument
    # URL-safe base64, unpadded, of the seller's signature over the evidence's
    # canonical JSON.
    proof: str


# -- the evidence a request names ---------------------------------------------

_HEX_DIGEST = re.compile(r"^[0-9a-f]{64}$")


class BareMetalEvidenceContractError(ValueError):
    """A digest that names no evidence, or an answer that holds none."""


def evidence_resource(evidence_digest: str) -> str:
    """The resource a request signs: the digest's 64 hex characters.

    Accepts the digest with or without its ``sha256:`` prefix.
    """
    value = evidence_digest.removeprefix("sha256:")
    if _HEX_DIGEST.fullmatch(value) is None:
        raise BareMetalEvidenceContractError(
            "an evidence digest is 64 lower-case hex characters"
        )
    return value


# -- route service ------------------------------------------------------------


class BareMetalEvidenceRouteError(Exception):
    """A refusal, carrying the HTTP status and detail the binding answers with."""

    def __init__(self, status_code: int, detail: Any) -> None:
        super().__init__(str(detail))
        self.status_code = status_code
        self.detail = detail


class BareMetalEvidenceRouteService:
    """Find a deal's evidence, say who may read it, and sign it for them."""

    def __init__(
        self,
        *,
        load_evidence: Callable[
            [str], Awaitable[BareMetalLeaseReadyEvidenceDocument | None]
        ],
        seller_principal: CanonicalPrincipal,
        sign: Callable[[bytes], bytes],
        admin_principals: tuple[CanonicalPrincipal, ...],
    ) -> None:
        self._load = load_evidence
        self._seller = seller_principal
        self._sign = sign
        self._admins = tuple(admin_principals)

    async def evidence(
        self, evidence_digest: str
    ) -> BareMetalLeaseReadyEvidenceDocument:
        """The evidence the path's digest names, or a 404 refusal."""
        try:
            resource = evidence_resource(evidence_digest)
        except BareMetalEvidenceContractError as exc:
            raise BareMetalEvidenceRouteError(404, "evidence not found") from exc
        evidence = await self._load("sha256:" + resource)
        if evidence is None:
            raise BareMetalEvidenceRouteError(404, "evidence not found")
        return evidence

    def readers(
        self, evidence: BareMetalLeaseReadyEvidenceDocument
    ) -> Mapping[str, tuple[CanonicalPrincipal, ...]]:
        """Who may read ``evidence``, by the role each signs as."""
        readers: dict[str, tuple[CanonicalPrincipal, ...]] = {
            "buyer": (evidence.buyer_principal,),
            "seller": (evidence.claimant_principal,),
            "admin": self._admins,
        }
        return readers

    def respond(
        self, evidence: BareMetalLeaseReadyEvidenceDocument
    ) -> BareMetalSignedLeaseReadyEvidence:
        """The evidence with the storefront's proof over its canonical form."""
        proof = (
            base64.urlsafe_b64encode(self._sign(evidence.canonical_bytes))
            .rstrip(b"=")
            .decode("ascii")
        )
        return BareMetalSignedLeaseReadyEvidence(
            seller_principal=self._seller, evidence=evidence, proof=proof
        )


# -- a reader's check ---------------------------------------------------------


def signed_lease_ready_evidence(
    answer: Any, evidence_digest: str
) -> BareMetalSignedLeaseReadyEvidence:
    """The evidence in ``answer``, a storefront's answer as JSON, held to be the
    evidence ``evidence_digest`` names.

    Raises ``ValueError`` where ``answer`` holds no evidence, holds one that is
    malformed, or holds another than the one asked for.
    """

    if not isinstance(answer, dict) or "evidence" not in answer:
        raise BareMetalEvidenceContractError("response has no evidence object")
    canonical_bytes = canonical_bare_metal_json(answer["evidence"]).encode("utf-8")
    document = BareMetalLeaseReadyEvidenceDocument(
        canonical_bytes, "sha256:" + evidence_resource(evidence_digest)
    )
    return BareMetalSignedLeaseReadyEvidence.model_validate(
        {**answer, "evidence": document}
    )


__all__ = [
    "BareMetalEvidenceContractError",
    "BareMetalEvidenceRouteError",
    "BareMetalEvidenceRouteService",
    "BareMetalSignedLeaseReadyEvidence",
    "EVIDENCE_SIGNATURE_PROTOCOL",
    "evidence_resource",
    "signed_lease_ready_evidence",
]
