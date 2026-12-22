"""Payments fee quotes: the terms a quote is bound to, its types, and its one verifier.

The service fee of a new paid checkout is the payments service's decision,
stated in a signed quote for the mandate's pre-fee terms. Both parties verify
the quote through :func:`verify_fee_quote`, which checks every binding but the
caller's own account and returns a fully bound :class:`VerifiedFeeQuote` or a
stated :class:`FeeQuoteRefused`; the caller then checks that its own account is
the terms' payee or payer. The verifier reads no clock: whether a quote is
still active is the payments service's answer, not the verifier's.

:class:`FeeQuotePort` is the kit's port to the payments service's quote routes,
and a quote's signature is checked over :data:`FEE_QUOTE_PROTOCOL`'s frame,
which is this kit's own: no fee-quote contract of the payments service is
vendored here, so the kit's double, not the service, is what signs that frame.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from market_identity import Identity as MarketplaceIdentity
from market_identity import IdentityScheme, frame_fields, get_identity_verifier
from market_identity import SignatureProof as MarketplaceSignatureProof
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from market_arkhai_payments.canonical import jcs_bytes, jcs_sha256, wire_json
from market_arkhai_payments.models import Fee, Identity, Mandate, SignatureProof
from market_arkhai_payments.receipts import ReceiptIdentity, transaction_id

FEE_QUOTE_PROTOCOL = "arkhai.payments.fee-quote.v1"
"""The protocol tag a quote's signature frame carries."""

_SHA256_HEX = r"^[0-9a-f]{64}$"
#: The largest integer every JSON reader holds exactly.
_MAX_SAFE_INTEGER = 9007199254740991


def pre_fee_terms(mandate: Mandate | Mapping[str, Any]) -> dict[str, Any]:
    """The mandate's terms a quote is requested for: the mandate without its fee.

    Every party derives the same mandate from the accepted Agreement, so every
    party computes the same terms whatever fee each would put in it.
    """

    terms = dict(wire_json(Mandate.model_validate(mandate)))
    del terms["fee"]
    return terms


def terms_hash(mandate: Mandate | Mapping[str, Any]) -> str:
    """The reference a quote is bound to: SHA-256 of the RFC 8785 pre-fee terms."""

    return jcs_sha256(pre_fee_terms(mandate))


class _StrictFee(Fee):
    """The quote's fee read as signed: a number, never its string form.

    The generated :class:`Fee` carries no strictness, and a strict outer model
    does not reach into it, so the quote's own field states it.
    """

    model_config = ConfigDict(extra="forbid", strict=True)


class FeeQuote(BaseModel):
    """What the payments service signs for one quote."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    terms: str = Field(pattern=_SHA256_HEX)
    transaction: str = Field(pattern=_SHA256_HEX)
    fee: _StrictFee
    at: int = Field(ge=0, le=_MAX_SAFE_INTEGER)
    termSeconds: int = Field(gt=0, le=_MAX_SAFE_INTEGER)
    expires: int = Field(ge=0, le=_MAX_SAFE_INTEGER)
    issuedAt: int = Field(ge=0, le=_MAX_SAFE_INTEGER)
    issuer: Identity
    livemode: bool


class SignedFeeQuote(BaseModel):
    """A quote and the payments service's signature over it."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    quote: FeeQuote
    proof: SignatureProof


FeeQuoteStatus = Literal["active", "expired"]


@dataclass(frozen=True, slots=True)
class FeeQuoteAnswer:
    """A payments answer holding a signed quote.

    ``signed_json`` is the signed quote as read, in its RFC 8785 form: the
    values the payments service sent, so it verifies as the answer did.
    """

    status: FeeQuoteStatus
    signed: SignedFeeQuote
    signed_json: str


@dataclass(frozen=True, slots=True)
class FeeQuoteRefused:
    """Why an answer is not a usable quote, or a quote does not verify.

    Every refusal is one the payments integration, not the counterparty, must
    explain: the terms are each party's own derivation.
    """

    reason: str


