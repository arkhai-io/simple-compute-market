"""Publication approval: the terms digest, the durable approval record, and the gate.

A storefront in ``operator`` mode publishes a new listing, or applies a changed
term of sale to a published one, only once an operator has approved its exact
terms. A publication approval names a candidate's derivation key and the digest
of its identity-and-terms document; the document is the domain's, built from the
fields its own listing comparison names, and this module never reads a field of
it, so approval and refresh share one definition of a term of sale.

What a cycle derives, writes, closes and reopens stays the domain's. The gate is
a decision the domain's own paths ask for -- its new-listing path before it
persists a candidate no listing holds, its reconcile path after its comparison
and before it writes, and the refusal path (``RefusedCandidates``) -- and it
answers apply, keep the approved terms, narrow them to the options the
storefront still admits, close for having none, or hold.

Approvals are scoped to a derivation key's withdrawal epoch, and name the epoch
their operator was shown: a cycle reads the epochs before it derives any terms,
so no reported epoch is later than the terms beside it except where the cycle's
own withdrawal raised it, and the store records an approval only while the epoch
it names is still the key's. Each withdrawal of
a settlement option the storefront rules out raises the key's epoch, committed
in the store's own transaction before the domain's listing write begins, since
the domain writes listings through its own repository and shares no transaction
with this store. A crash between the two leaves the epoch raised and the listing
unwritten, which fails closed: only approvals of the key's current epoch
authorize publication, so no approval made before a withdrawal re-adds what it
withdrew. The reverse order would let a listing be narrowed under an epoch an
earlier approval still names.

A seller who removes every settlement choice leaves nothing an approval could
name, so a proven removal closes the listing through the same no-option close,
whatever its options' mechanisms report. A domain answers what it could read of
a listing's settlement choices (:class:`SettlementChoices`); only *removed*
closes, and *unreadable* holds. A cycle that finds an open listing whose key is
marked ``closed`` closes it, which completes a close a stop interrupted.

A stored listing is its own approved baseline: a listing is stored only by a
publication its mode admitted, a refresh to approved terms or a withdrawal, a
seller's own create, or a carry-over of published terms. Pending candidates are
not stored; each cycle derives them. See
openspec/specs/storefront-publication/spec.md, "A publication approval binds a
candidate's identity and terms of sale" and "Publication approvals are durable
and idempotent".
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import sqlite3
from collections.abc import Awaitable, Callable, Mapping
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Protocol, TypeVar

import injected_time
from core_storefront.publication_runner import NO_SETTLEMENT_OPTION
from market_identity import canonical_json

from .listing_locks import ListingLocks

T = TypeVar("T")


#: The version of every domain's identity-and-terms document. A change to the
#: fields a domain's comparison names, or to their encoding, raises it, so an
#: approval recorded under an earlier version matches no candidate.
TERMS_DOCUMENT_VERSION = 1

#: The document's member naming its version.
TERMS_DOCUMENT_KEY = "terms_document"

_DIGEST_FORM = re.compile(r"sha256:[0-9a-f]{64}")

#: Why a published listing or a candidate is held while a registry whose
#: recommended dispute authorities its options carry could not be read.
DISPUTE_AUTHORITIES_UNREAD = "dispute_authorities_unread"
#: The cycle report's action, and the site derivation's entry, for a candidate
#: or a listing's change that waits for a publication approval.
AWAITING_APPROVAL = "awaiting_approval"
#: Why a published listing is held when no settlement choice is left to derive
#: and the source that could state one cannot be read.
SETTLEMENT_CLAUSES_UNREADABLE = "settlement_clauses_unreadable"

PUBLICATION_APPROVALS_TABLE = "publication_approvals"
PUBLICATION_WITHDRAWALS_TABLE = "publication_withdrawals"


class PublicationApprovalMode(str, Enum):
    """``[capacity].publication_approval``: whether publication waits for an
    operator's approval of each new listing's and changed term's exact terms."""

    AUTOMATIC = "automatic"
    OPERATOR = "operator"


