"""Driving one schema-opaque publication cycle from an async storefront.

The shared publication runner in ``core_storefront`` is synchronous and calls a
domain's publication-source callbacks as it goes, while a storefront's
persistence, site clients, and the publication runtime are async. A cycle
therefore runs the runner in a worker thread, and each callback that needs the
storefront's own async services hands its coroutine back to the event loop the
cycle started on and waits for the result.

What a cycle derives, closes, holds, and reopens is the domain's; this module
owns only how that work is driven, what the cycle reports, the registry
convergence every publication pass ends with, and the log of each site's
latest derivation the storefront's status reports. See
openspec/specs/storefront-publication/spec.md, "Registries converge on each
listing's local status" and "A compute storefront reports and logs its site
derivation".
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import copy
import json
import logging
import threading
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

from core_storefront.publication_runner import (
    NO_SETTLEMENT_OPTION,
    NoSettlementOption,
    PayloadBuilder,
    PublicationCycleResult,
    PublishOffer,
    run_publication_cycle,
)
from core_storefront.publication_sources import PublicationSource

from .approvals import (
    AWAITING_APPROVAL,
    GateAction,
    PublicationApprovalHook,
    PublicationGate,
    SettlementChoices,
)
from .publication import PublicationRuntime

T = TypeVar("T")

logger = logging.getLogger(__name__)


@dataclass
class PublicationCycleReport:
    """What one cycle did, or in a dry run would do, and why.

    Each action is a dictionary naming the action and its details, recorded in
    the order the cycle took it.
    """

    dry_run: bool = False
    actions: list[dict[str, Any]] = field(default_factory=list)

    def record(self, action: str, **details: Any) -> None:
        self.actions.append({"action": action, **details})

    def of(self, action: str) -> list[dict[str, Any]]:
        return [item for item in self.actions if item["action"] == action]

    def as_dict(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for item in self.actions:
            counts[item["action"]] = counts.get(item["action"], 0) + 1
        return {
            "dry_run": self.dry_run,
            "actions": list(self.actions),
            "counts": dict(sorted(counts.items())),
        }


#: Why a candidate refused for no settlement option is held, or refused with no
#: listing to hold: a mechanism it could publish has readiness that could not
#: be determined.
SETTLEMENT_MECHANISM_UNKNOWN = "settlement_mechanism_unknown"
#: Why a candidate is refused when its payload fails to build for any other
#: reason; the error's text is detail, not part of the reason.
PAYLOAD_UNBUILDABLE = "payload_unbuildable"
#: Why a refused candidate's open listing is held when its approved terms or
#: the gate's decision for them could not be read.
APPROVAL_UNREADABLE = "publication_approval_unreadable"


def payload_refusal_reason(refusal: Exception) -> str:
    """The reason code a refused candidate's payload is recorded under."""
    if not isinstance(refusal, NoSettlementOption):
        return PAYLOAD_UNBUILDABLE
    if refusal.ruled_out_by_configuration:
        return NO_SETTLEMENT_OPTION
    return SETTLEMENT_MECHANISM_UNKNOWN


def record_payload_refusal(
    report: PublicationCycleReport,
    source: Mapping[str, Any],
    refusal: Exception,
    *,
    listing_open: bool,
) -> None:
    """Record a candidate its payload builder refused, under the candidate's site.

    ``source`` names the candidate at the entry's top level -- at least its
    site and pool -- so the entry reaches that site's derivation.

    - A :class:`NoSettlementOption` whose every mechanism the storefront's
      configuration rules out is refused as ``no_settlement_option``, naming
      those mechanisms; the runner closes its open listing.
    - One with an unknown mechanism holds the candidate's open listing, as
      ``settlement_mechanism_unknown`` naming the unknown mechanisms; with no
      ``listing_open`` there is nothing to hold, so it is refused for that
      reason instead.
    - Any other failure is refused as ``payload_unbuildable``.

    The refusal's text is each entry's ``error``, which is not part of what
    makes it the same entry from cycle to cycle.
    """
    reason = payload_refusal_reason(refusal)
    if reason == PAYLOAD_UNBUILDABLE:
        report.record("refuse", **source, reason=reason, error=str(refusal))
    elif reason == NO_SETTLEMENT_OPTION:
        report.record(
            "refuse",
            **source,
            reason=reason,
            mechanisms=list(refusal.mechanisms),
            error=str(refusal),
        )
    else:
        report.record(
            "hold" if listing_open else "refuse",
            **source,
            reason=reason,
            mechanisms=list(refusal.unknown),
            error=str(refusal),
        )


