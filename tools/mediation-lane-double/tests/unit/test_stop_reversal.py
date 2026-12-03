"""The reversal following a stop whose time had passed: what the part still holds
beyond what a stop at that time would have earned under its partial-period rule."""

from __future__ import annotations

import pytest
from market_arkhai_mediation.contract import vectors

from mediation_lane_double.service import stop_reversal_amount

START = 1_000_000
HOUR = 3_600


def _snapshot(*, earned: int, held: int, started: int | None = START) -> dict:
    part: dict = {"part": 0, "held": str(held), "rate": {"grossEarned": str(earned)}}
    if started is not None:
        part["started"] = started
    return {"parts": [part], "receipt": {"receipt": {"parts": [
        {"gross": "300", "rate": {"period": "PT1H", "periodsReserved": "3"}}]}}}


@pytest.mark.parametrize(("at", "rule", "earned", "held", "amount"), [
    (START + HOUR // 2, "returned", 200, 200, 200),
    (START + HOUR + 60, "returned", 200, 200, 100),
    (START + HOUR, "returned", 200, 200, 100),
    (START + HOUR // 2, "charged", 200, 200, 100),
    (START + HOUR // 4, "prorated", 200, 200, 175),
    (START + HOUR // 2, "returned", 200, 50, 50),
    (START + 2 * HOUR, "returned", 200, 200, 0),
    (START - 60, "returned", 200, 200, 200),
], ids=["returned, in the first period", "returned, in the second period",
        "at a boundary", "charged, the started period earned",
        "prorated, its elapsed share earned", "never more than is held",
        "nothing earned since", "before the part started"])
def test_a_passed_stop_reverses_what_was_earned_beyond_a_stop_at_its_time(
    at: int, rule: str, earned: int, held: int, amount: int,
) -> None:
    assert stop_reversal_amount(_snapshot(earned=earned, held=held), 0, at, rule) == amount


def test_a_part_that_never_started_reverses_nothing() -> None:
    snapshot = _snapshot(earned=0, held=0, started=None)
    assert stop_reversal_amount(snapshot, 0, START, "returned") == 0


def _reversal(amount: int, request_id: str) -> dict:
    return {"account": "authority", "requestId": request_id,
            "event": {"kind": "reverse", "part": 0, "amount": str(amount)}}


def test_earlier_reversals_of_the_part_are_netted_but_a_penaltys() -> None:
    # Earned 300 and held 220 after an earlier case's stop reversal of 50 and its
    # penalty of 30: a stop in the second hour, returning it, keeps the first
    # hour's 100 and owes the other 200 less the 50 already returned; the
    # penalty was no refund of earnings.
    snapshot = _snapshot(earned=300, held=220)
    snapshot["events"] = [
        _reversal(50, "mediation:case-1:1:effect:1:reverse"),
        _reversal(30, "mediation:case-1:1:effect:2:part:0"),
    ]
    assert stop_reversal_amount(snapshot, 0, START + HOUR + 60, "returned") == 150


def test_an_earlier_reverse_effect_is_netted_and_another_parts_is_not() -> None:
    snapshot = _snapshot(earned=200, held=200)
    other = _reversal(70, "mediation:case-1:1:effect:1")
    other["event"]["part"] = 1
    snapshot["events"] = [_reversal(40, "mediation:case-1:1:effect:1"), other]
    assert stop_reversal_amount(snapshot, 0, START + HOUR // 2, "returned") == 160


#: The dispute authority's published traces of a payee's revision ruled after an
#: earlier ruling stopped the part.
REVISION_TRACES = [trace for trace in vectors()["ruling_traces"]
                   if trace["name"].startswith("payee-revision-")]


@pytest.mark.parametrize("trace", REVISION_TRACES, ids=lambda trace: trace["name"])
def test_a_revisions_stop_reverses_what_the_published_trace_reverses(trace: dict) -> None:
    # The revision is the later filed case; its stop is answered with the stop the
    # part holds, and the snapshot after it, with the earlier case's reversals and
    # penalty on it, is what the double derives the stop's reversal from.
    filed = [record["entry"] for record in trace["records"] if record["entry"]["kind"] == "filed"]
    revision = filed[-1]["case_ref"]
    closed = next(record["entry"] for record in trace["records"]
                  if record["entry"]["kind"] == "closed"
                  and record["entry"]["case_ref"] == revision)
    stop = next(item["effect"] for item in closed["outcome"] if item["effect"]["kind"] == "stop")
    calls = trace["payments_calls"]
    index = next(position for position, call in enumerate(calls)
                 if call["operation"] == "event" and call["event"]["kind"] == "stop"
                 and call["event"]["payload"]["case_ref"] == revision)
    reversal = next(call for call in calls[index + 1:]
                    if call["operation"] == "event"
                    and call["idempotency_key"].endswith(":reverse"))
    snapshot = calls[index]["snapshot"]["snapshot"]
    assert stop_reversal_amount(snapshot, stop["part"], stop["at"], stop["partialPeriod"]) == int(
        reversal["event"]["amount"])
