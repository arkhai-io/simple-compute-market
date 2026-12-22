"""One kit-owned order for servicing a page of a storefront's deals.

A storefront's servicing loop runs :meth:`ServicingCycle.cycle`. The cycle
first drives the physical end of every deal on its page, then discovers
counterparty cases, once per dispute authority, then runs each deal's steps in
one order: the authorities read, the domain's recovery steps, the physical end,
local reconciliation, site-report correction, filing dispatch and the physical
end again. Each step runs in its own error handler, so a failed step never
skips the steps after it, nor a failed physical end in the leading pass another
deal's. The leading pass tears down an end recorded before the cycle without
waiting behind any authority read, each of which may take a client's whole
timeout; a deal with no pending end costs it one local transaction. Within a
deal's steps the physical end runs twice because reconciliation, correction and
filing may record an end the first drive could not see; an end a deal's own
read discovers is thus torn down in its own steps, before later deals' reads.
See openspec/specs/deal-lifecycle/spec.md, "Each deal's servicing steps run in
one kit-owned order".

Local reconciliation runs after the deal's authorities are read, so the rule
ending a payments deal whose funded instant no verified read confirms
(:meth:`ServicingCycle.reconcile`) decides on the view that read saved, or, the
read having failed, on the last one saved; an end it records is torn down by
the deal's own second physical end.
"""

from __future__ import annotations

import enum
import logging
import sqlite3
from collections.abc import Awaitable, Callable, Sequence
from functools import partial
from pathlib import Path
from typing import Literal, Protocol, runtime_checkable

from market_deal_lifecycle.adapters import DisputeAdapter, DisputeBinding
from market_deal_lifecycle.respondent import RespondentAdapter, RespondentCase
from market_deal_lifecycle.terms import DisputeAuthority
from market_deal_lifecycle_contracts.models import AuthorityView, ListDealsRequest
from market_identity import Signer

from .end import EndService
from .evidence import in_transaction, transaction
from .journal import (
    Classification, ClassificationKind, DeliveryRecord, EndSession, FinalRequest, UnresolvedFundingBound,
)
from .projection import SellerDeal
from .respondent import RespondentPoller
from .seller import SellerServicing, SellerSession
from .watch import PAYMENT_STOP_SOURCE_PREFIX, WatchSession, payment_record_ref

logger = logging.getLogger(__name__)

#: The term end's source reference: one per deal, recorded once.
TERM_END_SOURCE = "term-end"

#: An end on an unconfirmed funded instant: its source identity names the
#: instant it counted from, its source the pool whose bound it applied.
UNCONFIRMED_FUNDING_SOURCE_PREFIX = "funding-unconfirmed:"
UNCONFIRMED_FUNDING_SOURCE = "pool"
UNCONFIRMED_FUNDING_CAUSE = "funding_unconfirmed"

#: The classification of an end on an unconfirmed funded instant that a later
#: verified read shows was funded: the seller stopped serving a paid deal.
SELLER_STOPPED_FUNDED_DEAL: ClassificationKind = "unentitled_withdrawal"


class PoolBound(enum.Enum):
    """A pool-bound reader's answer while the pool's statement cannot be read."""

    UNAVAILABLE = "unavailable"


#: A domain's read of a pool's unconfirmed-funding bound, keyed by site and
#: pool: a number of seconds, ``None`` for a pool bounding nothing, or
#: ``PoolBound.UNAVAILABLE``. Called inside a reconciliation's transaction, so
#: it must do no I/O.
PoolBoundReader = Callable[[str, str], "int | None | Literal[PoolBound.UNAVAILABLE]"]


def _bound_unavailable(site_id: str, pool_id: str) -> Literal[PoolBound.UNAVAILABLE]:
    return PoolBound.UNAVAILABLE


class ListingPoolBinding(Protocol):
    """The trusted binding of the listing a deal was accepted from: the site it
    binds, and its pool, ``None`` where it binds a specific resource and no
    pool."""

    @property
    def site_id(self) -> str: ...

    @property
    def pool_id(self) -> str | None: ...


class UntrustedListing(ValueError):
    """A deal's listing has no trusted binding to resolve its pool from."""


