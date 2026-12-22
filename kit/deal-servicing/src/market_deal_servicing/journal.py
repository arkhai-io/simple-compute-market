"""Caller-session delivery admission and an immutable effect journal."""

from __future__ import annotations

import hashlib
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Literal

from market_deal_lifecycle.adapters import DeliveryEndIntent
from market_deal_lifecycle.delivery import DeliveryPhase
from market_deal_lifecycle_contracts.models import (
    DeliveryView, Instant, LifecycleCommand, RecordedEnd, Reference, WireModel,
)
from market_identity import Identity, frame_fields
from pydantic import Field, model_validator

from .evidence import EvidenceSession
from .projection import read_seller_deal

Revision = Annotated[int, Field(strict=True, ge=0)]
ClassificationKind = Literal[
    "entitled_stop", "terms", "exhaustion", "ruling", "buyer_surrender",
    "unentitled_withdrawal", "provisioning_failure", "start_failure",
    "activation_lapse", "non_delivery",
]
PhysicalProgress = Literal["unstarted", "active", "end_recorded", "tearing_down", "released", "repair_required"]
IntentKind = Literal["terminate", "truncate", "billing", "filing", "append", "authorization"]
LAWFUL = frozenset({"entitled_stop", "terms", "exhaustion", "ruling", "buyer_surrender"})


class Classification(WireModel):
    kind: ClassificationKind
    evidence_refs: Annotated[list[Reference], Field(min_length=1)]

    @property
    def lawful(self) -> bool:
        return self.kind in LAWFUL


class FinalRequest(RecordedEnd):
    negotiation_id: Reference
    source_ref: Reference
    observed_at: Instant
    administrator_reason: str | None = None
    controlling_source_ref: Reference | None = None

    @property
    def attribution(self) -> RecordedEnd:
        return RecordedEnd(**self.model_dump(include={
            "ended_at", "actor", "cause", "source", "evidence_refs",
        }))


class UnresolvedFundingBound(WireModel):
    """The pool a deal was served from, whose unconfirmed-funding bound could
    not be read when the deal was registered.

    Kept so servicing can read the same pool again, through a reader keyed by
    site and pool, until it answers a number or none
    (``EndSession.freeze_unconfirmed_funding``).
    """

    site_id: Reference
    pool_id: Reference


class PaidTerm(WireModel):
    """The term a deal is paid for, held beside its record's immutable ``term_end``.

    ``verified_delivery`` is a term that starts at the instant the deal is first
    recorded available, within ``readiness_seconds`` of the commitment; ``start_utc``
    is the Agreement's signed window. ``end`` is written once, in the transaction
    that records ``available_at``, and is never later than the record's ``term_end``.
    """

    mode: Literal["verified_delivery", "start_utc"]
    readiness_seconds: Annotated[int, Field(strict=True, gt=0)] | None = None
    duration_seconds: Annotated[int, Field(strict=True, gt=0)]
    end: Instant | None = None

    @model_validator(mode="after")
    def coherent_mode(self) -> PaidTerm:
        if (self.mode == "verified_delivery") != (self.readiness_seconds is not None):
            raise ValueError("a readiness allowance belongs to a verified-delivery term alone")
        return self

    def without_end(self) -> PaidTerm:
        return self.model_copy(update={"end": None})


class DeliveryRecord(WireModel):
    """End service's record of one deal's delivery.

    ``unconfirmed_funding_seconds`` is how long delivery outlasts a funded
    instant no verified payment read confirms, as the deal's pool stated it
    when the deal was first registered: a number of seconds, ``None`` for a
    pool bounding nothing -- and for a record written before the field
    existed -- or an ``UnresolvedFundingBound`` naming the pool while its
    statement could not be read. A later registration never changes it, so a
    pool edit or a lapse in the site's projection cannot move a running deal's
    bound.
    """

    negotiation_id: Reference
    seller: Identity
    commitment_ref: Reference
    start_at: Instant
    term_end: Instant
    committed_at: Instant | None = None
    delivery_deadline_seconds: Annotated[int, Field(strict=True, gt=0)] | None = None
    unconfirmed_funding_seconds: Annotated[int, Field(strict=True, gt=0)] | UnresolvedFundingBound | None = None
    available_at: Instant | None = None
    phase: DeliveryPhase = DeliveryPhase.RESERVE
    progress: PhysicalProgress = "unstarted"
    revision: Revision = 0
    paid_term: PaidTerm | None = None

    @model_validator(mode="after")
    def coherent_term(self) -> DeliveryRecord:
        if self.term_end < self.start_at:
            raise ValueError("term end precedes Agreement start")
        paid_end = self.paid_term.end if self.paid_term is not None else None
        if paid_end is not None and not self.start_at <= paid_end <= self.term_end:
            raise ValueError("paid term ends outside the Agreement's envelope")
        if paid_end is not None and self.available_at is None:
            raise ValueError("a paid term's end is written with availability")
        return self

    @property
    def service_end(self) -> int:
        """The instant service ends: the paid term's end where one is recorded, else ``term_end``."""
        if self.paid_term is not None and self.paid_term.end is not None:
            return self.paid_term.end
        return self.term_end

    @property
    def deadline(self) -> int:
        if self.delivery_deadline_seconds is None or self.committed_at is None:
            return self.term_end
        return min(self.term_end, max(self.start_at, self.committed_at) + self.delivery_deadline_seconds)


