"""Framework-free introduction reveal mechanics for accepted contact deals.

Signed operations are keyed by the
negotiation and obligation ref, authorization delegated to the domain through
callbacks — with inverted durability: the contact payloads persist and the
read is idempotent. An introduction that could be lost to a missed poll would
not be an introduction.

The start and the read re-run on an exact retry, so no answer holding a
counterparty's contact is ever recorded for replay: the start is recognised by
the introduction's own record, which answers a repeat, and the read re-reads the
durable reveal. The operator's payload deletion records its outcome, since a
deletion that found no reveal would otherwise let a delayed retry redact a later
one. :data:`INTRODUCTION_ROUTES` declares each operation for the storefront
binding that admits it.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal, Protocol

from market_identity import ExactRetry, Identity
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .admin_client import DELETE_INTRODUCTION_PAYLOADS_OPERATION, INTRODUCTION_PAYLOADS_ROUTE
from .seller_client import INTRODUCTION_READ_OPERATION, INTRODUCTION_ROUTE
from .settlement_config import MECHANISM, validate_contact_payload

#: The route a storefront composing contact exchange serves for starting a reveal.
INTRODUCTIONS_ROUTE = "/api/v1/introductions"
#: The semantic operation the start authenticates; its resource is the
#: obligation ref its body names.
INTRODUCTION_START_OPERATION = "introduction_start"


@dataclass(frozen=True)
class IntroductionRoute:
    """One introduction operation's declaration, which a storefront's binding
    admits its requests under.

    Every operation acts on one introduction, named by its obligation ref:
    ``resource_field`` names where its request carries it, a path parameter of
    ``path`` or, where ``resource_in_body``, a member of the JSON body.
    """

    operation: str
    method: str
    path: str
    roles: frozenset[str]
    exact_retry: ExactRetry
    resource_field: str = "obligation_ref"
    resource_in_body: bool = False


#: Every introduction operation's declaration, by operation.
INTRODUCTION_ROUTES: Mapping[str, IntroductionRoute] = MappingProxyType({
    route.operation: route
    for route in (
        IntroductionRoute(
            INTRODUCTION_START_OPERATION, "POST", INTRODUCTIONS_ROUTE,
            frozenset({"buyer"}), ExactRetry.RERUN, resource_in_body=True,
        ),
        IntroductionRoute(
            INTRODUCTION_READ_OPERATION, "GET", INTRODUCTION_ROUTE,
            frozenset({"buyer", "seller"}), ExactRetry.RERUN,
        ),
        IntroductionRoute(
            DELETE_INTRODUCTION_PAYLOADS_OPERATION, "DELETE", INTRODUCTION_PAYLOADS_ROUTE,
            frozenset({"admin"}), ExactRetry.RECORDED,
        ),
    )
})


class IntroductionStart(BaseModel):
    """The complete caller-controlled input admitted by the start route.

    The buyer's contact payload accompanies start, so "available to both
    parties" is a well-defined terminal condition.
    """

    model_config = ConfigDict(extra="forbid")

    negotiation_id: str = Field(min_length=1)
    obligation_ref: str = Field(pattern=r"^[0-9a-f]{64}$")
    contact_payload: dict[str, str] = Field(min_length=1)

    @field_validator("contact_payload")
    @classmethod
    def bound_contact_payload(cls, value: dict[str, str]) -> dict[str, str]:
        return validate_contact_payload(value)


@dataclass(frozen=True, slots=True)
class IntroductionAgreement:
    """Server-authoritative accepted introduction loaded by a domain callback.

    ``origin`` is the listing origin recorded on the negotiation's durable
    binding: the one value the seller's contact and seller-side delivery
    routing are resolved from.
    """

    agreement_ref: str
    obligation_ref: str
    buyer_principal: Identity
    seller_principal: Identity
    introduction_package: Mapping[str, Any]
    origin: str | None = None


@dataclass(frozen=True, slots=True)
class AuthorizedIntroductionRequest:
    """Authorization result returned by the owning storefront boundary: the
    admitted principal, one the route service named for the request."""

    principal: Identity


class IntroductionRecord(BaseModel):
    """One durably persisted, idempotently re-readable introduction.

    ``payloads_deleted_at`` is set when the contact payloads were redacted; the
    record then holds empty contacts and remains only as the tombstone that
    stops the introduction being revealed again.
    """

    obligation_ref: str
    agreement_ref: str
    buyer_contact: dict[str, str]
    seller_contact: dict[str, str]
    introduction_package: dict[str, Any] = Field(default_factory=dict)
    payloads_deleted_at: str | None = None


#: The stable code of the outcome every introduction surface answers once the
#: payloads have been deleted.
INTRODUCTION_PAYLOADS_DELETED = "introduction_payloads_deleted"

#: The stable code of a start refused because the agreement's origin resolves
#: no seller contact under the running configuration.
SELLER_CONTACT_UNAVAILABLE = "seller_contact_unavailable"


class IntroductionPayloadsDeletedError(ValueError):
    """The introduction's contact payloads have been deleted.

    A ``ValueError`` so persistence callers that already refuse conflicting
    payloads refuse this too; the route service distinguishes it to answer the
    deleted outcome rather than a conflict.
    """

    def __init__(self, payloads_deleted_at: str) -> None:
        super().__init__("introduction contact payloads have been deleted")
        self.payloads_deleted_at = payloads_deleted_at


def introduction_payloads_deleted_detail(payloads_deleted_at: str) -> dict[str, str]:
    """The deleted outcome's body: its stable code and when deletion happened."""

    return {
        "code": INTRODUCTION_PAYLOADS_DELETED,
        "payloads_deleted_at": payloads_deleted_at,
    }


