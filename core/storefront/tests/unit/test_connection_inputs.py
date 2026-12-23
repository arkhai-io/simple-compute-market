"""A connection command's explicit inputs, checked before it starts, on real files:
each refusal names its problem, all are named at once, and none changes anything."""

from __future__ import annotations

import os
import stat
from datetime import UTC, datetime
from pathlib import Path

import pytest

from core_storefront.connection.custody import (
    CustodyError,
    client_key_reference,
    create_client_key,
)
from core_storefront.connection.inputs import (
    ConnectionInputError,
    check_connection_inputs,
    check_layer_files,
    configured_path_settings,
)
from core_storefront.connection.state import (
    ConnectionState,
    OverlayWritten,
    create_state_record,
    state_record_path,
)


#: A test that relies on a file's mode refusing an access the superuser always has.
ROOT_READS_ANYTHING = pytest.mark.skipif(
    os.geteuid() == 0, reason="root reads and writes a file whatever its mode"
)


def _directory_state(directory: Path) -> dict[str, tuple[int, bytes | None]]:
    state: dict[str, tuple[int, bytes | None]] = {}
    for entry in sorted(directory.rglob("*")):
        status = entry.lstat()
        content = entry.read_bytes() if entry.is_file() and os.access(entry, os.R_OK) else None
        state[str(entry.relative_to(directory))] = (stat.S_IMODE(status.st_mode), content)
    return state


@pytest.fixture
def files(tmp_path: Path) -> dict[str, Path]:
    secrets = tmp_path / "secrets"
    secrets.mkdir(mode=0o700)
    config = tmp_path / "storefront.toml"
    config.write_text('[Identity]\ncredential_file = "/run/operator/storefront.key"\n', encoding="utf-8")
    credential = tmp_path / "storefront.key"
    credential.write_text("not a real key\n", encoding="utf-8")
    credential.chmod(0o600)
    overlay = secrets / "storefront.secrets.toml"
    overlay.write_text("# operator's overlay\n", encoding="utf-8")
    overlay.chmod(0o600)
    bundle = tmp_path / "ca.pem"
    bundle.write_text("bundle\n", encoding="utf-8")
    return {"config": config, "credential": credential, "overlay": overlay, "bundle": bundle}


def _check(files: dict[str, Path], **overrides):
    arguments = {
        "config": files["config"],
        "secrets_file": files["overlay"],
        "credential": files["credential"],
        "path_settings": (("Settlement.arkhai_payments.ca_bundle_path", files["bundle"]),),
    }
    arguments.update(overrides)
    return check_connection_inputs(**arguments)


def test_readable_inputs_are_returned_with_the_public_configuration(files) -> None:
    inputs = _check(files)

    assert inputs.config == files["config"]
    assert inputs.secrets_file == files["overlay"]
    assert inputs.public == {"Identity": {"credential_file": "/run/operator/storefront.key"}}


def test_a_rendered_json_configuration_is_read_as_json(files, tmp_path) -> None:
    rendered = tmp_path / "storefront.json"
    rendered.write_text('{"StorefrontConnection": {"environment": "prod"}}', encoding="utf-8")

    inputs = _check(files, config=rendered)

    assert inputs.public == {"StorefrontConnection": {"environment": "prod"}}


def test_a_missing_overlay_in_a_writable_directory_is_accepted(files, tmp_path) -> None:
    before = _directory_state(tmp_path)

    _check(files, secrets_file=files["overlay"].with_name("new.secrets.toml"))

    assert _directory_state(tmp_path) == before


def _refused(files, tmp_path, **overrides) -> str:
    before = _directory_state(tmp_path)
    with pytest.raises(ConnectionInputError) as refused:
        _check(files, **overrides)
    assert _directory_state(tmp_path) == before
    return str(refused.value)


@ROOT_READS_ANYTHING
def test_an_unreadable_configuration_is_refused_naming_it(files, tmp_path) -> None:
    files["config"].chmod(0o000)
    try:
        message = _refused(files, tmp_path)
    finally:
        files["config"].chmod(0o600)

    assert f"the configuration {files['config']} is not a readable file" in message


def test_a_missing_configuration_is_refused_naming_it(files, tmp_path) -> None:
    missing = tmp_path / "absent.toml"

    message = _refused(files, tmp_path, config=missing)

    assert f"the configuration {missing} is not a readable file" in message


def test_a_configuration_that_does_not_parse_is_refused_without_its_text(files, tmp_path) -> None:
    files["config"].write_text('api_key = "sk_sentinel_never_printed', encoding="utf-8")

    message = _refused(files, tmp_path)

    assert f"the configuration {files['config']} cannot be parsed as TOML" in message
    assert "sk_sentinel_never_printed" not in message


@ROOT_READS_ANYTHING
def test_a_read_only_overlay_is_refused_naming_it(files, tmp_path) -> None:
    files["overlay"].chmod(0o400)

    message = _refused(files, tmp_path)

    assert f"the secret overlay {files['overlay']} is not readable and writable" in message