class Admission(WireModel):
    """Admission's answer for a protected phase.

    ``admitted`` admits it; ``ended`` reports an end due by now; ``retry``
    reports a stale expected revision. ``awaiting_observation`` admits nothing
    and records nothing: the delivery deadline has passed undelivered for a
    deal that is not once-only, and no payment observation made at or after it
    has yet shown whether an earlier end wins (``EndSession.admit``).
    """

    status: Literal["admitted", "ended", "retry", "awaiting_observation"]
    revision: Revision
    ended_at: Instant | None = None


class FilingIntent(WireModel):
    command: LifecycleCommand
    not_before: Instant


class JournalIntent(WireModel):
    intent_ref: Reference
    negotiation_id: Reference
    kind: IntentKind
    operation_key: Reference
    payload: dict
    not_before: Instant
    state: Literal["pending", "done", "skipped"] = "pending"
    result: dict | None = None


def _term_of(record: DeliveryRecord) -> PaidTerm | None:
    """The paid term as registered: its end is the record's own, written with availability."""
    return record.paid_term.without_end() if record.paid_term is not None else None


def stable_ref(negotiation_id: str, kind: str, key: str) -> str:
    return hashlib.sha256(frame_fields((
        "arkhai.deal-servicing.intent.v1", negotiation_id, kind, key,
    ))).hexdigest()


@contextmanager
def atomic(conn: sqlite3.Connection) -> Iterator[None]:
    if not conn.in_transaction:
        raise RuntimeError("servicing writes require the caller's active transaction")
    name = "servicing_" + uuid.uuid4().hex
    conn.execute(f"SAVEPOINT {name}")
    try:
        yield
    except BaseException:
        conn.execute(f"ROLLBACK TO {name}")
        conn.execute(f"RELEASE {name}")
        raise
    else:
        conn.execute(f"RELEASE {name}")


