"""Contact exchange composed over a storefront's accepted state.

Interpreting an accepted deal for this mechanism is the same in every domain:
load the negotiation thread, require it to have succeeded, require a plan with
exactly one contact-exchange obligation, re-derive that obligation's reference,
and drive it to collected. That interpretation lives here once. A composing
storefront supplies only the reads it alone can answer -- its negotiation
thread, its settlement obligation, and the origin its negotiation's binding
recorded -- plus its configuration and route bindings, and where its
introductions are held: in introduction custody, or in the kit's SQLite
introduction table.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Collection, Mapping
from typing import Any, Protocol

import injected_time
from market_core.schemas import SettlementObligation, SettlementPlan
from market_identity import Identity
from market_introduction_custody import IntroductionRetentionSweep
from market_settlement_runtime import SettlementObligationRecord, derive_obligation_ref

from .custody_store import CustodyIntroductionStore
from .introduction_routes import (
    AuthorizeIntroduction,
    introduction_projection,
    DeliverIntroduction,
    IntroductionAgreement,
    IntroductionNotRevealedError,
    IntroductionPayloadsDeletedError,
    IntroductionRecord,
    IntroductionRouteCallbacks,
    IntroductionRouteService,
)
from .retention import (
    IntroductionRetentionPolicy,
    IntroductionRetentionService,
    retention_disclosure,
    retention_policy,
)
from .settlement_config import (
    MECHANISM,
    ContactSettlementConfig,
    resolve_seller_contact,
    validate_contact_origins,
)
from .store import SQLiteIntroductionStore, SQLiteSellerDispatchClaims


class LoadNegotiationThread(Protocol):
    """The storefront's negotiation thread row: terminal state and plan."""

    def __call__(self, *, negotiation_id: str) -> Awaitable[Mapping[str, Any] | None]: ...


class LoadSettlementObligation(Protocol):
    """The storefront's settlement obligation row, for a reference-only read."""

    def __call__(self, obligation_ref: str) -> Awaitable[Mapping[str, Any] | None]: ...


class LoadAgreementOrigin(Protocol):
    """The origin recorded on the negotiation's durable binding, if any."""

    def __call__(self, negotiation_id: str) -> Awaitable[str | None]: ...


class IntroductionSettlementRuntime(Protocol):
    """The settlement-runtime operations the obligation drive uses."""

    def register_plan(self, *, agreement_ref: str, obligations: list[Any]) -> Awaitable[Any]: ...

    def materialize(
        self, *, obligation_ref: str, local_principal: Identity, worker_id: str
    ) -> Awaitable[Any]: ...

    def bind_fulfillment(
        self, obligation_ref: str, fulfillment_ref: str, *, local_principal: Identity
    ) -> Awaitable[Any]: ...

    def check(
        self, *, obligation_ref: str, local_principal: Identity, worker_id: str
    ) -> Awaitable[Any]: ...

    def collect(
        self, *, obligation_ref: str, local_principal: Identity, worker_id: str
    ) -> Awaitable[Any]: ...


async def accepted_introduction(
    *,
    load_thread: LoadNegotiationThread,
    load_origin: LoadAgreementOrigin,
    negotiation_id: str,
    obligation_ref: str,
) -> tuple[IntroductionAgreement, SettlementObligation]:
    """Interpret one accepted introduction deal, or refuse it.

    The ``obligation_ref`` re-derivation is the security check here: it is what
    stops a reveal being requested against an obligation the accepted plan
    does not contain.
    """

    thread = await load_thread(negotiation_id=negotiation_id)
    if thread is None or thread.get("terminal_state") != "success":
        raise ValueError("introduction deal is not accepted")
    plan = SettlementPlan.model_validate(thread.get("settlement_plan"))
    if len(plan.obligations) != 1:
        raise ValueError("introduction agreement must contain one obligation")
    obligation = plan.obligations[0]
    if obligation.mechanism != MECHANISM:
        raise ValueError("accepted deal is not an introduction")
    expected_ref = derive_obligation_ref(
        negotiation_id,
        0,
        obligation.model_dump(mode="json"),
    )
    if expected_ref != obligation_ref:
        raise ValueError("requested obligation does not match the accepted plan")
    package = plan.service_terms.get(MECHANISM)
    return (
        IntroductionAgreement(
            agreement_ref=negotiation_id,
            obligation_ref=obligation_ref,
            buyer_principal=Identity.model_validate(obligation.payer_principal),
            seller_principal=Identity.model_validate(obligation.claimant_principal),
            introduction_package=dict(package) if isinstance(package, Mapping) else {},
            origin=await load_origin(negotiation_id),
        ),
        obligation,
    )