class SettlementChoices(str, Enum):
    """What a domain could read of a listing's settlement choices.

    - ``REMOVED`` -- every source that may state them was read, and together
      they state none: the seller removed every choice.
    - ``STATED`` -- some source states a choice.
    - ``UNREADABLE`` -- none is stated, but a source that could state one holds
      something that cannot be read, which proves nothing.
    """

    REMOVED = "removed"
    STATED = "stated"
    UNREADABLE = "unreadable"


class CycleReport(Protocol):
    """What the gate records into: a publication cycle's report, whose
    ``dry_run`` marks a preview."""

    dry_run: bool

    def record(self, action: str, **details: Any) -> None: ...


# -- the terms document ------------------------------------------------------


def terms_digest(document: Mapping[str, Any]) -> str:
    """The digest of a terms document: SHA-256 over its RFC 8785 canonical JSON,
    written ``sha256:`` and 64 lowercase hexadecimal digits."""
    return "sha256:" + hashlib.sha256(canonical_json(dict(document))).hexdigest()


def is_terms_digest(value: object) -> bool:
    """Whether ``value`` has a terms digest's form, whatever document it names."""
    return isinstance(value, str) and _DIGEST_FORM.fullmatch(value) is not None


@dataclass(frozen=True)
class TermsDocument:
    """A domain's identity-and-terms document and its digest.

    ``fields`` is the domain's mapping of identity and term fields; the
    document adds its version beside them. The kit reads no field of it.
    """

    document: Mapping[str, Any]
    digest: str

    @classmethod
    def of(cls, fields: Mapping[str, Any]) -> TermsDocument:
        if TERMS_DOCUMENT_KEY in fields:
            raise ValueError(f"a domain's terms fields may not name {TERMS_DOCUMENT_KEY!r}")
        document = {**fields, TERMS_DOCUMENT_KEY: TERMS_DOCUMENT_VERSION}
        return cls(document=document, digest=terms_digest(document))

    def differing_fields(self, other: TermsDocument) -> list[str]:
        """The members whose values differ between two documents, sorted."""
        names = set(self.document) | set(other.document)
        return sorted(
            name for name in names
            if self.document.get(name) != other.document.get(name)
        )


# -- the durable record ------------------------------------------------------


def _timestamp(value: datetime) -> str:
    utc = value.astimezone(timezone.utc)
    return f"{utc.strftime('%Y-%m-%dT%H:%M:%S')}.{utc.microsecond // 1000:03d}Z"



@dataclass(frozen=True)
class WithdrawalState:
    """A derivation key's withdrawal epoch, 0 with no withdrawal recorded, and
    whether a close for having no settlement option awaits a fresh approval."""

    epoch: int = 0
    closed: bool = False
    withdrawn_at: str | None = None


@dataclass(frozen=True)
class PublicationApproval:
    """One recorded approval: who approved which terms of a key, in which epoch."""

    derivation_key: str
    terms_digest: str
    epoch: int
    approved_by: str
    approved_at: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "derivation_key": self.derivation_key,
            "terms_digest": self.terms_digest,
            "epoch": self.epoch,
            "approved_by": self.approved_by,
            "approved_at": self.approved_at,
        }


@dataclass(frozen=True)
class RecordedApproval:
    """A recorded approve request's result: the approval of the key's current
    epoch, and whether this request recorded it or found it already recorded."""

    approval: PublicationApproval
    recorded: bool