class ListingLookup(Protocol):
    """The storefront persistence a refused candidate's open listing is found in."""

    async def load_listing_binding_by_derivation(
        self, *, derivation_key: str
    ) -> Any: ...

    async def load_listing(self, *, listing_id: str) -> dict[str, Any] | None: ...


class RefusedCandidates:
    """What a publication cycle does with a candidate its payload builder refused.

    One implementation for every storefront that drives its cycle with
    ``PublicationCycleDriver``. ``refuse`` records the refusal under the
    candidate's site (``record_payload_refusal``) and hands the runner its
    result; ``close_candidate_listing`` is the source's close hook, which the
    runner calls when the refusal it was handed closes the listing: configuration
    rules out every mechanism the candidate could publish, or the gate decided
    the close. It closes the open listing bound under the candidate's
    derivation key through reconciliation, so the listing reopens under the
    same identity on the first cycle whose payload builds again; a listing its
    seller closed is not open and is left alone. A preview, the report's
    ``dry_run``, records the close it would make and applies none.

    A storefront supplies only what is its own: ``derivation_key`` and
    ``derivation_source`` read a candidate as its domain does, and
    ``reconciliation_close`` closes listings through its publication runtime.
    Both methods run on the runner's worker thread and reach the storefront's
    async services through ``call``, the cycle driver's.

    Given a ``gate`` that gates (``operator`` mode), the domain's ``approval``
    hook, and ``source_backing``, the backing label a candidate's source now
    declares, a candidate refused for having no settlement option
    whose open listing's approved terms the gate decides is handled by that
    decision rather than closed outright. A proven removal of every choice
    closes it first. Otherwise a listing whose approved terms keep an option is
    narrowed to them through the hook's write, one with none left closes with
    its key's epoch raised and marked, and one held for an unknown mechanism,
    an unread registry or unreadable clauses is left as it is. An open listing
    whose key is already marked ``closed`` closes whatever refused its
    candidate. The gate raises the epoch before the close or the narrowed
    write, and a preview raises and writes nothing. A source whose backing
    differs from the one the listing is bound under is not the gate's to
    decide: a backing change closes without approval, so it is refused as
    without the gate.
    """

    def __init__(
        self,
        report: PublicationCycleReport,
        *,
        call: Callable[[Awaitable[Any]], Any],
        listings: ListingLookup,
        derivation_key: Callable[[Mapping[str, Any]], str],
        derivation_source: Callable[[Mapping[str, Any]], Mapping[str, Any]],
        reconciliation_close: Callable[
            [list[str]], Awaitable[Mapping[str, Sequence[str]]]
        ],
        gate: PublicationGate | None = None,
        approval: PublicationApprovalHook | None = None,
        source_backing: Callable[[Mapping[str, Any]], str] | None = None,
    ) -> None:
        if gate is not None and gate.gates and (approval is None or source_backing is None):
            raise ValueError(
                "a gating refusal path needs the domain's approval hook and its "
                "candidates' backing"
            )
        self._source_backing = source_backing
        self._report = report
        self._gate = gate
        self._approval = approval
        self._call = call
        self._listings = listings
        self._derivation_key = derivation_key
        self._derivation_source = derivation_source
        self._reconciliation_close = reconciliation_close
        self._refused: set[int] = set()

    def refuse(
        self, candidate: Mapping[str, Any], refusal: Exception
    ) -> NoSettlementOption | str:
        """Record ``refusal`` under the candidate's site and return what the
        runner takes in place of a payload."""
        self._refused.add(id(candidate))
        if self._gate is not None and self._gate.gates:
            gated = self._gated_refusal(candidate, refusal)
            if gated is not None:
                return gated
        unknown = isinstance(refusal, NoSettlementOption) and not (
            refusal.ruled_out_by_configuration
        )
        listing_open = False
        if unknown:
            try:
                listing_open = self._open_listing_id(candidate) is not None
            except Exception as exc:
                # The runner does not guard its payload builder, so a lookup
                # that raises here would end the whole cycle. An unknown
                # mechanism leaves any open listing as it is whatever the
                # lookup would have found, so the refusal is recorded as the
                # hold it would be for an open listing, beside the failure.
                self._report.record(
                    "fail",
                    source=dict(self._derivation_source(candidate)),
                    reason=f"open listing lookup failed: {exc}",
                )
                listing_open = True
        record_payload_refusal(
            self._report,
            self._derivation_source(candidate),
            refusal,
            listing_open=listing_open,
        )
        return refusal if isinstance(refusal, NoSettlementOption) else str(refusal)

    def _choices(
        self, candidate: Mapping[str, Any], refusal: Exception
    ) -> SettlementChoices | None:
        answer = getattr(self._approval, "candidate_choices", None)
        return None if answer is None else self._call(answer(candidate, refusal))

    def _close(
        self, source: Mapping[str, Any], refusal: Exception
    ) -> NoSettlementOption:
        """The refusal the runner closes the open listing on."""
        closing = NoSettlementOption(
            str(refusal), mechanisms=getattr(refusal, "mechanisms", ())
        )
        record_payload_refusal(self._report, source, closing, listing_open=True)
        return closing

    def _gated_refusal(
        self, candidate: Mapping[str, Any], refusal: Exception
    ) -> NoSettlementOption | str | None:
        """The gate's handling of a refused candidate's open listing, or
        ``None`` when it has none to decide and the refusal is recorded as
        without the gate."""
        source = dict(self._derivation_source(candidate))
        refused_choices = isinstance(refusal, NoSettlementOption)
        try:
            found = self._open_listing(candidate)
            if found is None:
                return None
            listing_id, stored, bound_backing = found
            assert self._source_backing is not None
            if self._source_backing(candidate) != bound_backing:
                return None
            assert self._gate is not None and self._approval is not None
            choices = self._choices(candidate, refusal) if refused_choices else None
            # Ahead of the approved terms, which a close does not depend on.
            closing = self._call(
                self._gate.closing(
                    self._derivation_key(candidate),
                    listing_id=listing_id,
                    choices=choices,
                )
            )
            if closing is not None:
                return self._close(source, refusal)
            if not refused_choices:
                return None
            approved = self._call(self._approval.approved_terms(stored))
            decision = self._call(
                self._gate.listing(
                    self._derivation_key(candidate),
                    listing_id=listing_id,
                    is_open=True,
                    approved=approved,
                    fresh=None,
                    source=source,
                    choices=choices,
                )
            )
        except Exception as exc:
            # A payload that could not be built leaves its listing either way,
            # so it is still reported as that.
            if not refused_choices:
                self._report.record(
                    "fail", source=source, reason=f"open listing lookup failed: {exc}"
                )
                return None
            # As an unknown mechanism's lookup failure is: the listing is left
            # as it is, and the failure reported beside the hold.
            self._report.record(
                "hold", **source, reason=APPROVAL_UNREADABLE, error=f"{exc}: {refusal}"
            )
            return str(refusal)
        if decision.action is GateAction.CLOSE:
            return self._close(source, refusal)
        if decision.action is GateAction.NARROW:
            assert decision.terms is not None
            self._report.record(
                "refresh",
                listing_id=listing_id,
                reason="settlement_option_withdrawn",
                options=list(decision.terms.ruled_out),
            )
            if not self._report.dry_run:
                try:
                    self._call(self._approval.write_narrowed(listing_id, decision.terms))
                except Exception as exc:
                    self._report.record(
                        "fail", listing_id=listing_id, reason=f"narrowed write failed: {exc}"
                    )
            return str(refusal)
        if decision.reason is None:
            # Nothing the storefront rules out, yet nothing derivable: the
            # listing keeps its approved terms and the refusal stands beside it.
            self._report.record(
                "hold",
                **source,
                listing_id=listing_id,
                reason=NO_SETTLEMENT_OPTION,
                mechanisms=list(refusal.mechanisms),
                error=str(refusal),
            )
        return str(refusal)

    def refused(self, candidate: Mapping[str, Any]) -> bool:
        """Whether this cycle refused ``candidate``'s payload, and so recorded it
        in the site derivation, whose log records it when it appears."""
        return id(candidate) in self._refused

    def close_candidate_listing(
        self, _db_path: str, _base_url: str, candidate: dict[str, Any], reason: str
    ) -> None:
        """Close the open listing bound under a refused candidate's key, if any.

        A close that raises is reported before the runner records the
        candidate as failed.
        """
        try:
            listing_id = self._open_listing_id(candidate)
            if listing_id is None:
                return
            if self._report.dry_run:
                self._report.record("close", listing_id=listing_id, reason=reason)
                return
            result = self._call(self._reconciliation_close([listing_id]))
        except Exception as exc:
            self._report.record(
                "fail",
                source=dict(self._derivation_source(candidate)),
                reason=f"close failed: {exc}",
            )
            raise
        if listing_id in result["closed"]:
            self._report.record("close", listing_id=listing_id, reason=reason)
        else:
            self._report.record("fail", listing_id=listing_id, reason="local_close_failed")

    def _open_listing(
        self, candidate: Mapping[str, Any]
    ) -> tuple[str, dict[str, Any], str | None] | None:
        """The open listing bound under a candidate's derivation key, if any,
        its stored record, and the backing label it is bound under."""
        existing = self._call(
            self._listings.load_listing_binding_by_derivation(
                derivation_key=self._derivation_key(candidate)
            )
        )
        if existing is None:
            return None
        stored = self._call(self._listings.load_listing(listing_id=existing.listing_id))
        if stored is None or stored.get("status") != "open":
            return None
        return existing.listing_id, stored, getattr(existing, "capacity_backing", None)

    def _open_listing_id(self, candidate: Mapping[str, Any]) -> str | None:
        found = self._open_listing(candidate)
        return None if found is None else found[0]