@ROOT_READS_ANYTHING
def test_a_symlinked_overlay_is_refused_naming_it(files, tmp_path) -> None:
    target = files["overlay"].with_name("elsewhere.toml")
    files["overlay"].rename(target)
    files["overlay"].symlink_to(target)

    message = _refused(files, tmp_path)

    assert f"the secret overlay {files['overlay']} is not a regular file" in message


@ROOT_READS_ANYTHING
def test_an_overlay_directory_that_cannot_be_written_is_refused(files, tmp_path) -> None:
    directory = files["overlay"].parent
    directory.chmod(0o500)
    try:
        message = _refused(files, tmp_path, secrets_file=directory / "new.secrets.toml")
    finally:
        directory.chmod(0o700)

    assert f"the secret overlay's directory {directory} is not writable" in message


def test_an_overlay_in_a_missing_directory_is_refused(files, tmp_path) -> None:
    missing = tmp_path / "absent" / "storefront.secrets.toml"

    message = _refused(files, tmp_path, secrets_file=missing)

    assert f"the secret overlay's directory {missing.parent} does not exist" in message


@ROOT_READS_ANYTHING
def test_an_unreadable_credential_is_refused_naming_it(files, tmp_path) -> None:
    files["credential"].chmod(0o000)
    try:
        message = _refused(files, tmp_path)
    finally:
        files["credential"].chmod(0o600)

    assert f"the storefront's credential {files['credential']} is not a readable file" in message


def test_a_path_setting_naming_a_container_path_is_refused_naming_setting_and_path(
    files, tmp_path
) -> None:
    container_path = tmp_path / "etc" / "arkhai" / "ca.pem"

    message = _refused(
        files,
        tmp_path,
        path_settings=(("Settlement.arkhai_payments.ca_bundle_path", container_path),),
    )

    assert (
        f"Settlement.arkhai_payments.ca_bundle_path names {container_path}, "
        "which is not a readable file here"
    ) in message


@ROOT_READS_ANYTHING
def test_every_problem_is_named_at_once(files, tmp_path) -> None:
    files["overlay"].chmod(0o400)
    missing_config = tmp_path / "absent.toml"
    missing_bundle = tmp_path / "absent.pem"

    with pytest.raises(ConnectionInputError) as refused:
        _check(
            files,
            config=missing_config,
            credential=tmp_path / "absent.key",
            path_settings=(("ca_bundle_path", missing_bundle),),
        )

    assert len(refused.value.problems) == 4


WRITTEN = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def _record(connection: str, backup: Path | None = None) -> ConnectionState:
    state = ConnectionState(
        service_origin="https://connect.example.test",
        environment="prod",
        case="introductions",
        registries=("arkhai",),
        phase="starting",
    ).advanced("started", connection=connection)
    if backup is None:
        return state
    return state.sending(
        operation="token", request_id="req_1", body="{}", now=WRITTEN, phase="redeeming"
    ).installing(
        OverlayWritten(written_sha256="a" * 64, created=False, backup=str(backup))
    )


def test_another_operations_backup_is_refused_before_the_start(files, tmp_path) -> None:
    other = files["overlay"].with_name("storefront.secrets.toml.sc_other.bak")
    other.write_bytes(b"# a copy\n")

    message = _refused(files, tmp_path)

    assert f"its backup {other} remains" in message


def test_another_operations_state_record_is_refused_before_the_start(files, tmp_path) -> None:
    record = state_record_path(files["overlay"])
    create_state_record(record, _record("sc_other"))

    message = _refused(files, tmp_path)

    assert f"another operation's state record {record} exists" in message


def test_a_resumption_is_not_refused_by_its_own_record_and_backup(files, tmp_path) -> None:
    own = files["overlay"].with_name("storefront.secrets.toml.sc_1.bak")
    own.write_bytes(b"# a copy\n")
    resuming = _record("sc_1", backup=own)
    create_state_record(state_record_path(files["overlay"]), resuming)
    before = _directory_state(tmp_path)

    _check(files, resuming=resuming)

    assert _directory_state(tmp_path) == before
    other = files["overlay"].with_name("storefront.secrets.toml.sc_other.bak")
    other.write_bytes(b"# a copy\n")
    assert f"its backup {other} remains" in _refused(files, tmp_path, resuming=resuming)


@pytest.mark.parametrize("mode", [0o700, 0o750, 0o755, 0o770, 0o702, 0o777])
def test_the_overlay_directory_is_held_to_the_rule_the_client_key_is_created_under(
    files, tmp_path, mode
) -> None:
    """The inputs check refuses a directory exactly when the identity kit would
    refuse to create the connection's client key in it."""
    directory = files["overlay"].parent
    directory.chmod(mode)
    try:
        try:
            create_client_key(files["overlay"])
        except CustodyError:
            key_refused = True
        else:
            key_refused = False
            client_key_path = Path(client_key_reference(files["overlay"]).locator)
            client_key_path.unlink()

        if key_refused:
            assert str(directory) in _refused(files, tmp_path)
        else:
            _check(files)
        assert key_refused == bool(mode & 0o022)
    finally:
        directory.chmod(0o700)


