"""The RFQ as its buyer posts, reads, searches, lists, extends and closes it.

An RFQ is owned by the principal that signed its create, and only that principal
acts on it as owner. Its create's body is kept verbatim as its only copy and
parsed when served, the registry's fields laid over it: the deadline, which the
registry sets when the body states none, and the RFQ's id, state, version and
references. Its state is derived from the stored columns and the registry's
clock: taken down, closed, expired once its deadline has passed, or open. A
passed deadline is terminal.

What a reader sees follows its part in the RFQ. Search finds open RFQs only, and
its results carry neither the note nor any party reference. The detail carries
the note, ``null`` when there is none, and ``buyer_reference``, an opaque value
scoped to the one RFQ that links nothing across a buyer's RFQs; and the
responses its reader may see: every response, each with its respondent's
reference, to the owner; its own to a respondent; none to anyone else. An RFQ
that is not open reads as unknown to anyone but its parties, its owner and its
respondents, who keep reading their history until it is purged.

A response's state is stored once it settles -- withdrawn, dismissed, selected or
closed -- and a pending response reads ``expired`` once its RFQ's deadline has
passed, by the registry's clock, however long before the deadline worker settles
it. Closing an RFQ closes its pending responses and discards their held
contacts in its own transaction.

Each write is one transaction, and every check that decides it is made inside
that transaction, after the transaction has locked what the write depends on:
a create locks its owner's stripe in ``rfq_principal_locks`` before counting the
owner's open RFQs, so two creates racing at the cap create one; a deadline move
or a close locks the RFQ's row before reading its version, owner and deadline,
so a stale move, or one racing a close, cannot change the outcome. The lock is
an update rather than ``SELECT ... FOR UPDATE``, which SQLite does not have.
Every write settling a response locks its RFQ's row the same way
(:mod:`core_registry.rfq_responses`), so the writes to one RFQ and its responses
are decided one at a time.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

from market_core import parse_utc_instant
from market_identity import RequestRecord
from sqlalchemy import exists, func, select, text, update
from sqlalchemy.orm import Session

from core_registry.api.filter_eval import Criterion, FilterParamError, build_criteria, evaluate_all
from core_registry.config import (
    DEFAULT_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL,
    RFQ_DEFAULT_DEADLINE_SECONDS,
    Settings,
)
from core_registry.db.models import Rfq, RfqResponse, utcnow, wire_instant
from core_registry.rfq_declaration import RfqDeclaration
from core_registry.rfq_deadline import settle_responses
from core_registry.rfq_records import create_request_ids, keep_create_record
from core_registry.rfq_search import RfqSearch

__all__ = [
    "ResponseState",
    "RfqLimits",
    "RfqRefused",
    "RfqState",
    "Rfqs",
    "LOCK_STRIPES",
    "lock_principal",
    "lock_stripe",
    "lock_rfq",
    "response_state",
    "rfq_not_found",
    "response_view",
    "settle_pending",
    "state_of",
]

#: How many lock stripes ``rfq_principal_locks`` holds, as the RFQ revision seeds
#: them; a principal's writes lock the one :func:`lock_stripe` maps it to.
LOCK_STRIPES = 1024
#: How many candidates a search reads in one statement.
_READ_BATCH = 500


class RfqState(str, Enum):
    OPEN = "open"
    CLOSED = "closed"
    EXPIRED = "expired"
    TAKEN_DOWN = "taken_down"


class ResponseState(str, Enum):
    PENDING = "pending"
    WITHDRAWN = "withdrawn"
    DISMISSED = "dismissed"
    SELECTED = "selected"
    CLOSED = "closed"
    EXPIRED = "expired"


class RfqRefused(Exception):
    """An RFQ operation the registry refuses: ``status`` is its HTTP status, and
    ``code``, ``detail`` and any ``extra`` members its body."""

    def __init__(self, status: int, code: str, detail: str, **extra: Any) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.extra = extra

    def body(self) -> dict[str, Any]:
        return {"code": self.code, "detail": self.detail, **self.extra}


@dataclass(frozen=True)
class RfqLimits:
    """The bounds the registry holds every RFQ to."""

    max_horizon_seconds: int
    max_open_per_principal: int
    max_pending_per_principal: int = DEFAULT_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL
    default_deadline_seconds: int = RFQ_DEFAULT_DEADLINE_SECONDS

    @classmethod
    def from_settings(cls, settings: Settings) -> RfqLimits:
        return cls(
            max_horizon_seconds=settings.rfq_max_horizon_seconds,
            max_open_per_principal=settings.rfq_max_open_per_principal,
            max_pending_per_principal=settings.rfq_max_pending_responses_per_principal,
        )


def _naive_utc(instant: datetime) -> datetime:
    """An aware instant as the registry stores times: UTC with no zone."""

    return instant.astimezone(timezone.utc).replace(tzinfo=None)


def state_of(rfq: Rfq, now: datetime) -> RfqState:
    """``rfq``'s state at ``now``, a naive UTC instant."""

    if rfq.taken_down_at is not None:
        return RfqState.TAKEN_DOWN
    if rfq.closed_at is not None:
        return RfqState.CLOSED
    if now >= rfq.respond_by:
        return RfqState.EXPIRED
    return RfqState.OPEN


