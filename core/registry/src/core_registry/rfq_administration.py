"""An operator's takedown of an RFQ, and the administrator's read of its state
and records.

A takedown closes the RFQ's pending responses -- or, past its deadline, settles
them expired, as they already read -- and discards their held contacts,
and marks the RFQ taken down, in one transaction under the RFQ's lock, so a
response settles once whichever of a takedown and a party's write commits
first. It leaves every introduction as it is: custody's operator deletion
removes one where that is wanted. The parties read the state ``taken_down``;
anyone else reads the RFQ as unknown, as any RFQ that is not open reads. A
takedown is final: the RFQ never opens again, which frees its owner's open
slot, and a repeat finds it taken down and changes nothing. No reason is kept.

The administrator's read answers the RFQ, its stored body, the create's request
record, and each response's state and consent records. No contact is ever in
it: a contact is held only in custody, and no record keeps one.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core_registry.db.models import Rfq, RfqConsentRecord, RfqResponse, RfqWriteRecord, utcnow
from core_registry.rfqs import (
    ResponseState,
    lock_rfq,
    response_state,
    rfq_not_found,
    settle_pending,
    state_of,
    wire_instant,
)

__all__ = ["RfqAdministration"]


class RfqAdministration:
    """The administrator's RFQ operations over one session."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def take_down(self, rfq_id: str) -> dict[str, Any]:
        """Take the RFQ down, in whatever state it is, and answer the
        administrator's read of it; a repeat answers the same read."""

        now = utcnow()
        rfq = self._lock_rfq(rfq_id)
        if rfq is None:
            raise rfq_not_found()
        if rfq.taken_down_at is None:
            # A response pending past its RFQ's deadline already reads expired,
            # and settles as it reads; one still open to selection is closed.
            expired = rfq.respond_by <= now
            settle_pending(self.db, rfq_id, state=ResponseState.EXPIRED if expired else ResponseState.CLOSED, now=now)
            rfq.taken_down_at = now
            if rfq.ended_at is None:
                # An RFQ whose deadline passed ended then, however much later it
                # is taken down; its retention runs from that end.
                rfq.ended_at = rfq.respond_by if expired else now
            rfq.version += 1
            self.db.commit()
        else:
            self.db.rollback()
        return self.read(rfq_id)

    def read(self, rfq_id: str) -> dict[str, Any]:
        """The RFQ, its stored body, its create's request record, and each
        response with its consent records, in the order the responses arrived."""

        now = utcnow()
        rfq = self.db.get(Rfq, rfq_id)
        if rfq is None:
            raise rfq_not_found()
        record = self.db.get(RfqWriteRecord, rfq_id)
        responses = list(
            self.db.scalars(
                select(RfqResponse)
                .where(RfqResponse.rfq_id == rfq_id)
                .order_by(RfqResponse.created_at, RfqResponse.response_id)
            )
        )
        consents: dict[str, list[RfqConsentRecord]] = {}
        if responses:
            for consent in self.db.scalars(
                select(RfqConsentRecord)
                .where(RfqConsentRecord.response_id.in_([response.response_id for response in responses]))
                .order_by(RfqConsentRecord.signed_at, RfqConsentRecord.kind)
            ):
                consents.setdefault(consent.response_id, []).append(consent)
        return {
            "rfq_id": rfq.rfq_id,
            "state": state_of(rfq, now).value,
            "version": rfq.version,
            "owner_principal": rfq.owner_principal,
            "buyer_reference": rfq.buyer_reference,
            "created_at": wire_instant(rfq.created_at),
            "respond_by": wire_instant(rfq.respond_by),
            "latest_respond_by": wire_instant(rfq.latest_respond_by),
            "closed_at": _instant(rfq.closed_at),
            "taken_down_at": _instant(rfq.taken_down_at),
            "ended_at": _instant(rfq.ended_at),
            "replacement": rfq.replacement_rfq_id,
            "body": rfq.body,
            "request": json.loads(rfq.body),
            "create_record": None if record is None else record.request,
            "responses": [
                _response(response, rfq, now, consents.get(response.response_id, [])) for response in responses
            ],
        }

    # -- persistence steps --------------------------------------------------------

    def _lock_rfq(self, rfq_id: str) -> Rfq | None:
        return lock_rfq(self.db, rfq_id)


def _response(response: RfqResponse, rfq: Rfq, now: datetime, consents: list[RfqConsentRecord]) -> dict[str, Any]:
    return {
        "response_id": response.response_id,
        "respondent_principal": response.respondent_principal,
        "respondent_reference": response.respondent_reference,
        "state": response_state(response, rfq, now).value,
        "node_count": response.node_count,
        "created_at": wire_instant(response.created_at),
        "settled_at": _instant(response.settled_at),
        "introduction_id": response.introduction_id,
        "consents": [
            {
                "kind": consent.kind,
                "principal": consent.principal,
                "account_issuer": consent.account_issuer,
                "account_subject": consent.account_subject,
                "request_id": consent.request_id,
                "signed_at": consent.signed_at,
                "counterparty": consent.counterparty,
                "disclosed": consent.disclosed,
                "consent": consent.consent,
            }
            for consent in consents
        ],
    }


def _instant(stored: datetime | None) -> str | None:
    return None if stored is None else wire_instant(stored)

