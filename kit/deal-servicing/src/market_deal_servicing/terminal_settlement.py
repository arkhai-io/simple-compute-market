"""The one step a settlement worker's terminal report reaches end service through.

Both compute storefronts wire their settlement worker's terminal callback to a
:class:`TerminalSettlement`, composed with their family's classifier of
terminal outcomes and their physical end, as :class:`~.watch.DealWatch` is
composed with a payment-stop classifier, so this kit names neither the
settlement runtime nor any domain. See openspec/specs/deal-lifecycle/spec.md,
"Terminal settlement reaches end service through one step in both compute
domains".
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Protocol

from .evidence import in_transaction
from .journal import Classification, EndSession, FinalRequest

logger = logging.getLogger(__name__)

#: The terminal outcomes a settlement worker names. Anything else it passes --
#: a generic status such as ``terminal`` or ``ready`` -- says nothing of the
#: escrow.
TERMINAL_OUTCOMES = frozenset({"collected", "expired", "reclaimed", "failed", "manual_required"})

#: The source identity prefix of a terminal settlement's final request; the
#: obligation follows it, so each obligation of a plan keeps its own request.
TERMINAL_SETTLEMENT_SOURCE_PREFIX = "settlement-terminal:"
TERMINAL_SETTLEMENT_SOURCE = "settlement"


class TerminalSettlementRecord(Protocol):
    """The fields of a settlement worker's obligation record the step reads."""

    @property
    def obligation_ref(self) -> str | None: ...

    @property
    def agreement_ref(self) -> str | None: ...

    @property
    def collection_state(self) -> str: ...

    @property
    def reclaim_state(self) -> str: ...


class TerminalClassifier(Protocol):
    """A family's rule for the end a terminal outcome makes: a classification
    kind, or ``None`` when the outcome ends nothing."""

    def __call__(self, outcome: str, *, at: int, term_end: int) -> str | None: ...


class TerminalSettlement:
    """Record the end a terminal settlement outcome makes, then drive the
    deal's physical end.

    Called with the worker's terminal callback's arguments, ``(record,
    outcome, reason)``. The deal is the record's Agreement, as each storefront
    keys its deals. ``prepare`` runs in the recording transaction before the
    deal's delivery record is read, for a domain that registers delivery
    lazily. ``drive_physical`` is the domain's physical end
    (``EndService.drive_physical``). ``clock`` is the process's time source:
    the end is recorded at the instant the storefront observes the outcome.
    """

    def __init__(
        self, path: str | Path, *, classify: TerminalClassifier,
        drive_physical: Callable[[str], Awaitable[object]], clock: Callable[[], int],
        prepare: Callable[[sqlite3.Connection, str], object] | None = None,
    ):
        self.path = Path(path)
        self.classify = classify
        self.drive_physical = drive_physical
        self.clock = clock
        self.prepare = prepare

    async def __call__(self, record: TerminalSettlementRecord, outcome: str, reason: str | None) -> None:
        """Decide from the record's own state, then the reported outcome.

        A record naming no obligation or no Agreement ends nothing and is
        logged as a diagnosed refusal, whatever its state. The worker reports
        a succeeded collection as a generic ``terminal``, passing whatever
        mechanism status the record holds, which may be the ``ready`` it was
        created with; so a succeeded collection is taken as ``collected`` and
        ends nothing, and a succeeded reclaim as ``reclaimed``, whatever
        string arrives. Only then is the outcome read. An outcome outside the
        worker's named five, or an Agreement with no delivery record here,
        ends nothing and is logged as a diagnosed refusal too, never raised:
        the obligation is terminal for the worker, and nothing on the record
        would change between retries.
        """
        obligation, agreement = record.obligation_ref, record.agreement_ref
        if record.collection_state == "succeeded":
            decided = "collected"
        elif record.reclaim_state == "succeeded":
            decided = "reclaimed"
        else:
            decided = outcome
        if not obligation or not agreement or decided not in TERMINAL_OUTCOMES:
            logger.warning(
                "terminal settlement ends nothing: obligation %s, Agreement %s, outcome %r%s",
                obligation or "(none)", agreement or "(none)", outcome,
                "" if decided in TERMINAL_OUTCOMES else " is not a named terminal outcome",
            )
            return
        if record.collection_state == "succeeded":
            return
        now = self.clock()
        if await in_transaction(self.path, lambda conn: self._record(conn, obligation, agreement, decided, now)):
            await self.drive_physical(agreement)

    def _record(
        self, conn: sqlite3.Connection, obligation: str, negotiation_id: str, outcome: str, now: int,
    ) -> bool:
        """Record the outcome's end once; whether the outcome ends delivery."""
        if self.prepare is not None:
            self.prepare(conn, negotiation_id)
        end = EndSession(conn)
        try:
            delivery = end.read(negotiation_id)
        except KeyError:
            logger.warning(
                "terminal settlement ends nothing: obligation %s, Agreement %s has no delivery record",
                obligation, negotiation_id,
            )
            return False
        kind = self.classify(outcome, at=now, term_end=delivery.service_end)
        if kind is None:
            return False
        source_ref = TERMINAL_SETTLEMENT_SOURCE_PREFIX + obligation
        if any(request.source_ref == source_ref for request in end.requests(negotiation_id)):
            return True
        end.record_end(FinalRequest(
            negotiation_id=negotiation_id, source_ref=source_ref, ended_at=now, observed_at=now,
            actor=delivery.seller, cause="settlement_" + outcome, source=TERMINAL_SETTLEMENT_SOURCE,
            evidence_refs=[obligation],
        ), now=now, classification=Classification.model_validate({"kind": kind, "evidence_refs": [obligation]}))
        return True
