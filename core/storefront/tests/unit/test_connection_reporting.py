"""The connection a storefront reports, over settings resolved through
``market_config``'s explicit layers: its id while every setting it installed
resolves to the value installed, and none once one is overridden from the
environment or stated in another form, the log naming settings only."""

from __future__ import annotations

import logging
import tomllib
from pathlib import Path

import pytest

from connection_layers import PREFIX, install, storefront_resolver, write_defaults
from core_storefront.connection.reporting import reported_connection
from core_storefront.connection.settings import ConnectionValues, DisputeBinding, setting_at
from core_storefront.connection_config import storefront_connection_config

CONNECTION = "sc_01JF8Q2W7KEXAMPLE"
REGISTRY = "https://registry.example.test"
SENTINEL = "sk_sentinel_never_logged"
DISPUTE = DisputeBinding(
    interface="arkhai.mediation.v1",
    origin="https://mediation.example.test",
    account="acct_example",
    record_key="record_example",
)
VALUES = ConnectionValues(
    connection=CONNECTION,
    case="paid",
    registry_keys={REGISTRY: f"rk_{SENTINEL}"},
    payments_key=f"pk_{SENTINEL}",
    dispute=DISPUTE,
    dispute_key=f"mk_{SENTINEL}",
)


@pytest.fixture
def resolved(tmp_path: Path):
    """Resolves the installed overlay over the public configuration and the
    environment as they are when called."""
    secrets = tmp_path / "secrets"
    secrets.mkdir(mode=0o700)
    public = tmp_path / "storefront.toml"
    public.write_text('agent_id = "operator"\n', encoding="utf-8")
    overlay = secrets / "storefront.secrets.toml"
    resolve = storefront_resolver(defaults=write_defaults(tmp_path), public=public)
    install(overlay, VALUES, public=tomllib.loads(public.read_text()), resolve=resolve)

    def read():
        return resolve(overlay.read_bytes(), validate=False)

    return read


def _reported(settings) -> str | None:
    section = next(
        value for key, value in settings.items() if key.lower() == "storefrontconnection"
    )
    return reported_connection(storefront_connection_config(section).installed, settings)


def test_each_owned_setting_path_names_its_setting() -> None:
    for owned in VALUES.owns():
        setting = setting_at(owned.setting)
        assert setting is not None and setting.setting == owned.setting
    assert setting_at("Wallet.private_key") is None


def test_the_installed_values_report_the_connection(resolved) -> None:
    assert _reported(resolved()) == CONNECTION


@pytest.mark.parametrize(
    ("variable", "value", "differing"),
    [
        (
            f"{PREFIX}_REGISTRY__AUTH",
            f'@json {{"{REGISTRY}": "rk_other_{SENTINEL}"}}',
            f'registry.auth."{REGISTRY}"',
        ),
        (
            f"{PREFIX}_SETTLEMENT__ARKHAI_PAYMENTS__API_KEY",
            f"pk_other_{SENTINEL}",
            "Settlement.arkhai_payments.api_key",
        ),
        (
            f"{PREFIX}_SETTLEMENT__ARKHAI_PAYMENTS__API_KEY_ENV",
            "SOME_VARIABLE",
            "Settlement.arkhai_payments.api_key",
        ),
        (
            f"{PREFIX}_DISPUTECREDENTIAL",
            '@json [{"interface": "arkhai.mediation.v1", '
            '"origin": "https://mediation.example.test", "account": "acct_example", '
            f'"record_key": "record_example", "api_key": "mk_other_{SENTINEL}"}}]',
            "DisputeCredential[arkhai.mediation.v1",
        ),
    ],
    ids=["registry key", "payments key", "payments key variable", "mediation key"],
)
def test_a_value_the_environment_overrides_reports_no_connection(
    resolved, monkeypatch, caplog, variable, value, differing
) -> None:
    monkeypatch.setenv(variable, value)

    with caplog.at_level(logging.WARNING):
        assert _reported(resolved()) is None

    assert differing in caplog.text
    assert SENTINEL not in caplog.text
    assert not any(owned.sha256 in caplog.text for owned in VALUES.owns())
