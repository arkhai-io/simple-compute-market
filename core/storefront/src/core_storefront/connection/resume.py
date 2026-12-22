"""How an interrupted operation resumes: a pure function of its state record, the
provider's answer where one was had, the overlay's digest and whether the
operation's backup is there, and the instant now.

The provider's redemption window runs ten minutes from issue, and governs only
the arrival of the ``installed`` acknowledgement: past it the provider revokes
what it issued. The window is judged from the instant the issuing request was
written ahead, which precedes the issue, so a window judged here never outlasts
the provider's, whatever the two clocks read: an instant at or after the anchor
plus the window is past it. The rules:

- ``starting``: the provider refuses a repeated start, so a new connection starts;
  the orphaned approval expires.
- ``started`` with no overlay write recorded: nothing is known to have been
  issued, so no window runs. The operation keeps polling, re-sending a poll in
  flight as its exact retry, and ends only on the provider's answer: issued
  credentials are installed, a denied or expired approval is reported as that,
  never as a lapse.
- ``redeeming``, and any operation holding an overlay write recorded ahead, which
  ``started`` does once a poll was answered with credentials: credentials were
  issued, so the window runs from the request in flight. Within it, a write the
  overlay's digest shows landed is installed with nothing written again, and
  otherwise the request is re-sent as its exact retry; past it, nothing more is
  sent and the operation lapses. A lapse rolls back a write that may have landed —
  the overlay at its digest, the operation's backup there, or any write that
  creates the overlay — and the rollback itself tells a write that never
  replaced the overlay, or one edited or removed since, apart; a write that
  certainly never landed rolls nothing back. A re-sent request refused as
  lapsed lapses the same way.
- ``installed`` with no acknowledgement sent: within the window the
  acknowledgement is sent; past it the operation lapses and rolls the overlay back.
- An acknowledgement in flight, in ``acknowledging`` or ``verifying``, is re-sent
  as its exact retry at any time, since its outcome is unknown, never failed:
  recorded, the phase advances; unanswered, nothing changes. An ``installed``
  acknowledgement refused as lapsed lapses the operation, rolling it back.
- ``acknowledged`` and ``verifying`` never lapse: verification continues, and a
  ``verified`` acknowledgement the provider refuses ends the operation with
  nothing rolled back, since the provider has recorded the installation and a
  replaced connection's values are never restored then.
- ``disconnecting`` re-sends its recorded disconnect until the provider answers.
- ``verified``: nothing is owed.

A lapsed or ended operation keeps its case, so a ``paid`` one is reported, and
connected again, as ``paid``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from core_storefront.connection.state import ConnectionState, Phase, RequestInFlight
from core_storefront.connection_config import ConnectionCase

REDEMPTION_WINDOW = timedelta(minutes=10)
"""The provider's window, from issue, for the ``installed`` acknowledgement."""

AnswerKind = Literal["pending", "issued", "denied", "expired", "recorded", "lapsed", "unanswered"]


@dataclass(frozen=True, slots=True)
class ProviderAnswer:
    """The provider's verified answer to the request a resume sent: approval
    ``pending``, credentials ``issued``, approval ``denied`` or ``expired``, an
    acknowledgement or disconnect ``recorded``, a request refused as ``lapsed``, or
    no answer at all, ``unanswered``."""

    kind: AnswerKind


@dataclass(frozen=True, slots=True)
class StartNew:
    """Start a new connection in the recorded case."""

    case: ConnectionCase


@dataclass(frozen=True, slots=True)
class Poll:
    """Poll for the seller's approval: ``retry`` re-sent exactly where a poll is in
    flight, otherwise a new poll."""

    retry: RequestInFlight | None


@dataclass(frozen=True, slots=True)
class Resend:
    """Re-send the recorded request as its exact retry."""

    request: RequestInFlight


@dataclass(frozen=True, slots=True)
class SendAcknowledgement:
    """Write ahead and send the ``installed`` acknowledgement."""


@dataclass(frozen=True, slots=True)
class Install:
    """Install the issued credentials into the overlay."""


@dataclass(frozen=True, slots=True)
class Installed:
    """The recorded overlay write has landed: the operation is installed, with
    nothing written again."""


@dataclass(frozen=True, slots=True)
class ContinueVerification:
    """Continue the verification of the installed credentials."""


@dataclass(frozen=True, slots=True)
class Advance:
    """The reply is handled: the operation advances to ``phase``."""

    phase: Phase


@dataclass(frozen=True, slots=True)
class Lapse:
    """The operation has lapsed: it sends nothing more, rolls the overlay back
    where it wrote it, and is reported lapsed in its case."""

    case: ConnectionCase
    roll_back: bool


@dataclass(frozen=True, slots=True)
class Ended:
    """The operation ended on the provider's answer: an approval ``denied`` or
    ``expired``, the connection ``disconnected``, or a ``verified``
    acknowledgement ``refused``, with nothing rolled back."""

    case: ConnectionCase
    reason: Literal["denied", "expired", "disconnected", "refused"]


@dataclass(frozen=True, slots=True)
class Unchanged:
    """Nothing changes; the command is run again."""


@dataclass(frozen=True, slots=True)
class Done:
    """The operation owes nothing more."""


