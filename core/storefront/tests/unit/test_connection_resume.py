"""How an interrupted operation resumes, phase by phase, on an injected instant: the
provider's window judged from the issuing request, the provider's answer ending
an approval awaited, an acknowledgement in flight re-sent at any time, and the
case kept."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from core_storefront.connection.resume import (
    REDEMPTION_WINDOW,
    Advance,
    ContinueVerification,
    Done,
    Ended,
    Install,
    Installed,
    Lapse,
    Poll,
    ProviderAnswer,
    Resend,
    SendAcknowledgement,
    StartNew,
    Unchanged,
    UnexpectedAnswer,
    resume_step,
)
from core_storefront.connection.state import ConnectionState, OverlayWritten

WRITTEN = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
WITHIN = WRITTEN + REDEMPTION_WINDOW - timedelta(seconds=1)
AT_CLOSE = WRITTEN + REDEMPTION_WINDOW
DAYS_LATER = WRITTEN + timedelta(days=3)
OVERLAY = OverlayWritten(written_sha256="a" * 64, created=False, backup="/secrets/x.bak")


def _answer(kind: str) -> ProviderAnswer:
    return ProviderAnswer(kind=kind)  # type: ignore[arg-type]


def _record(phase: str = "starting", case: str = "paid") -> ConnectionState:
    """A record in a phase no request opens."""
    starting = ConnectionState(
        service_origin="https://connect.example.test",
        environment="prod",
        case=case,  # type: ignore[arg-type]
        registries=("arkhai",),
        phase="starting",
    )
    if phase == "starting":
        return starting
    return starting.advanced(phase, connection="sc_1")  # type: ignore[arg-type]


def _sent(state: ConnectionState, operation: str, phase: str | None = None) -> ConnectionState:
    return state.sending(
        operation=operation, request_id=f"req_{operation}", body="{}", now=WRITTEN, phase=phase
    )


def _redeeming() -> ConnectionState:
    return _sent(_record("started"), "token", "redeeming")


def _installed() -> ConnectionState:
    return _redeeming().with_installation(OVERLAY)


def _acknowledging() -> ConnectionState:
    return _sent(_installed(), "installation", "acknowledging")


def test_starting_resumes_as_a_new_connection_in_its_case() -> None:
    assert resume_step(_record("starting"), now=DAYS_LATER) == StartNew(case="paid")


def test_started_keeps_polling_however_long_ago_it_started() -> None:
    started = _record("started")

    assert resume_step(started, now=DAYS_LATER) == Poll(retry=None)
    in_flight = _sent(started, "token")
    assert resume_step(in_flight, now=DAYS_LATER) == Poll(retry=in_flight.request)


@pytest.mark.parametrize(
    ("kind", "step"),
    [
        ("pending", Poll(retry=None)),
        ("issued", Install()),
        ("denied", Ended(case="paid", reason="denied")),
        ("expired", Ended(case="paid", reason="expired")),
        ("unanswered", Unchanged()),
    ],
)
def test_started_ends_only_on_the_providers_answer(kind, step) -> None:
    assert resume_step(_record("started"), now=DAYS_LATER, answer=_answer(kind)) == step


def test_redeeming_within_the_window_resends_its_exact_request() -> None:
    redeeming = _redeeming()

    assert resume_step(redeeming, now=WITHIN) == Resend(request=redeeming.request)


@pytest.mark.parametrize("now", [AT_CLOSE, DAYS_LATER], ids=["at the close", "days later"])
def test_redeeming_past_the_window_lapses_sending_nothing(now) -> None:
    assert resume_step(_redeeming(), now=now) == Lapse(case="paid", roll_back=False)


@pytest.mark.parametrize(
    ("kind", "step"),
    [
        ("issued", Install()),
        ("lapsed", Lapse(case="paid", roll_back=False)),
        ("unanswered", Unchanged()),
    ],
)
def test_a_resent_redeem_is_judged_on_its_answer(kind, step) -> None:
    assert resume_step(_redeeming(), now=WITHIN, answer=_answer(kind)) == step


def test_installed_within_the_window_sends_its_acknowledgement() -> None:
    assert resume_step(_installed(), now=WITHIN) == SendAcknowledgement()


@pytest.mark.parametrize("now", [AT_CLOSE, DAYS_LATER], ids=["at the close", "days later"])
def test_installed_past_the_window_lapses_and_rolls_back_in_its_case(now) -> None:
    assert resume_step(_installed(), now=now) == Lapse(case="paid", roll_back=True)


def test_an_introductions_operation_lapses_as_introductions() -> None:
    installed = _sent(_record("started", case="introductions"), "token", "redeeming").with_installation(
        OVERLAY
    )

    assert resume_step(installed, now=DAYS_LATER) == Lapse(case="introductions", roll_back=True)


@pytest.mark.parametrize("now", [WITHIN, DAYS_LATER], ids=["within", "days later"])
def test_an_installed_acknowledgement_in_flight_is_resent_at_any_time(now) -> None:
    acknowledging = _acknowledging()

    assert resume_step(acknowledging, now=now) == Resend(request=acknowledging.request)


@pytest.mark.parametrize(
    ("kind", "step"),
    [
        ("recorded", Advance(phase="acknowledged")),
        ("lapsed", Lapse(case="paid", roll_back=True)),
        ("unanswered", Unchanged()),
    ],
)
def test_a_resent_installed_acknowledgement_acts_on_the_recorded_outcome(kind, step) -> None:
    assert resume_step(_acknowledging(), now=DAYS_LATER, answer=_answer(kind)) == step


@pytest.mark.parametrize("phase", ["acknowledged", "verifying"])
def test_acknowledged_and_verifying_never_lapse(phase) -> None:
    state = _installed().advanced(phase)

    assert resume_step(state, now=DAYS_LATER) == ContinueVerification()


def test_a_verified_acknowledgement_in_flight_is_resent_and_advances_when_recorded() -> None:
    verifying = _sent(_installed().advanced("verifying"), "installation")

    assert resume_step(verifying, now=DAYS_LATER) == Resend(request=verifying.request)
    assert resume_step(verifying, now=DAYS_LATER, answer=_answer("recorded")) == Advance(
        phase="verified"
    )
    assert resume_step(verifying, now=DAYS_LATER, answer=_answer("unanswered")) == Unchanged()


def test_a_refused_verified_acknowledgement_ends_with_nothing_rolled_back() -> None:
    verifying = _sent(_installed().advanced("verifying"), "installation")

    assert resume_step(verifying, now=DAYS_LATER, answer=_answer("lapsed")) == Ended(
        case="paid", reason="refused"
    )


def _writing(created: bool = False) -> ConnectionState:
    """A redeem answered and its overlay write recorded ahead, the phase kept."""
    intended = OVERLAY if not created else OverlayWritten(written_sha256="a" * 64, created=True)
    return _redeeming().installing(intended)


@pytest.mark.parametrize("now", [WITHIN, AT_CLOSE], ids=["within", "past"])
def test_an_install_interrupted_after_its_write_is_found_by_its_digest(now) -> None:
    step = resume_step(_writing(), now=now, overlay_sha256="a" * 64, backup_present=True)

    assert step == (Installed() if now == WITHIN else Lapse(case="paid", roll_back=True))


def test_an_install_interrupted_before_its_write_resends_within_and_rolls_nothing_back_past() -> None:
    writing = _writing()

    assert resume_step(writing, now=WITHIN, overlay_sha256="b" * 64) == Resend(
        request=writing.request
    )
    assert resume_step(writing, now=AT_CLOSE, overlay_sha256="b" * 64) == Lapse(
        case="paid", roll_back=False
    )


def test_a_write_that_may_have_landed_and_been_edited_is_rolled_back_past_the_window() -> None:
    # The backup is there and the overlay is not at the digest: the rollback
    # compares, and reports the conflict rather than restoring.
    assert resume_step(
        _writing(), now=AT_CLOSE, overlay_sha256="b" * 64, backup_present=True
    ) == Lapse(case="paid", roll_back=True)
    assert resume_step(_writing(created=True), now=AT_CLOSE, overlay_sha256="b" * 64) == Lapse(
        case="paid", roll_back=True
    )
    # Absent, a created overlay may be held aside by a removal stopped part way.
    assert resume_step(_writing(created=True), now=AT_CLOSE, overlay_sha256=None) == Lapse(
        case="paid", roll_back=True
    )


def test_a_write_recorded_while_polling_is_judged_by_the_window() -> None:
    started = _sent(_record("started"), "token").installing(OVERLAY)

    assert resume_step(started, now=WITHIN, overlay_sha256="a" * 64) == Installed()
    assert resume_step(started, now=WITHIN, overlay_sha256=None) == Poll(retry=started.request)
    assert resume_step(started, now=DAYS_LATER, overlay_sha256="a" * 64) == Lapse(
        case="paid", roll_back=True
    )
    assert resume_step(started, now=DAYS_LATER, overlay_sha256="b" * 64) == Lapse(
        case="paid", roll_back=False
    )
    assert resume_step(started, now=WITHIN, answer=_answer("lapsed")) == Lapse(
        case="paid", roll_back=False
    )


def test_a_resent_redeem_with_a_recorded_write_refused_as_lapsed_lapses() -> None:
    assert resume_step(
        _writing(), now=WITHIN, answer=_answer("lapsed"), overlay_sha256="a" * 64
    ) == Lapse(case="paid", roll_back=True)


def test_disconnecting_resends_its_disconnect_until_answered() -> None:
    disconnecting = _sent(_installed().advanced("verifying"), "disconnect", "disconnecting")

    assert resume_step(disconnecting, now=DAYS_LATER) == Resend(request=disconnecting.request)
    assert resume_step(disconnecting, now=DAYS_LATER, answer=_answer("unanswered")) == Unchanged()
    assert resume_step(disconnecting, now=DAYS_LATER, answer=_answer("recorded")) == Ended(
        case="paid", reason="disconnected"
    )


def test_verified_owes_nothing() -> None:
    assert resume_step(_installed().advanced("verified"), now=DAYS_LATER) == Done()


@pytest.mark.parametrize(
    ("state", "kind"),
    [
        (_record("started"), "recorded"),
        (_installed(), "recorded"),
        (_record("acknowledged"), "issued"),
    ],
    ids=["a poll recorded", "installed with an answer", "acknowledged issued"],
)
def test_an_answer_the_phase_cannot_have_is_refused(state, kind) -> None:
    with pytest.raises(UnexpectedAnswer):
        resume_step(state, now=DAYS_LATER, answer=_answer(kind))
