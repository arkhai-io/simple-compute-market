from __future__ import annotations

import base64
import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from dynaconf import Dynaconf
from market_identity import Ed25519Signer, Eip191Signer

from compute_provisioning_service import config as config_module
from compute_provisioning_service.config import InvalidSettingError, RetiredSettingsError, Settings
from compute_provisioning_service.identity import (
    refuse_retired_signing_variable,
    resolve_identity_context,
)


def _credential(scheme: str, seed: bytes) -> str:
    if scheme == "ed25519":
        return base64.urlsafe_b64encode(seed).rstrip(b"=").decode()
    return seed.hex()


def _credential_file(directory: Path, scheme: str, seed: bytes) -> str:
    path = directory / "provisioning.credential"
    path.write_text(_credential(scheme, seed) + "\n", encoding="utf-8")
    return str(path)


def _settings(service, storefront, **overrides):
    admin = (
        Ed25519Signer(b"\x13" * 32)
        if service.identity.scheme.value == "ed25519"
        else Eip191Signer(b"\x23" * 32)
    )
    values = {
        "identity.scheme": service.identity.scheme.value,
        "identity.identifier": service.identity.identifier,
        "storefront_identity.scheme": storefront.identity.scheme.value,
        "storefront_identity.identifier": storefront.identity.identifier,
        "admin_identity.scheme": admin.identity.scheme.value,
        "admin_identity.identifier": admin.identity.identifier,
        "storefront_site_id": "default",
    }
    values.update(overrides)
    return SimpleNamespace(_source=values)


_SERVICE = Ed25519Signer(b"\x11" * 32)
_STOREFRONT = Ed25519Signer(b"\x12" * 32)


@pytest.mark.parametrize(
    ("scheme", "service", "storefront", "secret"),
    (
        (
            "ed25519",
            Ed25519Signer(b"\x11" * 32),
            Ed25519Signer(b"\x12" * 32),
            b"\x11" * 32,
        ),
        (
            "eip191",
            Eip191Signer(b"\x21" * 32),
            Eip191Signer(b"\x22" * 32),
            b"\x21" * 32,
        ),
    ),
)
def test_identity_composition_reads_the_signer_from_its_credential_file(
    tmp_path,
    scheme,
    service,
    storefront,
    secret,
):
    credential_file = _credential_file(tmp_path, scheme, secret)
    context = resolve_identity_context(
        _settings(service, storefront, **{"identity.credential_file": credential_file})
    )

    assert context.signer.identity == service.identity
    assert context.storefront_principal == storefront.identity
    assert context.admin_principal not in {
        context.signer.identity,
        context.storefront_principal,
    }
    assert context.storefront_site_id == "default"
    assert _credential(scheme, secret) not in repr(context)


@pytest.mark.parametrize(
    ("overrides", "message"),
    (
        ({"identity.identifier": ""}, "identity.scheme and identity.identifier are required"),
        ({"identity.credential_file": ""}, r"identity\.credential_file is required"),
        (
            {"storefront_identity.identifier": ""},
            "storefront_identity.scheme and storefront_identity.identifier are required",
        ),
        ({"storefront_site_id": ""}, "storefront_site_id is required"),
        (
            {"admin_identity.scheme": "", "admin_identity.identifier": ""},
            "admin_identity.scheme and admin_identity.identifier are required",
        ),
    ),
)
def test_missing_identity_configuration_fails_startup_naming_the_setting(
    tmp_path,
    overrides,
    message,
):
    values = {"identity.credential_file": _credential_file(tmp_path, "ed25519", b"\x11" * 32)}
    values.update(overrides)

    with pytest.raises(RuntimeError, match=message):
        resolve_identity_context(_settings(_SERVICE, _STOREFRONT, **values))


def test_a_credential_file_the_kit_refuses_fails_startup_as_a_configuration_error(tmp_path):
    """The kit names the file and the principal; the service raises it as the
    ``RuntimeError`` its callers treat as misconfiguration."""
    credential_file = _credential_file(tmp_path, "ed25519", b"\x14" * 32)

    with pytest.raises(RuntimeError, match="another principal"):
        resolve_identity_context(
            _settings(_SERVICE, _STOREFRONT, **{"identity.credential_file": credential_file})
        )


