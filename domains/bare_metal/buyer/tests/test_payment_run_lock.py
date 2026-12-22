"""The bare-metal buyer approves a payment only while it holds the run."""

from __future__ import annotations

import base64
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
import typer
from arkhai_bare_metal_buyer.settlement_stages import PaymentStage
from core_buyer.run_log import RunLog, exclusive_run, read_run
from market_identity import Ed25519Signer

SIGNER = Ed25519Signer(bytes([3]) * 32)


class _Approving(Exception):
    """Raised by the approval, where the stage's own sending would begin."""


def test_a_held_run_is_not_approved_on_until_it_is_released(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    approvals: list[bytes] = []

    def approve(agreement_bytes, settlement_data, **_kwargs):
        approvals.append(agreement_bytes)
        raise _Approving

    run_log = RunLog.start(profile_id=uuid.uuid4(), principal=SIGNER.identity)
    outcome = SimpleNamespace(
        agreement=object(), agreement_bytes=base64.b64encode(b"agreement").decode(),
        settlement_data={}, negotiation_id="negotiation-1",
    )

    def settle() -> None:
        PaymentStage().settle(
            outcome=outcome, approval=SimpleNamespace(approve=approve),
            seller_url="http://seller.invalid", signer=SIGNER, publishers=None,
            config=None, timeout=60, run_log=run_log,
        )

    with exclusive_run(run_log.run_id):
        with pytest.raises(typer.BadParameter, match="is in use by another command"):
            settle()

    assert approvals == []
    assert [event["event"] for event in read_run(run_log.run_id, signer=SIGNER)] == ["run_started"]

    with pytest.raises(_Approving):
        settle()

    assert approvals == [b"agreement"]
