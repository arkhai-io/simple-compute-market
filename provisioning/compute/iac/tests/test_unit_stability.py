"""Unit tests of the stability read's decision, through its injected read and sleep.

The read answers as `systemctl show` does for a unit at each moment of a
scripted clock, and the sleep advances that clock, so no test waits. The
invocation IDs are synthetic.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "ansible/roles/relay-client/files/unit_stability.py"
spec = importlib.util.spec_from_file_location("unit_stability", MODULE)
unit_stability = importlib.util.module_from_spec(spec)
spec.loader.exec_module(unit_stability)

SECOND = 1_000_000
BOOTED = 500 * SECOND


def running(invocation="a" * 32, restarts=2, entered=BOOTED - 100 * SECOND):
    return {"ActiveState": "active", "SubState": "running", "InvocationID": invocation,
            "NRestarts": str(restarts), "ActiveEnterTimestampMonotonic": str(entered),
            "Result": "success", "ExecMainStatus": "0"}


class Unit:
    """A unit whose state at each read is ``states(clock, reads)``."""

    def __init__(self, states):
        self.states = states
        self.clock = BOOTED
        self.reads = 0
        self.slept = []
        #: How long each read takes to answer, and the timeout each was given.
        self.read_takes = 0
        self.timeouts = []

    def read(self, name, timeout):
        assert name == "frpc-buyers"
        state = self.states(self.clock, self.reads)
        self.reads += 1
        self.timeouts.append(timeout)
        answered = self.clock
        self.clock += self.read_takes
        return answered, state

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.clock += int(seconds * SECOND)

    def verdict(self, stable=15, bound=60):
        return unit_stability.verdict("frpc-buyers", str(stable), str(bound), read=self.read, sleep=self.sleep,
                                      clock=lambda: self.clock)


def test_a_unit_up_past_the_threshold_is_read_twice_with_no_wait():
    unit = Unit(lambda clock, reads: running())
    result = unit.verdict()
    assert result["stable"] is True
    assert (unit.reads, unit.slept) == (2, [])
    assert result["UpSeconds"] == 100


def test_a_unit_just_started_is_read_again_once_it_has_been_up_the_threshold():
    unit = Unit(lambda clock, reads: running(entered=BOOTED))
    result = unit.verdict(stable=3)
    assert result["stable"] is True
    assert unit.slept == [1.0, 1.0, 1.0]
    assert result["UpSeconds"] == 3


def test_a_restart_between_reads_ends_the_read_at_once():
    unit = Unit(lambda clock, reads: running() if reads == 0 else running("b" * 32, 3, clock))
    result = unit.verdict()
    assert result["stable"] is False
    assert (unit.reads, unit.slept) == (2, [])
    assert (result["FirstInvocationID"], result["InvocationID"]) == ("a" * 32, "b" * 32)
    assert (result["FirstNRestarts"], result["NRestarts"]) == ("2", "3")


def test_a_unit_that_cannot_start_is_read_until_the_bound():
    failing = {**running(), "ActiveState": "activating", "SubState": "auto-restart",
               "Result": "exit-code", "ExecMainStatus": "203"}
    unit = Unit(lambda clock, reads: failing)
    result = unit.verdict(stable=15, bound=4)
    assert result["stable"] is False
    assert sum(unit.slept) == 4
    assert (result["ExecMainStatus"], result["UpSeconds"]) == ("203", None)


def test_a_unit_up_for_less_than_the_threshold_when_the_bound_passes_is_not_stable():
    unit = Unit(lambda clock, reads: running(entered=BOOTED))
    result = unit.verdict(stable=15, bound=2)
    assert result["stable"] is False
    # No read starts once the bound has passed, so the last one is at one second.
    assert result["UpSeconds"] == 1


def test_a_unit_with_no_invocation_or_entry_time_is_not_stable():
    for state in (running(invocation=""), running(entered=0), {**running(), "ActiveEnterTimestampMonotonic": ""}):
        unit = Unit(lambda clock, reads, state=state: state)
        assert unit.verdict(stable=1, bound=1)["stable"] is False


def test_a_read_near_the_deadline_is_given_only_the_time_left():
    unit = Unit(lambda clock, reads: running(entered=clock))
    unit.read_takes = SECOND * 7 // 4
    result = unit.verdict(stable=15, bound=5)
    assert result["stable"] is False
    # 5 s, then what is left after each read and sleep, fractions kept.
    assert unit.timeouts == [5.0, 3.25, 0.5]


@pytest.mark.parametrize("answered", [True, False])
def test_a_read_cut_off_by_the_deadline_keeps_the_last_verdict(answered):
    """In the last second the cut-off read is dropped; with more time left, a
    read that does not answer ends the run."""
    bound = 3 if answered else 30
    hung_from = 3 if answered else 2
    unit = Unit(lambda clock, reads: running(entered=BOOTED))
    unit.read_takes = SECOND // 4
    answering = unit.read

    def read(name, timeout):
        if unit.reads >= hung_from:
            raise unit_stability.Unanswered("did not answer")
        return answering(name, timeout)

    unit.read = read
    if answered:
        result = unit.verdict(stable=15, bound=bound)
        assert (result["stable"], result["ActiveState"]) == (False, "active")
    else:
        with pytest.raises(unit_stability.Unanswered):
            unit.verdict(stable=15, bound=bound)


FIRST_READ = "at the first read: ActiveState=active SubState=running NRestarts=2 Result=success ExecMainStatus=0"


def test_a_second_read_that_does_not_answer_reports_the_first():
    unit = Unit(lambda clock, reads: running())
    answering = unit.read

    def read(name, timeout):
        if unit.reads:
            raise unit_stability.Unanswered("did not answer")
        return answering(name, timeout)

    unit.read = read
    with pytest.raises(unit_stability.Unanswered, match=FIRST_READ):
        unit.verdict()


def test_a_read_that_fails_while_waiting_reports_the_first():
    unit = Unit(lambda clock, reads: running(entered=BOOTED))
    answering = unit.read

    def read(name, timeout):
        if unit.reads >= 2:
            raise SystemExit("systemctl show frpc-buyers failed")
        return answering(name, timeout)

    unit.read = read
    with pytest.raises(SystemExit, match="failed; " + FIRST_READ):
        unit.verdict()


def test_a_deadline_passed_before_the_second_read_reports_the_first():
    unit = Unit(lambda clock, reads: running())
    unit.read_takes = 3 * SECOND
    with pytest.raises(SystemExit, match=FIRST_READ):
        unit.verdict(bound=2)


def test_no_read_starts_after_the_deadline():
    unit = Unit(lambda clock, reads: running(entered=clock))
    unit.read_takes = 3 * SECOND
    with pytest.raises(SystemExit, match="could not be read within 2 s"):
        unit.verdict(bound=2)
    assert unit.reads == 1


def shown(stdout, returncode=0):
    def run(argv, **kwargs):
        run.kwargs = kwargs
        return subprocess.CompletedProcess(argv, returncode, stdout, "")
    return run


def test_a_systemctl_read_that_does_not_answer_ends_the_run(monkeypatch):
    def hang(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

    monkeypatch.setattr(unit_stability.subprocess, "run", hang)
    with pytest.raises(SystemExit, match="did not answer within 60 s"):
        unit_stability.read("frpc-buyers", timeout=60)


def test_the_systemctl_read_is_given_its_bound(monkeypatch):
    run = shown("ActiveState=active\nInvocationID=\nNRestarts=0\n")
    monkeypatch.setattr(unit_stability.subprocess, "run", run)
    unit_stability.read("frpc-buyers", timeout=60)
    assert run.kwargs["timeout"] == 60


def test_a_read_without_the_restart_count_ends_the_run(monkeypatch):
    monkeypatch.setattr(unit_stability.subprocess, "run", shown("ActiveState=active\nInvocationID=" + "a" * 32 + "\n"))
    with pytest.raises(SystemExit, match="did not report NRestarts"):
        unit_stability.read("frpc-buyers", timeout=60)


def test_a_read_without_the_invocation_ends_the_run(monkeypatch):
    monkeypatch.setattr(unit_stability.subprocess, "run", shown("ActiveState=active\nNRestarts=1\n"))
    with pytest.raises(SystemExit, match="did not report InvocationID"):
        unit_stability.read("frpc-buyers", timeout=60)