#: One site's derivation: its ``holds``, ``refusals``, ``reports``, and
#: ``awaiting_approval``, each entry a reason code with the pool or resource it
#: concerns and any detail.
SiteDerivation = dict[str, list[dict[str, Any]]]

# Each derivation action a site's summary lists, by the summary's name for it.
_DERIVATION_ACTIONS = {
    "hold": "holds",
    "refuse": "refusals",
    "report": "reports",
    AWAITING_APPROVAL: AWAITING_APPROVAL,
}


def site_derivations(
    report: PublicationCycleReport, site_ids: Iterable[str]
) -> dict[str, SiteDerivation]:
    """Each of ``site_ids``' derivation from one cycle's report.

    Every hold, refusal, report, and awaiting-approval action naming one of
    the sites, without its action and site, in the order the cycle took them.
    A site the cycle derived cleanly has empty lists, so it is told apart from
    one no cycle has derived.
    """
    summary: dict[str, SiteDerivation] = {
        site_id: {name: [] for name in _DERIVATION_ACTIONS.values()}
        for site_id in site_ids
    }
    for item in report.actions:
        name = _DERIVATION_ACTIONS.get(item["action"])
        site_id = item.get("site_id")
        site = summary.get(site_id) if isinstance(site_id, str) else None
        if name is None or site is None:
            continue
        site[name].append(
            {key: value for key, value in item.items() if key not in ("action", "site_id")}
        )
    return summary


