"""The buyer's delivery record read, projected from end service's journal.

It is answered from the record's retained first availability and the journaled
evidence alone, never from a payment or dispute authority's outcome, so it needs
neither to be reachable.
"""

from __future__ import annotations

import sqlite3

from market_deal_lifecycle_contracts.models import (
    DeliveryAvailability, EvidenceItem, LifecycleDeliveryRead, PaidTermWindow,
)

from .evidence import EvidenceSession
from .journal import DeliveryRecord, EndSession


def read_delivery_record(
    conn: sqlite3.Connection, negotiation_id: str, *, agreement_digest: str,
) -> LifecycleDeliveryRead:
    """Project the deal's delivery record; ``KeyError`` when none is registered."""

    end = EndSession(conn)
    record = end.read(negotiation_id)
    items = EvidenceSession(conn).read(negotiation_id).items
    return LifecycleDeliveryRead(
        negotiation_id=negotiation_id,
        commitment_ref=record.commitment_ref,
        agreement_digest=agreement_digest,
        rule="existing" if record.paid_term is None else "paid_term.v1",
        paid_term_start=None if record.paid_term is None else record.paid_term.mode,
        availability=DeliveryAvailability(state="none_recorded") if record.available_at is None
        else DeliveryAvailability(state="recorded", available_at=record.available_at),
        paid_term=_paid_window(record),
        arming=_latest(items, "delivery_arming"),
        verification=_latest(items, "delivery_verification"),
        recorded_end=end.view(negotiation_id).recorded_end,
    )


def _paid_window(record: DeliveryRecord) -> PaidTermWindow | None:
    term = record.paid_term
    if term is None or term.end is None or record.available_at is None:
        return None
    start = record.available_at if term.mode == "verified_delivery" else record.start_at
    return PaidTermWindow(start=start, end=term.end)


def _latest(items: list[EvidenceItem], kind: str) -> EvidenceItem | None:
    """The most recently journaled item of ``kind``."""

    return next((item for item in reversed(items) if item.kind == kind), None)