def response_state(response: RfqResponse, rfq: Rfq, now: datetime) -> ResponseState:
    """``response``'s state at ``now``: its stored state, but a pending response
    whose RFQ's deadline has passed is expired."""

    if response.state == ResponseState.PENDING.value and now >= rfq.respond_by:
        return ResponseState.EXPIRED
    return ResponseState(response.state)


def response_view(response: RfqResponse, rfq: Rfq, now: datetime) -> dict[str, Any]:
    """A response as its parties see it: never its contact, which custody holds."""

    return {
        "response_id": response.response_id,
        "rfq_id": response.rfq_id,
        "respondent_reference": response.respondent_reference,
        "state": response_state(response, rfq, now).value,
        "node_count": response.node_count,
        "created_at": wire_instant(response.created_at),
        "introduction_id": response.introduction_id,
    }


def lock_stripe(principal: str) -> int:
    """The lock stripe ``principal`` maps to, the same in every process: the
    first eight bytes of its SHA-256 digest, modulo :data:`LOCK_STRIPES`."""

    return int.from_bytes(hashlib.sha256(principal.encode("utf-8")).digest()[:8], "big") % LOCK_STRIPES


def lock_principal(db: Session, principal: str) -> None:
    """Lock ``principal``'s stripe in ``rfq_principal_locks`` for the rest of the
    transaction. The stripes are fixed, so the table holds no principal and never
    grows; two principals sharing a stripe wait for each other only while one
    write's transaction lasts."""

    db.execute(
        text("UPDATE rfq_principal_locks SET stripe = stripe WHERE stripe = :stripe"),
        {"stripe": lock_stripe(principal)},
    )


def lock_rfq(db: Session, rfq_id: str) -> Rfq | None:
    """Lock the RFQ's row for the rest of the transaction, and read it as the
    lock found it."""

    locked = db.execute(
        update(Rfq)
        .where(Rfq.rfq_id == rfq_id)
        .values(version=Rfq.version)
        .execution_options(synchronize_session=False)
    )
    if locked.rowcount == 0:
        return None
    return db.get(Rfq, rfq_id, populate_existing=True)


def settle_pending(db: Session, rfq_id: str, *, state: ResponseState, now: datetime) -> int:
    """Settle every pending response to the RFQ as ``state``, discarding each held
    contact, in the caller's transaction, which has locked the RFQ."""

    pending = list(
        db.scalars(
            select(RfqResponse.response_id).where(
                RfqResponse.rfq_id == rfq_id, RfqResponse.state == ResponseState.PENDING.value
            )
        )
    )
    db.flush()
    settled = settle_responses(db.connection(), pending, state=state.value, now=now)
    # The step writes beneath the session, so the responses it loaded are read
    # again when next used.
    for loaded in list(db.identity_map.values()):
        if isinstance(loaded, RfqResponse):
            db.expire(loaded)
    return settled


def _result(rfq: Rfq, published: dict[str, Any]) -> dict[str, Any]:
    """An open RFQ as a search result: its published request, never its note or
    a party reference."""

    return {"rfq_id": rfq.rfq_id, "state": RfqState.OPEN.value, "created_at": wire_instant(rfq.created_at), **published}


def rfq_not_found() -> RfqRefused:
    """The refusal of an RFQ the reader may not see, or that does not exist."""

    return RfqRefused(404, "rfq_not_found", "No such RFQ")


def _refuse_constant(name: str) -> Any:
    raise ValueError(f"{name} is not JSON")


