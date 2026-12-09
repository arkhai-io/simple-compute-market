"""Responses to RFQs, their consents, selection, and the introductions selection makes.

Any principal but an RFQ's owner may respond to it, with no publisher record or
listing. A response names what its respondent was shown: the RFQ's
``buyer_reference`` as its counterparty, and the retention disclosure and the
RFQ's latest deadline it consents under; one that differs from what is current
is refused, holding nothing, so a consent never outlives what it consented to. Its contact
is held in introduction custody under the response's id, never in an RFQ
table, and the registry keeps its own consent record in the same transaction.

One response per respondent is pending per RFQ. The rule is the partial unique
index over pending responses: a second pending response's insert conflicts and
is refused, with no check before the insert to race past. A respondent's
pending responses across RFQs are capped, counted once its row in
``rfq_principal_locks`` is locked, as an owner's open RFQs are.

The owner selects a pending response by its respondent's reference, naming its
own contact and the disclosure it was shown: custody promotes the held contact
beside the owner's into an introduction, whose id is the response's
introduction id, in the transaction that marks the response selected and keeps
the consent record. The owner may select several respondents, and the RFQ stays
open. A selection repeated is recognised by the introduction custody holds for
the response before any check governing a new selection -- the deadline, the
disclosure -- and answered as applied, even once the introduction has ended.

Selection, withdrawal by the respondent, dismissal by the owner and closure each
settle a pending response once: each locks the response's RFQ and reads the
response under that lock, so whichever commits first decides and the others find
it settled. Selection first reads the response unlocked only to recognise a
repeat, and reads it again under the lock before acting. Withdrawal and
dismissal discard the held contact in the transaction that settles the response.

An introduction is read and ended by its pair alone, through custody: a read
carries the other party's contact and the retention disclosure, and an end
redacts both contacts for both, answering when they were deleted, as a read
then does.
"""

from __future__ import annotations

import json
import secrets
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from market_core import parse_utc_instant
from market_introduction_custody import (
    IntroductionConflictError,
    IntroductionCustody,
    IntroductionNotRevealedError,
    IntroductionRedactedError,
    RedactedIntroduction,
    discard,
    end,
    format_timestamp,
)
from market_introduction_custody_contracts import INTRODUCTION_PAYLOADS_DELETED
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core_registry.db.models import Rfq, RfqResponse, utcnow
from core_registry.rfq_records import (
    RESPOND,
    SELECT,
    ConsentSigner,
    keep_consent_record,
    respond_request_ids,
)
from core_registry.rfqs import (
    ResponseState,
    RfqLimits,
    RfqRefused,
    RfqState,
    lock_principal,
    lock_rfq,
    response_state,
    response_view,
    state_of,
    wire_instant,
)

__all__ = ["BUYER_ROLE", "RESPONDENT_ROLE", "RfqResponses"]

#: The role labels custody holds each party's contact under.
BUYER_ROLE = "buyer"
RESPONDENT_ROLE = "respondent"
#: The slot of an introduction the respondent's held contact is promoted into;
#: the owner's contact fills the other.
_RESPONDENT_SLOT = "b"


def _not_found() -> RfqRefused:
    return RfqRefused(404, "rfq_not_found", "No such RFQ")


def _response_not_found() -> RfqRefused:
    return RfqRefused(404, "rfq_response_not_found", "No such response to the RFQ")


def _introduction_not_found() -> RfqRefused:
    return RfqRefused(404, "rfq_introduction_not_found", "No such introduction")


def _deleted(tombstone: RedactedIntroduction) -> dict[str, Any]:
    return {
        "code": INTRODUCTION_PAYLOADS_DELETED,
        "introduction_id": tombstone.introduction_id,
        "payloads_deleted_at": format_timestamp(tombstone.redacted_at),
    }