class SQLitePublicationApprovalStore:
    """The approval record and withdrawal epochs over a storefront's database.

    Every method is async and opens its own connection, as the storefront's
    other repositories do; each write commits in its own transaction.
    ``clock`` is the process's time source unless a caller injects one.
    """

    def __init__(
        self, db_path: str, *, clock: Callable[[], datetime] = injected_time.now_datetime
    ) -> None:
        self.db_path = db_path
        self._clock = clock

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, isolation_level=None)
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    @staticmethod
    def _state(conn: sqlite3.Connection, key: str) -> WithdrawalState:
        row = conn.execute(
            f"SELECT epoch, closed, withdrawn_at FROM {PUBLICATION_WITHDRAWALS_TABLE} "
            "WHERE derivation_key = ?",
            (key,),
        ).fetchone()
        if row is None:
            return WithdrawalState()
        return WithdrawalState(epoch=int(row[0]), closed=bool(row[1]), withdrawn_at=str(row[2]))

    def _read(self, key: str) -> WithdrawalState:
        conn = self._connect()
        try:
            return self._state(conn, key)
        finally:
            conn.close()

    async def withdrawal(self, derivation_key: str) -> WithdrawalState:
        """The key's current epoch and ``closed`` mark."""
        return await asyncio.to_thread(self._read, derivation_key)

    def _raise(self, key: str, close: bool) -> WithdrawalState:
        stamp = _timestamp(self._clock())
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    f"INSERT INTO {PUBLICATION_WITHDRAWALS_TABLE} "
                    "(derivation_key, epoch, closed, withdrawn_at) VALUES (?, 1, ?, ?) "
                    "ON CONFLICT(derivation_key) DO UPDATE SET epoch = epoch + 1, "
                    "closed = excluded.closed, withdrawn_at = excluded.withdrawn_at",
                    (key, int(close), stamp),
                )
                state = self._state(conn, key)
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            return state
        finally:
            conn.close()

    async def raise_epoch(self, derivation_key: str, *, close: bool = False) -> WithdrawalState:
        """Raise the key's withdrawal epoch, marking it ``closed`` when the
        withdrawal closes its listing, and commit before returning, so the
        caller's listing write follows a committed raise."""
        return await asyncio.to_thread(self._raise, derivation_key, close)

    def _clear(self, key: str) -> None:
        conn = self._connect()
        try:
            conn.execute(
                f"UPDATE {PUBLICATION_WITHDRAWALS_TABLE} SET closed = 0 WHERE derivation_key = ?",
                (key,),
            )
        finally:
            conn.close()

    async def clear_closed(self, derivation_key: str) -> None:
        """Clear the key's ``closed`` mark once its listing has reopened."""
        await asyncio.to_thread(self._clear, derivation_key)

    def _record(
        self, key: str, digest: str, epoch: int, approved_by: str
    ) -> RecordedApproval | None:
        stamp = _timestamp(self._clock())
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                if self._state(conn, key).epoch != epoch:
                    conn.execute("ROLLBACK")
                    return None
                cursor = conn.execute(
                    f"INSERT OR IGNORE INTO {PUBLICATION_APPROVALS_TABLE} "
                    "(derivation_key, terms_digest, epoch, approved_by, approved_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (key, digest, epoch, approved_by, stamp),
                )
                row = conn.execute(
                    f"SELECT approved_by, approved_at FROM {PUBLICATION_APPROVALS_TABLE} "
                    "WHERE derivation_key = ? AND terms_digest = ? AND epoch = ?",
                    (key, digest, epoch),
                ).fetchone()
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()
        return RecordedApproval(
            PublicationApproval(key, digest, epoch, str(row[0]), str(row[1])),
            recorded=cursor.rowcount > 0,
        )

    async def record_approval(
        self, derivation_key: str, terms_digest: str, *, epoch: int, approved_by: str
    ) -> RecordedApproval | None:
        """Record an approval of ``epoch``, or ``None``, writing nothing, when
        that is not the key's current epoch.

        The comparison and the insert are one transaction, so no withdrawal
        falls between them. Idempotent within the epoch: a repeat keeps the
        first row, its subject and time included. The same digest in a later
        epoch is a new row.
        """
        return await asyncio.to_thread(
            self._record, derivation_key, terms_digest, epoch, approved_by
        )

    def _approved(self, key: str, digest: str) -> bool:
        conn = self._connect()
        try:
            epoch = self._state(conn, key).epoch
            row = conn.execute(
                f"SELECT 1 FROM {PUBLICATION_APPROVALS_TABLE} "
                "WHERE derivation_key = ? AND terms_digest = ? AND epoch = ?",
                (key, digest, epoch),
            ).fetchone()
        finally:
            conn.close()
        return row is not None

    async def approved(self, derivation_key: str, terms_digest: str) -> bool:
        """Whether an approval of the key's current epoch names ``terms_digest``."""
        return await asyncio.to_thread(self._approved, derivation_key, terms_digest)

    def _list(self) -> list[PublicationApproval]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT derivation_key, terms_digest, epoch, approved_by, approved_at "
                f"FROM {PUBLICATION_APPROVALS_TABLE} "
                "ORDER BY derivation_key, epoch, approved_at, terms_digest"
            ).fetchall()
        finally:
            conn.close()
        return [
            PublicationApproval(str(a), str(b), int(c), str(d), str(e))
            for a, b, c, d, e in rows
        ]

    async def approvals(self) -> list[PublicationApproval]:
        """Every recorded approval, every epoch's."""
        return await asyncio.to_thread(self._list)

    def _current_epochs(self) -> dict[str, int]:
        conn = self._connect()
        try:
            rows = conn.execute(
                f"SELECT derivation_key, epoch FROM {PUBLICATION_WITHDRAWALS_TABLE}"
            ).fetchall()
        finally:
            conn.close()
        return {str(key): int(epoch) for key, epoch in rows}

    async def current_epochs(self) -> dict[str, int]:
        """Each key with a withdrawal recorded, and its current epoch."""
        return await asyncio.to_thread(self._current_epochs)

    def _prune(self, retention_seconds: int) -> int:
        cutoff = _timestamp(self._clock() - timedelta(seconds=retention_seconds))
        conn = self._connect()
        try:
            cursor = conn.execute(
                f"DELETE FROM {PUBLICATION_APPROVALS_TABLE} WHERE EXISTS ("
                f"SELECT 1 FROM {PUBLICATION_WITHDRAWALS_TABLE} AS w "
                f"WHERE w.derivation_key = {PUBLICATION_APPROVALS_TABLE}.derivation_key "
                f"AND {PUBLICATION_APPROVALS_TABLE}.epoch < w.epoch "
                "AND w.withdrawn_at < ?)",
                (cutoff,),
            )
        finally:
            conn.close()
        return cursor.rowcount

    async def prune(self, retention_seconds: int | None) -> int:
        """Remove the approvals that authorize nothing once their age,
        measured from their key's latest withdrawal, passes the limit.

        Only a row of an epoch earlier than its key's current one is removed,
        and only once the key's latest ``withdrawn_at`` is older than
        ``retention_seconds``: that withdrawal is never earlier than the raise
        that superseded the row, so the clock never starts before the row
        stopped authorizing. A current-epoch row may authorize a candidate still
        waiting to publish and a withdrawal row holds the epoch itself, so
        neither is ever removed. With no limit nothing is. Returns how many
        rows were removed.
        """
        if retention_seconds is None:
            return 0
        return await asyncio.to_thread(self._prune, retention_seconds)


