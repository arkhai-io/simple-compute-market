"""Accepted bare-metal bindings in the caller's delivery-ordering transaction."""

import hashlib
import json
from datetime import datetime
from contextvars import ContextVar

from core_storefront.sqlite_client import read_listing_binding
from market_arkhai_payments import ARKHAI_PAYMENTS_MECHANISM, PaymentSettlementData
from market_capacity_publication import PoolBoundUnavailable, SiteProjectionState
from market_core.schemas import Agreement
from market_deal_lifecycle.adapters import PaymentSelector
from market_deal_lifecycle.terms import decode_terms
from market_deal_servicing import (
    DeliveryRecord,
    EndSession,
    EvidenceSession,
    PoolBound,
    PoolBoundReader,
    SellerDeal,
    SellerSession,
    registration_funding_bound,
)
from market_identity import CapturedEnvelope, Identity, canonical_json
from market_identity.records import principal_identity


# Request-local capture follows acceptance into asyncio.to_thread without ever
# sharing one buyer's signed message with another concurrent negotiation. The
# message is the admitted request's record and exact body, which the item keeps
# in place of headers.
acceptance_envelope: ContextVar[CapturedEnvelope | None] = ContextVar("bare_metal_acceptance", default=None)


def commitment_ref(agreement_bytes: bytes, settlement_data=None) -> str:
    """The commitment an accepted Agreement's servicing record is registered under.

    A payment deal commits to its mandate's transaction; any other deal to the
    digest of its canonical Agreement.
    """
    agreement = Agreement.model_validate_json(agreement_bytes)
    if agreement.settlement is not None and agreement.settlement.settlement_schema == ARKHAI_PAYMENTS_MECHANISM:
        data = PaymentSettlementData.parse(settlement_data)
        data.require_bound_to(json.loads(agreement_bytes))
        return data.transaction_id
    return hashlib.sha256(canonical_json(json.loads(agreement_bytes))).hexdigest()


def pool_bound_reader(site_projections: SiteProjectionState) -> PoolBoundReader:
    """The pool-bound read over the storefront's held site projections.

    Registration and every servicing cycle read a deal's pool through it: a
    site holding no generation, or a value that cannot be read, answers
    unavailable.
    """

    def read(site_id: str, pool_id: str):
        try:
            return site_projections.pool_unconfirmed_funding(site_id, pool_id)
        except PoolBoundUnavailable:
            return PoolBound.UNAVAILABLE

    return read


def register_agreement(
    conn, agreement_bytes: bytes, settlement_data=None, *, capture=False,
    pool_bound: PoolBoundReader | None = None,
) -> None:
    """Register an accepted deal's servicing records in the caller's transaction.

    The first registration records the deal's unconfirmed-funding bound, its
    pool's as the Agreement's listing binding resolves it and ``pool_bound``
    reads it; a registration holding no reader records the pool unresolved,
    which the next servicing cycle reads. A later registration keeps the first
    bound and reads nothing. A listing with no trusted binding refuses the
    first registration.
    """
    agreement = Agreement.model_validate_json(agreement_bytes)
    option = agreement.settlement
    if option is None:
        return
    end = EndSession(conn)
    try:
        bound = end.read(agreement.negotiation_id).unconfirmed_funding_seconds
    except KeyError:
        bound = registration_funding_bound(
            agreement.listing_id, read_listing_binding(conn, agreement.listing_id), pool_bound,
        )
    terms = decode_terms(option.lifecycle)
    commitment = commitment_ref(agreement_bytes, settlement_data)
    expiry = None
    if option.settlement_schema == ARKHAI_PAYMENTS_MECHANISM:
        expiry = PaymentSettlementData.parse(settlement_data).mandate.expires
    start = int(datetime.fromisoformat(agreement.start_utc.replace("Z", "+00:00")).timestamp())
    captured = acceptance_envelope.get() if capture else None
    if captured is not None:
        envelope = captured.envelope
        evidence = EvidenceSession(conn)
        evidence.capture(
            agreement.negotiation_id, evidence_id=envelope.request_id,
            body=captured.body, headers={},
            context=envelope.model_dump(mode="json"), recorded_at=captured.verified_at,
        )
        evidence.accept(
            agreement.negotiation_id, message_id=envelope.request_id,
            accepted_by=principal_identity(envelope.principal), expires_at=expiry if expiry is not None else start + agreement.duration_seconds,
            terms=terms,
        )
    end.register(DeliveryRecord(
        negotiation_id=agreement.negotiation_id, commitment_ref=commitment,
        seller=Identity.model_validate(agreement.seller), start_at=start,
        term_end=start + agreement.duration_seconds,
        delivery_deadline_seconds=terms.delivery_deadline_seconds if terms else None,
        unconfirmed_funding_seconds=bound,
    ))
    SellerSession(conn).register(SellerDeal(
        negotiation_id=agreement.negotiation_id, commitment_ref=commitment,
        domain="bare_metal", buyer=Identity.model_validate(agreement.buyer),
        payment=PaymentSelector(option.settlement_schema),
        dispute=terms.adjudication.dispute if terms else None,
        entitlements=(terms.early_termination.model_dump(mode="json")["entitlements"]
                      if terms and terms.early_termination else {}),
        once_only=(option.settlement_schema != ARKHAI_PAYMENTS_MECHANISM
                   or all(part.root.kind == "once" for part in PaymentSettlementData.parse(settlement_data).mandate.parts)),
    ))
