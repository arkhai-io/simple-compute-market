"""The records the registry keeps of RFQ writes, for its administrator alone.

Each create's request record -- every value the owner's signature covered, the
account certificate included when the request carried one, as the identity
specification's evidence record has it -- is kept beside the RFQ, whose stored
body is the create's exact bytes, so the record and the body verify offline and
authorship of what was published never rests on the registry's word.

A response and a selection carry a contact, and their bodies are never kept, so
their signed messages cannot be kept as evidence: the evidence record needs the
exact body, and a digest of it would show only that some bytes were signed. For
each, the registry keeps its own consent record instead -- the signer's
principal and account, the request ID, the signing instant, the counterparty
named, the disclosure echoed and that consent was given, the values it checked
before acting. That record is the registry's attestation, the registry being the
party that shares the contact, not an offline-verifiable proof.

No party route serves a record; each party's own list reads only the request ID
from the record of the write that made its entry, so a caller whose create or
response ended unanswered finds whether it applied.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from market_identity import RequestRecord
from sqlalchemy import select
from sqlalchemy.orm import Session

from core_registry.db.models import RfqConsentRecord, RfqWriteRecord

__all__ = [
    "RESPOND",
    "SELECT",
    "ConsentSigner",
    "create_request_ids",
    "keep_consent_record",
    "keep_create_record",
    "respond_request_ids",
]

#: The kinds of consent record: a respondent's response, an owner's selection.
RESPOND = "respond"
SELECT = "select"


@dataclass(frozen=True)
class ConsentSigner:
    """Who signed a consenting write, and when, as its admission verified it."""

    principal: str
    account_issuer: str | None
    account_subject: str | None
    request_id: str
    signed_at: int


def keep_create_record(db: Session, rfq_id: str, record: RequestRecord) -> None:
    """Keep the create's request record in the creating transaction."""

    db.add(RfqWriteRecord(rfq_id=rfq_id, request=record.model_dump(mode="json")))


def keep_consent_record(
    db: Session,
    response_id: str,
    kind: str,
    *,
    signer: ConsentSigner,
    counterparty: str,
    disclosed: Mapping[str, Any],
) -> None:
    """Keep the registry's record of a consent, in the transaction acting on it."""

    db.add(
        RfqConsentRecord(
            response_id=response_id,
            kind=kind,
            principal=signer.principal,
            account_issuer=signer.account_issuer,
            account_subject=signer.account_subject,
            request_id=signer.request_id,
            signed_at=signer.signed_at,
            counterparty=counterparty,
            disclosed=dict(disclosed),
            consent=True,
        )
    )


def create_request_ids(db: Session, rfq_ids: Iterable[str]) -> dict[str, str]:
    """The ``Market-Request-ID`` of the create of each of ``rfq_ids``."""

    wanted = list(rfq_ids)
    if not wanted:
        return {}
    rows = db.execute(
        select(RfqWriteRecord.rfq_id, RfqWriteRecord.request).where(RfqWriteRecord.rfq_id.in_(wanted))
    )
    return {rfq_id: request["request_id"] for rfq_id, request in rows}


def respond_request_ids(db: Session, response_ids: Iterable[str]) -> dict[str, str]:
    """The ``Market-Request-ID`` of the response that made each of ``response_ids``."""

    wanted = list(response_ids)
    if not wanted:
        return {}
    rows = db.execute(
        select(RfqConsentRecord.response_id, RfqConsentRecord.request_id).where(
            RfqConsentRecord.response_id.in_(wanted), RfqConsentRecord.kind == RESPOND
        )
    )
    return {response_id: request_id for response_id, request_id in rows}
