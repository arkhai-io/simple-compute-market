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
scoped to the one RFQ that links nothing across a buyer's RFQs. An RFQ that is no
longer open reads as unknown to anyone but its owner.

Each write is one transaction, and every check that decides it is made inside
that transaction, after the transaction has locked what the write depends on:
a create locks its owner's row in ``rfq_principal_locks`` before counting the
owner's open RFQs, so two creates racing at the cap create one; a deadline move
or a close locks the RFQ's row before reading its version, owner and deadline,
so a stale move, or one racing a close, cannot change the outcome. The lock is
an update rather than ``SELECT ... FOR UPDATE``, which SQLite does not have.
"""

from __future__ import annotations

import json
import secrets
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

from market_core import format_utc_instant, parse_utc_instant
from market_identity import RequestRecord
from sqlalchemy import and_, func, select, text, update
from sqlalchemy.orm import Session

from core_registry.api.filter_eval import FilterParamError, build_criteria, evaluate_all
from core_registry.config import RFQ_DEFAULT_DEADLINE_SECONDS, Settings
from core_registry.db.models import Rfq, utcnow
from core_registry.rfq_declaration import RfqDeclaration
from core_registry.rfq_records import create_request_ids, keep_create_record

__all__ = ["RfqLimits", "RfqRefused", "RfqState", "Rfqs"]


class RfqState(str, Enum):
    OPEN = "open"
    CLOSED = "closed"
    EXPIRED = "expired"
    TAKEN_DOWN = "taken_down"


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
    default_deadline_seconds: int = RFQ_DEFAULT_DEADLINE_SECONDS

    @classmethod
    def from_settings(cls, settings: Settings) -> RfqLimits:
        return cls(
            max_horizon_seconds=settings.rfq_max_horizon_seconds,
            max_open_per_principal=settings.rfq_max_open_per_principal,
        )


def _naive_utc(instant: datetime) -> datetime:
    """An aware instant as the registry stores times: UTC with no zone."""

    return instant.astimezone(timezone.utc).replace(tzinfo=None)


def _wire(stored: datetime) -> str:
    """A stored time as a UTC instant on the wire."""

    return format_utc_instant(stored.replace(tzinfo=timezone.utc))


def state_of(rfq: Rfq, now: datetime) -> RfqState:
    """``rfq``'s state at ``now``, a naive UTC instant."""

    if rfq.taken_down_at is not None:
        return RfqState.TAKEN_DOWN
    if rfq.closed_at is not None:
        return RfqState.CLOSED
    if now >= rfq.respond_by:
        return RfqState.EXPIRED
    return RfqState.OPEN


def _open_at(now: datetime) -> Any:
    """The condition an RFQ open at ``now`` meets."""

    return and_(Rfq.closed_at.is_(None), Rfq.taken_down_at.is_(None), Rfq.respond_by > now)


def _not_found() -> RfqRefused:
    return RfqRefused(404, "rfq_not_found", "No such RFQ")


def _refuse_constant(name: str) -> Any:
    raise ValueError(f"{name} is not JSON")