def registration_funding_bound(
    listing_id: str, binding: ListingPoolBinding | None, read: PoolBoundReader | None,
) -> int | UnresolvedFundingBound | None:
    """The unconfirmed-funding bound a deal's first registration records.

    The pool is the one the listing's trusted binding names, which cannot
    change under the deal. A binding naming no pool records none. Otherwise
    ``read`` answers for that pool: a number, or none, recorded as answered;
    unavailable, or no ``read`` on a registration path that holds no
    projection, records the pool's identity unresolved, for each servicing
    cycle to read again. A listing with no trusted binding is refused, never
    recorded as none, which would drop a configured bound for the deal's whole
    life. A read that raises fails the registration for its retry.
    """
    if binding is None:
        raise UntrustedListing(
            f"listing {listing_id!r} has no trusted binding to resolve the deal's pool from"
        )
    if binding.pool_id is None:
        return None
    answer = PoolBound.UNAVAILABLE if read is None else read(binding.site_id, binding.pool_id)
    if answer is PoolBound.UNAVAILABLE:
        return UnresolvedFundingBound(site_id=binding.site_id, pool_id=binding.pool_id)
    return answer


class RespondentPort(Protocol):
    """What a domain answers for respondent discovery."""

    def credential_available(self, authority: DisputeAuthority) -> bool:
        """Whether the authority's credential can build a client."""
        ...

    def dispute_adapter(self, binding: DisputeBinding) -> DisputeAdapter:
        """The deal's dispute adapter over its accepted Agreement."""
        ...


@runtime_checkable
class AgreementRespondent(RespondentAdapter, Protocol):
    """A respondent adapter bound to one accepted Agreement by its digest.

    A listed case names the Agreement it was filed under by that digest, so
    discovery resolves a case to a local deal only when they agree.
    """

    agreement_digest: str


#: A domain recovery step, run for each deal after the authorities read.
RecoveryStep = Callable[[SellerDeal], Awaitable[object]]

#: The domain's site-report correction, applying its site-report classifier to
#: each pending site report of one deal inside the caller's transaction.
SiteCorrections = Callable[[EndSession, str, int], None]