def _worker(operation: str) -> str:
    return f"{operation}:{uuid.uuid4().hex}"


class _SQLiteIntroductions:
    """Introductions in the kit's SQLite introduction table.

    Both holdings answer the same operations: ``find`` loads an introduction
    from its ref alone, with the agreement it belongs to, and ``delete``
    redacts one through the one deletion operation, answering whether this call
    did and when its payloads were deleted.
    """

    def __init__(self, store: SQLiteIntroductionStore) -> None:
        self.store = store

    async def persist(self, record: IntroductionRecord) -> IntroductionRecord:
        return await self.store.insert(record)

    async def load(self, agreement: IntroductionAgreement) -> IntroductionRecord | None:
        return await self.store.load(agreement.obligation_ref)

    async def find(self, obligation_ref: str) -> IntroductionRecord | None:
        return await self.store.load(obligation_ref)

    async def delete(self, obligation_ref: str) -> tuple[bool, str | None]:
        redacted = await self.store.delete_payloads(obligation_ref, injected_time.now_datetime())
        record = await self.store.load(obligation_ref)
        return redacted, record.payloads_deleted_at if record is not None else None

    async def end(self, agreement: IntroductionAgreement) -> str:
        _, payloads_deleted_at = await self.delete(agreement.obligation_ref)
        if payloads_deleted_at is None:
            raise IntroductionNotRevealedError(agreement.obligation_ref)
        return payloads_deleted_at

    async def claim_seller_dispatch(self, obligation_ref: str) -> bool:
        return await self.store.claim_seller_dispatch(obligation_ref)


class _CustodyIntroductions:
    """Introductions in introduction custody, with seller-dispatch claims beside them."""

    def __init__(
        self,
        custody: CustodyIntroductionStore,
        claims: SQLiteSellerDispatchClaims,
        load_obligation: LoadSettlementObligation,
    ) -> None:
        self.custody = custody
        self._claims = claims
        self._load_obligation = load_obligation

    async def persist(self, record: IntroductionRecord) -> IntroductionRecord:
        return await self.custody.reveal(record)

    async def load(self, agreement: IntroductionAgreement) -> IntroductionRecord | None:
        return await self.custody.read(
            agreement.obligation_ref, agreement_ref=agreement.agreement_ref
        )

    async def find(self, obligation_ref: str) -> IntroductionRecord | None:
        # Custody records no agreement, so the deal is found from its settlement
        # obligation, as a read of the introduction finds it. A reveal whose
        # completion never registered the obligation was never answered.
        row = await self._load_obligation(obligation_ref)
        if row is None:
            return None
        agreement_ref = SettlementObligationRecord.model_validate(row).agreement_ref
        return await self.custody.read(obligation_ref, agreement_ref=agreement_ref)

    async def delete(self, obligation_ref: str) -> tuple[bool, str | None]:
        return await self.custody.redact(obligation_ref)

    async def end(self, agreement: IntroductionAgreement) -> str:
        return await self.custody.end(agreement.obligation_ref)

    async def claim_seller_dispatch(self, obligation_ref: str) -> bool:
        return await self._claims.claim(obligation_ref)