class ApprovalStore(Protocol):
    """What the gate reads and writes of the approval record; the store above
    is the storefronts' one implementation."""

    async def withdrawal(self, derivation_key: str) -> WithdrawalState: ...

    async def current_epochs(self) -> dict[str, int]: ...

    async def raise_epoch(self, derivation_key: str, *, close: bool = False) -> WithdrawalState: ...

    async def clear_closed(self, derivation_key: str) -> None: ...

    async def approved(self, derivation_key: str, terms_digest: str) -> bool: ...

    async def prune(self, retention_seconds: int | None) -> int: ...


# -- what a domain contributes -----------------------------------------------


@dataclass(frozen=True)
class CandidateTerms:
    """A fresh derivation's terms document, or why it is held.

    ``hold`` is ``settlement_mechanism_unknown`` while any mechanism the
    candidate could publish is unknown, or ``dispute_authorities_unread`` while
    a registry whose recommended authorities its options would carry is
    unread: its digest would move with whether a dependency answered, so it is
    never offered for approval. ``detail`` is reported beside the hold.
    """

    terms: TermsDocument
    hold: str | None = None
    detail: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ApprovedTerms:
    """A listing's stored, approved terms, each approved option classified.

    ``approved`` is the stored listing's document; ``narrowed`` the same less
    the options the storefront now rules out, equal to ``approved`` when none
    is; ``remaining_options`` how many options ``narrowed`` keeps. ``hold`` is
    set as :class:`CandidateTerms`' is, from the approved options' mechanisms
    and the registries their authorities come from. ``payload`` is the domain's
    own data for its narrowed write; the kit passes it back untouched.
    """

    approved: TermsDocument
    narrowed: TermsDocument
    remaining_options: int
    ruled_out: tuple[str, ...] = ()
    hold: str | None = None
    detail: Mapping[str, Any] = field(default_factory=dict)
    payload: Any = None

    @property
    def withdraws(self) -> bool:
        return self.narrowed.digest != self.approved.digest


