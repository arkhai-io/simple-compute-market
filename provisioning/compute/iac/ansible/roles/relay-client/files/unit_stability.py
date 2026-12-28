"""Read a systemd unit until it has stayed up for a threshold, or a bound passes.

Usage: unit_stability.py UNIT STABLE_SECONDS BOUND_SECONDS

Prints one JSON object: systemd's fields at the last read, the invocation and
restart count at the first, how long the unit had been up at the last read, and
whether it is stable. It only runs `systemctl show`, so it changes no unit,
journal or log.

A unit is stable when it is active and running, has been up at least the
threshold by the monotonic clock, and kept one invocation and restart count from
the first read to the last. `Type=simple` units with `Restart=always` report a
start that exec never completed, and between restarts a crash-looping unit is
briefly active, so a single `is-active` proves nothing. A unit already up past
the threshold is read twice with no wait; one up for less is read again once it
would have been up long enough. An invocation or restart count that changed
ends the read at once: the unit restarted while it was being read.
"""

import json
import subprocess
import sys
import time

FIELDS = (
    "ActiveState", "SubState", "InvocationID", "NRestarts",
    "ActiveEnterTimestampMonotonic", "Result", "ExecMainStatus",
)
SECOND = 1_000_000


class Unanswered(SystemExit):
    """A `systemctl show` that did not answer within the time it was given."""


def read(unit, timeout=None):
    """The monotonic clock in microseconds, then the unit's fields.

    The clock is read first, so the time the unit has been up is never
    overstated. A read that does not answer within ``timeout`` seconds, or that
    omits the invocation or the restart count, ends the run: a unit that cannot
    be read is never reported stable.
    """
    now = time.monotonic_ns() // 1000
    try:
        shown = subprocess.run(
            ["systemctl", "show", unit, "--property=" + ",".join(FIELDS)],
            capture_output=True, text=True, check=False, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise Unanswered(f"systemctl show {unit} did not answer within {timeout:g} s")
    if shown.returncode != 0:
        raise SystemExit(f"systemctl show {unit} failed: {shown.stderr.strip()}")
    values = dict(line.split("=", 1) for line in shown.stdout.splitlines() if "=" in line)
    missing = [field for field in ("InvocationID", "NRestarts") if field not in values]
    if missing:
        raise SystemExit(f"systemctl show {unit} did not report {', '.join(missing)}")
    return now, {field: values.get(field, "") for field in FIELDS}


def up_for(now, fields):
    """Microseconds the unit has been active and running, or None if it is not."""
    if (fields["ActiveState"], fields["SubState"]) != ("active", "running"):
        return None
    try:
        entered = int(fields["ActiveEnterTimestampMonotonic"])
    except ValueError:
        return None
    return max(0, now - entered) if entered > 0 else None


def same_run(first, last):
    return (first["InvocationID"], first["NRestarts"]) == (last["InvocationID"], last["NRestarts"])


def monotonic():
    return time.monotonic_ns() // 1000


def verdict(unit, stable_seconds, bound_seconds, read=read, sleep=time.sleep, clock=monotonic):
    """Read ``unit`` through ``read`` until a verdict, sleeping through ``sleep``.

    ``bound_seconds`` is the whole wait: each read is given only the time left
    before the deadline, and none starts after it. The first two reads are what a
    verdict rests on, so a deadline that passes before the second ends the run.
    A later read begun in the deadline's last second and cut off by it ends the
    wait with what was last read, which was not stable.
    """
    stable = int(stable_seconds) * SECOND
    deadline = clock() + int(bound_seconds) * SECOND

    def bounded_read():
        left = deadline - clock()
        if left <= 0:
            raise SystemExit(f"{unit} could not be read within {bound_seconds} s")
        return read(unit, timeout=left / SECOND)

    _, first = bounded_read()

    def later_read():
        # A failure after the first read still reports what systemd answered.
        try:
            return bounded_read()
        except SystemExit as failure:
            seen = " ".join(f"{key}={first[key]}" for key in
                            ("ActiveState", "SubState", "NRestarts", "Result", "ExecMainStatus"))
            raise type(failure)(f"{failure}; at the first read: {seen}")

    now, last = later_read()
    while True:
        up = up_for(now, last)
        remaining = deadline - clock()
        if not same_run(first, last) or (up is not None and up >= stable) or remaining <= 0:
            break
        wait = stable - up if up is not None else SECOND
        sleep(min(wait, SECOND, remaining) / SECOND)
        left = deadline - clock()
        if left <= 0:
            break
        try:
            now, last = later_read()
        except Unanswered:
            if left >= SECOND:
                raise
            break
    return {
        **last,
        "FirstInvocationID": first["InvocationID"],
        "FirstNRestarts": first["NRestarts"],
        "UpSeconds": None if up is None else up // SECOND,
        "stable": up is not None and up >= stable and same_run(first, last) and last["InvocationID"] != "",
    }


if __name__ == "__main__":
    unit, stable_seconds, bound_seconds = sys.argv[1:]
    print(json.dumps(verdict(unit, stable_seconds, bound_seconds)))