class ServicingCycle:
    """A storefront's servicing of its deals, one page per cycle.

    ``loop`` names the page position the cycle keeps in kit-owned state
    (``servicing_page_position``), so a restarted storefront resumes from it.
    ``recovery`` holds the domain's named recovery steps, run in order.
    ``pool_bound`` reads a pool's unconfirmed-funding bound again for a deal
    registered while it could not be read; by default no pool can be read, so
    such a deal keeps its bound unresolved rather than losing it to none.
    """

    def __init__(
        self, path: str | Path, *, domain: str, loop: str, seller: SellerServicing, end: EndService,
        respondents: RespondentPort, signer: Signer, clock: Callable[[], int],
        recovery: Sequence[tuple[str, RecoveryStep]] = (),
        resolve_site_corrections: SiteCorrections,
        pool_bound: PoolBoundReader = _bound_unavailable,
    ):
        self.path = Path(path)
        self.domain = domain
        self.loop = loop
        self.seller = seller
        self.end = end
        self.respondents = respondents
        self.signer = signer
        self.clock = clock
        self.recovery = tuple(recovery)
        self.resolve_site_corrections = resolve_site_corrections
        self.pool_bound = pool_bound

    async def cycle(self, *, limit: int = 100) -> int:
        """Service one page of every registered deal, committed or not; the
        number of deals it held.

        The page's physical ends are driven first, then discovery, then each
        deal's steps in turn.
        """
        deals, continuation = await in_transaction(self.path, lambda conn: self._page(conn, limit))
        for deal in deals:
            await self._step(deal, "physical end", partial(self.end.drive_physical, deal.negotiation_id))
        await self.discover(deals)
        for deal in deals:
            await self.service(deal)
        # Saved once the page is serviced, so a storefront stopped mid-page
        # services that page again rather than skipping its remaining deals,
        # and a page that reached the end starts the next cycle from the first.
        await in_transaction(self.path, lambda conn: conn.execute(
            """INSERT INTO servicing_page_position VALUES (?,?)
               ON CONFLICT(loop) DO UPDATE SET continuation=excluded.continuation""",
            (self.loop, continuation),
        ).rowcount)
        return len(deals)

    def _page(self, conn: sqlite3.Connection, limit: int) -> tuple[list[SellerDeal], str | None]:
        row = conn.execute(
            "SELECT continuation FROM servicing_page_position WHERE loop=?", (self.loop,),
        ).fetchone()
        return SellerSession(conn).page(
            ListDealsRequest(limit=limit, continuation=row[0] if row else None), committed_only=False,
        )

    async def discover(self, deals: Sequence[SellerDeal]) -> None:
        """Run respondent discovery once per dispute authority of the page.

        The respondent listing is scoped by the authority's one credential, so
        one discovery serves every deal under that authority, whichever comes
        first on the page. A deal with no dispute authority, or whose
        authority's credential is unusable, is left out; its credential repair
        already shows it. One authority's failure is logged and every other
        authority still runs.
        """
        authorities: dict[str, SellerDeal] = {}
        for deal in deals:
            if deal.dispute is not None:
                authorities.setdefault(deal.dispute.model_dump_json(), deal)
        for deal in authorities.values():
            authority = deal.dispute
            binding = deal.dispute_binding
            if authority is None or binding is None:
                continue
            try:
                if not self.respondents.credential_available(authority):
                    continue
                adapter = self.respondents.dispute_adapter(binding)
                if not isinstance(adapter, AgreementRespondent):
                    continue
                await RespondentPoller(
                    self.path, authority=authority, read=adapter.respondent,
                    resolve=partial(self._resolve, authority),
                    signer=self.signer, clock=self.clock,
                ).poll()
            except Exception:
                logger.exception(
                    "%s servicing step respondent discovery awaits recovery for authority %s",
                    self.domain, authority.identity,
                )

    def _resolve(self, authority: DisputeAuthority, case: RespondentCase) -> tuple[str, DisputeAdapter] | None:
        """The local deal and dispute adapter a listed case names, or ``None``.

        A case whose Agreement digest differs from the local deal's raises, so
        the poller keeps it as a repair naming the mismatch.
        """
        with transaction(self.path) as conn:
            rows = conn.execute(
                "SELECT deal FROM servicing_seller_deals WHERE json_extract(deal, '$.commitment_ref')=?",
                (case.commitment_ref,),
            ).fetchall()
        for row in rows:
            deal = SellerDeal.model_validate_json(row[0])
            if deal.dispute != authority or deal.dispute_binding is None:
                continue
            adapter = self.respondents.dispute_adapter(deal.dispute_binding)
            if not isinstance(adapter, AgreementRespondent) or adapter.agreement_digest != case.agreement_ref:
                raise ValueError("respondent case differs from accepted Agreement")
            return deal.negotiation_id, adapter
        return None

    async def service(self, deal: SellerDeal) -> None:
        """Run one deal's steps in the kit's order, each isolated."""
        steps: list[tuple[str, Callable[[], Awaitable[object]]]] = [
            ("authorities read", lambda: self.read_authorities(deal)),
            *((name, lambda step=step: step(deal)) for name, step in self.recovery),
            ("physical end", lambda: self.end.drive_physical(deal.negotiation_id)),
            ("local reconciliation", lambda: in_transaction(
                self.path, lambda conn: self.reconcile(EndSession(conn), deal.negotiation_id),
            )),
            ("site-report correction", lambda: in_transaction(
                self.path, lambda conn: self.resolve_site_corrections(
                    EndSession(conn), deal.negotiation_id, self.clock(),
                ),
            )),
            ("filing dispatch", lambda: self.seller.dispatch_filings(deal.negotiation_id)),
            ("physical end", lambda: self.end.drive_physical(deal.negotiation_id)),
        ]
        for name, step in steps:
            await self._step(deal, name, step)

    async def _step(self, deal: SellerDeal, name: str, step: Callable[[], Awaitable[object]]) -> None:
        """Run one step of a deal, logging its failure rather than raising it."""
        try:
            await step()
        except Exception:
            logger.exception(
                "%s servicing step %s awaits recovery for %s", self.domain, name, deal.negotiation_id,
            )

    async def read_authorities(self, deal: SellerDeal) -> None:
        """Read the payment and dispute authorities of a committed deal.

        The payment authority is read before a missed deadline is admitted, so
        a buyer stop it recorded while the storefront was down is the deal's
        end rather than seller non-delivery; admission waits for that read
        itself, so a failed one delays the deadline to a later cycle. An
        uncommitted deal has no authority record to read. The read dispatches
        no filing: that is the filing step's alone.
        """
        committed = await in_transaction(
            self.path, lambda conn: EndSession(conn).read(deal.negotiation_id).committed_at is not None,
        )
        if committed:
            await self.seller.read(deal.negotiation_id)

    def reconcile(self, session: EndSession, negotiation_id: str) -> None:
        """Bring the deal's journal up to what is due by now, after its authorities read.

        In order: an unresolved unconfirmed-funding bound is read again and
        frozen; a pending end on an unconfirmed funded instant is resolved where
        a later verified read decides it; a missed delivery deadline is
        admitted, then the term end recorded once due; and an end on an
        unconfirmed funded instant is recorded once its pool's bound has passed.

        Admission establishes a missed deadline before the term end can turn
        non-delivery into a lawful end. While it holds that deadline for a
        payment observation, the term end and the unconfirmed-funding end wait
        too: either would otherwise be selected in the deadline's place, and the
        deadline's own filing would follow a second one for the later end.
        The term end is recorded at the Agreement's end, classified as the term
        end; a payment authority's own stop at the same instant sorts first.
        Admitting at the recorded phase writes nothing unless the deadline is
        recorded, so concurrent readers of the revision are not invalidated.
        """
        record = session.read(negotiation_id)
        if record.committed_at is None:
            return
        now = self.clock()
        self._freeze_unconfirmed_funding(session, record)
        self._resolve_unconfirmed_funding(session, negotiation_id, now=now)
        record = session.read(negotiation_id)
        admission = session.admit(negotiation_id, record.phase, record.revision, now=now)
        if admission.status == "awaiting_observation":
            return
        if now >= record.service_end and not any(
            request.source_ref == TERM_END_SOURCE for request in session.requests(negotiation_id)
        ):
            session.record_end(FinalRequest(
                negotiation_id=negotiation_id, source_ref=TERM_END_SOURCE, ended_at=record.service_end,
                observed_at=now, actor=record.seller, cause="terms", source="agreement",
                evidence_refs=[record.commitment_ref],
            ), now=now, classification=Classification(kind="terms", evidence_refs=[record.commitment_ref]))
        self._end_unconfirmed_funding(session, negotiation_id, now=now)

    def _freeze_unconfirmed_funding(self, session: EndSession, record: DeliveryRecord) -> None:
        """Freeze the first number or none the pool-bound reader answers for an
        unresolved bound.

        While it answers unavailable the deal is delivered as any other and
        nothing is recorded for it. A reader that raises, or answers anything
        but a positive whole number, none or unavailable, is logged as this
        step's failure and the rest of reconciliation still runs, as for an
        unavailable answer: the bound stays unresolved for a later cycle.
        """
        bound = record.unconfirmed_funding_seconds
        if not isinstance(bound, UnresolvedFundingBound):
            return
        try:
            answer = self.pool_bound(bound.site_id, bound.pool_id)
        except Exception:
            logger.exception(
                "%s servicing step local reconciliation awaits recovery of pool %s at site %s for %s",
                self.domain, bound.pool_id, bound.site_id, record.negotiation_id,
            )
            return
        if answer is PoolBound.UNAVAILABLE:
            return
        if answer is not None and (type(answer) is not int or answer <= 0):
            logger.error(
                "%s servicing step local reconciliation refuses bound %r of pool %s at site %s for %s",
                self.domain, answer, bound.pool_id, bound.site_id, record.negotiation_id,
            )
            return
        session.freeze_unconfirmed_funding(record.negotiation_id, answer, expected_revision=record.revision)

    def _resolve_unconfirmed_funding(self, session: EndSession, negotiation_id: str, *, now: int) -> None:
        """Resolve each pending end on an unconfirmed funded instant a later
        verified read decides.

        A payment authority stop effective at or before the recorded end decides
        first, whatever the read reports reserved: the end is that stop's echo,
        linked to it with its classification, and nothing is filed. While that
        stop's own classification is pending, so is the end, since only a
        classified end can control another; a later cycle tries again. With no
        such stop, a saved verified view whose deadline is past the recorded end
        -- a later funded instant, or a stop effective after it -- shows the deal
        was funded: the end is the seller's failure, its
        ``delivery_end(cause=payee)`` filing journaled on the recorded end. Any
        other read decides nothing. See openspec/specs/deal-lifecycle/spec.md,
        "An end on an unconfirmed funded instant resolves on the authority's
        later read".
        """
        requests = session.requests(negotiation_id)
        pending = [
            request for request in requests
            if request.source == UNCONFIRMED_FUNDING_SOURCE
            and request.source_ref.startswith(UNCONFIRMED_FUNDING_SOURCE_PREFIX)
            and session.classification(negotiation_id, request.source_ref) is None
        ]
        if not pending:
            return
        record = session.read(negotiation_id)
        view = WatchSession(session.conn).view(negotiation_id, payment_record_ref(record.commitment_ref))
        for local in pending:
            # Requests are ordered by instant, so this is the earliest such stop.
            stop = next((
                request for request in requests
                if request.source_ref.startswith(PAYMENT_STOP_SOURCE_PREFIX) and request.ended_at <= local.ended_at
            ), None)
            if stop is not None:
                classified = session.classification(negotiation_id, stop.source_ref)
                if classified is None:
                    continue
                evidence = list(dict.fromkeys([stop.source_ref, *stop.evidence_refs]))
                session.resolve_correction(
                    negotiation_id, local.source_ref, session.read(negotiation_id).revision,
                    evidence=evidence, classification=Classification(kind=classified.kind, evidence_refs=evidence),
                    controlling_source_ref=stop.source_ref,
                )
                continue
            if view is None or view.deadline is None or view.deadline <= local.ended_at:
                continue
            evidence = _view_evidence(view)
            session.resolve_correction(
                negotiation_id, local.source_ref, session.read(negotiation_id).revision,
                evidence=evidence,
                classification=Classification(kind=SELLER_STOPPED_FUNDED_DEAL, evidence_refs=evidence),
                filing_intent=session.failure_filing(local, now=now, delivered=record.available_at is not None),
            )

    def _end_unconfirmed_funding(self, session: EndSession, negotiation_id: str, *, now: int) -> None:
        """Record a payments deal's end once its funded instant has passed
        unconfirmed for its pool's bound.

        The instant counted from is the deadline of the latest verified view the
        watch saved -- the earliest of each rate part's end, funded instant,
        pending stop and final stop -- since every verified read that confirms
        it, by a later funded instant, replaces that view, and every read that
        shows the mechanism's own stop records that stop. A failed, unverified
        or refused read saves nothing, and a verified one showing neither saves
        the same deadline, so neither confirms it. The end is recorded once the
        storefront's clock reaches the deadline plus the bound, at that instant
        and never the cycle's, with its classification pending for a later read
        to decide (``_resolve_unconfirmed_funding``); physical work does not wait
        for it. A pending stop is only counted from, never recorded as the end.
        Not the rule's: a deal whose record carries no bound, one with no saved
        verified view or whose view has no deadline (a once-only commitment), a
        deadline at or after the Agreement's end, which the term end ends, and a
        view showing a final stop. Nothing is recorded behind an end already
        selected at or before the instant, which governs anyway. Only instants
        are read: no balance, amount or price. See
        openspec/specs/deal-lifecycle/spec.md, "A funded instant no read
        confirms ends delivery at its pool's bound".
        """
        record = session.read(negotiation_id)
        bound = record.unconfirmed_funding_seconds
        if not isinstance(bound, int):
            return
        view = WatchSession(session.conn).view(negotiation_id, payment_record_ref(record.commitment_ref))
        if view is None or view.deadline is None or view.deadline >= record.service_end:
            return
        if any(part.final_stop is not None for part in view.parts):
            return
        ended_at = view.deadline + bound
        if now < ended_at:
            return
        source_ref = UNCONFIRMED_FUNDING_SOURCE_PREFIX + str(view.deadline)
        if any(request.source_ref == source_ref for request in session.requests(negotiation_id)):
            return
        selected = session.selected_end(negotiation_id)
        if selected is not None and selected.ended_at <= ended_at:
            return
        session.record_end(FinalRequest(
            negotiation_id=negotiation_id, source_ref=source_ref, ended_at=ended_at, observed_at=now,
            actor=record.seller, cause=UNCONFIRMED_FUNDING_CAUSE, source=UNCONFIRMED_FUNDING_SOURCE,
            evidence_refs=_view_evidence(view),
        ), now=now, pending_classification=True)


def _view_evidence(view: AuthorityView) -> list[str]:
    """The verified read a saved view records: each rate part's snapshot reference."""
    return list(dict.fromkeys(part.evidence_ref for part in view.parts))