@dataclass(frozen=True, slots=True)
class VerifiedFeeQuote:
    """A quote verified against every binding of the mandate derived with its fee.

    ``signed_json`` is the signed quote as read, in its RFC 8785 form, which
    each party keeps as its evidence of the fee the payments service promised.
    """

    signed: SignedFeeQuote
    signed_json: str
    mandate: Mandate
    terms_hash: str
    transaction_id: str

    @property
    def fee_bps(self) -> int:
        return self.signed.quote.fee.bps

    @property
    def deadline(self) -> int:
        return self.signed.quote.expires


class FeeQuotePort(Protocol):
    """The payments service's quote routes, as this kit reaches them.

    Each call is blocking, made off the event loop, and answers the response
    body as read. A refusal is raised as ``PaymentsAPIError``, and a call whose
    outcome is unknown, such as a response lost in transit, as
    ``PaymentsTransportError``; an identical repeat of :meth:`create` answers
    the quote first issued.
    """

    def create(self, payee: str, request: Mapping[str, Any]) -> bytes:
        """Create the quote for ``request``'s terms as the payee account ``payee``."""
        ...

    def read(self, payer: str, terms: str) -> bytes:
        """Read the quote for a terms hash as the payer account ``payer``."""
        ...


def fee_quote_request(mandate: Mandate, *, at: int, term_seconds: int) -> dict[str, Any]:
    """The create request for a mandate's pre-fee terms and its attested acceptance."""

    return {"terms": pre_fee_terms(mandate), "acceptance": {"at": at, "termSeconds": term_seconds}}


