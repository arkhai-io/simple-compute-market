"""Interpret site ends, payment stops and terminal settlement outcomes from retained
compute command and Agreement evidence.

The caller supplies journal facts; this module owns no storage, authority client
or delivery effects. A site cause alone never establishes financial entitlement.
"""

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar


class SiteEnd(Protocol):
    event_id: str
    effective_at: int
    reason: str | None
    caller: Any
    cause: str
    source_state: str
    deadline_phase: str | None
    claimed_deadline: int | None


@dataclass(frozen=True)
class CommandEnd:
    command_ref: str
    kind: str
    at: int
    source_ref: str
    classification: str | None
    evidence_refs: list[str]


@dataclass(frozen=True)
class ClassifiedEnd:
    """An end the deal's journal has already classified, as a later site
    report may echo it."""

    source_ref: str
    source: str
    at: int
    kind: str
    lawful: bool
    evidence_refs: list[str]


@dataclass(frozen=True)
class SiteClassification:
    kind: str | None
    evidence_refs: list[str]
    controlling_source_ref: str | None = None


class EndRequest(Protocol):
    source_ref: str
    source: str
    ended_at: int


class PhysicalCommand(Protocol):
    intent_ref: str
    kind: str
    payload: dict


class ClassifiedEvidence(Protocol):
    kind: str
    evidence_refs: list[str]
    lawful: bool


class PaymentStop(Protocol):
    cause: str
    at: int


RequestT = TypeVar("RequestT", bound=EndRequest)
ActorT = TypeVar("ActorT")


def site_classification(
    event: SiteEnd, *, seller: Any, term_end: int, deadline: int | None, available: bool,
    payment_unobserved: bool,
    intents: Iterable[PhysicalCommand], requests: Iterable[EndRequest],
    classifications: Mapping[str, ClassifiedEvidence | None], termination_ref: str,
    clock_bound: int = 0,
) -> SiteClassification:
    """Correlate supplied immutable journal facts without owning their storage.

    ``term_end`` is the deal's service end. ``clock_bound`` is how far past it a
    truncated lease is held, so a report of that lease's end correlates with the
    service end; it is zero for a lease that ends with the term.

    ``deadline`` is the deal's own delivery deadline as end service's delivery
    record holds it, or ``None`` where the deal has none. ``payment_unobserved`` is whether the deal still awaits a payment
    observation made at or after the report's instant: true for a deal that is
    not once-only, whose buyer may have ended it at the payment authority, until
    such an observation has had the chance to record that earlier end; false
    for a once-only deal, and for one with no seller projection, which has no
    payment watch.
    """
    requests = tuple(requests)
    ends = [
        ClassifiedEnd(
            request.source_ref, request.source, request.ended_at, classification.kind,
            classification.lawful, list(classification.evidence_refs),
        )
        for request in requests
        if (classification := classifications.get(request.source_ref)) is not None
    ]
    commands = []
    for intent in intents:
        if intent.kind not in {"terminate", "truncate"}:
            continue
        for request in requests:
            classification = classifications.get(request.source_ref)
            if request.ended_at == intent.payload["at"] and classification is not None:
                commands.append(CommandEnd(
                    intent.intent_ref, intent.kind, intent.payload["at"], request.source_ref,
                    classification.kind, classification.evidence_refs,
                ))
    return classify_site_end(
        event, seller=seller, term_end=term_end, deadline=deadline, available=available,
        payment_unobserved=payment_unobserved, commands=commands, ends=ends,
        termination_ref=termination_ref, clock_bound=clock_bound,
    )


def resolve_site_corrections(
    requests: Iterable[RequestT], *, classifications: Mapping[str, ClassifiedEvidence | None],
    report_for: Callable[[str], SiteEnd], classify: Callable[[SiteEnd], SiteClassification],
) -> Iterator[tuple[RequestT, SiteClassification]]:
    """Select resolvable pending site statements; callers own codec and atomic writes."""
    for request in requests:
        if request.source != "lease_ended" or classifications.get(request.source_ref) is not None:
            continue
        result = classify(report_for(request.source_ref))
        if result.kind is not None:
            yield request, result


def payment_actor(
    value: str, *, payer_account: str | None, payee_account: str | None,
    buyer: ActorT, seller: ActorT, authority_account: str | None, authority: ActorT | None,
) -> ActorT:
    """Match accepted opaque accounts, never parse one as a marketplace identity."""
    if payer_account is not None and value == payer_account:
        return buyer
    if value == "terms" or payee_account is not None and value == payee_account:
        return seller
    if authority_account is not None and value == authority_account and authority is not None:
        return authority
    raise ValueError("unrecognized payment actor")


def classify_payment_stop(
    event: PaymentStop, *, entitlements: Mapping[str, object], term_end: int,
) -> str | None:
    """Classify a verified payment final stop by its cause, or ``None`` while pending.

    A party's stop is lawful only when the accepted entitlements name that
    party; otherwise it waits for evidence, never assumed a seller failure. The
    payments service records funds running out and the term end under one
    cause, ``terms``, so the stop's effective instant against the Agreement's
    end (its start plus its duration, whole seconds) tells them apart. See
    openspec/specs/deal-lifecycle/spec.md, "Cause classification is owned by
    end service".
    """
    if event.cause in {"payer", "payee"}:
        return "entitled_stop" if event.cause in entitlements else None
    if event.cause == "authority":
        return "ruling"
    if event.cause == "terms":
        return "terms" if event.at >= term_end else "exhaustion"
    return None


#: The settlement worker's terminal outcomes that end delivery: the escrow can no
#: longer pay the seller. A collection pays the seller, and an answer that says
#: nothing of the escrow -- ``manual_required``, or a generic status -- ends
#: nothing.
_UNCOLLECTED_OUTCOMES = frozenset({"expired", "reclaimed", "failed"})


