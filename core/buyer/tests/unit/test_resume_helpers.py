"""A run's recorded settlement request, as ``load_deal_context`` reads it back."""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
import typer
from core_buyer.deal_helpers import (
    SETTLEMENT_REQUEST_PREPARED,
    hold_run,
    load_deal_context,
    require_settlement_request,
)
from core_buyer.run_log import RunLog, runs_dir
from market_identity import Ed25519Signer, TrustedIdentitySet

_BUYER = Ed25519Signer(b"\x31" * 32)
_PUBLISHER = Ed25519Signer(b"\x32" * 32)
# Opaque to core: whatever the mechanism recorded, nested values included.
_REQUEST = {"key": "op-1", "body": "opaque", "nested": {"values": [1, None, True]}}


@pytest.fixture(autouse=True)
def _state_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    runs_dir().mkdir(parents=True)


def _accepted_run(negotiation_id: str = "neg-1") -> RunLog:
    log = RunLog.start(
        profile_id=uuid.uuid4(), principal=_BUYER.identity,
        seller_url="http://seller", listing_id="listing-1",
        publisher_principals=TrustedIdentitySet(identities=(_PUBLISHER.identity,)).model_dump(mode="json"),
        publisher_id="publisher-1", source_registry_url="http://registry",
        source_registry_authority="registry", initial_price=10, max_price=12,
    )
    log.event(
        "negotiation_completed", status="agreed", negotiation_id=negotiation_id, agreed_amount=12,
    )
    return log


def _load(log: RunLog):
    return load_deal_context(
        log.run_id, signer=_BUYER,
        refresh_publisher_principals=lambda *_binding: TrustedIdentitySet(
            identities=(_PUBLISHER.identity,)
        ),
    )


def test_a_recorded_request_is_read_back_unchanged():
    log = _accepted_run()
    log.event(SETTLEMENT_REQUEST_PREPARED, negotiation_id="neg-1", settlement_request=_REQUEST)
    # A resumed run records nothing new, but repeating the same record is no conflict.
    log.event(SETTLEMENT_REQUEST_PREPARED, negotiation_id="neg-1", settlement_request=_REQUEST)
    assert _load(log).settlement_request == _REQUEST


def test_a_run_that_recorded_none_has_none():
    assert _load(_accepted_run()).settlement_request is None


def test_a_request_recorded_for_an_earlier_negotiation_is_not_this_deals():
    log = _accepted_run("neg-0")
    log.event(SETTLEMENT_REQUEST_PREPARED, negotiation_id="neg-0", settlement_request=_REQUEST)
    log.event("negotiation_completed", status="agreed", negotiation_id="neg-1", agreed_amount=12)
    assert _load(log).settlement_request is None


def test_two_different_requests_for_one_negotiation_leave_the_deal_loadable_and_a_send_refused():
    log = _accepted_run()
    log.event(SETTLEMENT_REQUEST_PREPARED, negotiation_id="neg-1", settlement_request=_REQUEST)
    log.event(
        SETTLEMENT_REQUEST_PREPARED, negotiation_id="neg-1",
        settlement_request={**_REQUEST, "body": "another"},
    )
    # A command that only reads the deal or ends the run still loads it.
    deal = _load(log)
    assert deal.negotiation_id == "neg-1"
    assert deal.settlement_request is None
    assert "conflicting recorded settlement requests" in deal.settlement_request_fault
    with pytest.raises(typer.BadParameter, match="conflicting recorded settlement requests"):
        require_settlement_request(deal)


@pytest.mark.parametrize(
    "fields",
    [{"settlement_request": _REQUEST}, {"negotiation_id": "neg-1", "settlement_request": "x"}],
    ids=["no-negotiation", "not-a-mapping"],
)
def test_a_malformed_record_leaves_the_deal_loadable_and_a_send_refused(fields):
    log = _accepted_run()
    log.event(SETTLEMENT_REQUEST_PREPARED, **fields)
    deal = _load(log)
    assert deal.negotiation_id == "neg-1"
    with pytest.raises(typer.BadParameter, match="malformed recorded settlement request"):
        require_settlement_request(deal)


def test_a_run_with_sound_records_passes_the_send_check():
    log = _accepted_run()
    assert require_settlement_request(_load(log)) is None
    log.event(SETTLEMENT_REQUEST_PREPARED, negotiation_id="neg-1", settlement_request=_REQUEST)
    assert require_settlement_request(_load(log)) == _REQUEST


def test_a_run_in_use_is_refused_naming_it_and_free_again_once_released():
    run_id = _accepted_run().run_id
    with hold_run(run_id):
        with pytest.raises(typer.BadParameter, match=f"run {run_id} is in use by another command"):
            with hold_run(run_id):
                raise AssertionError("a second holder got the run")
        # Another run is unaffected, and a run that does not exist is left to its reader.
        with hold_run(_accepted_run().run_id):
            pass
        with hold_run("no-such-run"):
            pass
    with hold_run(run_id):
        pass


def test_a_run_is_held_against_another_process(tmp_path):
    run_id = _accepted_run().run_id
    script = (
        "import sys; from core_buyer.run_log import exclusive_run, RunLogBusy\n"
        "try:\n"
        "    with exclusive_run(sys.argv[1]): print('got')\n"
        "except RunLogBusy as exc: print('busy', exc)\n"
    )
    with hold_run(run_id):
        held = subprocess.run(
            [sys.executable, "-I", "-c", script, run_id], capture_output=True, text=True,
            env={**os.environ, "XDG_STATE_HOME": str(tmp_path)},
        )
    free = subprocess.run(
        [sys.executable, "-I", "-c", script, run_id], capture_output=True, text=True,
        env={**os.environ, "XDG_STATE_HOME": str(tmp_path)},
    )
    assert held.stdout.startswith(f"busy run {run_id} is in use by another command")
    assert free.stdout.strip() == "got"
