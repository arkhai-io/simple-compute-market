"""Settlement polling separates public progress from private delivery, and runs on the
clock its caller gives it.

Library integration: the progress is recorded by the real run log, on disk.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from market_identity import Ed25519Signer

from core_buyer.orchestration import wait_for_settlement
from core_buyer.run_log import RunLog, read_run, runs_dir

# Public deterministic development identity; never use on a public network.
BUYER = Ed25519Signer(b"\x11" * 32)


class Seller:
    """A storefront whose settlement answers ``answer(read_index)`` to each status read."""

    def __init__(self, answer: Callable[[int], dict[str, Any]]) -> None:
        self._answer = answer
        self.reads: list[str] = []

    def settle_status(self, escrow_uid: str) -> dict[str, Any]:
        self.reads.append(escrow_uid)
        return self._answer(len(self.reads) - 1)

    def negotiate_new(self, body: dict[str, Any], *, request_id: str) -> dict[str, Any]:
        raise AssertionError("a wait only reads the settlement's status")

    def negotiate_continue(self, negotiation_id: str, body: dict[str, Any], *, request_id: str) -> dict[str, Any]:
        raise AssertionError("a wait only reads the settlement's status")

    def settle_escrow(self, escrow_uid: str, body: dict[str, Any], *, request_id: str) -> dict[str, Any]:
        raise AssertionError("a wait only reads the settlement's status")


def _wait(seller: Seller, **kwargs: Any) -> dict[str, Any]:
    return wait_for_settlement(calls=seller, escrow_uid="fixture-settlement", **kwargs)


class FakeClock:
    """A monotonic clock advanced only by the sleeps it is given."""

    def __init__(self):
        self.now = 1000.0
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_private_delivery_never_reaches_public_progress(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    private = {
        "tenant_credentials": {"password": "PRIVATE-DELIVERY-CANARY"},
        "connection_details": "PRIVATE-CONNECTION-CANARY",
        "future_private_field": "FUTURE-DELIVERY-CANARY",
    }
    served = [{"status": "pending", **private}, {"status": "ready", **private}]

    log = RunLog.start(profile_id=uuid.uuid4(), principal=BUYER.identity)
    observed = []
    def observe(attempt, body):
        observed.append(body)
        log.event("settlement_poll", attempt=attempt, body=body)

    seller = Seller(lambda index: served[index])
    result = _wait(seller, poll_interval=0, total_timeout=5, on_poll=observe)
    assert result == served[-1]
    assert observed == [{"status": "pending"}, {"status": "ready"}]
    assert seller.reads == ["fixture-settlement"] * 2
    events = read_run(log.run_id, signer=BUYER)
    assert [event["body"] for event in events if event.get("event") == "settlement_poll"] == observed
    persisted = next(runs_dir().glob("*.jsonl")).read_text()
    assert "CANARY" not in persisted


def test_the_wait_polls_on_its_callers_clock_until_terminal():
    clock = FakeClock()
    served = [{"status": "pending"}, {"status": "pending"}, {"status": "ready"}]

    seller = Seller(lambda index: served[index])
    result = _wait(seller, poll_interval=30, total_timeout=600, sleep=clock.sleep, monotonic=clock.monotonic)

    assert result == {"status": "ready"}
    assert len(seller.reads) == 3
    # Both pauses went to the caller's sleep, none to the process's.
    assert clock.slept == [30, 30]


def test_the_wait_times_out_after_its_total_in_its_callers_time():
    clock = FakeClock()

    seller = Seller(lambda _index: {"status": "pending"})
    with pytest.raises(TimeoutError, match="within 90"):
        _wait(seller, poll_interval=30, total_timeout=90, sleep=clock.sleep, monotonic=clock.monotonic)

    # Polled at 0, 30, 60 and 90 seconds of fake time, then timed out.
    assert clock.slept == [30, 30, 30]
    assert len(seller.reads) == 4