@pytest.mark.parametrize("link", ["same path", "symlink", "hard link"])
def test_a_configuration_that_is_the_overlay_is_refused_naming_both(files, tmp_path, link) -> None:
    config = files["overlay"]
    if link != "same path":
        config = tmp_path / "linked.toml"
        if link == "symlink":
            config.symlink_to(files["overlay"])
        else:
            config.hardlink_to(files["overlay"])

    message = _refused(files, tmp_path, config=config)

    assert str(config) in message and str(files["overlay"]) in message
    assert "are one file" in message


@pytest.mark.parametrize("name", ["storefront.conf", "storefront", "storefront.yaml", "storefront.JSON"])
def test_a_configuration_the_loader_would_pass_over_is_refused(files, tmp_path, name) -> None:
    config = tmp_path / name
    config.write_text(files["config"].read_text(encoding="utf-8"), encoding="utf-8")

    assert "must be named .toml or .json" in _refused(files, tmp_path, config=config)


def test_an_overlay_the_loader_would_pass_over_is_refused(files, tmp_path) -> None:
    overlay = files["overlay"].with_name("overlay.txt")
    overlay.write_text("", encoding="utf-8")
    overlay.chmod(0o600)

    assert "must be named .toml" in _refused(files, tmp_path, secrets_file=overlay)


def test_an_overlay_that_does_not_parse_is_refused_without_its_text(files, tmp_path) -> None:
    files["overlay"].write_text('api_key = "sk_canary\n', encoding="utf-8")

    message = _refused(files, tmp_path)

    assert "cannot be parsed as TOML" in message and "sk_canary" not in message


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads and writes a file whatever its mode")
def test_a_reading_command_accepts_an_overlay_it_could_not_write(files, tmp_path) -> None:
    """A command that writes nothing asks only to read: a read-only overlay in a
    read-only directory, beside another operation's record and backup."""
    directory = files["overlay"].parent
    (directory / f"{files['overlay'].name}.sc_other.bak").write_text("", encoding="utf-8")
    state_record_path(files["overlay"]).write_text("{}", encoding="utf-8")
    files["overlay"].chmod(0o400)
    directory.chmod(0o500)
    try:
        before = _directory_state(tmp_path)
        _check(files, read_only=True)
        check_layer_files(config=files["config"], secrets_file=files["overlay"])
        assert _directory_state(tmp_path) == before
    finally:
        directory.chmod(0o700)


def test_a_reading_command_refuses_a_missing_overlay(files, tmp_path) -> None:
    missing = files["overlay"].with_name("new.secrets.toml")

    message = _refused(files, tmp_path, secrets_file=missing, read_only=True)

    assert str(missing) in message
    with pytest.raises(ConnectionInputError):
        check_layer_files(config=files["config"], secrets_file=missing)


def test_no_credential_named_anywhere_is_refused(files, tmp_path) -> None:
    message = _refused(files, tmp_path, credential=None, read_only=True)

    assert "--credential-file" in message


def test_path_settings_are_found_by_pattern_in_any_case() -> None:
    settings = {
        "SETTLEMENT": {
            "books": {"anvil": "/books/anvil.json", "unset": ""},
            "service": {"ca_bundle_path": "/ca/service.pem"},
        },
        "CREDENTIALS": [{"origin": "a"}, {"origin": "b", "ca_bundle_path": "/ca/b.pem"}],
    }

    assert configured_path_settings(
        settings,
        ("Settlement.books.*", "Settlement.service.ca_bundle_path", "Credentials.*.ca_bundle_path"),
    ) == [
        ("Settlement.books.anvil", "/books/anvil.json"),
        ("Settlement.service.ca_bundle_path", "/ca/service.pem"),
        ("Credentials[1].ca_bundle_path", "/ca/b.pem"),
    ]
    assert configured_path_settings({}, ("Settlement.books.*",)) == []


@pytest.mark.parametrize("named", ["config", "overlay"])
def test_a_local_sibling_the_loader_would_read_over_a_named_file_is_refused(
    files, tmp_path, named
) -> None:
    path = files[named]
    sibling = path.with_name(f"{path.stem}.local{path.suffix}")
    sibling.write_text("", encoding="utf-8")

    assert str(sibling) in _refused(files, tmp_path)


def test_a_path_the_loader_would_read_as_a_pattern_is_refused(files, tmp_path) -> None:
    directory = tmp_path / "a[1]"
    directory.mkdir()
    config = directory / "storefront.toml"
    config.write_text(files["config"].read_text(encoding="utf-8"), encoding="utf-8")

    assert "pattern" in _refused(files, tmp_path, config=config)


@pytest.mark.parametrize(
    "value", [{"api_key": "CANARY"}, ["CANARY"], 0, False, {}],
    ids=["table", "list", "number", "boolean", "empty-table"],
)
def test_a_path_setting_that_is_not_text_is_refused_by_name_without_its_value(value) -> None:
    with pytest.raises(ConnectionInputError) as refused:
        configured_path_settings(
            {"Settlement": {"service": {"ca_bundle_path": value}}},
            ("Settlement.service.ca_bundle_path",),
        )

    assert "Settlement.service.ca_bundle_path" in str(refused.value)
    assert "CANARY" not in str(refused.value)