class PrepareIntroduction(Protocol):
    def __call__(
        self,
        negotiation_id: str | None,
        obligation_ref: str,
    ) -> Awaitable[IntroductionAgreement]: ...


class AuthorizeIntroduction(Protocol):
    def __call__(
        self,
        request_context: Any,
        operation: str,
        resource_id: str,
        allowed_principals: tuple[Identity, ...],
        body: Mapping[str, Any] | None,
    ) -> Awaitable[AuthorizedIntroductionRequest]: ...


class PersistIntroduction(Protocol):
    def __call__(
        self,
        agreement: IntroductionAgreement,
        buyer_contact: Mapping[str, str],
        seller_contact: Mapping[str, str],
    ) -> Awaitable[IntroductionRecord]: ...


class LoadIntroduction(Protocol):
    def __call__(self, obligation_ref: str) -> Awaitable[IntroductionRecord | None]: ...


class CompleteIntroduction(Protocol):
    def __call__(self, agreement: IntroductionAgreement) -> Awaitable[None]: ...


class ClaimSellerDispatch(Protocol):
    """Durably claim one introduction's seller-side delivery.

    Answers ``True`` for exactly one caller per introduction, however many
    starts complete its reveal, and ``False`` for every other.
    """

    def __call__(self, obligation_ref: str) -> Awaitable[bool]: ...


#: Returns the retention disclosure to embed in a reveal, read from the running
#: configuration at each call so a reveal never states a stale window.
IntroductionDisclosure = Callable[[], Mapping[str, Any]]

#: Returns the seller contact for one agreement under the running
#: configuration, or None when its origin has none.
ResolveSellerContact = Callable[[IntroductionAgreement], Mapping[str, str] | None]


