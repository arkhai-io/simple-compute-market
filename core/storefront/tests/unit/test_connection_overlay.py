"""A connection's values merged into the storefront's secret overlay, on real files:
the first installation, an existing overlay kept byte for byte with its backup,
another operation's backup refusing, a stale original refused, and no secret in
anything the installation says."""

from __future__ import annotations

import hashlib
import stat
import tomllib
from pathlib import Path

import pytest
from market_config import StaleConfigurationError

from connection_layers import install, storefront_resolver, write_defaults
from core_storefront.connection.judgement import ManualValueRefusal
from core_storefront.connection.overlay import (
    OverlayError,
    backup_path,
    merge_connection_values,
    read_overlay,
    write_overlay,
)
from core_storefront.connection.settings import ConnectionValues, DisputeBinding
from core_storefront.connection_config import storefront_connection_config

CONNECTION = "sc_01JF8Q2W7KEXAMPLE"
REGISTRY = "https://registry.example.test"
#: A secret no output, refusal or log line may carry.
SENTINEL = "sk_sentinel_never_printed"
DISPUTE = DisputeBinding(
    interface="arkhai.mediation.v1",
    origin="https://mediation.example.test",
    account="acct_example",
    record_key="record_example",
)


def _values(**overrides) -> ConnectionValues:
    arguments = {
        "connection": CONNECTION,
        "case": "paid",
        "registry_keys": {REGISTRY: f"rk_{SENTINEL}"},
        "payments_key": f"pk_{SENTINEL}",
        "dispute": DISPUTE,
        "dispute_key": f"mk_{SENTINEL}",
    }
    arguments.update(overrides)
    return ConnectionValues(**arguments)


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


@pytest.fixture
def layout(tmp_path: Path) -> dict[str, Path]:
    secrets = tmp_path / "secrets"
    secrets.mkdir(mode=0o700)
    public = tmp_path / "storefront.toml"
    public.write_text('agent_id = "operator"\n', encoding="utf-8")
    return {
        "overlay": secrets / "storefront.secrets.toml",
        "public": public,
        "defaults": write_defaults(tmp_path),
    }


def _install(layout, values: ConnectionValues, **options):
    return install(
        layout["overlay"],
        values,
        public=tomllib.loads(layout["public"].read_text()),
        resolve=storefront_resolver(defaults=layout["defaults"], public=layout["public"]),
        **options,
    )


def test_a_first_installation_creates_the_overlay_owner_only_with_no_backup(layout) -> None:
    overlay = layout["overlay"]
    values = _values()

    written = _install(layout, values)

    assert stat.S_IMODE(overlay.stat().st_mode) == 0o600
    assert written.created is True and written.backup is None
    assert written.written_sha256 == hashlib.sha256(overlay.read_bytes()).hexdigest()
    assert sorted(path.name for path in overlay.parent.iterdir()) == [overlay.name]
    installed = tomllib.loads(overlay.read_text())
    assert installed["registry"]["auth"] == {REGISTRY: f"rk_{SENTINEL}"}
    assert installed["Settlement"]["arkhai_payments"] == {"api_key": f"pk_{SENTINEL}"}
    assert installed["DisputeCredential"] == [{**DISPUTE.fields(), "api_key": f"mk_{SENTINEL}"}]
    marker = storefront_connection_config(installed["StorefrontConnection"]).installed
    assert marker is not None and marker.connection == CONNECTION and marker.case == "paid"
    assert [(owned.setting, owned.sha256) for owned in marker.owns] == [
        (f'registry.auth."{REGISTRY}"', _digest(f"rk_{SENTINEL}")),
        ("Settlement.arkhai_payments.api_key", _digest(f"pk_{SENTINEL}")),
        (
            "DisputeCredential[arkhai.mediation.v1, https://mediation.example.test, "
            "acct_example, record_example].api_key",
            _digest(f"mk_{SENTINEL}"),
        ),
    ]


EXISTING = b"""# The operator's own secrets.
[Wallet]
private_key = "0x0000000000000000000000000000000000000000000000000000000000000001"  # dev only

[Seller]
# Never shared.
token = "operator-token"
"""


def test_an_existing_overlay_keeps_every_byte_and_its_backup_holds_the_original(layout) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(EXISTING)
    overlay.chmod(0o640)

    written = _install(layout, _values(case="introductions", payments_key=None, dispute=None, dispute_key=None))

    content = overlay.read_bytes()
    assert content.startswith(EXISTING)
    assert written.created is False
    assert written.backup == backup_path(overlay, CONNECTION)
    assert written.backup == overlay.with_name(f"storefront.secrets.toml.{CONNECTION}.bak")
    assert written.backup.read_bytes() == EXISTING
    assert stat.S_IMODE(written.backup.stat().st_mode) == 0o600
    assert stat.S_IMODE(overlay.stat().st_mode) == 0o600
    assert written.written_sha256 == hashlib.sha256(content).hexdigest()
    installed = tomllib.loads(content.decode())
    assert installed["Wallet"]["private_key"].endswith("01")
    assert installed["registry"]["auth"] == {REGISTRY: f"rk_{SENTINEL}"}
    assert "Settlement" not in installed and "DisputeCredential" not in installed