class ContactExchangeComposition:
    """Contact exchange for one storefront, under its running configuration.

    Each product is built from configuration when asked for, so the reveal,
    the retention sweep, an operator's deletion, and every disclosure read the
    same policy. Construction refuses a contact configuration that does not
    fit the storefront's origins, so the mistake surfaces at startup.

    Introductions are held in the kit's SQLite table (``store``), or in
    introduction custody (``custody``, with the seller-dispatch ``claims``
    beside it): exactly one of the two is given.
    """

    def __init__(
        self,
        *,
        config: Callable[[], ContactSettlementConfig | None],
        load_thread: LoadNegotiationThread,
        load_obligation: LoadSettlementObligation,
        load_origin: LoadAgreementOrigin,
        settlement_runtime: IntroductionSettlementRuntime,
        known_origins: Collection[str],
        deliver: DeliverIntroduction | None = None,
        store: SQLiteIntroductionStore | None = None,
        custody: CustodyIntroductionStore | None = None,
        claims: SQLiteSellerDispatchClaims | None = None,
    ) -> None:
        self._introductions: _SQLiteIntroductions | _CustodyIntroductions
        if store is not None and custody is None and claims is None:
            self._introductions = _SQLiteIntroductions(store)
        elif store is None and custody is not None and claims is not None:
            self._introductions = _CustodyIntroductions(custody, claims, load_obligation)
        else:
            raise TypeError(
                "contact exchange holds introductions either in its SQLite store, "
                "or in custody with its seller-dispatch claims"
            )
        self._config = config
        self._load_thread = load_thread
        self._load_obligation = load_obligation
        self._load_origin = load_origin
        self._settlement_runtime = settlement_runtime
        self._deliver = deliver
        self._known_origins = frozenset(known_origins)
        section = config()
        if section is not None:
            validate_contact_origins(section, known_origins)

    @property
    def store(self) -> SQLiteIntroductionStore | None:
        """The SQLite introduction table, when introductions are held there."""

        introductions = self._introductions
        return introductions.store if isinstance(introductions, _SQLiteIntroductions) else None

    @property
    def custody(self) -> CustodyIntroductionStore | None:
        """Introduction custody, when introductions are held there."""

        introductions = self._introductions
        return introductions.custody if isinstance(introductions, _CustodyIntroductions) else None

    def config(self) -> ContactSettlementConfig | None:
        """The contact-exchange section while the mechanism is enabled, else None."""

        return self._config()

    def retention(self) -> IntroductionRetentionService | None:
        """Retention of the SQLite introduction table under the running configuration.

        Present whenever contact exchange is enabled and its introductions are
        held in the SQLite table, whether or not a contact is configured to
        reveal: payloads already revealed are held under the window either way.
        ``None`` while the mechanism is disabled, and for introductions held in
        custody, whose sweep is :meth:`retention_sweep` and whose operator
        deletion is :meth:`delete_introduction`.
        """

        section = self._config()
        store = self.store
        if section is None or store is None:
            return None
        return IntroductionRetentionService(
            policy=IntroductionRetentionPolicy.from_config(section),
            select_expired=store.select_expired,
            delete_payloads=store.delete_payloads,
            load=store.load,
        )

    def retention_sweep(self) -> IntroductionRetentionSweep | None:
        """Custody's retention sweep under the running configuration's window.

        Present whenever contact exchange is enabled and its introductions are
        held in custody; ``None`` otherwise. The ``[Settlement.contact]``
        ``retention_seconds`` is custody's window, and the storefront's timer
        runs the sweep every ``retention_sweep_interval_seconds``. Each call builds a worker under
        the window configured when it is called, with a gate, lock and last
        cycle of its own, so a host whose timer and operator's step must share
        them keeps the worker it got.
        """

        section = self._config()
        custody = self.custody
        if section is None or custody is None:
            return None
        return IntroductionRetentionSweep(custody.engine, retention_policy(section))

    async def delete_introduction(self, obligation_ref: str) -> dict[str, Any] | None:
        """Delete one introduction's payloads now, whatever the window says.

        The operator's deletion, through the one deletion operation the sweep
        uses too. Converges on an introduction already deleted or never
        revealed: ``redacted`` says whether this call deleted, and
        ``payloads_deleted_at`` when the payloads were deleted, or None when
        nothing was revealed. ``None`` while the mechanism is disabled.
        """

        if self._config() is None:
            return None
        redacted, payloads_deleted_at = await self._introductions.delete(obligation_ref)
        return {
            "obligation_ref": obligation_ref,
            "redacted": redacted,
            "payloads_deleted_at": payloads_deleted_at,
        }

    def _disclosure(self) -> dict[str, Any] | None:
        section = self._config()
        if section is None:
            return None
        return retention_disclosure(IntroductionRetentionPolicy.from_config(section))

    def disclosures(self) -> dict[str, dict[str, Any]]:
        """Readiness disclosures, keyed by subject; empty while disabled.

        A buyer weighing whether to start an introduction reads these before
        handing over anything, so the retention window is disclosed here as
        well as in the reveal.
        """

        disclosure = self._disclosure()
        if disclosure is None:
            return {}
        return {"introduction_retention": disclosure}

    async def _accepted(
        self, negotiation_id: str, obligation_ref: str
    ) -> tuple[IntroductionAgreement, SettlementObligation]:
        return await accepted_introduction(
            load_thread=self._load_thread,
            load_origin=self._load_origin,
            negotiation_id=negotiation_id,
            obligation_ref=obligation_ref,
        )

    def _resolve_seller_contact(
        self, agreement: IntroductionAgreement
    ) -> Mapping[str, str] | None:
        section = self._config()
        if section is None:
            return None
        return resolve_seller_contact(section, agreement.origin, self._known_origins)

    async def _persist(
        self,
        agreement: IntroductionAgreement,
        buyer_contact: Mapping[str, str],
        seller_contact: Mapping[str, str],
    ) -> IntroductionRecord:
        return await self._introductions.persist(
            IntroductionRecord(
                obligation_ref=agreement.obligation_ref,
                agreement_ref=agreement.agreement_ref,
                buyer_contact=dict(buyer_contact),
                seller_contact=dict(seller_contact),
                introduction_package=dict(agreement.introduction_package),
            )
        )

    def reveal_service(
        self, authorize: AuthorizeIntroduction
    ) -> IntroductionRouteService | None:
        """The start, read and end service, or None while the mechanism is disabled."""

        if self._config() is None:
            return None

        async def prepare(
            negotiation_id: str | None,
            obligation_ref: str,
        ) -> IntroductionAgreement:
            if negotiation_id is None:
                row = await self._load_obligation(obligation_ref)
                if row is None:
                    raise ValueError("introduction not found")
                negotiation_id = SettlementObligationRecord.model_validate(
                    row
                ).agreement_ref
            agreement, _ = await self._accepted(negotiation_id, obligation_ref)
            return agreement

        async def complete(agreement: IntroductionAgreement) -> None:
            """Drive the one non-financial obligation to collected; every step is
            idempotent, so a retried start converges instead of failing."""

            _, obligation = await self._accepted(
                agreement.agreement_ref, agreement.obligation_ref
            )
            runtime = self._settlement_runtime
            await runtime.register_plan(
                agreement_ref=agreement.agreement_ref,
                obligations=[obligation.model_dump(mode="json")],
            )
            await runtime.materialize(
                obligation_ref=agreement.obligation_ref,
                local_principal=agreement.buyer_principal,
                worker_id=_worker("introduction-materialize"),
            )
            await runtime.bind_fulfillment(
                agreement.obligation_ref,
                f"introduction:{agreement.obligation_ref}",
                local_principal=agreement.seller_principal,
            )
            await runtime.check(
                obligation_ref=agreement.obligation_ref,
                local_principal=agreement.seller_principal,
                worker_id=_worker("introduction-check"),
            )
            await runtime.collect(
                obligation_ref=agreement.obligation_ref,
                local_principal=agreement.seller_principal,
                worker_id=_worker("introduction-collect"),
            )

        return IntroductionRouteService(
            callbacks=IntroductionRouteCallbacks(
                prepare=prepare,
                authorize=authorize,
                persist=self._persist,
                load=self._introductions.load,
                complete=complete,
                claim_seller_dispatch=self._introductions.claim_seller_dispatch,
                end=self._introductions.end,
            ),
            resolve_seller_contact=self._resolve_seller_contact,
            deliver=self._deliver,
            disclosure=self._reveal_disclosure,
        )

    def _reveal_disclosure(self) -> dict[str, Any]:
        disclosure = self._disclosure()
        # The reveal service exists only while the mechanism is enabled, and a
        # disclosure is read at each reveal from the same configuration.
        return disclosure if disclosure is not None else {}

    async def load_revealed(
        self, obligation_ref: str
    ) -> tuple[IntroductionRecord, IntroductionAgreement]:
        """Load one already-revealed introduction and the deal it belongs to.

        The path an operator's re-delivery takes: it reads the durable reveal
        rather than reconstructing one, so a re-send can never invent contact
        data that was never exchanged, and once the payloads are deleted there
        is nothing it may send.
        """

        record = await self._introductions.find(obligation_ref)
        if record is None:
            raise ValueError("introduction has not been revealed")
        if record.payloads_deleted_at is not None:
            raise IntroductionPayloadsDeletedError(record.payloads_deleted_at)
        agreement, _ = await self._accepted(record.agreement_ref, obligation_ref)
        return record, agreement

    async def seller_view(
        self, obligation_ref: str
    ) -> tuple[dict[str, Any], IntroductionAgreement]:
        """An already-revealed introduction as the seller sees it, for re-delivery."""

        record, agreement = await self.load_revealed(obligation_ref)
        return introduction_projection(record, for_role="seller"), agreement


__all__ = [
    "ContactExchangeComposition",
    "IntroductionSettlementRuntime",
    "LoadAgreementOrigin",
    "LoadNegotiationThread",
    "LoadSettlementObligation",
    "accepted_introduction",
]
