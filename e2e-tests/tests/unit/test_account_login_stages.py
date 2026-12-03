"""The shared account stages use the issuer's recorded time and redact session tokens."""

from __future__ import annotations

import hashlib
import logging

import pytest

from tests.e2e.roles.helpers.account_login_stages import grace_end, log_refresh_token


@pytest.mark.parametrize(("issued_at", "grace", "expected"), [
    (1_800_000_000, 0, 1_800_000_001),
    (1_800_000_000, 10, 1_800_000_011),
])
def test_the_reuse_probe_targets_the_first_second_past_grace(
    issued_at: int, grace: int, expected: int,
) -> None:
    assert grace_end(issued_at, grace) == expected


def test_account_stage_logs_only_the_fingerprint_of_the_token(caplog) -> None:
    token = "synthetic-refresh-token-for-this-unit-test"
    caplog.set_level(logging.INFO)
    log_refresh_token("rotating refresh", token)
    expected = hashlib.sha256(token.encode()).hexdigest()[:16]
    assert f"rotating refresh refresh token fingerprint {expected}" in caplog.text
    assert token not in caplog.text
