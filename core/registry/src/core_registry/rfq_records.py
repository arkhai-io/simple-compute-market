"""The records the registry keeps of RFQ writes, for its administrator alone.

Each create's request record -- every value the owner's signature covered, the
account certificate included when the request carried one, as the identity
specification's evidence record has it -- is kept beside the RFQ, whose stored
body is the create's exact bytes, so the record and the body verify offline and
authorship of what was published never rests on the registry's word. No party
route serves a record; the owner's own list reads only the request ID from it, so
an owner whose create ended unanswered finds whether it applied.
"""

from __future__ import annotations

from collections.abc import Iterable

from market_identity import RequestRecord
from sqlalchemy import select
from sqlalchemy.orm import Session

from core_registry.db.models import RfqWriteRecord

__all__ = ["create_request_ids", "keep_create_record"]


def keep_create_record(db: Session, rfq_id: str, record: RequestRecord) -> None:
    """Keep the create's request record in the creating transaction."""

    db.add(RfqWriteRecord(rfq_id=rfq_id, request=record.model_dump(mode="json")))


def create_request_ids(db: Session, rfq_ids: Iterable[str]) -> dict[str, str]:
    """The ``Market-Request-ID`` of the create of each of ``rfq_ids``."""

    wanted = list(rfq_ids)
    if not wanted:
        return {}
    rows = db.execute(
        select(RfqWriteRecord.rfq_id, RfqWriteRecord.request).where(RfqWriteRecord.rfq_id.in_(wanted))
    )
    return {rfq_id: request["request_id"] for rfq_id, request in rows}