class RfqResponses:
    """The respondent's and the owner's operations on responses and their
    introductions, over one database session.

    Each write commits the transaction it decided in; a refusal after a lock's
    write leaves the rollback to the caller, as the registry's request session
    does when it closes.
    """

    def __init__(
        self,
        db: Session,
        *,
        custody: IntroductionCustody,
        disclosure: Mapping[str, Any],
        limits: RfqLimits,
    ) -> None:
        self.db = db
        self.custody = custody
        self.disclosure = dict(disclosure)
        self.limits = limits

    # -- the respondent's writes ------------------------------------------------

    def respond(
        self,
        rfq_id: str,
        *,
        signer: ConsentSigner,
        counterparty: str,
        disclosed: Mapping[str, Any],
        contact: Mapping[str, str],
        node_count: int | None,
    ) -> dict[str, Any]:
        """Respond to an open RFQ, holding ``contact`` for the owner should it
        select the response. Answers the response, which carries no contact."""

        respondent = signer.principal
        now = utcnow()
        rfq = self._lock_rfq(rfq_id)
        if rfq is None:
            raise _not_found()
        state = state_of(rfq, now)
        if rfq.owner_principal == respondent:
            raise RfqRefused(403, "rfq_owner_may_not_respond", "An RFQ's owner may not respond to it")
        if state is not RfqState.OPEN:
            if self._has_responded(rfq_id, respondent):
                raise RfqRefused(409, "rfq_not_open", f"The RFQ is {state.value}", state=state.value)
            raise _not_found()
        if counterparty != rfq.buyer_reference:
            raise RfqRefused(
                409,
                "rfq_counterparty_changed",
                "The counterparty named is not the RFQ's buyer reference",
                counterparty=rfq.buyer_reference,
            )
        current = {"retention": self.disclosure, "latest_respond_by": wire_instant(rfq.latest_respond_by)}
        if disclosed.get("retention") != self.disclosure or not self._same_instant(
            disclosed.get("latest_respond_by"), rfq.latest_respond_by
        ):
            raise RfqRefused(409, "stale_disclosure", "What the response consents to has changed", disclosed=current)
        stated = json.loads(rfq.body).get("node_count")
        if node_count is not None and stated is not None and node_count > stated:
            raise RfqRefused(
                422,
                "rfq_response_invalid",
                "The response is not valid",
                problems=[f"node_count: at most the RFQ's {stated}"],
            )
        self._lock_principal(respondent)
        pending = self.db.scalar(
            select(func.count())
            .select_from(RfqResponse)
            .join(Rfq, Rfq.rfq_id == RfqResponse.rfq_id)
            .where(
                RfqResponse.respondent_principal == respondent,
                RfqResponse.state == ResponseState.PENDING.value,
                Rfq.respond_by > now,
            )
        )
        if pending >= self.limits.max_pending_per_principal:
            raise RfqRefused(
                409,
                "rfq_pending_limit_reached",
                "The principal holds as many pending responses as the registry allows",
                limit=self.limits.max_pending_per_principal,
            )
        response = RfqResponse(
            response_id=uuid.uuid4().hex,
            rfq_id=rfq_id,
            respondent_principal=respondent,
            respondent_reference=f"rp_{secrets.token_hex(12)}",
            node_count=node_count,
            state=ResponseState.PENDING.value,
            created_at=now,
        )
        self.db.add(response)
        try:
            self.db.flush()
        except IntegrityError:
            # The partial unique index over pending responses: the respondent
            # already holds one to this RFQ. The reference's own unique index
            # cannot be what conflicted but by a 96-bit random collision.
            self.db.rollback()
            raise RfqRefused(
                409, "rfq_response_pending", "The respondent already holds a pending response to the RFQ"
            ) from None
        self.custody.hold(self.db.connection(), response.response_id, RESPONDENT_ROLE, contact)
        keep_consent_record(
            self.db, response.response_id, RESPOND, signer=signer, counterparty=counterparty, disclosed=disclosed
        )
        self.db.commit()
        return response_view(response, rfq, now)

    def withdraw(self, rfq_id: str, reference: str, *, respondent: str) -> dict[str, Any]:
        """Withdraw the respondent's pending response, discarding its contact."""

        now = utcnow()
        rfq = self._lock_rfq(rfq_id)
        response = None if rfq is None else self._response(rfq_id, reference)
        if response is None or response.respondent_principal != respondent:
            raise _response_not_found()
        return self._settle(response, rfq, now, ResponseState.WITHDRAWN)

    # -- the owner's writes -----------------------------------------------------

    def dismiss(self, rfq_id: str, reference: str, *, owner: str) -> dict[str, Any]:
        """Dismiss a pending response to the owner's RFQ, discarding its contact."""

        now = utcnow()
        rfq = self._lock_rfq(rfq_id)
        self._require_owner(rfq, owner, now)
        response = self._response(rfq_id, reference)
        if response is None:
            raise _response_not_found()
        return self._settle(response, rfq, now, ResponseState.DISMISSED)

    def select(
        self,
        rfq_id: str,
        *,
        signer: ConsentSigner,
        counterparty: str,
        disclosed: Mapping[str, Any],
        contact: Mapping[str, str],
    ) -> dict[str, Any]:
        """Select the pending response whose respondent's reference is
        ``counterparty``, completing its introduction beside the owner's
        ``contact``. Answers the selected response."""

        owner = signer.principal
        now = utcnow()
        # The repeat is recognised before the RFQ is locked or any check of a
        # new selection is made; ownership is who may ask at all.
        self._require_owner(self.db.get(Rfq, rfq_id), owner, now)
        response = self._response(rfq_id, counterparty)
        if response is None:
            raise _response_not_found()
        if response.state == ResponseState.SELECTED.value:
            return self._selected_again(response, contact, now)
        rfq = self._lock_rfq(rfq_id)
        response = self._response(rfq_id, counterparty)
        if rfq is None or response is None:
            raise _response_not_found()
        if response.state == ResponseState.SELECTED.value:
            return self._selected_again(response, contact, now)
        state = state_of(rfq, now)
        if state is not RfqState.OPEN:
            raise RfqRefused(409, "rfq_not_open", f"The RFQ is {state.value}", state=state.value)
        settled = response_state(response, rfq, now)
        if settled is not ResponseState.PENDING:
            raise RfqRefused(
                409, "rfq_response_not_pending", f"The response is {settled.value}", state=settled.value
            )
        if disclosed.get("retention") != self.disclosure:
            raise RfqRefused(
                409,
                "stale_disclosure",
                "What the selection consents to has changed",
                disclosed={"retention": self.disclosure},
            )
        introduction_id = uuid.uuid4().hex
        self.custody.promote(
            self.db.connection(),
            held_id=response.response_id,
            introduction_id=introduction_id,
            held_slot=_RESPONDENT_SLOT,
            other_role=BUYER_ROLE,
            other_contact=contact,
            context=self._context(response),
        )
        response.state = ResponseState.SELECTED.value
        response.introduction_id = introduction_id
        response.settled_at = now
        keep_consent_record(
            self.db, response.response_id, SELECT, signer=signer, counterparty=counterparty, disclosed=disclosed
        )
        self.db.commit()
        return response_view(response, rfq, now)

    # -- reads ------------------------------------------------------------------

    def list_own(self, respondent: str, *, limit: int, offset: int) -> dict[str, Any]:
        """``respondent``'s responses in every state, newest first, paged, each
        with the request ID of the response that made it."""

        now = utcnow()
        mine = RfqResponse.respondent_principal == respondent
        count = self.db.scalar(select(func.count()).select_from(RfqResponse).where(mine))
        page = list(
            self.db.execute(
                select(RfqResponse, Rfq)
                .join(Rfq, Rfq.rfq_id == RfqResponse.rfq_id)
                .where(mine)
                .order_by(RfqResponse.created_at.desc(), RfqResponse.response_id)
                .offset(offset)
                .limit(limit)
            ).tuples()
        )
        request_ids = respond_request_ids(self.db, (response.response_id for response, _ in page))
        return {
            "items": [
                {**response_view(response, rfq, now), "request_id": request_ids[response.response_id]}
                for response, rfq in page
            ],
            "count": count,
        }

    def read_introduction(self, introduction_id: str, *, reader: str) -> dict[str, Any]:
        """The introduction as one of its pair reads it: the other's contact and
        the retention disclosure, or, once ended, when its contacts were deleted."""

        response, rfq = self._introduction_of(introduction_id, reader)
        record = self.custody.read(self.db.connection(), introduction_id)
        if record is None:
            raise _introduction_not_found()
        if isinstance(record, RedactedIntroduction):
            deleted = _deleted(record)
            raise RfqRefused(
                410,
                INTRODUCTION_PAYLOADS_DELETED,
                "The introduction's contacts have been deleted",
                introduction_id=deleted["introduction_id"],
                payloads_deleted_at=deleted["payloads_deleted_at"],
            )
        counterparty = record.b if reader == rfq.owner_principal else record.a
        return {
            "introduction_id": introduction_id,
            "rfq_id": rfq.rfq_id,
            "respondent_reference": response.respondent_reference,
            "counterparty_contact": dict(counterparty.contact),
            "revealed_at": format_timestamp(record.revealed_at),
            "retention": self.disclosure,
        }

    def end_introduction(self, introduction_id: str, *, reader: str) -> dict[str, Any]:
        """End the introduction for both of its pair, deleting both contacts;
        an end repeated answers when they were deleted."""

        self._introduction_of(introduction_id, reader)
        try:
            tombstone = end(self.db.connection(), introduction_id)
        except IntroductionNotRevealedError:
            raise _introduction_not_found() from None
        self.db.commit()
        return _deleted(tombstone)

    # -- persistence steps --------------------------------------------------------

    def _lock_rfq(self, rfq_id: str) -> Rfq | None:
        return lock_rfq(self.db, rfq_id)

    def _lock_principal(self, principal: str) -> None:
        lock_principal(self.db, principal)

    # -- helpers ------------------------------------------------------------------

    def _response(self, rfq_id: str, reference: str) -> RfqResponse | None:
        return self.db.scalar(
            select(RfqResponse)
            .where(RfqResponse.rfq_id == rfq_id, RfqResponse.respondent_reference == reference)
            .execution_options(populate_existing=True)
        )

    def _has_responded(self, rfq_id: str, principal: str) -> bool:
        return (
            self.db.scalar(
                select(func.count())
                .select_from(RfqResponse)
                .where(RfqResponse.rfq_id == rfq_id, RfqResponse.respondent_principal == principal)
            )
            > 0
        )

    def _require_owner(self, rfq: Rfq | None, owner: str, now: datetime) -> None:
        if rfq is None:
            raise _not_found()
        if rfq.owner_principal != owner:
            # Another principal sees an open RFQ, so it is told it is not the
            # owner; one that is not open is unknown to it.
            if state_of(rfq, now) is RfqState.OPEN:
                raise RfqRefused(403, "rfq_not_owner", "Only the RFQ's owner may act on it")
            raise _not_found()

    def _settle(self, response: RfqResponse, rfq: Rfq, now: datetime, settled: ResponseState) -> dict[str, Any]:
        state = response_state(response, rfq, now)
        if state is not ResponseState.PENDING:
            raise RfqRefused(409, "rfq_response_not_pending", f"The response is {state.value}", state=state.value)
        discard(self.db.connection(), response.response_id)
        response.state = settled.value
        response.settled_at = now
        self.db.commit()
        return response_view(response, rfq, now)

    @staticmethod
    def _context(response: RfqResponse) -> dict[str, str]:
        return {"rfq_id": response.rfq_id, "respondent_reference": response.respondent_reference}

    def _selected_again(self, response: RfqResponse, contact: Mapping[str, str], now: datetime) -> dict[str, Any]:
        """A selection of a response already selected: applied, when custody's
        introduction was promoted from the response beside the same contact of
        the owner's, whether or not it has since ended."""

        try:
            self.custody.promote(
                self.db.connection(),
                held_id=response.response_id,
                introduction_id=response.introduction_id,
                held_slot=_RESPONDENT_SLOT,
                other_role=BUYER_ROLE,
                other_contact=contact,
                context=self._context(response),
            )
        except IntroductionRedactedError:
            pass
        except IntroductionConflictError:
            raise RfqRefused(
                409, "rfq_response_not_pending", "The response is selected", state=ResponseState.SELECTED.value
            ) from None
        self.db.rollback()
        rfq = self.db.get(Rfq, response.rfq_id)
        if rfq is None:
            raise _response_not_found()
        return response_view(response, rfq, now)

    def _introduction_of(self, introduction_id: str, reader: str) -> tuple[RfqResponse, Rfq]:
        found = self.db.execute(
            select(RfqResponse, Rfq)
            .join(Rfq, Rfq.rfq_id == RfqResponse.rfq_id)
            .where(RfqResponse.introduction_id == introduction_id)
        ).first()
        if found is None:
            raise _introduction_not_found()
        response, rfq = found.tuple()
        if reader not in (rfq.owner_principal, response.respondent_principal):
            raise _introduction_not_found()
        return response, rfq

    @staticmethod
    def _same_instant(stated: object, stored: datetime) -> bool:
        """Whether ``stated`` is a UTC instant naming the stored naive UTC time."""

        if not isinstance(stated, str):
            return False
        parsed = parse_utc_instant(stated)
        return parsed is not None and parsed.astimezone(timezone.utc).replace(tzinfo=None) == stored