def _unrepeated(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """A JSON object's members, refusing a name it states twice.

    A reader that keeps one of the two reads another document than a reader that
    keeps the other, so an answer repeating a name says nothing this kit acts on.
    """

    members = dict(pairs)
    if len(members) != len(pairs):
        raise ValueError("a JSON object repeats a name")
    return members


def parse_fee_quote_answer(body: bytes) -> FeeQuoteAnswer | FeeQuoteRefused:
    """Read a quote answer: ``{"status": ..., "quote": <signed quote>}``.

    An empty or malformed body, an unknown status, and a signed statement of
    another kind, such as a receipt, are each refused with their reason.
    """

    if not body.strip():
        return FeeQuoteRefused("the payments service answered with an empty body")
    try:
        value = json.loads(body, object_pairs_hook=_unrepeated)
    except ValueError:
        return FeeQuoteRefused("the payments service answered with a malformed body")
    if not isinstance(value, dict) or set(value) != {"status", "quote"}:
        return FeeQuoteRefused("the payments service answered with a malformed body")
    status = value["status"]
    if status not in ("active", "expired"):
        return FeeQuoteRefused(f"the payments service answered an unknown quote status {status!r}")
    signed = value["quote"]
    if isinstance(signed, dict) and "proof" in signed and "quote" not in signed:
        kinds = sorted(str(key) for key in signed if key != "proof")
        return FeeQuoteRefused(
            "the payments service answered a signed statement of another kind: "
            + ", ".join(kinds)
        )
    try:
        parsed = SignedFeeQuote.model_validate_json(json.dumps(signed))
    except ValidationError:
        return FeeQuoteRefused("the payments service answered with a malformed quote")
    # The signature is checked over the parsed quote, and the evidence kept is the
    # answer as read, so the two must be one document: a value the model read
    # loosely, or filled in, would otherwise verify as something the service did
    # not send.
    if jcs_bytes(wire_json(parsed)) != jcs_bytes(signed):
        return FeeQuoteRefused("the payments service answered with a malformed quote")
    return FeeQuoteAnswer(
        status=status,
        signed=parsed,
        signed_json=jcs_bytes(signed).decode(),
    )


def fee_quote_message(quote: FeeQuote | Mapping[str, Any]) -> bytes:
    """The exact bytes a quote's signature covers, framed under :data:`FEE_QUOTE_PROTOCOL`."""

    body = wire_json(quote) if isinstance(quote, BaseModel) else dict(quote)
    return frame_fields((FEE_QUOTE_PROTOCOL, jcs_sha256(body)))


def _signature_valid(signed: SignedFeeQuote, pins: Sequence[ReceiptIdentity]) -> bool:
    quote = signed.quote
    for pin in pins:
        trusted = pin.identity
        if (
            not pin.valid_at(quote.issuedAt)
            or trusted.scheme != IdentityScheme.ED25519
            or quote.issuer.scheme != trusted.scheme.value
            or quote.issuer.identifier != trusted.identifier
        ):
            continue
        try:
            proof = MarketplaceSignatureProof.model_validate(wire_json(signed.proof))
            if get_identity_verifier(trusted.scheme).verify_signature(
                trusted, fee_quote_message(quote), proof.to_bytes()
            ):
                return True
        except (TypeError, ValueError, ValidationError):
            continue
    return False


def verify_fee_quote(
    answer: FeeQuoteAnswer,
    *,
    mandate: Mandate,
    at: int,
    term_seconds: int,
    trusted: MarketplaceIdentity | Sequence[ReceiptIdentity],
    livemode: bool,
) -> VerifiedFeeQuote | FeeQuoteRefused:
    """Verify a signed quote against the mandate derived with its fee.

    ``mandate`` is the caller's own derivation from the accepted Agreement,
    with the quote's fee; ``at`` and ``term_seconds`` are the acceptance
    instant and approval term the caller attests from the same Agreement. The
    quote verifies only when its issuer is a receipt identity valid at its
    ``issuedAt`` and its signature verifies under that identity; its mode is
    ``livemode``; its terms hash is the mandate's; its fee is the mandate's;
    its transaction is the mandate's transaction ID; and its ``at``,
    ``termSeconds`` and ``expires`` are the caller's, with ``expires`` the
    mandate's. Each caller adds its own role's account check.
    """

    pins = (
        (ReceiptIdentity(identity=trusted),)
        if isinstance(trusted, MarketplaceIdentity)
        else tuple(trusted)
    )
    quote = answer.signed.quote
    expected_terms = terms_hash(mandate)
    expected_transaction = transaction_id(mandate)
    if not _signature_valid(answer.signed, pins):
        return FeeQuoteRefused("the fee quote's issuer or signature does not verify")
    if quote.livemode is not livemode:
        return FeeQuoteRefused("the fee quote is for another mode")
    if quote.terms != expected_terms:
        return FeeQuoteRefused("the fee quote is bound to other terms")
    if quote.fee.bps != mandate.fee.bps:
        return FeeQuoteRefused("the fee quote's fee differs from the mandate's")
    if quote.transaction != expected_transaction:
        return FeeQuoteRefused("the fee quote names another transaction")
    if (
        quote.at != at
        or quote.termSeconds != term_seconds
        or quote.expires != at + term_seconds
        or quote.expires != mandate.expires
    ):
        return FeeQuoteRefused("the fee quote attests another acceptance or deadline")
    return VerifiedFeeQuote(
        signed=answer.signed,
        signed_json=answer.signed_json,
        mandate=mandate,
        terms_hash=expected_terms,
        transaction_id=expected_transaction,
    )


__all__ = [
    "FEE_QUOTE_PROTOCOL",
    "FeeQuote",
    "FeeQuoteAnswer",
    "FeeQuotePort",
    "FeeQuoteRefused",
    "FeeQuoteStatus",
    "SignedFeeQuote",
    "VerifiedFeeQuote",
    "fee_quote_message",
    "fee_quote_request",
    "parse_fee_quote_answer",
    "pre_fee_terms",
    "terms_hash",
    "verify_fee_quote",
]