# An entry's error text is what an unreachable source happened to answer this
# time, so it is not part of what makes the entry the same entry.
_VOLATILE_DETAIL = frozenset({"error"})


def _entry_key(entry: Mapping[str, Any]) -> str:
    return json.dumps(
        {key: value for key, value in entry.items() if key not in _VOLATILE_DETAIL},
        sort_keys=True,
        default=str,
    )


def _detail_text(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        if all(isinstance(item, (str, int, float, bool)) for item in value):
            return "; ".join(str(item) for item in value)
        return f"{len(value)} item(s)"
    if isinstance(value, Mapping):
        return f"{len(value)} field(s)"
    return str(value)


def _entry_text(entry: Mapping[str, Any]) -> str:
    details = ", ".join(
        f"{key}={_detail_text(entry[key])}" for key in sorted(entry) if key != "reason"
    )
    reason = entry.get("reason", "unspecified")
    return f"{reason} ({details})" if details else str(reason)


def _holds_the_site(entry: Mapping[str, Any]) -> bool:
    return "pool_id" not in entry


def _standing(previous: SiteDerivation, derivation: SiteDerivation) -> SiteDerivation:
    """A site's derivation as it now stands.

    A hold naming no pool holds the whole site: the cycle could not read it,
    so every other entry of the last derivation that did still describes it
    and stands beside the site's hold, rather than clearing until the site is
    read again. The earlier site hold itself is replaced by the current one.
    """
    current = {name: list(derivation.get(name, ())) for name in _DERIVATION_ACTIONS.values()}
    if not any(_holds_the_site(entry) for entry in current["holds"]):
        return current
    for name in _DERIVATION_ACTIONS.values():
        current[name].extend(
            entry
            for entry in previous.get(name, ())
            if not (name == "holds" and _holds_the_site(entry))
        )
    return current


class SiteDerivationLog:
    """Each site's latest publication derivation, kept per publication source.

    Only a publication cycle that ran records into it: a previewed cycle's
    report is ignored, and a listing-source check or capacity-event
    reconciliation has no cycle report to record, so status always reports
    what the last publication cycle derived. Each source keeps its own
    derivation of a site, so two sources composed in one storefront never clear
    or raise each other's entries. A site no cycle has recorded since start is
    absent.

    An entry is logged as a warning when it first appears in a site's
    derivation and at info when it clears; a standing entry is not logged
    again, however many cycles it stands for, nor when only its error text
    changes. While a hold naming no pool holds a whole site, the site's pool
    entries from its last derivation stand beside it (see ``_standing``).
    """

    def __init__(self) -> None:
        self._latest: dict[str, dict[str, SiteDerivation]] = {}

    def record(
        self, source: str, report: PublicationCycleReport, site_ids: Iterable[str]
    ) -> None:
        """Record ``source``'s derivation of each of ``site_ids`` from one cycle.

        A previewed cycle records and logs nothing.
        """
        if report.dry_run:
            return
        recorded = self._latest.setdefault(source, {})
        for site_id, derived in site_derivations(report, site_ids).items():
            previous = recorded.get(site_id, {})
            derivation = _standing(previous, derived)
            for name in _DERIVATION_ACTIONS.values():
                before = {_entry_key(entry): entry for entry in previous.get(name, ())}
                after = {_entry_key(entry): entry for entry in derivation.get(name, ())}
                for key in after.keys() - before.keys():
                    logger.warning(
                        "[PUBLICATION] %s site %s %s: %s",
                        source, site_id, name, _entry_text(after[key]),
                    )
                for key in before.keys() - after.keys():
                    logger.info(
                        "[PUBLICATION] %s site %s %s cleared: %s",
                        source, site_id, name, _entry_text(before[key]),
                    )
            recorded[site_id] = copy.deepcopy(
                {name: list(derivation.get(name, ())) for name in _DERIVATION_ACTIONS.values()}
            )

    def latest(self) -> dict[str, SiteDerivation]:
        """Each recorded site's derivation, every source's entries together."""
        merged: dict[str, SiteDerivation] = {}
        for derivations in self._latest.values():
            for site_id, derivation in derivations.items():
                site = merged.setdefault(
                    site_id, {name: [] for name in _DERIVATION_ACTIONS.values()}
                )
                for name in _DERIVATION_ACTIONS.values():
                    site[name].extend(copy.deepcopy(derivation[name]))
        return merged


class PublicationCycleStopped(RuntimeError):
    """The cycle a callback belongs to was cancelled, so its call cannot complete."""


class PublicationCycleDriver:
    """Runs the synchronous publication runner under an async storefront.

    :meth:`run` binds the event loop the cycle runs on, then runs the runner in
    a worker thread. A source callback, which the runner calls on that thread,
    passes each coroutine it needs to :meth:`call`, which runs it on the bound
    loop and returns its result. Calling :meth:`call` on the loop's own thread
    would deadlock, so it is only for callbacks.

    A worker thread cannot be cancelled, so cancelling the cycle stops it at
    its callbacks instead: the call waiting on the loop fails at once with
    :class:`PublicationCycleStopped`, and so does every later call, so the
    runner unwinds and the thread ends. Without that, a call whose coroutine
    the loop never completes -- a loop closing behind a cancelled cycle --
    would hold the thread forever, and an interpreter exit with it.
    """

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()
        self._pending: set[concurrent.futures.Future[Any]] = set()
        self._stopped = False

    def call(self, awaitable: Awaitable[T]) -> T:
        with self._lock:
            if self._loop is None:
                raise RuntimeError("a publication cycle is not running")
            if self._stopped:
                if asyncio.iscoroutine(awaitable):
                    awaitable.close()
                raise PublicationCycleStopped("the publication cycle was cancelled")
            future = asyncio.run_coroutine_threadsafe(
                awaitable,  # type: ignore[arg-type]
                self._loop,
            )
            self._pending.add(future)
        try:
            return future.result()
        except concurrent.futures.CancelledError as exc:
            if self._stopped:
                raise PublicationCycleStopped(
                    "the publication cycle was cancelled"
                ) from exc
            raise
        finally:
            with self._lock:
                self._pending.discard(future)

    def _stop(self) -> None:
        with self._lock:
            self._stopped = True
            pending = tuple(self._pending)
        for future in pending:
            future.cancel()

    async def run(
        self,
        sources: Iterable[PublicationSource],
        *,
        db_path: str,
        base_url: str,
        build_payload: PayloadBuilder,
        publish_listing: PublishOffer,
        close_stale: bool = True,
        skip_open: bool = False,
    ) -> PublicationCycleResult:
        with self._lock:
            self._loop = asyncio.get_running_loop()
            self._stopped = False
        try:
            return await asyncio.to_thread(
                run_publication_cycle,
                tuple(sources),
                db_path=db_path,
                base_url=base_url,
                build_payload=build_payload,
                publish_listing=publish_listing,
                close_stale=close_stale,
                skip_open=skip_open,
            )
        except asyncio.CancelledError:
            self._stop()
            raise


async def converge_registries(
    runtime: PublicationRuntime[Any],
    report: PublicationCycleReport,
) -> None:
    """Repair every registry that missed a publish, close, or reopen.

    Run after a cycle's own publication, so it sees that cycle's outcomes. Each
    diverged listing is reported; a dry run reports what it would resend and
    sends nothing, and a registry still unreachable afterwards is reported as a
    failure, to be repaired by a later pass.
    """
    divergences = await runtime.publication_divergence()
    for divergence in divergences:
        report.record(
            "converge",
            listing_id=divergence.listing_id,
            status=divergence.listing_status,
            registries=list(divergence.registry_urls),
        )
    if report.dry_run or not divergences:
        return
    result = await runtime.converge(divergences)
    for listing_id in result["unrepaired"]:
        report.record("fail", listing_id=listing_id, reason="registry_not_converged")


#: Why the registry sweep closes a listing: the storefront does not hold it open.
NOT_HELD = "not_held"


async def retire_unheld_listings(
    runtime: PublicationRuntime[Any],
    report: PublicationCycleReport,
) -> None:
    """Close at each registry the open listings the storefront does not hold.

    Run after :func:`converge_registries`, so a listing whose registry record
    convergence repairs is not also swept. Each close is reported as ``close``
    with the reason :data:`NOT_HELD` and the registry it is made at; a dry run
    reports the closes and makes none. A registry that could not be read is
    reported as ``skip`` and swept by a later pass, and a close a registry did
    not take is reported as ``fail``.
    """
    sweep = await runtime.retire_unheld(dry_run=report.dry_run)
    for url in sweep.unreachable:
        report.record("skip", registry=url, reason="registry_unreachable")
    for close in sweep.closes:
        if close.status == "failed":
            report.record(
                "fail",
                listing_id=close.listing_id,
                registry=close.registry_url,
                reason="registry_close_failed",
                error=close.error,
            )
            continue
        report.record(
            "close",
            listing_id=close.listing_id,
            registry=close.registry_url,
            reason=NOT_HELD,
        )


__all__ = [
    "APPROVAL_UNREADABLE",
    "NOT_HELD",
    "PAYLOAD_UNBUILDABLE",
    "SETTLEMENT_MECHANISM_UNKNOWN",
    "ListingLookup",
    "PublicationCycleDriver",
    "PublicationCycleStopped",
    "PublicationCycleReport",
    "RefusedCandidates",
    "SiteDerivation",
    "SiteDerivationLog",
    "converge_registries",
    "record_payload_refusal",
    "retire_unheld_listings",
    "site_derivations",
]