def test_the_retired_credential_variable_is_refused_as_a_retired_setting():
    with pytest.raises(RetiredSettingsError, match="'credential_file' setting"):
        refuse_retired_signing_variable({"ARKHAI_IDENTITY_CREDENTIAL": ""})


def test_provisioning_bootstrap_layers_the_directorys_profiles_in_order(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings_file = tmp_path / "settings.toml"
    settings_file.write_text(
        "[bootstrap_characterization]\n"
        'settings_vs_base = "settings"\n'
        'settings_only = "settings"\n'
    )
    (tmp_path / "config.yml").write_text(
        "bootstrap_characterization:\n"
        "  settings_vs_base: base\n"
        "  base_vs_first: base\n"
        "  base_only: base\n"
    )
    (tmp_path / "config-first.yml").write_text(
        "bootstrap_characterization:\n"
        "  base_vs_first: first\n"
        "  first_vs_second: first\n"
        "  first_only: first\n"
    )
    (tmp_path / "config-second.yml").write_text(
        "bootstrap_characterization:\n"
        "  first_vs_second: second\n"
        "  second_only: second\n"
    )

    options = replace(
        config_module._BOOTSTRAP_OPTIONS,
        default_config_directory=tmp_path / "unused-default",
        settings_files=(settings_file,),
        load_dotenv=False,
    )
    monkeypatch.setattr(config_module, "_BOOTSTRAP_OPTIONS", options)

    result = config_module._load_bootstrap(
        config_directory=str(tmp_path), active_profiles=" first, second, missing "
    )

    assert result.config_directory == tmp_path
    assert result.active_profiles == ("first", "second", "missing")
    assert result.includes == (
        tmp_path / "config.yml",
        tmp_path / "config-first.yml",
        tmp_path / "config-second.yml",
    )
    values = result.settings.BOOTSTRAP_CHARACTERIZATION
    assert values.SETTINGS_VS_BASE == "base"
    assert values.BASE_VS_FIRST == "first"
    assert values.FIRST_VS_SECOND == "second"
    assert values.SETTINGS_ONLY == "settings"
    assert values.BASE_ONLY == "base"
    assert values.FIRST_ONLY == "first"
    assert values.SECOND_ONLY == "second"
    assert options.envvar_prefix == "PROVISIONING"
    assert options.nested_separator_keyword == "envvar_separator"
    assert options.filter_missing_includes is True


def test_provisioning_bootstrap_without_a_directory_includes_the_packaged_base_file_alone() -> None:
    result = config_module._load_bootstrap(config_directory=None, active_profiles="")

    assert result.config_directory == _PACKAGED_CONFIG
    assert result.active_profiles == ()
    assert result.includes == (_PACKAGED_CONFIG / "config.yml",)


def test_provisioning_bootstrap_without_profiles_loads_no_profile_file(
    tmp_path: Path,
) -> None:
    (tmp_path / "config.yml").write_text("base_only: base\n")
    (tmp_path / "config-first.yml").write_text("first_only: first\n")

    result = config_module._load_bootstrap(
        config_directory=str(tmp_path), active_profiles=""
    )

    assert result.includes == (tmp_path / "config.yml",)
    assert result.settings.BASE_ONLY == "base"
    assert not result.settings.exists("FIRST_ONLY")


def test_provisioning_bootstrap_dotenv_uses_environment_layer_without_dotenv_local(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings_file = tmp_path / "settings.toml"
    settings_file.write_text(
        "[bootstrap_characterization]\n"
        'dotenv_vs_file = "settings"\n'
        'environment_vs_dotenv = "settings"\n'
        'local_only = "settings"\n'
    )
    dotenv_key = "PROVISIONING_BOOTSTRAP_CHARACTERIZATION__DOTENV_VS_FILE"
    environment_key = (
        "PROVISIONING_BOOTSTRAP_CHARACTERIZATION__ENVIRONMENT_VS_DOTENV"
    )
    local_key = "PROVISIONING_BOOTSTRAP_CHARACTERIZATION__LOCAL_ONLY"
    (tmp_path / ".env").write_text(
        f"{dotenv_key}=dotenv\n"
        f"{environment_key}=dotenv\n"
    )
    (tmp_path / ".env.local").write_text(f"{local_key}=dotenv-local\n")
    monkeypatch.delenv(dotenv_key, raising=False)
    monkeypatch.delenv(local_key, raising=False)
    monkeypatch.setenv(environment_key, "environment")
    monkeypatch.chdir(tmp_path)
    # Dynaconf's discovery returns the first `.env` found walking up from the
    # invoked script before it tries the working directory, so a `.env` in any
    # ancestor of the test runner would shadow this one. Rooting discovery here
    # keeps the service's discovery path while excluding the runner's
    # surroundings.
    monkeypatch.setenv("ROOT_PATH_FOR_DYNACONF", str(tmp_path))

    options = replace(
        config_module._BOOTSTRAP_OPTIONS,
        default_config_directory=tmp_path,
        settings_files=(settings_file,),
    )
    monkeypatch.setattr(config_module, "_BOOTSTRAP_OPTIONS", options)

    result = config_module._load_bootstrap(
        config_directory=str(tmp_path), active_profiles=""
    )

    values = result.settings.BOOTSTRAP_CHARACTERIZATION
    assert values.DOTENV_VS_FILE == "dotenv"
    assert values.ENVIRONMENT_VS_DOTENV == "environment"
    assert values.LOCAL_ONLY == "settings"
    assert options.load_dotenv is True


_RETENTION_ENV = "PROVISIONING_AUTHENTICATED_REQUESTS__RECORDED_OUTCOME_RETENTION_SECONDS"
_SWEEP_ENV = "PROVISIONING_AUTHENTICATED_REQUESTS__REPLAY_PRUNE_INTERVAL_SECONDS"


def _layered_settings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    profile: str = "",
    environment: dict[str, str] | None = None,
) -> Settings:
    """The service's own settings file under one profile, loaded as the service
    loads it, with no dotenv file in reach and no playbook setting in the
    process environment beyond ``environment``, and no pool seed path there."""
    for name in (
        "PROVISIONING_VM_PLAYBOOK_PATH",
        "PROVISIONING_PLAYBOOK_PATH",
        "PROVISIONING_POOL_SEED_PATH",
        "PROVISIONING_INVENTORY_INI",
        "PROVISIONING_INVENTORY_PATH",
        "PROVISIONING_HOST_DEFINITIONS_PATH",
        _RETENTION_ENV,
        _SWEEP_ENV,
    ):
        monkeypatch.delenv(name, raising=False)
    for name, value in (environment or {}).items():
        monkeypatch.setenv(name, value)
    (tmp_path / "config-first.yml").write_text(profile)
    monkeypatch.chdir(tmp_path)
    options = replace(
        config_module._BOOTSTRAP_OPTIONS,
        default_config_directory=tmp_path,
        load_dotenv=False,
    )
    monkeypatch.setattr(config_module, "_BOOTSTRAP_OPTIONS", options)
    result = config_module._load_bootstrap(
        config_directory=str(tmp_path), active_profiles="first"
    )
    return Settings(result.settings)


def test_the_vm_playbook_resolves_from_its_domain_named_setting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _layered_settings(
        tmp_path, monkeypatch, profile='vm_playbook_path: "playbooks/vm.yaml"\n'
    )

    assert settings.resolved_vm_playbook_path == (tmp_path / "playbooks/vm.yaml").resolve()
    assert settings.stated_retired_settings() == ()
    settings.refuse_retired_settings()


def test_the_packaged_defaults_state_no_retired_setting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _layered_settings(tmp_path, monkeypatch)

    assert settings.resolved_vm_playbook_path == Path(
        "/opt/domains/vms/provisioning/iac/ansible/playbooks/single-tenant/vm-operations.yaml"
    )
    settings.refuse_retired_settings()


_SETTINGS_DIR = Path(config_module.__file__).parent


def test_the_packaged_pool_seed_document_is_the_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _layered_settings(tmp_path, monkeypatch)

    assert settings.resolved_pool_seed_path == (_SETTINGS_DIR / "seed/pools.yaml").resolve()
    assert settings.resolved_pool_seed_path.is_file()


def test_an_absolute_pool_seed_path_is_taken_as_stated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _layered_settings(
        tmp_path, monkeypatch, profile=f'pool_seed_path: "{tmp_path / "pools.yaml"}"\n'
    )

    assert settings.resolved_pool_seed_path == (tmp_path / "pools.yaml").resolve()


def test_a_relative_pool_seed_path_resolves_against_the_settings_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Not against the working directory, which the profile loader moved to."""
    settings = _layered_settings(
        tmp_path, monkeypatch, profile='pool_seed_path: "seed/other.yaml"\n'
    )

    assert settings.resolved_pool_seed_path == (_SETTINGS_DIR / "seed/other.yaml").resolve()


@pytest.mark.parametrize("value", ['""', '"  "'])
def test_an_empty_pool_seed_path_disables_seeding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    value: str,
) -> None:
    settings = _layered_settings(tmp_path, monkeypatch, profile=f"pool_seed_path: {value}\n")

    assert settings.resolved_pool_seed_path is None


def test_the_retired_playbook_setting_in_a_profile_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _layered_settings(
        tmp_path, monkeypatch, profile='playbook_path: "/opt/vm.yaml"\n'
    )

    assert settings.stated_retired_settings() == ("playbook_path",)
    with pytest.raises(
        RetiredSettingsError,
        match=r"playbook_path \(state vm_playbook_path instead\)",
    ):
        settings.refuse_retired_settings()


def test_the_retired_playbook_setting_in_the_environment_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _layered_settings(
        tmp_path,
        monkeypatch,
        environment={"PROVISIONING_PLAYBOOK_PATH": "/opt/vm.yaml"},
    )

    with pytest.raises(RetiredSettingsError, match="vm_playbook_path"):
        settings.refuse_retired_settings()


@pytest.mark.parametrize(
    "statement",
    [
        'inventory_ini: "[kvm_hosts]\\nkvm1 ansible_host=192.0.2.1\\n"\n',
        'inventory_ini: ""\n',
        'inventory_path: "/opt/inventory/provisioning-hosts.ini"\n',
        'inventory_path: ""\n',
    ],
    ids=["inventory_ini", "empty inventory_ini", "inventory_path", "empty inventory_path"],
)
def test_a_retired_inventory_setting_in_a_profile_is_refused_naming_host_definitions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    statement: str,
) -> None:
    """Whatever value it states, an empty one included: the refusal is the
    one existence test every retired setting shares."""
    name = statement.split(":", 1)[0]
    settings = _layered_settings(tmp_path, monkeypatch, profile=statement)

    assert settings.stated_retired_settings() == (name,)
    with pytest.raises(
        RetiredSettingsError,
        match=rf"{name} \(state host_definitions_path instead\)",
    ):
        settings.refuse_retired_settings()


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("PROVISIONING_INVENTORY_INI", "[kvm_hosts]"),
        ("PROVISIONING_INVENTORY_INI", ""),
        ("PROVISIONING_INVENTORY_PATH", "/opt/inventory/provisioning-hosts.ini"),
    ],
    ids=["inventory_ini", "empty inventory_ini", "inventory_path"],
)
def test_a_retired_inventory_setting_in_the_environment_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    variable: str,
    value: str,
) -> None:
    settings = _layered_settings(tmp_path, monkeypatch, environment={variable: value})

    with pytest.raises(RetiredSettingsError, match="host_definitions_path"):
        settings.refuse_retired_settings()


def test_every_stated_retired_setting_is_named_at_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _layered_settings(
        tmp_path,
        monkeypatch,
        profile='inventory_ini: ""\ninventory_path: "/opt/hosts.ini"\nplaybook_path: "/opt/vm.yaml"\n',
    )

    assert sorted(settings.stated_retired_settings()) == [
        "inventory_ini",
        "inventory_path",
        "playbook_path",
    ]


_PACKAGED_CONFIG = _SETTINGS_DIR / "config"
_PACKAGED_PROFILES = sorted(
    path.name.removeprefix("config-").removesuffix(".yml")
    for path in _PACKAGED_CONFIG.glob("config-*.yml")
)


def test_the_service_is_packaged_with_profiles() -> None:
    assert {"docker", "mock", "seller"} <= set(_PACKAGED_PROFILES)


@pytest.mark.parametrize("profiles", ["", *_PACKAGED_PROFILES])
def test_the_packaged_configuration_states_no_retired_setting(
    monkeypatch: pytest.MonkeyPatch, profiles: str
) -> None:
    """The packaged ``settings.toml``, the base ``config.yml``, and each
    packaged profile, loaded by the service's own loader from the packaged
    directory with no dotenv file and no operator configuration, state nothing
    the startup refusal refuses."""
    for name in config_module.RETIRED_SETTINGS:
        monkeypatch.delenv(f"PROVISIONING_{name.upper()}", raising=False)
    options = replace(config_module._BOOTSTRAP_OPTIONS, load_dotenv=False)
    monkeypatch.setattr(config_module, "_BOOTSTRAP_OPTIONS", options)
    result = config_module._load_bootstrap(
        config_directory=str(_PACKAGED_CONFIG), active_profiles=profiles
    )
    settings = Settings(result.settings)

    assert settings.stated_retired_settings() == ()
    settings.refuse_retired_settings()


def test_the_host_definitions_path_resolves_when_stated_and_is_absent_by_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _layered_settings(tmp_path, monkeypatch).resolved_host_definitions_path is None

    settings = _layered_settings(
        tmp_path,
        monkeypatch,
        profile=f'host_definitions_path: "{tmp_path / "hosts.yaml"}"\n',
    )

    assert settings.resolved_host_definitions_path == (tmp_path / "hosts.yaml").resolve()


def test_the_admission_settings_default_to_a_day_each(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _layered_settings(tmp_path, monkeypatch)

    assert settings.authenticated_requests.recorded_outcome_retention_seconds == 86_400
    assert settings.authenticated_requests.replay_prune_interval_seconds == 86_400


def test_the_admission_settings_are_read_from_a_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _layered_settings(
        tmp_path,
        monkeypatch,
        profile=(
            "authenticated_requests:\n"
            "  recorded_outcome_retention_seconds: 3600\n"
            "  replay_prune_interval_seconds: 600\n"
        ),
    )

    assert settings.authenticated_requests.recorded_outcome_retention_seconds == 3_600
    assert settings.authenticated_requests.replay_prune_interval_seconds == 600


def test_the_environment_overrides_a_profile_s_admission_settings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _layered_settings(
        tmp_path,
        monkeypatch,
        profile="authenticated_requests:\n  recorded_outcome_retention_seconds: 3600\n",
        environment={_RETENTION_ENV: "7200", _SWEEP_ENV: "300"},
    )

    assert settings.authenticated_requests.recorded_outcome_retention_seconds == 7_200
    assert settings.authenticated_requests.replay_prune_interval_seconds == 300


@pytest.mark.parametrize("value", ["0", "-1", "a-day"])
@pytest.mark.parametrize(
    ("variable", "key"),
    [
        (_RETENTION_ENV, "authenticated_requests.recorded_outcome_retention_seconds"),
        (_SWEEP_ENV, "authenticated_requests.replay_prune_interval_seconds"),
    ],
    ids=["retention", "sweep"],
)
def test_an_admission_setting_that_is_not_a_positive_integer_is_refused_naming_its_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    variable: str,
    key: str,
    value: str,
) -> None:
    settings = _layered_settings(tmp_path, monkeypatch, environment={variable: value})

    with pytest.raises(InvalidSettingError, match=re.escape(key)):
        settings.authenticated_requests


def test_an_admission_key_the_section_does_not_hold_is_refused_naming_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _layered_settings(
        tmp_path, monkeypatch, profile="authenticated_requests:\n  retention_seconds: 3600\n"
    )

    with pytest.raises(
        InvalidSettingError, match=r"authenticated_requests\.retention_seconds is not a setting"
    ):
        settings.authenticated_requests