def test_a_section_the_seller_spelled_in_another_case_is_written_into_with_its_comments(
    layout,
) -> None:
    original = (
        b'[REGISTRY.auth]\n"https://other.example.test" = "manual"  # the seller\'s own\n'
    )

    candidate = merge_connection_values(original, _values(), layout["overlay"]).decode()

    assert candidate.startswith(
        '[REGISTRY.auth]\n"https://other.example.test" = "manual"  # the seller\'s own\n'
        f'"{REGISTRY}" = "rk_{SENTINEL}"\n'
    )
    assert "[registry" not in candidate


def test_a_replaced_value_keeps_its_trailing_comment_byte_for_byte(layout) -> None:
    original = (
        f'[registry.auth]\n"{REGISTRY}" = "rk_old"  # installed by the previous connection\n'
        "\n[Wallet]\nprivate_key = \"0x01\"\n"
    ).encode()

    candidate = merge_connection_values(original, _values(), layout["overlay"]).decode()

    assert candidate.startswith(
        f'[registry.auth]\n"{REGISTRY}" = "rk_{SENTINEL}"  # installed by the previous connection\n'
        "\n[Wallet]\nprivate_key = \"0x01\"\n"
    )


def test_an_own_backup_that_differs_from_the_overlay_refuses_naming_it(layout) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(EXISTING)
    own = backup_path(overlay, CONNECTION)
    own.write_bytes(b"# something else\n")

    with pytest.raises(OverlayError) as refused:
        _install(layout, _values())

    assert str(own) in str(refused.value)
    assert overlay.read_bytes() == EXISTING and own.read_bytes() == b"# something else\n"


def test_a_listed_dispute_credential_is_replaced_in_its_own_entry(layout) -> None:
    original = (
        b"[[DisputeCredential]]\n"
        b'interface = "arkhai.mediation.v1"\n'
        b'origin = "https://mediation.example.test"\n'
        b'account = "acct_example"\n'
        b'record_key = "record_example"\n'
        b'api_key = "mk_old"  # installed by the previous connection\n'
    )

    candidate = tomllib.loads(
        merge_connection_values(original, _values(), layout["overlay"]).decode()
    )

    assert candidate["DisputeCredential"] == [{**DISPUTE.fields(), "api_key": f"mk_{SENTINEL}"}]


def test_another_operations_backup_refuses_naming_it_and_changes_nothing(layout) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(EXISTING)
    other = overlay.with_name("storefront.secrets.toml.sc_other.bak")
    other.write_bytes(EXISTING)

    with pytest.raises(OverlayError) as refused:
        _install(layout, _values())

    assert str(other) in str(refused.value)
    assert overlay.read_bytes() == EXISTING
    assert sorted(path.name for path in overlay.parent.iterdir()) == [
        "storefront.secrets.toml",
        "storefront.secrets.toml.sc_other.bak",
    ]


def test_a_migration_backup_is_no_operation_backup(layout) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(EXISTING)
    overlay.with_name("storefront.secrets.toml.bak").write_bytes(EXISTING)

    written = _install(layout, _values())

    assert written.backup is not None and written.backup.exists()


def test_an_overlay_changed_after_it_was_read_is_refused_with_nothing_written(layout) -> None:
    overlay = layout["overlay"]
    overlay.write_bytes(EXISTING)
    snapshot = read_overlay(overlay)
    candidate = merge_connection_values(snapshot.content, _values(), overlay)
    edited = EXISTING + b"\n[Edited]\nby = 'the seller'\n"
    overlay.write_bytes(edited)

    with pytest.raises(StaleConfigurationError):
        write_overlay(snapshot, candidate, CONNECTION)

    assert overlay.read_bytes() == edited
    assert sorted(path.name for path in overlay.parent.iterdir()) == ["storefront.secrets.toml"]


def test_no_secret_reaches_any_output_or_refusal(layout) -> None:
    overlay = layout["overlay"]
    values = _values()
    said: list[str] = [repr(values), str(values)]

    written = _install(layout, values)
    said.append(repr(written))
    said.append(repr(read_overlay(overlay)))
    # A manual value the seller wrote is refused naming its setting alone.
    overlay.unlink()
    overlay.write_text(f'[registry.auth]\n"{REGISTRY}" = "{SENTINEL}_manual"\n', encoding="utf-8")
    with pytest.raises(ManualValueRefusal) as manual:
        _install(layout, values)
    said.append(str(manual.value))
    # An overlay that does not parse is refused without the text it stopped at.
    overlay.write_text(f'api_key = "{SENTINEL}\n', encoding="utf-8")
    with pytest.raises(OverlayError) as malformed:
        _install(layout, values)
    said.append(str(malformed.value))

    assert said and all(SENTINEL not in text for text in said)
    assert f'registry.auth."{REGISTRY}"' in str(manual.value)