class PublicationApprovalHook(Protocol):
    """What the refusal path needs of a domain: its stored listing's approved
    terms, classified, and the write of those terms narrowed.

    The domain's new-listing and reconcile paths build the same values and
    perform the same writes themselves, beside their own comparison.
    """

    async def approved_terms(self, listing: Mapping[str, Any]) -> ApprovedTerms: ...

    async def write_narrowed(self, listing_id: str, terms: ApprovedTerms) -> Any: ...


class SettlementChoiceHook(Protocol):
    """A domain's two answers about a listing's settlement choices: for a
    candidate its payload builder refused, from the derivation that refused it,
    and for one stored listing, from what the storefront holds, with no network
    call. A cycle takes a domain with no ``candidate_choices`` to prove
    nothing, closing and holding nothing on that ground; the judgement of
    current permissions requires ``listing_choices``."""

    async def candidate_choices(
        self, candidate: Mapping[str, Any], refusal: Exception
    ) -> SettlementChoices: ...

    async def listing_choices(
        self, listing: Mapping[str, Any]
    ) -> SettlementChoices: ...


# -- reopening outside a cycle ------------------------------------------------


async def reopen_unless_marked(
    store: ApprovalStore,
    locks: ListingLocks,
    derivation_key: str,
    *,
    listing_id: str,
    write: Callable[[], Awaitable[Any]],
) -> bool:
    """Run ``write``, a local reopen of ``listing_id``, unless its key is marked
    ``closed``; returns whether it ran.

    The check and the write are one step under the listing's state lock, which
    a withdrawal's raise also takes, so no withdrawal falls between them. A
    marked key reopens only through a publication cycle, on a current approval.
    ``write`` is local only: it takes no lock and sends nothing.
    """
    async with locks.state(listing_id):
        if (await store.withdrawal(derivation_key)).closed:
            return False
        await write()
    return True


# -- the gate ----------------------------------------------------------------


class GateAction(str, Enum):
    """What the gate answers a domain's path.

    - ``APPLY`` -- publish, refresh or reopen at the fresh terms, as without
      the gate.
    - ``KEEP`` -- keep the stored, approved terms: an open listing is left as
      it is, and one reconciliation closed reopens at them.
    - ``NARROW`` -- write the approved terms less the ruled-out options, and
      refresh or reopen at them; the epoch is already raised.
    - ``CLOSE`` -- close as ``no_settlement_option``; the epoch is already
      raised and the key marked ``closed``.
    - ``HOLD`` -- change nothing: no listing is published, written or reopened.
    """

    APPLY = "apply"
    KEEP = "keep"
    NARROW = "narrow"
    CLOSE = "close"
    HOLD = "hold"


@dataclass(frozen=True)
class GateDecision:
    action: GateAction
    #: The narrowed terms a ``NARROW`` writes.
    terms: ApprovedTerms | None = None
    #: Why the gate held, kept or closed.
    reason: str | None = None

    @property
    def awaiting(self) -> bool:
        return self.reason == AWAITING_APPROVAL


_APPLY = GateDecision(GateAction.APPLY)


