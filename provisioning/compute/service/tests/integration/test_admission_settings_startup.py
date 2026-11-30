"""The service refuses to start on an admission setting that is not a positive integer.

The admission core takes its retention and sweep interval when the composition
root builds it, so the refusal is the composition root's own: it is started in
a process of its own, with the value set through the loader's override layer,
and refuses naming the key in full.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    ("variable", "key"),
    [
        (
            "PROVISIONING_AUTHENTICATED_REQUESTS__RECORDED_OUTCOME_RETENTION_SECONDS",
            "authenticated_requests.recorded_outcome_retention_seconds",
        ),
        (
            "PROVISIONING_AUTHENTICATED_REQUESTS__REPLAY_PRUNE_INTERVAL_SECONDS",
            "authenticated_requests.replay_prune_interval_seconds",
        ),
    ],
    ids=["retention", "sweep"],
)
def test_a_service_started_with_a_zero_admission_setting_refuses_naming_it(variable, key):
    started = subprocess.run(
        [sys.executable, "-c", "import compute_provisioning_service.main"],
        env={**os.environ, variable: "0"},
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert started.returncode != 0
    assert f"InvalidSettingError: the provisioning configuration states invalid settings: {key}" in (
        started.stderr
    )