class EndSession:
    """All ordering writes share the caller's delivery/Agreement transaction.

    The session issues no DDL: its tables are the storefront chain's
    (``market_deal_servicing.schema``).
    """

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def register(self, record: DeliveryRecord) -> None:
        """Record a deal for delivery once; a repeated registration changes nothing.

        A repeat that changes the accepted timing or identity is refused. One
        carrying another unconfirmed-funding bound is not: the bound is the
        pool's statement when the deal was first registered, which a later
        reading of the pool neither replaces nor contradicts.
        """
        with atomic(self.conn):
            old = self.conn.execute(
                "SELECT record FROM servicing_delivery WHERE negotiation_id=?", (record.negotiation_id,),
            ).fetchone()
            if old:
                previous = DeliveryRecord.model_validate_json(old[0])
                fields = {"seller", "commitment_ref", "start_at", "term_end", "delivery_deadline_seconds"}
                if record.committed_at is not None and previous.committed_at != record.committed_at:
                    raise ValueError("delivery registration changes verified commitment time")
                if previous.model_dump(include=fields) != record.model_dump(include=fields):
                    raise ValueError("delivery registration changes accepted timing or identity")
                if _term_of(previous) != _term_of(record):
                    raise ValueError("delivery registration changes the paid term")
                return
            self.conn.execute(
                "INSERT INTO servicing_delivery VALUES (?,?,?)",
                (record.negotiation_id, record.revision, record.model_dump_json()),
            )

    def confirm_commitment(self, negotiation_id: str, *, committed_at: int) -> DeliveryRecord:
        """Bind authority-verified timing without discarding pre-dispatch ends."""
        with atomic(self.conn):
            record = self.read(negotiation_id)
            if record.committed_at is not None:
                if record.committed_at != committed_at:
                    raise ValueError("verified commitment time cannot change")
                return record
            return self._write(record.model_copy(update={"committed_at": committed_at}))

    def freeze_unconfirmed_funding(
        self, negotiation_id: str, bound: int | None, *, expected_revision: int,
    ) -> Admission:
        """Replace an unresolved unconfirmed-funding bound with the pool's answer.

        ``bound`` is a number of seconds, or ``None`` for a pool bounding
        nothing. Under the record's revision, so of two concurrent answers only
        the first is kept: a stale revision answers ``retry`` and writes
        nothing, and a bound already resolved -- a number or none -- is left as
        it is.
        """
        with atomic(self.conn):
            record = self.read(negotiation_id)
            if record.revision != expected_revision:
                return Admission(status="retry", revision=record.revision)
            if not isinstance(record.unconfirmed_funding_seconds, UnresolvedFundingBound):
                return Admission(status="admitted", revision=record.revision)
            record = self._write(DeliveryRecord.model_validate(
                {**record.model_dump(), "unconfirmed_funding_seconds": bound},
            ))
            return Admission(status="admitted", revision=record.revision)

    def read(self, negotiation_id: str) -> DeliveryRecord:
        row = self.conn.execute(
            "SELECT revision,record FROM servicing_delivery WHERE negotiation_id=?", (negotiation_id,),
        ).fetchone()
        if row is None:
            raise KeyError(negotiation_id)
        return DeliveryRecord.model_validate_json(row[1]).model_copy(update={"revision": row[0]})

    def is_paid_term(self, negotiation_id: str) -> bool:
        """Whether the deal is paid for under the paid-term rule.

        Such a deal is returned only by the dispute authority's ruling on its
        ``delivery_end`` filing, so its seller sends no refund, reversal or stop.
        A deal with no delivery record is not one.
        """
        try:
            return self.read(negotiation_id).paid_term is not None
        except KeyError:
            return False

    def _write(self, record: DeliveryRecord) -> DeliveryRecord:
        revision = record.revision + 1
        updated = record.model_copy(update={"revision": revision})
        if self.conn.execute(
            "UPDATE servicing_delivery SET revision=?,record=? WHERE negotiation_id=? AND revision=?",
            (revision, updated.model_dump_json(), record.negotiation_id, record.revision),
        ).rowcount != 1:
            raise RuntimeError("delivery revision changed; retry the transaction")
        return updated

    def requests(self, negotiation_id: str) -> list[FinalRequest]:
        return [FinalRequest.model_validate_json(row[0]) for row in self.conn.execute(
            """SELECT request FROM servicing_final_requests WHERE negotiation_id=?
               ORDER BY ended_at, source_ref COLLATE BINARY""", (negotiation_id,),
        )]

    def classification(self, negotiation_id: str, source_ref: str) -> Classification | None:
        """A recorded final request's classification; ``None`` while its slot is pending."""
        row = self.conn.execute(
            "SELECT classification FROM servicing_final_requests WHERE negotiation_id=? AND source_ref=?",
            (negotiation_id, source_ref),
        ).fetchone()
        if row is None:
            raise KeyError(source_ref)
        return Classification.model_validate_json(row[0]) if row[0] is not None else None

    def selected_end(self, negotiation_id: str) -> FinalRequest | None:
        """The deal's end: the earliest request that echoes no other.

        A request naming a controlling end is that end's evidence, never an end
        of its own, even where its instant, read on another clock, is earlier.
        See openspec/specs/deal-lifecycle/spec.md, "End service keeps the
        earliest final request".
        """
        return next((request for request in self.requests(negotiation_id)
                     if request.controlling_source_ref is None), None)

    def view(self, negotiation_id: str) -> DeliveryView:
        record = self.read(negotiation_id)
        selected = self.selected_end(negotiation_id)
        return DeliveryView(
            recorded_end=selected.attribution if selected else None, progress=record.progress,
            site_reports=[
                item for item in EvidenceSession(self.conn).read(negotiation_id).items
                if item.kind == "lease_ended"
            ],
        )

    def journal(
        self, negotiation_id: str, kind: IntentKind,
        operation_key: str, payload: dict, *, not_before: int,
    ) -> JournalIntent:
        if not self.conn.in_transaction:
            raise RuntimeError("intent journaling requires the caller's transaction")
        ref = stable_ref(negotiation_id, kind, operation_key)
        intent = JournalIntent(
            intent_ref=ref, negotiation_id=negotiation_id, kind=kind,
            operation_key=operation_key, payload=payload, not_before=not_before,
        )
        old = self.intent(ref)
        if old is not None:
            fields = {"payload", "not_before"}
            if old.model_dump(include=fields) != intent.model_dump(include=fields):
                raise ValueError("intent key retry changes content")
            return old
        self.conn.execute(
            "INSERT INTO servicing_intents VALUES (?,?,?,?,?)",
            (ref, negotiation_id, kind, operation_key, intent.model_dump_json()),
        )
        return intent

    def intent(self, ref: str) -> JournalIntent | None:
        row = self.conn.execute(
            "SELECT intent FROM servicing_intents WHERE intent_ref=?", (ref,),
        ).fetchone()
        return JournalIntent.model_validate_json(row[0]) if row else None

    def intents(self, negotiation_id: str, *, pending_only: bool = False) -> list[JournalIntent]:
        items = [JournalIntent.model_validate_json(row[0]) for row in self.conn.execute(
            "SELECT intent FROM servicing_intents WHERE negotiation_id=? ORDER BY rowid", (negotiation_id,),
        )]
        return [item for item in items if not pending_only or item.state == "pending"]

    def acknowledge(self, ref: str, result: dict, *, state: Literal["pending", "done", "skipped"]) -> None:
        with atomic(self.conn):
            old = self.intent(ref)
            if old is None:
                raise KeyError(ref)
            if old.state != "pending":
                if old.state != state or old.result != result:
                    raise ValueError("completed intent cannot change")
                return
            updated = old.model_copy(update={"state": state, "result": result})
            self.conn.execute(
                "UPDATE servicing_intents SET intent=? WHERE intent_ref=?", (updated.model_dump_json(), ref),
            )

    def record_end(
        self, request: FinalRequest, *, now: int, filing_intent: FilingIntent | None = None,
        pending_classification: bool = False, classification: Classification | None = None,
    ) -> DeliveryRecord:
        with atomic(self.conn):
            record = self.read(request.negotiation_id)
            if request.observed_at > now:
                raise ValueError("end observation cannot be future-dated")
            if classification is None and not pending_classification:
                raise ValueError("an end requires verified classification or a pending slot")
            if classification is not None and pending_classification:
                raise ValueError("classification is either resolved or pending")
            if classification is not None and classification.lawful and filing_intent is not None:
                raise ValueError("lawful end cannot carry a self-penalty filing")
            if (classification is not None and not classification.lawful and filing_intent is None
                    and request.controlling_source_ref is None):
                raise ValueError("seller failure must atomically journal its filing")
            if pending_classification and filing_intent is not None:
                raise ValueError("pending classification cannot yet carry a filing")
            old = self.conn.execute(
                """SELECT request,classification FROM servicing_final_requests
                   WHERE negotiation_id=? AND source_ref=?""", (request.negotiation_id, request.source_ref),
            ).fetchone()
            if old:
                stored = FinalRequest.model_validate_json(old[0])
                # A pending request may since have been resolved as an echo,
                # which names its controlling end on the stored request
                # (``resolve_correction``); the pending request recorded again
                # as first recorded is still the same one.
                if pending_classification and request.controlling_source_ref is None:
                    stored = stored.model_copy(update={"controlling_source_ref": None})
                if stored != request:
                    raise ValueError("final-request identity retry changes content")
                if classification is not None and (
                    old[1] is None or Classification.model_validate_json(old[1]) != classification
                ):
                    raise ValueError("classification changes require pending-slot resolution")
                if filing_intent is not None:
                    self._filing(request, filing_intent)
                return record
            if request.controlling_source_ref is not None:
                self._validate_controlling(request, classification, request.controlling_source_ref)
                if filing_intent is not None:
                    raise ValueError("correlated report adopts its controlling filing")
            # A never-delivered correction covers the entire accepted term.
            basis = record.start_at
            self.conn.execute(
                "INSERT INTO servicing_final_requests VALUES (?,?,?,?,?,?)",
                (
                    request.negotiation_id, request.source_ref, request.ended_at, request.model_dump_json(),
                    classification.model_dump_json() if classification else None, basis,
                ),
            )
            if filing_intent is not None:
                self._filing(request, filing_intent)
            record = self._write(record.model_copy(update={
                "progress": record.progress if record.progress in {"released", "tearing_down"} else "end_recorded",
            }))
            self.schedule_physical(request.negotiation_id, now=now)
            return record

    def _validate_controlling(
        self, request: FinalRequest, classification: Classification | None, source_ref: str,
    ) -> None:
        """Refuse a correlated report unless it preserves its controlling end.

        A controlling end precedes the report it controls, except this journal's
        own missed delivery deadline: a site report timed on a clock behind the
        storefront's can name an earlier instant for the same end, and it is
        still that end's evidence, never an end of its own (``selected_end``).
        """
        row = self.conn.execute(
            """SELECT request,classification FROM servicing_final_requests
               WHERE negotiation_id=? AND source_ref=?""", (request.negotiation_id, source_ref),
        ).fetchone()
        if row is None or row[1] is None or source_ref == request.source_ref:
            raise ValueError("correlated end requires its verified controlling request")
        controlling = FinalRequest.model_validate_json(row[0])
        if (classification is None or Classification.model_validate_json(row[1]).kind != classification.kind
                or (controlling.ended_at > request.ended_at and controlling.source != "delivery_deadline")):
            raise ValueError("correlated report must preserve its controlling classification and end")
        if not classification.lawful:
            key = stable_ref(request.negotiation_id, "filing", source_ref)
            filing = self.intent(stable_ref(request.negotiation_id, "filing", key))
            selected = self.selected_end(request.negotiation_id)
            if filing is None and (selected is None or selected.source_ref == source_ref):
                raise ValueError("controlling seller failure requires its journaled filing")

    def _filing(self, request: FinalRequest, filing: FilingIntent) -> None:
        command = filing.command
        if command.negotiation_id != request.negotiation_id or command.kind != "delivery_end":
            raise ValueError("correction must be this deal's delivery_end intent")
        claim = DeliveryEndIntent.model_validate(command.payload)
        row = self.conn.execute(
            """SELECT correction_basis FROM servicing_final_requests
               WHERE negotiation_id=? AND source_ref=?""", (request.negotiation_id, request.source_ref),
        ).fetchone()
        if command.operation_key != stable_ref(request.negotiation_id, "filing", request.source_ref):
            raise ValueError("filing key must bind the correction source")
        if claim.cause != "payee":
            raise ValueError("seller correction has cause payee")
        if not claim.delivered and claim.ended_at != row[0]:
            raise ValueError("never-delivered correction must preserve its fixed basis")
        if filing.not_before < claim.ended_at:
            raise ValueError("a filing cannot be future-dated")
        # A classified earlier end settles whether a financial claim is owed.
        # An unclassified report cannot discharge this seller failure's filing.
        selected = self.selected_end(request.negotiation_id)
        if selected is not None and selected.source_ref != request.source_ref:
            classification = self.conn.execute(
                """SELECT classification FROM servicing_final_requests
                   WHERE negotiation_id=? AND source_ref=?""", (request.negotiation_id, selected.source_ref),
            ).fetchone()[0]
            if classification is not None:
                return
        self.journal(
            request.negotiation_id, "filing", command.operation_key,
            command.model_dump(mode="json"), not_before=filing.not_before,
        )

    def resolve_correction(
        self, negotiation_id: str, source_ref: str, expected_revision: int, *,
        evidence: list[str], classification: Classification, filing_intent: FilingIntent | None = None,
        controlling_source_ref: str | None = None,
    ) -> Admission:
        with atomic(self.conn):
            record = self.read(negotiation_id)
            if record.revision != expected_revision:
                return Admission(status="retry", revision=record.revision)
            if not evidence or not set(classification.evidence_refs).issubset(evidence):
                raise ValueError("classification requires the verified resolution evidence")
            row = self.conn.execute(
                """SELECT request,classification FROM servicing_final_requests
                   WHERE negotiation_id=? AND source_ref=?""", (negotiation_id, source_ref),
            ).fetchone()
            if row is None:
                raise KeyError(source_ref)
            request = FinalRequest.model_validate_json(row[0])
            linked = request.controlling_source_ref
            if controlling_source_ref is not None and linked is not None and controlling_source_ref != linked:
                raise ValueError("resolved controlling end cannot change")
            controlling = controlling_source_ref or linked
            if controlling is not None:
                self._validate_controlling(request, classification, controlling)
                if filing_intent is not None:
                    raise ValueError("correlated report adopts its controlling filing")
            if row[1] is not None:
                if Classification.model_validate_json(row[1]) != classification:
                    raise ValueError("resolved classification cannot change")
                if controlling_source_ref is not None and linked != controlling_source_ref:
                    raise ValueError("resolved controlling end cannot change")
                return Admission(status="admitted", revision=record.revision)
            if classification.lawful:
                if filing_intent is not None:
                    raise ValueError("lawful classification discharges correction")
            elif filing_intent is None and controlling is None:
                raise ValueError("seller failure requires a filing in the same transaction")
            if filing_intent is not None:
                self._filing(request, filing_intent)
            # An echo names its controlling end on the stored request, in the
            # classification's own transaction, so it is that end's evidence and
            # never selected as an end of its own (``selected_end``), even at an
            # equal instant where its source identity sorts first. Its source
            # identity, instant, actor, cause, source and evidence stay as recorded.
            if controlling is not None and linked is None:
                request = request.model_copy(update={"controlling_source_ref": controlling})
            self.conn.execute(
                """UPDATE servicing_final_requests SET classification=?, request=?
                   WHERE negotiation_id=? AND source_ref=?""",
                (classification.model_dump_json(), request.model_dump_json(), negotiation_id, source_ref),
            )
            record = self._write(record)
            return Admission(status="admitted", revision=record.revision)

    def failure_filing(self, request: FinalRequest, *, now: int, delivered: bool) -> FilingIntent:
        record = self.read(request.negotiation_id)
        old = self.conn.execute(
            "SELECT correction_basis FROM servicing_final_requests WHERE negotiation_id=? AND source_ref=?",
            (request.negotiation_id, request.source_ref),
        ).fetchone()
        basis = old[0] if old else record.start_at
        if delivered:
            basis = request.ended_at
        command = LifecycleCommand(
            negotiation_id=request.negotiation_id, kind="delivery_end",
            operation_key=stable_ref(request.negotiation_id, "filing", request.source_ref),
            payload=DeliveryEndIntent(ended_at=basis, delivered=delivered, cause="payee").model_dump(mode="json"),
        )
        return FilingIntent(command=command, not_before=max(request.observed_at, record.start_at, basis))

    def _deadline_failure(self, record: DeliveryRecord, *, now: int) -> None:
        request = FinalRequest(
            negotiation_id=record.negotiation_id, source_ref="delivery-deadline",
            ended_at=record.deadline, observed_at=record.deadline,
            actor=record.seller, cause="non_delivery", source="delivery_deadline",
            evidence_refs=["delivery-deadline"],
        )
        self.record_end(
            request, now=now, classification=Classification(kind="non_delivery", evidence_refs=request.evidence_refs),
            filing_intent=self.failure_filing(request, now=now, delivered=False),
        )

    def payment_observed_at(self, negotiation_id: str, commitment_ref: str) -> int | None:
        """The instant of the latest successful payment observation of the commitment."""
        row = self.conn.execute(
            """SELECT observed_at FROM servicing_payment_observations
               WHERE negotiation_id=? AND commitment_ref=?""", (negotiation_id, commitment_ref),
        ).fetchone()
        return row[0] if row else None

    def _deadline_unobserved(self, record: DeliveryRecord) -> bool:
        """Whether a missed deadline waits for a payment observation made at or after it.

        A rate buyer ends at the payment authority, and its hint to the
        storefront is lost while the storefront is down, so its stop reaches
        this journal only through a later payment observation. A recorded seller
        non-delivery is never reclassified, so for a deal that is not once-only
        the deadline is recorded only once an observation made at or after it
        has had the chance to record an earlier end; until then, an authority
        outage included, nothing is recorded or filed. A once-only buyer ends at
        the storefront, and a deal with no seller projection has no payment
        watch, so both keep the deadline rule. See
        openspec/specs/deal-lifecycle/spec.md, "Delivery authorization
        delegates payment interpretation".
        """
        return payment_unobserved(self, record, record.deadline)

    def admit(
        self, negotiation_id: str, phase: DeliveryPhase, expected_revision: int, *, now: int,
    ) -> Admission:
        with atomic(self.conn):
            record = self.read(negotiation_id)
            if record.revision != expected_revision:
                return Admission(status="retry", revision=record.revision)
            selected = self.selected_end(negotiation_id)
            missed_deadline = (
                record.committed_at is not None and record.delivery_deadline_seconds is not None and now > record.deadline
                and (record.available_at is None or record.available_at > record.deadline)
            )
            if selected is not None and selected.ended_at <= now and (
                not missed_deadline or selected.ended_at <= record.deadline
            ):
                return Admission(status="ended", revision=record.revision, ended_at=selected.ended_at)
            if missed_deadline:
                if self._deadline_unobserved(record):
                    return Admission(status="awaiting_observation", revision=record.revision)
                self._deadline_failure(record, now=now)
                return Admission(status="ended", revision=self.read(negotiation_id).revision, ended_at=record.deadline)
            if now >= record.service_end:
                return Admission(status="ended", revision=record.revision, ended_at=record.service_end)
            phases = list(DeliveryPhase)
            latest_phase = max((record.phase, phase), key=phases.index)
            if latest_phase != record.phase:
                record = self._write(record.model_copy(update={"phase": latest_phase}))
            return Admission(
                status="admitted", revision=record.revision,
                ended_at=selected.ended_at if selected else None,
            )

    def available(self, negotiation_id: str, *, at: int, expected_revision: int, now: int) -> Admission:
        with atomic(self.conn):
            record = self.read(negotiation_id)
            if record.revision != expected_revision:
                return Admission(status="retry", revision=record.revision)
            if record.available_at is not None and record.available_at != at:
                raise ValueError("durable availability cannot change")
            if at > now:
                raise ValueError("availability cannot be future-dated")
            admission = self.admit(negotiation_id, DeliveryPhase.DISCLOSE, expected_revision, now=now)
            if admission.status != "admitted":
                return admission
            record = self.read(negotiation_id)
            if record.available_at is not None:
                return Admission(status="admitted", revision=record.revision)
            update: dict[str, object] = {"available_at": at, "progress": "active"}
            if record.paid_term is not None:
                started = at if record.paid_term.mode == "verified_delivery" else record.start_at
                update["paid_term"] = record.paid_term.model_copy(
                    update={"end": started + record.paid_term.duration_seconds},
                )
            record = self._write(DeliveryRecord.model_validate({**record.model_dump(), **update}))
            return Admission(status="admitted", revision=record.revision)

    def schedule_physical(self, negotiation_id: str, *, now: int) -> JournalIntent | None:
        selected = self.selected_end(negotiation_id)
        if selected is None:
            return None
        terminate = selected.ended_at <= now
        kind: IntentKind = "terminate" if terminate else "truncate"
        key = "terminate" if terminate else f"truncate:{selected.ended_at}"
        # A termination is independent of later earlier evidence; never restart it.
        old = self.intent(stable_ref(negotiation_id, kind, key))
        if old is not None:
            return old
        return self.journal(
            negotiation_id, kind, key, {"at": selected.ended_at}, not_before=now,
        )

    def physical_progress(self, negotiation_id: str, progress: PhysicalProgress) -> None:
        with atomic(self.conn):
            record = self.read(negotiation_id)
            if record.progress == "released" and progress != "released":
                return
            if record.progress == "tearing_down" and progress in {"unstarted", "active", "end_recorded"}:
                return
            self._write(record.model_copy(update={"progress": progress}))

    def check_and_record(self, negotiation_id: str, operation_key: str, digest: str) -> bool:
        self.conn.execute(
            "INSERT OR IGNORE INTO servicing_operations VALUES (?,?,?)", (negotiation_id, operation_key, digest),
        )
        return self.conn.execute(
            "SELECT digest FROM servicing_operations WHERE negotiation_id=? AND operation_key=?",
            (negotiation_id, operation_key),
        ).fetchone()[0] == digest


def payment_unobserved(session: EndSession, record: DeliveryRecord, instant: int) -> bool:
    """Whether the deal still awaits a payment observation made at or after ``instant``.

    True for a deal that is not once-only until such an observation exists:
    its buyer ends it at the payment authority, so only a later observation can
    record that earlier end, and an end the storefront would record at
    ``instant`` waits for it. A once-only deal, and one with no seller
    projection, which has no payment watch, never waits.
    """
    deal = read_seller_deal(session.conn, record.negotiation_id)
    if deal is None or deal.once_only:
        return False
    observed_at = session.payment_observed_at(record.negotiation_id, record.commitment_ref)
    return observed_at is None or observed_at < instant