class Rfqs:
    """The buyer's RFQ operations over one database session.

    Each write commits the transaction it decided in. A refusal may come after
    a lock's write, so the caller rolls the session's transaction back, as
    the registry's request session does when it closes.
    """

    def __init__(self, db: Session, *, declaration: RfqDeclaration, limits: RfqLimits, registry: str) -> None:
        self.db = db
        self.declaration = declaration
        self.limits = limits
        self.registry = registry

    # -- writes ----------------------------------------------------------------

    def create(self, *, owner: str, body: bytes, record: RequestRecord) -> dict[str, Any]:
        """Create an RFQ from the exact bytes ``owner`` signed, keeping them and
        the request's record. Answers the owner's detail."""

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
            select(func.count()).select_from(Rfq).where(Rfq.owner_principal == owner, _open_at(now))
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
        self.db.add(rfq)
        self.db.flush()
        keep_create_record(self.db, rfq.rfq_id, record)
        self.db.commit()
        return self._detail(rfq, now)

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
        return self._detail(rfq, now)

    def close(self, rfq_id: str, *, owner: str, replacement: str | None) -> dict[str, Any]:
        """Close an open RFQ, naming as its replacement, if any, another RFQ the
        same owner holds in this registry. Closing frees the owner's open slot."""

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
        rfq.closed_at = now
        rfq.ended_at = now
        rfq.replacement_rfq_id = replacement
        rfq.version += 1
        self.db.commit()
        return self._detail(rfq, now)

    # -- reads -----------------------------------------------------------------

    def read(self, rfq_id: str, *, reader: str) -> dict[str, Any]:
        """The RFQ's detail, as ``reader`` sees it: an RFQ that is not open
        is unknown to anyone but its owner."""

        now = utcnow()
        rfq = self.db.get(Rfq, rfq_id)
        if rfq is None or (state_of(rfq, now) is not RfqState.OPEN and rfq.owner_principal != reader):
            raise _not_found()
        return self._detail(rfq, now)

    def search(
        self, filters: Mapping[str, str], *, etag: str | None, limit: int, offset: int
    ) -> dict[str, Any]:
        """Open RFQs passing every filter of the declaration, newest first with
        the RFQ id breaking ties, paged; ``count`` is how many pass in all.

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
        # ``created_at``; the RFQ id keeps their order stable between reads.
        rows = self.db.scalars(select(Rfq).where(_open_at(now)).order_by(Rfq.created_at.desc(), Rfq.rfq_id))
        matched = []
        for rfq in rows:
            published = self._published(rfq)
            if evaluate_all(published, criteria):
                matched.append({"rfq_id": rfq.rfq_id, "state": RfqState.OPEN.value, "created_at": _wire(rfq.created_at), **published})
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
                    "respond_by": _wire(rfq.respond_by),
                    "version": rfq.version,
                    "created_at": _wire(rfq.created_at),
                    "request_id": request_ids[rfq.rfq_id],
                }
                for rfq in page
            ],
            "count": count,
        }

    # -- persistence steps -----------------------------------------------------

    def _lock_principal(self, principal: str) -> None:
        """Lock ``principal``'s row, creating it on its first write, for the rest
        of the transaction."""

        self.db.execute(
            text(
                "INSERT INTO rfq_principal_locks (principal) VALUES (:principal) "
                "ON CONFLICT (principal) DO UPDATE SET principal = excluded.principal"
            ),
            {"principal": principal},
        )

    def _lock_rfq(self, rfq_id: str) -> Rfq | None:
        """Lock the RFQ's row for the rest of the transaction, and read it."""

        locked = self.db.execute(
            update(Rfq)
            .where(Rfq.rfq_id == rfq_id)
            .values(version=Rfq.version)
            .execution_options(synchronize_session=False)
        )
        if locked.rowcount == 0:
            return None
        return self.db.get(Rfq, rfq_id, populate_existing=True)

    # -- helpers ---------------------------------------------------------------

    def _owned_open(self, rfq_id: str, owner: str, now: datetime) -> Rfq:
        rfq = self._lock_rfq(rfq_id)
        if rfq is None:
            raise _not_found()
        state = state_of(rfq, now)
        if rfq.owner_principal != owner:
            # Another principal sees an open RFQ, so it is told it is not the
            # owner; one that is not open is unknown to it.
            if state is RfqState.OPEN:
                raise RfqRefused(403, "rfq_not_owner", "Only the RFQ's owner may act on it")
            raise _not_found()
        if state is not RfqState.OPEN:
            raise RfqRefused(409, "rfq_not_open", f"The RFQ is {state.value}", state=state.value)
        return rfq

    def _parse_body(self, body: bytes) -> dict[str, Any]:
        # The body is kept and answered as UTF-8 JSON, so it is decoded as
        # UTF-8 alone rather than by the parser's guess at its encoding, and
        # NaN and the infinities, which no JSON answer can carry, are refused.
        try:
            document = json.loads(body.decode("utf-8"), parse_constant=_refuse_constant)
        except (UnicodeDecodeError, ValueError):
            raise RfqRefused(422, "rfq_invalid", "The RFQ is not valid", problems=["<root>: not JSON"]) from None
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
                latest_respond_by=_wire(latest),
            )
        return deadline

    def _published(self, rfq: Rfq) -> dict[str, Any]:
        """The published request without its note, the registry's deadline laid over it."""

        published = json.loads(rfq.body)
        published.pop("note", None)
        published["respond_by"] = _wire(rfq.respond_by)
        return published

    def _detail(self, rfq: Rfq, now: datetime) -> dict[str, Any]:
        state = state_of(rfq, now)
        return {
            "rfq_id": rfq.rfq_id,
            "registry": self.registry,
            "state": state.value,
            "version": rfq.version,
            "created_at": _wire(rfq.created_at),
            "latest_respond_by": _wire(rfq.latest_respond_by),
            "buyer_reference": rfq.buyer_reference,
            "replacement": rfq.replacement_rfq_id if state is RfqState.CLOSED else None,
            "note": json.loads(rfq.body).get("note"),
            **self._published(rfq),
        }