class DeliverIntroduction(Protocol):
    """Hand one revealed introduction to the seller's own delivery.

    Injected rather than imported: this kit knows that a reveal is worth
    telling its owner about, not how the owner reads things. The
    implementation is expected to return promptly -- the composition root
    schedules the actual sending -- and anything it raises is swallowed, since
    a convenience must not undo a completed deal.
    """

    def __call__(
        self,
        projection: Mapping[str, Any],
        agreement: IntroductionAgreement,
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class IntroductionRouteCallbacks:
    """Domain-owned interpretation injected into common route mechanics."""

    prepare: PrepareIntroduction
    authorize: AuthorizeIntroduction
    persist: PersistIntroduction
    load: LoadIntroduction
    complete: CompleteIntroduction
    claim_seller_dispatch: ClaimSellerDispatch


#: What a start answers, as HTTP 503, when completing its reveal or claiming
#: its seller-side delivery fails. Both are retried by starting again, a new
#: start or the failed one's exact replay, which completes idempotently and
#: claims.
INTRODUCTION_COMPLETION_UNAVAILABLE = (
    "introduction completion is temporarily unavailable; "
    "starting the introduction again completes it"
)


class IntroductionRouteError(RuntimeError):
    """HTTP-shaped failure emitted without depending on a web framework."""

    def __init__(self, status_code: int, detail: Any) -> None:
        super().__init__(str(detail))
        self.status_code = status_code
        self.detail = detail


def introduction_projection(
    record: IntroductionRecord,
    *,
    for_role: Literal["buyer", "seller"],
    mechanism_id: str = MECHANISM,
    retention: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The reveal as one side sees it: the counterparty's half, not its own.

    One definition, so a re-delivery outside the request path shows the
    operator exactly what the reveal itself showed them. A redacted record is
    refused rather than rendered: its contacts are empty, and a projection of
    it would present no contact as though it were a reveal.
    """

    if record.payloads_deleted_at is not None:
        raise IntroductionPayloadsDeletedError(record.payloads_deleted_at)
    counterparty_contact = (
        record.seller_contact if for_role == "buyer" else record.buyer_contact
    )
    projection: dict[str, Any] = {
        "obligation_ref": record.obligation_ref,
        "mechanism": mechanism_id,
        "revealed": True,
        "introduction": dict(record.introduction_package),
        "counterparty_contact": dict(counterparty_contact),
    }
    if retention is not None:
        projection["retention"] = dict(retention)
    return projection


class IntroductionRouteService:
    """Run the signed start/read reveal family over an injected domain contract.

    The seller's contact payload binds from configuration at the first
    introduction operation, resolved from the agreement's origin; acceptance
    stays payload-free by construction, so deals that never start persist no
    contact data at all.
    """

    def __init__(
        self,
        *,
        callbacks: IntroductionRouteCallbacks,
        resolve_seller_contact: ResolveSellerContact,
        mechanism_id: str = MECHANISM,
        deliver: DeliverIntroduction | None = None,
        disclosure: IntroductionDisclosure | None = None,
    ) -> None:
        self._callbacks = callbacks
        self._resolve_seller_contact = resolve_seller_contact
        self._mechanism_id = mechanism_id
        self._deliver = deliver
        self._disclosure = disclosure

    async def _prepare(
        self,
        negotiation_id: str | None,
        obligation_ref: str,
    ) -> IntroductionAgreement:
        try:
            return await self._callbacks.prepare(negotiation_id, obligation_ref)
        except IntroductionRouteError:
            raise
        except ValueError as exc:
            raise IntroductionRouteError(404, str(exc)) from exc

    def _projection(
        self,
        record: IntroductionRecord,
        *,
        viewer: Identity,
        buyer_principal: Identity,
    ) -> dict[str, Any]:
        return introduction_projection(
            record,
            for_role="buyer" if viewer == buyer_principal else "seller",
            mechanism_id=self._mechanism_id,
            retention=self._disclosure() if self._disclosure is not None else None,
        )

    @staticmethod
    def _deleted(payloads_deleted_at: str) -> IntroductionRouteError:
        return IntroductionRouteError(
            410, introduction_payloads_deleted_detail(payloads_deleted_at)
        )

    async def _complete(self, agreement: IntroductionAgreement) -> None:
        try:
            await self._callbacks.complete(agreement)
        except Exception as exc:
            raise IntroductionRouteError(503, INTRODUCTION_COMPLETION_UNAVAILABLE) from exc

    async def _claim_seller_dispatch(self, agreement: IntroductionAgreement) -> bool:
        try:
            return await self._callbacks.claim_seller_dispatch(agreement.obligation_ref)
        except Exception as exc:
            raise IntroductionRouteError(503, INTRODUCTION_COMPLETION_UNAVAILABLE) from exc

    async def start(
        self,
        request_context: Any,
        start: IntroductionStart,
    ) -> Mapping[str, Any]:
        """Persist both contact payloads and complete the introduction claim.

        A start whose introduction already holds a record with the same buyer
        payload -- an exact replay, or a repeat under a new request -- is answered
        from that record before the seller's contact is resolved, so a contact
        reconfigured since does not refuse a start already applied; it still
        completes and claims, which is how a start whose first completion failed
        converges.
        """

        agreement = await self._prepare(start.negotiation_id, start.obligation_ref)
        auth = await self._callbacks.authorize(
            request_context,
            INTRODUCTION_START_OPERATION,
            agreement.obligation_ref,
            (agreement.buyer_principal,),
            start.model_dump(mode="json"),
        )
        # A redacted record must stop the start before anything is persisted
        # or delivered.
        existing = await self._callbacks.load(agreement.obligation_ref)
        if existing is not None and existing.payloads_deleted_at is not None:
            # Completion still runs: it is idempotent, and it is how a deal
            # whose earlier completion failed converges after deletion.
            await self._complete(agreement)
            raise self._deleted(existing.payloads_deleted_at)
        # The seller contact a repeat is answered with is the one its record
        # holds, never one resolved again from configuration; persisting it again
        # changes nothing, and refuses a deletion that committed since the read.
        seller_contact = (
            existing.seller_contact
            if existing is not None and existing.buyer_contact == start.contact_payload
            else self._seller_contact_for(agreement)
        )
        try:
            record = await self._callbacks.persist(
                agreement,
                start.contact_payload,
                seller_contact,
            )
        except IntroductionPayloadsDeletedError as exc:
            # Redacted between the read above and the persist.
            await self._complete(agreement)
            raise self._deleted(exc.payloads_deleted_at) from exc
        except ValueError as exc:
            raise IntroductionRouteError(409, str(exc)) from exc
        await self._complete(agreement)
        # Whether a record existed before this start cannot decide delivery:
        # a start that persisted and then failed completion leaves one behind,
        # and the start that completes the reveal must still tell the seller.
        # Only the start that wins the durable claim dispatches, so a repeat,
        # concurrent, or later start sends nothing. The record this start holds
        # is delivered even if a deletion has since committed: the reveal it
        # completed preceded the deletion.
        if await self._claim_seller_dispatch(agreement):
            self._deliver_to_seller(record, agreement)
        return self._projection(
            record,
            viewer=auth.principal,
            buyer_principal=agreement.buyer_principal,
        )

    def _seller_contact_for(self, agreement: IntroductionAgreement) -> dict[str, str]:
        """The contact configured for this agreement's origin, or a refusal.

        Resolved before anything is persisted, driven, or delivered, and never
        substituted: an origin with no contact refuses the reveal rather than
        revealing another origin's.
        """

        contact = self._resolve_seller_contact(agreement)
        if not contact:
            raise IntroductionRouteError(
                503,
                {
                    "code": SELLER_CONTACT_UNAVAILABLE,
                    "message": "no seller contact is configured for this listing's origin",
                },
            )
        return validate_contact_payload(contact)

    def _deliver_to_seller(
        self,
        record: IntroductionRecord,
        agreement: IntroductionAgreement,
    ) -> None:
        """Tell the seller's own side, once, about a reveal that just happened.

        Reached only by the start that claimed the introduction's seller-side
        delivery, so one introduction is announced once. The claim marks this
        start as the one that dispatches; it records neither whether a sink is
        routed for the origin nor whether one received the event, and a lost
        or failed send is recovered by the operator's re-delivery. The seller's
        view is built explicitly here rather than reusing the response
        projection, whose counterparty half belongs to whoever asked.
        """

        if self._deliver is None:
            return
        try:
            self._deliver(
                self._projection(
                    record,
                    viewer=agreement.seller_principal,
                    buyer_principal=agreement.buyer_principal,
                ),
                agreement,
            )
        except Exception:  # noqa: BLE001 - delivery never undoes a settled deal
            pass

    async def read(
        self,
        request_context: Any,
        obligation_ref: str,
    ) -> Mapping[str, Any]:
        """Serve the counterparty payload and agreed context, idempotently."""

        agreement = await self._prepare(None, obligation_ref)
        auth = await self._callbacks.authorize(
            request_context,
            INTRODUCTION_READ_OPERATION,
            agreement.obligation_ref,
            (agreement.buyer_principal, agreement.seller_principal),
            None,
        )
        record = await self._callbacks.load(agreement.obligation_ref)
        if record is None:
            raise IntroductionRouteError(409, "introduction has not been started")
        if record.payloads_deleted_at is not None:
            raise self._deleted(record.payloads_deleted_at)
        return self._projection(
            record,
            viewer=auth.principal,
            buyer_principal=agreement.buyer_principal,
        )


__all__ = [
    "INTRODUCTIONS_ROUTE",
    "INTRODUCTION_COMPLETION_UNAVAILABLE",
    "INTRODUCTION_PAYLOADS_DELETED",
    "INTRODUCTION_ROUTES",
    "INTRODUCTION_START_OPERATION",
    "SELLER_CONTACT_UNAVAILABLE",
    "AuthorizedIntroductionRequest",
    "ClaimSellerDispatch",
    "DeliverIntroduction",
    "IntroductionAgreement",
    "IntroductionDisclosure",
    "IntroductionPayloadsDeletedError",
    "IntroductionRecord",
    "IntroductionRouteCallbacks",
    "IntroductionRoute",
    "IntroductionRouteError",
    "IntroductionRouteService",
    "IntroductionStart",
    "LoadIntroduction",
    "ResolveSellerContact",
    "introduction_payloads_deleted_detail",
    "introduction_projection",
]