ResumeStep = (
    StartNew
    | Poll
    | Resend
    | SendAcknowledgement
    | Install
    | Installed
    | ContinueVerification
    | Advance
    | Lapse
    | Ended
    | Unchanged
    | Done
)


class UnexpectedAnswer(ValueError):
    """An answer the request a phase sends cannot have."""

    def __init__(self, phase: Phase, answer: ProviderAnswer) -> None:
        super().__init__(f"a {answer.kind} answer does not apply in the phase {phase}")


def past_window(anchor: datetime, now: datetime) -> bool:
    """Whether ``now`` is at or after the window opened at ``anchor`` closes."""
    return now >= anchor + REDEMPTION_WINDOW


@dataclass(frozen=True, slots=True)
class _Overlay:
    """What the resumption sees of the overlay against the write its record keeps."""

    sha256: str | None
    backup_present: bool

    def landed(self, state: ConnectionState) -> bool:
        return state.overlay is not None and self.sha256 == state.overlay.written_sha256

    def may_have_landed(self, state: ConnectionState) -> bool:
        if state.overlay is None:
            return False
        # A created overlay that is absent may still be held aside by a removal
        # stopped part way, so only the rollback can tell.
        return self.landed(state) or self.backup_present or state.overlay.created


def _lapse(state: ConnectionState, roll_back: bool) -> Lapse:
    return Lapse(case=state.case, roll_back=roll_back)


def _in_flight(state: ConnectionState) -> RequestInFlight:
    # The record refuses a phase a request opens without it.
    if state.request is None:
        raise ValueError(f"the phase {state.phase} has its request in flight")
    return state.request


def _issued_or_ended(state: ConnectionState, answer: ProviderAnswer) -> ResumeStep:
    if answer.kind == "issued":
        return Install()
    if answer.kind in ("denied", "expired"):
        return Ended(case=state.case, reason=answer.kind)  # type: ignore[arg-type]
    if answer.kind == "pending":
        return Poll(retry=None)
    if answer.kind == "unanswered":
        return Unchanged()
    raise UnexpectedAnswer(state.phase, answer)


def _acknowledged(
    state: ConnectionState, answer: ProviderAnswer, then: Phase, refused: ResumeStep
) -> ResumeStep:
    if answer.kind == "recorded":
        return Advance(phase=then)
    if answer.kind == "lapsed":
        return refused
    if answer.kind == "unanswered":
        return Unchanged()
    raise UnexpectedAnswer(state.phase, answer)


def resume_step(
    state: ConnectionState,
    *,
    now: datetime,
    answer: ProviderAnswer | None = None,
    overlay_sha256: str | None = None,
    backup_present: bool = False,
) -> ResumeStep:
    """What a resumed operation does next.

    Without ``answer``, the step to take from the record; with it, what the
    provider's answer to the request that step sent makes of the operation.
    ``overlay_sha256`` is the digest of the overlay's bytes now, ``None`` when it
    does not exist, and ``backup_present`` whether the backup the record names is
    there; both are read only where the record keeps an overlay write not yet
    known to have landed.
    """

    phase = state.phase
    overlay = _Overlay(sha256=overlay_sha256, backup_present=backup_present)
    if phase == "starting":
        return StartNew(case=state.case)
    if phase == "redeeming" or (phase == "started" and state.overlay is not None):
        request = _in_flight(state)
        if answer is None:
            if past_window(request.written_at, now):
                return _lapse(state, overlay.may_have_landed(state))
            if overlay.landed(state):
                return Installed()
            if phase == "started":
                return Poll(retry=request)
            return Resend(request=request)
        if answer.kind == "lapsed":
            return _lapse(state, overlay.may_have_landed(state))
        return _issued_or_ended(state, answer)
    if phase == "started":
        if answer is None:
            return Poll(retry=state.request)
        return _issued_or_ended(state, answer)
    if phase == "installed":
        if answer is not None:
            raise UnexpectedAnswer(phase, answer)
        if state.issued_at is None or past_window(state.issued_at, now):
            return _lapse(state, True)
        return SendAcknowledgement()
    if phase == "acknowledging":
        request = _in_flight(state)
        if answer is None:
            return Resend(request=request)
        return _acknowledged(state, answer, "acknowledged", _lapse(state, True))
    if phase == "acknowledged":
        if answer is not None:
            raise UnexpectedAnswer(phase, answer)
        return ContinueVerification()
    if phase == "verifying":
        if answer is None:
            if state.request is None:
                return ContinueVerification()
            return Resend(request=state.request)
        return _acknowledged(
            state, answer, "verified", Ended(case=state.case, reason="refused")
        )
    if phase == "disconnecting":
        request = _in_flight(state)
        if answer is None:
            return Resend(request=request)
        if answer.kind == "recorded":
            return Ended(case=state.case, reason="disconnected")
        if answer.kind == "unanswered":
            return Unchanged()
        raise UnexpectedAnswer(phase, answer)
    return Done()


__all__ = [
    "REDEMPTION_WINDOW",
    "Advance",
    "AnswerKind",
    "ContinueVerification",
    "Done",
    "Ended",
    "Install",
    "Installed",
    "Lapse",
    "Poll",
    "ProviderAnswer",
    "Resend",
    "ResumeStep",
    "SendAcknowledgement",
    "StartNew",
    "Unchanged",
    "UnexpectedAnswer",
    "past_window",
    "resume_step",
]