@dataclass(frozen=True)
class _TermsStop:
    at: int
    cause: str = "terms"


def classify_terminal_settlement(outcome: str, *, at: int, term_end: int) -> str | None:
    """Classify the end a terminal settlement outcome makes, or ``None`` when it
    ends nothing.

    ``at`` is the instant the storefront observed the outcome. An uncollected
    outcome is the mechanism's own verified answer that the escrow cannot pay
    the seller, which says nothing of why, as a payment ``terms`` stop does; so
    it is classified as one: the term end at or after the Agreement's end, and
    exhaustion before it. ``collected``, ``manual_required`` and any other
    string end nothing. Whether the record's own collection or reclaim
    overrides the reported string is the caller's to decide before asking.
    See openspec/specs/deal-lifecycle/spec.md, "Terminal settlement reaches end
    service through one step in both compute domains".
    """
    if outcome not in _UNCOLLECTED_OUTCOMES:
        return None
    return classify_payment_stop(_TermsStop(at), entitlements={}, term_end=term_end)


def classify_site_end(
    event: SiteEnd, *, seller: Any, term_end: int, deadline: int | None, available: bool,
    payment_unobserved: bool, commands: list[CommandEnd], ends: list[ClassifiedEnd],
    termination_ref: str, clock_bound: int = 0,
) -> SiteClassification:
    """Correlate exact commands, preserving unresolved and independent sources.

    ``ends`` are the ends the journal has already classified, which a report
    of the site's activation deadline may echo.
    """
    ref = "site-event:" + event.event_id
    for command in commands:
        commanded = (
            command.kind == "terminate" and event.reason == command.command_ref
            and (event.caller == seller or (
                event.caller is None and event.cause == "release"
                and event.source_state in {"reserved", "leased"} and not available
            )) and command.at <= event.effective_at
        ) or (
            command.kind == "truncate" and event.deadline_phase == "lease"
            and event.claimed_deadline == event.effective_at == command.at
        )
        if commanded:
            # An echo is the same end even when its controlling source is a
            # failure. Do not file the financial consequence a second time.
            return SiteClassification(
                command.classification, [ref, command.source_ref, *command.evidence_refs],
                command.source_ref,
            )
    if event.deadline_phase == "activation":
        return _activation_end(
            event, ref, deadline=deadline, available=available,
            payment_unobserved=payment_unobserved, ends=ends,
        )
    if event.deadline_phase == "lease" and event.claimed_deadline == event.effective_at and (
        event.effective_at in (term_end, term_end + clock_bound)
    ):
        return SiteClassification("terms", [ref])
    if (event.deadline_phase == "reservation" and event.claimed_deadline == event.effective_at
            and not available):
        return SiteClassification("provisioning_failure", [ref])
    if event.reason == termination_ref:
        return SiteClassification(None, [ref])
    if event.cause in {"termination", "force_release"}:
        return SiteClassification("unentitled_withdrawal", [ref])
    # Release/teardown failures can precede the authority end that caused them.
    return SiteClassification(None, [ref])


def _echo(ref: str, end: ClassifiedEnd) -> SiteClassification:
    return SiteClassification(end.kind, [ref, end.source_ref, *end.evidence_refs], end.source_ref)


def _activation_end(
    event: SiteEnd, ref: str, *, deadline: int | None, available: bool, payment_unobserved: bool,
    ends: list[ClassifiedEnd],
) -> SiteClassification:
    """Classify a report naming the site's activation deadline by its cause.

    Only the activation-lapse cause states a lapse. It echoes the storefront's own
    missed delivery deadline wherever the journal recorded one, whatever the order
    of the two instants: a site clock behind the storefront's can name an earlier
    instant for the lapse of the same lease, and the journal keeps such an echo as
    that end's evidence, never as the deal's end. Else it echoes the earliest
    lawful end recorded at or before its instant. With neither, a deal whose own
    deadline passed before the report's instant is pending, since end service
    records that missed deadline, with its filing, at its next admission, and the
    report then echoes it; classifying the report first would file the one failure
    twice. A deadline passes only after its instant, as end service counts it, so
    a report at the deal's own deadline precedes it: end service never records
    that deadline behind a report already ending the deal there, and a pending
    report would wait for it for ever. Otherwise it is the seller's activation
    lapse where nothing was available, once no payment observation is awaited that
    could still record an earlier end: the site lapsed at or before the deal's own
    deadline, or the deal accepted none. A release failure carrying the activation
    phase is the site failing to release a lapse it already reported in the same
    transaction, at the same instant, so it echoes the end that report was
    classified as and is never a second end; it stays pending until that report is
    classified. See openspec/specs/deal-lifecycle/spec.md, "A site's
    activation-lapse report is classified by its cause and its phase".
    """
    earlier = [end for end in ends if end.source_ref != ref]
    if event.cause == "release_failed":
        lapse = next((
            end for end in earlier if end.source == "lease_ended" and end.at == event.effective_at
        ), None)
        return _echo(ref, lapse) if lapse is not None else SiteClassification(None, [ref])
    if event.cause != "activation_lapsed":
        return SiteClassification(None, [ref])
    missed = next((end for end in earlier if end.source == "delivery_deadline"), None)
    if missed is not None:
        return _echo(ref, missed)
    lawful = sorted((end for end in earlier if end.lawful and end.at <= event.effective_at), key=lambda end: end.at)
    if lawful:
        return _echo(ref, lawful[0])
    if deadline is not None and deadline < event.effective_at:
        return SiteClassification(None, [ref])
    if not available and not payment_unobserved:
        return SiteClassification("activation_lapse", [ref])
    return SiteClassification(None, [ref])