class PublicationGate:
    """The gate's decision for a storefront's publication cycle.

    In ``automatic`` mode every decision is ``APPLY`` and no epoch is raised:
    publication runs as it does without the gate. In ``operator`` mode the gate
    reads the store and records into ``report`` what waits and what is held,
    under the entry's ``source`` (its site and pool at least), so each entry
    reaches its site's derivation. A preview, the report's ``dry_run``, raises
    no epoch and writes nothing; it reports what it would decide.

    Given the storefront's ``locks``, each epoch raise is made under the
    listing's state lock, so none falls between another path's check of the
    mark and its write.
    """

    def __init__(
        self,
        *,
        mode: PublicationApprovalMode,
        store: ApprovalStore | None,
        report: CycleReport,
        retention_seconds: int | None = None,
        locks: ListingLocks | None = None,
    ) -> None:
        if mode is PublicationApprovalMode.OPERATOR and store is None:
            raise ValueError("operator mode needs an approval store")
        self.mode = mode
        self._store = store
        self._report = report
        self._retention_seconds = retention_seconds
        self._locks = locks
        # Each withdrawn key's epoch as of ``read_epochs``, and as this cycle's
        # own withdrawals raised it since; ``None`` before the read.
        self._epochs: dict[str, int] | None = None

    @property
    def gates(self) -> bool:
        return self.mode is PublicationApprovalMode.OPERATOR

    def _require_store(self) -> ApprovalStore:
        assert self._store is not None
        return self._store

    async def read_epochs(self) -> None:
        """Read every key's withdrawal epoch, before the cycle derives any
        terms: the epoch a report names must be one its terms were not derived
        ahead of."""
        if self.gates:
            self._epochs = dict(await self._require_store().current_epochs())

    def _epoch(self, derivation_key: str) -> int:
        if self._epochs is None:
            raise RuntimeError("a cycle reads the withdrawal epochs before it derives terms")
        return self._epochs.get(derivation_key, 0)

    def _hold(
        self, source: Mapping[str, Any], reason: str, detail: Mapping[str, Any], **extra: Any
    ) -> GateDecision:
        self._report.record("hold", **source, **extra, reason=reason, **detail)
        return GateDecision(GateAction.HOLD, reason=reason)

    async def candidate(
        self, derivation_key: str, fresh: CandidateTerms, *, source: Mapping[str, Any]
    ) -> GateDecision:
        """Decide a candidate no listing holds: ``APPLY`` once an approval of
        the key's current epoch names its digest, otherwise ``HOLD``, reported
        as awaiting approval or as its hold."""
        if not self.gates:
            return _APPLY
        if fresh.hold is not None:
            return self._hold(source, fresh.hold, fresh.detail, derivation_key=derivation_key)
        if await self._require_store().approved(derivation_key, fresh.terms.digest):
            return _APPLY
        self._report.record(
            AWAITING_APPROVAL,
            **source,
            derivation_key=derivation_key,
            terms_digest=fresh.terms.digest,
            epoch=self._epoch(derivation_key),
            terms=dict(fresh.terms.document),
            reason=AWAITING_APPROVAL,
        )
        return GateDecision(GateAction.HOLD, reason=AWAITING_APPROVAL)

    def _state_lock(self, listing_id: str):
        return nullcontext() if self._locks is None else self._locks.state(listing_id)

    async def _raise(
        self, derivation_key: str, listing_id: str, *, close: bool
    ) -> None:
        """Raise the key's withdrawal epoch, marked for a close; a preview
        raises nothing."""
        if self._report.dry_run:
            return
        async with self._state_lock(listing_id):
            raised = await self._require_store().raise_epoch(
                derivation_key, close=close
            )
        # Only this raise: an epoch further on also holds a withdrawal the
        # terms were not derived after.
        if (
            self._epochs is not None
            and raised.epoch == self._epoch(derivation_key) + 1
        ):
            self._epochs[derivation_key] = raised.epoch

    async def closing(
        self,
        derivation_key: str,
        *,
        listing_id: str,
        choices: SettlementChoices | None = None,
    ) -> GateDecision | None:
        """The close an open listing is due before any of its options is judged,
        or ``None``.

        A key already marked ``closed`` closes, whatever the source now states,
        which completes a close a stop interrupted. ``choices`` of ``REMOVED``
        closes too, raising the epoch and marking the key, whatever the stored
        options' mechanisms report and ahead of any hold.
        """
        if not self.gates:
            return None
        if (await self._require_store().withdrawal(derivation_key)).closed:
            return GateDecision(GateAction.CLOSE, reason=NO_SETTLEMENT_OPTION)
        if choices is SettlementChoices.REMOVED:
            await self._raise(derivation_key, listing_id, close=True)
            return GateDecision(GateAction.CLOSE, reason=NO_SETTLEMENT_OPTION)
        return None

    async def listing(
        self,
        derivation_key: str,
        *,
        listing_id: str,
        is_open: bool,
        approved: ApprovedTerms,
        fresh: CandidateTerms | None,
        source: Mapping[str, Any],
        choices: SettlementChoices | None = None,
    ) -> GateDecision:
        """Decide a listing the key's candidate is bound to.

        ``fresh`` is the candidate's fresh derivation, or ``None`` on the
        refusal path, where nothing could be derived, and ``choices`` what the
        domain read of its settlement choices there. In order:

        - an open listing whose key is marked ``closed``, or whose seller
          removed every choice, closes (``closing``);
        - ``UNREADABLE`` choices hold the listing as an unknown mechanism does,
          as ``settlement_clauses_unreadable``;
        - a key marked ``closed`` reopens only on an approval of the current
          epoch naming the fresh digest; until then it is held, awaiting it;
        - approved options the storefront rules out are withdrawn: the epoch
          is raised, marked ``closed`` when none remains (``CLOSE``), and the
          listing narrowed (``NARROW``); an approval of the current epoch
          naming the fresh digest applies it instead (``APPLY``), after the
          same raise;
        - a hold (an unknown mechanism, an unread registry) keeps the listing
          as it is, and reports no change awaiting approval;
        - fresh terms equal to the approved ones, or named by an approval of
          the current epoch, are applied; any other change is reported
          awaiting approval and the approved terms are kept (``KEEP``).
        """
        if not self.gates:
            return _APPLY
        store = self._require_store()
        if is_open:
            closing = await self.closing(
                derivation_key, listing_id=listing_id, choices=choices
            )
            if closing is not None:
                return closing
        held = (fresh.hold if fresh is not None else None) or approved.hold
        detail = {
            **(dict(fresh.detail) if fresh is not None and fresh.hold else {}),
            **(dict(approved.detail) if approved.hold else {}),
        }
        if choices is SettlementChoices.UNREADABLE:
            held, detail = SETTLEMENT_CLAUSES_UNREADABLE, {}
        state = await store.withdrawal(derivation_key)

        if state.closed and not is_open:
            if held is not None:
                return self._hold(source, held, detail, listing_id=listing_id)
            if fresh is not None and await store.approved(derivation_key, fresh.terms.digest):
                return _APPLY
            if fresh is not None:
                self._awaiting(source, derivation_key, listing_id, approved.approved, fresh)
                return GateDecision(GateAction.HOLD, reason=AWAITING_APPROVAL)
            return GateDecision(GateAction.HOLD, reason=NO_SETTLEMENT_OPTION)

        if approved.withdraws:
            fresh_approved = (
                held is None
                and fresh is not None
                and approved.remaining_options > 0
                and await store.approved(derivation_key, fresh.terms.digest)
            )
            closes = approved.remaining_options == 0
            await self._raise(derivation_key, listing_id, close=closes)
            if closes:
                return GateDecision(GateAction.CLOSE, terms=approved, reason=NO_SETTLEMENT_OPTION)
            if fresh_approved:
                return _APPLY
            if held is not None:
                self._report.record("hold", **source, listing_id=listing_id, reason=held, **detail)
            elif fresh is not None and fresh.terms.digest != approved.narrowed.digest:
                self._awaiting(source, derivation_key, listing_id, approved.narrowed, fresh)
            return GateDecision(GateAction.NARROW, terms=approved, reason=held)

        if held is not None:
            return self._hold(source, held, detail, listing_id=listing_id)
        if fresh is None:
            return GateDecision(GateAction.HOLD)
        if fresh.terms.digest == approved.approved.digest:
            return _APPLY
        if await store.approved(derivation_key, fresh.terms.digest):
            return _APPLY
        self._awaiting(source, derivation_key, listing_id, approved.approved, fresh)
        return GateDecision(GateAction.KEEP, reason=AWAITING_APPROVAL)

    def _awaiting(
        self,
        source: Mapping[str, Any],
        derivation_key: str,
        listing_id: str,
        approved: TermsDocument,
        fresh: CandidateTerms,
    ) -> None:
        self._report.record(
            AWAITING_APPROVAL,
            **source,
            listing_id=listing_id,
            derivation_key=derivation_key,
            approved_digest=approved.digest,
            pending_digest=fresh.terms.digest,
            epoch=self._epoch(derivation_key),
            fields=approved.differing_fields(fresh.terms),
            terms=dict(fresh.terms.document),
            reason=AWAITING_APPROVAL,
        )

    async def write_reopen(
        self,
        derivation_key: str,
        *,
        listing_id: str,
        write: Callable[[], Awaitable[Any]],
    ) -> bool:
        """Run a cycle's local reopen, one no registry is told of included, and
        clear the key's mark with it, under the listing's state lock. Returns
        whether it ran: it does not where the key was withdrawn after the cycle
        decided (``unwithdrawn``)."""
        async with self._state_lock(listing_id):
            if not await self.unwithdrawn(derivation_key):
                return False
            await write()
            await self.reopened(derivation_key)
        return True

    async def unwithdrawn(self, derivation_key: str) -> bool:
        """Whether no withdrawal of the key has committed since the cycle read
        it, apart from the cycle's own.

        A cycle decides a reopen before it takes the listing's state lock, and
        an acceptance's or a resume's judgement raises the epoch under that
        lock in between. Asked under the lock, so that such a reopen neither
        reopens the listing nor clears the mark the other path set.
        """
        if not self.gates or self._report.dry_run:
            return True
        state = await self._require_store().withdrawal(derivation_key)
        return state.epoch == self._epoch(derivation_key)

    async def reopened(self, derivation_key: str) -> None:
        """Clear the key's ``closed`` mark with the write that reopens its
        listing, under the listing's state lock. Whether a registry then takes
        the reopen does not matter: the send is owed to convergence."""
        if self.gates and not self._report.dry_run:
            await self._require_store().clear_closed(derivation_key)

    async def prune(self) -> int:
        """Prune the approval record by its retention, at a cycle's end.

        A preview prunes nothing. Approvals recorded while the storefront ran
        ``operator`` mode are pruned under the same rule in either mode.
        """
        if self._store is None or self._report.dry_run:
            return 0
        return await self._store.prune(self._retention_seconds)


__all__ = [
    "AWAITING_APPROVAL",
    "DISPUTE_AUTHORITIES_UNREAD",
    "PUBLICATION_APPROVALS_TABLE",
    "PUBLICATION_WITHDRAWALS_TABLE",
    "SETTLEMENT_CLAUSES_UNREADABLE",
    "TERMS_DOCUMENT_KEY",
    "TERMS_DOCUMENT_VERSION",
    "ApprovalStore",
    "ApprovedTerms",
    "CandidateTerms",
    "CycleReport",
    "GateAction",
    "GateDecision",
    "PublicationApproval",
    "PublicationApprovalHook",
    "PublicationApprovalMode",
    "PublicationGate",
    "RecordedApproval",
    "SQLitePublicationApprovalStore",
    "SettlementChoiceHook",
    "SettlementChoices",
    "TermsDocument",
    "WithdrawalState",
    "is_terms_digest",
    "reopen_unless_marked",
    "terms_digest",
]