class Rfqs:
    """The buyer's RFQ operations over one database session.

    Each write commits the transaction it decided in. A refusal may come after
    a lock's write, so the caller rolls the session's transaction back, as
    the registry's request session does when it closes.

    ``evaluate`` is the filter evaluator a search decides each candidate with,
    the registry's own unless a caller gives another.
    """

    def __init__(
        self,
        db: Session,
        *,
        declaration: RfqDeclaration,
        limits: RfqLimits,
        registry: str,
        evaluate: Callable[[dict[str, Any], list[Criterion]], bool] = evaluate_all,
    ) -> None:
        self.db = db
        self.declaration = declaration
        self.evaluate = evaluate
        self.limits = limits
        self.registry = registry
        self.search_values = RfqSearch(db, declaration)

    # -- writes ----------------------------------------------------------------

    def create(
        self,
        *,
        owner: str,
        body: bytes,
        record: RequestRecord,
        on_created: Callable[[str], None] = lambda rfq_id: None,
    ) -> dict[str, Any]:
        """Create an RFQ from the exact bytes ``owner`` signed, keeping them and
        the request's record. Answers the owner's detail.

        ``on_created`` is told the RFQ's id once it is generated, before the
        commit, so a failure after the commit can still name the RFQ.
        """

        document = self._parse_body(body)
        now = utcnow()
        latest = now + timedelta(seconds=self.limits.max_horizon_seconds)
        stated = document.get("respond_by")
        if stated is None:
            respond_by = now + timedelta(seconds=self.limits.default_deadline_seconds)
        else:
            respond_by = self._deadline(stated, now=now, latest=latest)
        self._lock_principal(owner)
        held = self.db.scalar(
            select(func.count()).select_from(Rfq).where(Rfq.owner_principal == owner, Rfq.open_at(now))
        )
        if held >= self.limits.max_open_per_principal:
            raise RfqRefused(
                409,
                "rfq_open_limit_reached",
                "The principal holds as many open RFQs as the registry allows",
                limit=self.limits.max_open_per_principal,
            )
        rfq = Rfq(
            rfq_id=uuid.uuid4().hex,
            owner_principal=owner,
            buyer_reference=f"br_{secrets.token_hex(12)}",
            body=body.decode("utf-8"),
            respond_by=respond_by,
            latest_respond_by=latest,
            version=1,
            created_at=now,
        )
        on_created(rfq.rfq_id)
        self.db.add(rfq)
        self.db.flush()
        self.search_values.project(rfq.rfq_id, rfq.published_request())
        keep_create_record(self.db, rfq.rfq_id, record)
        self.db.commit()
        return self._detail(rfq, now, reader=owner)

    def move_deadline(self, rfq_id: str, *, owner: str, version: int, respond_by: str) -> dict[str, Any]:
        """Move an open RFQ's deadline, naming the version its owner read, to an
        instant after now and no later than the RFQ's latest deadline."""

        now = utcnow()
        rfq = self._owned_open(rfq_id, owner, now)
        if version != rfq.version:
            raise RfqRefused(
                409, "rfq_version_stale", "The RFQ changed since the version named", version=rfq.version
            )
        rfq.respond_by = self._deadline(respond_by, now=now, latest=rfq.latest_respond_by)
        rfq.version += 1
        self.db.commit()
        return self._detail(rfq, now, reader=owner)

    def close(self, rfq_id: str, *, owner: str, replacement: str | None) -> dict[str, Any]:
        """Close an open RFQ, naming as its replacement, if any, another RFQ the
        same owner holds in this registry. Closing frees the owner's open slot,
        and closes the RFQ's pending responses, discarding their held contacts."""

        now = utcnow()
        rfq = self._owned_open(rfq_id, owner, now)
        if replacement is not None:
            named = self.db.get(Rfq, replacement) if replacement != rfq_id else None
            if named is None or named.owner_principal != owner:
                raise RfqRefused(
                    422,
                    "rfq_replacement_refused",
                    "A replacement is another RFQ the same owner holds in this registry",
                )
        settle_pending(self.db, rfq_id, state=ResponseState.CLOSED, now=now)
        rfq.closed_at = now
        rfq.ended_at = now
        rfq.replacement_rfq_id = replacement
        rfq.version += 1
        self.db.commit()
        return self._detail(rfq, now, reader=owner)

    # -- reads -----------------------------------------------------------------

    def read(self, rfq_id: str, *, reader: str) -> dict[str, Any]:
        """The RFQ's detail, as ``reader`` sees it: an RFQ that is not open
        is unknown to anyone but its parties."""

        now = utcnow()
        rfq = self.db.get(Rfq, rfq_id)
        if rfq is None or (state_of(rfq, now) is not RfqState.OPEN and not self.is_party(rfq, reader)):
            raise rfq_not_found()
        return self._detail(rfq, now, reader=reader)

    def is_party(self, rfq: Rfq, principal: str) -> bool:
        """Whether ``principal`` owns the RFQ or has responded to it."""

        if rfq.owner_principal == principal:
            return True
        return bool(
            self.db.scalar(
                select(
                    exists().where(
                        RfqResponse.rfq_id == rfq.rfq_id, RfqResponse.respondent_principal == principal
                    )
                )
            )
        )

    def search(
        self, filters: Mapping[str, str], *, etag: str | None, limit: int, offset: int
    ) -> dict[str, Any]:
        """Open RFQs passing every filter of the declaration, newest first with
        the RFQ id breaking ties, paged; ``count`` is how many pass in all.

        A search with filters takes its candidates from the search values, a
        superset of the open RFQs its filters pass, and the filter evaluator
        decides each over its published body, so the answer is exactly what
        evaluating every open RFQ answers, while an RFQ whose values rule it out
        is never read. Counting what passes reads every candidate. A search
        without filters counts and pages open RFQs in the database and evaluates
        none.

        ``etag`` is the declaration's ETag the filters were compiled under; a
        stale one is refused before anything is evaluated.
        """

        if etag is not None and etag != self.declaration.etag:
            raise RfqRefused(
                412,
                "filter_spec_etag_mismatch",
                "The RFQ declaration changed since the filters were compiled",
                current_etag=self.declaration.etag,
            )
        try:
            criteria = build_criteria(self.declaration.search_spec, dict(filters))
        except FilterParamError as error:
            raise RfqRefused(400, "rfq_filter_invalid", str(error)) from None
        now = utcnow()
        # Times are whole seconds, so RFQs created in one second tie on
        # ``created_at``; the RFQ id keeps their order stable between reads, here
        # and in the candidates' order.
        if not criteria:
            open_now = Rfq.open_at(now)
            count = self.db.scalar(select(func.count()).select_from(Rfq).where(open_now))
            page = self.db.scalars(
                select(Rfq).where(open_now).order_by(Rfq.created_at.desc(), Rfq.rfq_id).offset(offset).limit(limit)
            )
            return {"items": [_result(rfq, rfq.published_request()) for rfq in page], "count": count}
        matched = []
        for rfq in self._open_rfqs(self.search_values.candidates(criteria, now), now):
            published = rfq.published_request()
            if self.evaluate(published, criteria):
                matched.append(_result(rfq, published))
        return {"items": matched[offset : offset + limit], "count": len(matched)}

    def list_own(self, owner: str, *, limit: int, offset: int) -> dict[str, Any]:
        """``owner``'s RFQs in every state, newest first, paged, each with the
        request ID of the create that made it."""

        now = utcnow()
        mine = Rfq.owner_principal == owner
        count = self.db.scalar(select(func.count()).select_from(Rfq).where(mine))
        page = list(
            self.db.scalars(
                select(Rfq).where(mine).order_by(Rfq.created_at.desc(), Rfq.rfq_id).offset(offset).limit(limit)
            )
        )
        request_ids = create_request_ids(self.db, (rfq.rfq_id for rfq in page))
        return {
            "items": [
                {
                    "rfq_id": rfq.rfq_id,
                    "state": state_of(rfq, now).value,
                    "respond_by": wire_instant(rfq.respond_by),
                    "version": rfq.version,
                    "created_at": wire_instant(rfq.created_at),
                    "request_id": request_ids[rfq.rfq_id],
                }
                for rfq in page
            ],
            "count": count,
        }

    # -- persistence steps -----------------------------------------------------

    def _open_rfqs(self, rfq_ids: list[str], now: datetime) -> Iterator[Rfq]:
        """The RFQs ``rfq_ids`` names that are open at ``now``, in its order, read
        a batch at a time: an RFQ may be closed or taken down between the statement
        naming the candidates and the one reading it."""

        for start in range(0, len(rfq_ids), _READ_BATCH):
            batch = rfq_ids[start : start + _READ_BATCH]
            found = {
                rfq.rfq_id: rfq
                for rfq in self.db.scalars(select(Rfq).where(Rfq.rfq_id.in_(batch), Rfq.open_at(now)))
            }
            yield from (found[rfq_id] for rfq_id in batch if rfq_id in found)

    def _lock_principal(self, principal: str) -> None:
        lock_principal(self.db, principal)

    def _lock_rfq(self, rfq_id: str) -> Rfq | None:
        return lock_rfq(self.db, rfq_id)

    # -- helpers ---------------------------------------------------------------

    def _owned_open(self, rfq_id: str, owner: str, now: datetime) -> Rfq:
        rfq = self._lock_rfq(rfq_id)
        if rfq is None:
            raise rfq_not_found()
        state = state_of(rfq, now)
        if rfq.owner_principal != owner:
            # Another principal sees an open RFQ, so it is told it is not the
            # owner; one that is not open is unknown to it.
            if state is RfqState.OPEN:
                raise RfqRefused(403, "rfq_not_owner", "Only the RFQ's owner may act on it")
            raise rfq_not_found()
        if state is not RfqState.OPEN:
            raise RfqRefused(409, "rfq_not_open", f"The RFQ is {state.value}", state=state.value)
        return rfq

    def _parse_body(self, body: bytes) -> dict[str, Any]:
        # The body is kept and answered as UTF-8 JSON, so it is decoded as
        # UTF-8 alone rather than by the parser's guess at its encoding, and
        # NaN and the infinities, which no JSON answer can carry, are refused,
        # as is a text holding a lone surrogate, which JSON's escapes admit and
        # no UTF-8 answer can carry.
        try:
            document = json.loads(body.decode("utf-8"), parse_constant=_refuse_constant)
        except (UnicodeDecodeError, ValueError):
            raise RfqRefused(422, "rfq_invalid", "The RFQ is not valid", problems=["<root>: not JSON"]) from None
        try:
            json.dumps(document, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError:
            raise RfqRefused(
                422, "rfq_invalid", "The RFQ is not valid", problems=["<root>: a text holds a lone surrogate"]
            ) from None
        problems = self.declaration.problems(document)
        if problems:
            raise RfqRefused(422, "rfq_invalid", "The RFQ is not valid", problems=problems)
        return document

    def _deadline(self, stated: str, *, now: datetime, latest: datetime) -> datetime:
        parsed = parse_utc_instant(stated)
        if parsed is None:
            raise RfqRefused(
                422, "rfq_invalid", "The RFQ is not valid", problems=[f"respond_by: {json.dumps(stated)} is not a UTC instant"]
            )
        deadline = _naive_utc(parsed)
        if deadline <= now or deadline > latest:
            raise RfqRefused(
                422,
                "rfq_deadline_out_of_range",
                "respond_by: a deadline is after now and no later than the RFQ's latest deadline",
                latest_respond_by=wire_instant(latest),
            )
        return deadline

    def _responses_seen_by(self, rfq: Rfq, reader: str, now: datetime) -> list[dict[str, Any]]:
        """The responses ``reader`` sees in the RFQ's detail: every one to its
        owner, its own to a respondent, none to anyone else; oldest first."""

        seen = select(RfqResponse).where(RfqResponse.rfq_id == rfq.rfq_id)
        if rfq.owner_principal != reader:
            seen = seen.where(RfqResponse.respondent_principal == reader)
        rows = self.db.scalars(seen.order_by(RfqResponse.created_at, RfqResponse.response_id))
        return [response_view(response, rfq, now) for response in rows]

    def _detail(self, rfq: Rfq, now: datetime, *, reader: str) -> dict[str, Any]:
        state = state_of(rfq, now)
        return {
            "rfq_id": rfq.rfq_id,
            "registry": self.registry,
            "state": state.value,
            "version": rfq.version,
            "created_at": wire_instant(rfq.created_at),
            "latest_respond_by": wire_instant(rfq.latest_respond_by),
            "buyer_reference": rfq.buyer_reference,
            "replacement": rfq.replacement_rfq_id if state is RfqState.CLOSED else None,
            "note": json.loads(rfq.body).get("note"),
            "responses": self._responses_seen_by(rfq, reader, now),
            **rfq.published_request(),
        }
