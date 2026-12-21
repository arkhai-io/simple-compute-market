"""The write-ahead state record and the custody of the client key and device code,
on real files: atomic owner-only writes, one operation at a time, the record's
phases holding what they need, and the kept secrets created exclusively and
deleted at the end."""

from __future__ import annotations

import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from core_storefront.connection.custody import (
    CustodyError,
    client_key_reference,
    client_key_signer,
    create_client_key,
    device_code_reference,
    discard_custody,
    keep_device_code,
    load_device_code,
)
from core_storefront.connection.state import (
    ConnectionState,
    OverlayWritten,
    StateRecordError,
    create_state_record,
    read_state_record,
    remove_state_record,
    state_record_path,
    write_state_record,
)

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
DIGEST = "a" * 64
SENTINEL = "dc_sentinel_never_printed"


@pytest.fixture
def overlay(tmp_path: Path) -> Path:
    directory = tmp_path / "secrets"
    directory.mkdir(mode=0o700)
    return directory / "storefront.secrets.toml"


def _starting() -> ConnectionState:
    return ConnectionState(
        service_origin="https://connect.example.test",
        environment="prod",
        case="paid",
        registries=("arkhai",),
        phase="starting",
    )


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_the_record_is_beside_the_overlay_owner_only_and_reads_back(overlay) -> None:
    path = state_record_path(overlay)
    state = _starting().sending(
        operation="start", request_id="req_1", body='{"case":"paid"}', now=NOW
    )

    create_state_record(path, state)

    assert path == overlay.with_name("storefront.secrets.toml.connection.json")
    assert _mode(path) == 0o600
    assert read_state_record(path) == state
    assert sorted(entry.name for entry in path.parent.iterdir()) == [path.name]


def test_a_second_operation_is_refused_while_a_record_exists(overlay) -> None:
    path = state_record_path(overlay)
    create_state_record(path, _starting())
    before = path.read_bytes()

    with pytest.raises(StateRecordError) as refused:
        create_state_record(path, _starting().advanced("started", connection="sc_other"))

    assert str(path) in str(refused.value)
    assert path.read_bytes() == before
    assert sorted(entry.name for entry in path.parent.iterdir()) == [path.name]


def test_each_write_replaces_the_record_atomically_and_owner_only(overlay) -> None:
    path = state_record_path(overlay)
    create_state_record(path, _starting())
    started = _starting().advanced("started", connection="sc_1")

    write_state_record(path, started)

    assert read_state_record(path) == started
    assert _mode(path) == 0o600
    assert sorted(entry.name for entry in path.parent.iterdir()) == [path.name]


def test_no_record_reads_as_none_and_a_malformed_one_is_refused_without_its_content(
    overlay,
) -> None:
    path = state_record_path(overlay)
    assert read_state_record(path) is None

    path.write_text(f'{{"phase": "{SENTINEL}"}}', encoding="utf-8")
    with pytest.raises(StateRecordError) as refused:
        read_state_record(path)

    assert str(path) in str(refused.value) and SENTINEL not in str(refused.value)
    remove_state_record(path)
    assert not path.exists()


def test_a_request_is_written_ahead_and_cleared_once_its_reply_is_handled() -> None:
    started = _starting().advanced("started", connection="sc_1")

    redeeming = started.sending(
        operation="token", request_id="req_2", body="{}", now=NOW, phase="redeeming"
    )
    installed = redeeming.with_installation(
        OverlayWritten(written_sha256=DIGEST, created=False, backup="/x.bak")
    )

    assert redeeming.phase == "redeeming" and redeeming.request is not None
    assert redeeming.request.request_id == "req_2" and redeeming.request.written_at == NOW
    assert installed.phase == "installed" and installed.request is None
    # The window opens when the issuing request was written, before any issue.
    assert installed.issued_at == NOW
    assert installed.overlay == OverlayWritten(written_sha256=DIGEST, created=False, backup="/x.bak")
    assert installed.case == "paid"


@pytest.mark.parametrize("phase", ["redeeming", "acknowledging", "disconnecting"])
def test_a_phase_opened_by_a_request_needs_it(phase) -> None:
    with pytest.raises(ValidationError):
        _starting().advanced(phase, connection="sc_1")


def test_installed_needs_its_issue_instant_and_overlay_write() -> None:
    with pytest.raises(ValidationError):
        _starting().advanced("installed", connection="sc_1")


def test_the_record_takes_no_field_it_does_not_define() -> None:
    with pytest.raises(ValidationError):
        ConnectionState.model_validate({**_starting().model_dump(), "api_key": SENTINEL})


def test_the_client_key_is_generated_exclusively_owner_only_beside_the_overlay(overlay) -> None:
    principal = create_client_key(overlay)

    key = Path(client_key_reference(overlay).locator)
    assert key == overlay.with_name("storefront.secrets.toml.connection-client-key")
    assert _mode(key) == 0o600
    assert principal == client_key_signer(overlay).identity
    secret = key.read_bytes()
    with pytest.raises(CustodyError) as refused:
        create_client_key(overlay)
    assert key.read_bytes() == secret
    assert secret.decode().strip() not in str(refused.value)


def test_the_device_code_is_kept_exclusively_owner_only_and_both_deleted_at_the_end(
    overlay,
) -> None:
    create_client_key(overlay)
    keep_device_code(overlay, SENTINEL)

    code = Path(device_code_reference(overlay).locator)
    assert code == overlay.with_name("storefront.secrets.toml.connection-device-code")
    assert _mode(code) == 0o600
    assert load_device_code(overlay) == SENTINEL
    with pytest.raises(CustodyError) as refused:
        keep_device_code(overlay, "dc_other")
    assert SENTINEL not in str(refused.value)
    assert load_device_code(overlay) == SENTINEL

    discard_custody(overlay)

    assert list(overlay.parent.iterdir()) == []
    discard_custody(overlay)


def test_a_record_written_later_is_judged_on_the_instant_it_was_written() -> None:
    later = NOW + timedelta(hours=3)
    state = _starting().advanced("started", connection="sc_1").sending(
        operation="token", request_id="req_3", body="{}", now=later, phase="redeeming"
    )

    assert state.request is not None and state.request.written_at == later
