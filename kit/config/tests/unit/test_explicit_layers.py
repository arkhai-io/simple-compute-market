"""A storefront's settings over layer files named explicitly, on real files.

Each storefront's own suite shows that its settings source, given named files,
reads what it reads from its fixed files; these cases hold what the shared
construction does whatever storefront calls it.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from dynaconf.utils.inspect import get_history
from market_config.explicit_layers import (
    HELD_OVERLAY_SOURCE,
    StorefrontLayerError,
    StorefrontLayers,
    storefront_settings,
)

PREFIX = "LAYERTEST"


@pytest.fixture
def defaults(tmp_path: Path) -> Path:
    path = tmp_path / "settings.toml"
    path.write_text('agent_id = "packaged"\npolicies = ["packaged"]\n', encoding="utf-8")
    return path


def _settings(defaults: Path, layers: StorefrontLayers | None = None):
    return storefront_settings(
        defaults_file=defaults,
        envvar_prefix=PREFIX,
        envvar_separator="__",
        layers=layers,
    )


def _public(tmp_path: Path) -> Path:
    path = tmp_path / "storefront.toml"
    path.write_text(
        'agent_id = "operator"\npolicies = ["operator"]\n\n[[DisputeCredential]]\nlabel = "public"\n',
        encoding="utf-8",
    )
    return path


OVERLAY = b'agent_id = "overlay"\n\n[[DisputeCredential]]\nlabel = "overlay"\n'


def test_an_overlay_held_in_memory_wins_over_the_public_layers(defaults, tmp_path):
    settings = _settings(defaults, StorefrontLayers(public=(_public(tmp_path),), overlay=OVERLAY))

    assert settings.get("agent_id") == "overlay"
    # Lists concatenate across layers, the packaged defaults included, as a
    # storefront's fixed files merge.
    assert settings.get("policies") == ["packaged", "operator"]
    assert [entry["label"] for entry in settings.get("DisputeCredential")] == [
        "public",
        "overlay",
    ]
    assert sorted(item.name for item in tmp_path.iterdir()) == [
        "settings.toml",
        "storefront.toml",
    ]


def test_an_overlay_held_in_memory_merges_as_the_same_overlay_in_a_file(defaults, tmp_path):
    content = (
        b'agent_id = "overlay"\npolicies = ["overlay"]\n'
        b'Settlement.arkhai_payments.api_key = "dotted"\n\n'
        b'[registry.auth]\n"https://registry.example.test" = "rk_overlay"\n\n'
        b'[[DisputeCredential]]\nlabel = "overlay"\n'
    )
    path = tmp_path / "storefront.secrets.toml"
    path.write_bytes(content)
    public = (_public(tmp_path),)
    keys = ("agent_id", "policies", "Settlement", "registry", "DisputeCredential")

    held = _settings(defaults, StorefrontLayers(public=public, overlay=content))
    filed = _settings(defaults, StorefrontLayers(public=public, overlay=path))

    assert {key: held.get(key) for key in keys} == {key: filed.get(key) for key in keys}


@pytest.mark.parametrize(
    "value",
    ['["env"]', '@merge ["env"]', '@merge_unique ["env"]', '@merge ["overlay"]'],
    ids=["plain", "merge", "merge_unique", "merge of a layer's item"],
)
@pytest.mark.parametrize("public_layers", [True, False], ids=["public layers", "overlay only"])
def test_the_environment_merges_over_a_held_overlay_as_over_the_same_file(
    defaults, tmp_path, monkeypatch, value, public_layers
):
    content = b'policies = ["overlay"]\n'
    path = tmp_path / "storefront.secrets.toml"
    path.write_bytes(content)
    public = (_public(tmp_path),) if public_layers else ()
    monkeypatch.setenv(f"{PREFIX}_POLICIES", value)

    held = _settings(defaults, StorefrontLayers(public=public, overlay=content))
    filed = _settings(defaults, StorefrontLayers(public=public, overlay=path))

    assert held.get("policies") == filed.get("policies")


def test_an_overlay_held_in_memory_leaves_no_text_or_value_in_the_history(defaults, tmp_path):
    content = b'[registry.auth]\n"https://registry.example.test" = "rk_sentinel_never_recorded"\n'

    settings = _settings(
        defaults, StorefrontLayers(public=(_public(tmp_path),), overlay=content)
    )

    history = get_history(settings)
    assert HELD_OVERLAY_SOURCE in {entry["identifier"] for entry in history}
    assert "rk_sentinel_never_recorded" not in repr(history)


@pytest.mark.parametrize("overlay_form", ["in memory", "file"])
def test_the_environment_stays_the_last_layer(defaults, tmp_path, monkeypatch, overlay_form):
    monkeypatch.setenv(f"{PREFIX}_AGENT_ID", "environment")
    overlay: Path | bytes = OVERLAY
    if overlay_form == "file":
        overlay = tmp_path / "storefront.secrets.toml"
        overlay.write_bytes(OVERLAY)

    settings = _settings(defaults, StorefrontLayers(public=(_public(tmp_path),), overlay=overlay))

    assert settings.get("agent_id") == "environment"


def test_with_no_layers_the_fixed_files_present_are_read(defaults, tmp_path, monkeypatch):
    directory = tmp_path / "xdg" / "arkhai"
    directory.mkdir(parents=True)
    (directory / "storefront.secrets.toml").write_bytes(OVERLAY)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(directory.parent))

    assert _settings(defaults).get("agent_id") == "overlay"


def test_a_missing_named_layer_is_refused_naming_its_path(defaults, tmp_path):
    missing = tmp_path / "storefront.json"

    with pytest.raises(StorefrontLayerError) as refused:
        _settings(defaults, StorefrontLayers(public=(missing,)))

    assert str(missing) in str(refused.value)


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file whatever its mode")
def test_an_unreadable_named_overlay_is_refused_naming_its_path(defaults, tmp_path):
    overlay = tmp_path / "storefront.secrets.toml"
    overlay.write_bytes(OVERLAY)
    overlay.chmod(0o000)

    with pytest.raises(StorefrontLayerError) as refused:
        _settings(defaults, StorefrontLayers(public=(_public(tmp_path),), overlay=overlay))

    assert str(overlay) in str(refused.value)


@pytest.mark.parametrize(
    "variable",
    [
        name
        for control in (
            "CORE_LOADERS_FOR_DYNACONF", "DYNACONF_INCLUDE", "ENVIRONMENTS_FOR_DYNACONF",
            "ENVVAR_FOR_DYNACONF",
            "INCLUDES_FOR_DYNACONF", "LOADERS_FOR_DYNACONF", "PRELOAD_FOR_DYNACONF",
            "REDIS_ENABLED_FOR_DYNACONF", "SECRETS_FOR_DYNACONF",
            "SETTINGS_FILE_FOR_DYNACONF", "VAULT_ENABLED_FOR_DYNACONF",
            "ENVVAR_PREFIX_FOR_DYNACONF", "IGNORE_UNKNOWN_ENVVARS_FOR_DYNACONF",
            "SETTINGS_FILES_FOR_DYNACONF", "SETTINGS_MODULE", "DYNACONF_SETTINGS",
            "DYNACONF_SETTINGS_MODULE",
        )
        for name in (control, f"{PREFIX}_{control}", f"DYNACONF_{control}")
    ],
)
def test_named_layers_refuse_a_loader_control_variable_naming_it_alone(
    defaults, tmp_path, monkeypatch, variable
) -> None:
    monkeypatch.setenv(variable, "CANARY")

    with pytest.raises(StorefrontLayerError) as refused:
        _settings(defaults, StorefrontLayers(public=(_public(tmp_path),)))

    assert variable in str(refused.value)
    assert "CANARY" not in str(refused.value)


def test_the_fixed_files_are_read_with_a_control_variable_set(
    defaults, tmp_path, monkeypatch
) -> None:
    """The running storefront's loading is the loader's own."""
    third = tmp_path / "third.toml"
    third.write_text('agent_id = "third"\n', encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "empty"))
    monkeypatch.setenv("SECRETS_FOR_DYNACONF", str(third))

    assert _settings(defaults).agent_id == "third"


@pytest.mark.parametrize("beside", ["public", "overlay"])
def test_named_layers_refuse_a_hooks_file_beside_a_named_file(defaults, tmp_path, beside) -> None:
    (tmp_path / "secrets").mkdir()
    public = _public(tmp_path)
    overlay = tmp_path / "secrets" / "storefront.secrets.toml"
    overlay.write_bytes(OVERLAY)
    hooks = (tmp_path if beside == "public" else overlay.parent) / "dynaconf_hooks.py"
    # Inert: were it run, it would change nothing.
    hooks.write_text("", encoding="utf-8")

    with pytest.raises(StorefrontLayerError) as refused:
        _settings(defaults, StorefrontLayers(public=(public,), overlay=overlay))

    assert str(hooks) in str(refused.value)


@pytest.mark.parametrize("prefix", [PREFIX, "DYNACONF"])
def test_named_layers_refuse_an_environment_value_that_reads_a_file(
    defaults, tmp_path, monkeypatch, prefix
) -> None:
    monkeypatch.setenv(f"{prefix}_AGENT_ID", "@read_file /nowhere/CANARY")

    with pytest.raises(StorefrontLayerError) as refused:
        _settings(defaults, StorefrontLayers(public=(_public(tmp_path),)))

    assert f"{prefix}_AGENT_ID" in str(refused.value)
    assert "CANARY" not in str(refused.value)


@pytest.mark.parametrize("layer", ["public", "held-overlay"])
def test_named_layers_refuse_a_layer_value_that_reads_a_file(defaults, tmp_path, layer) -> None:
    reference = 'agent_id = "@read_file /nowhere/CANARY"\n'
    public = _public(tmp_path)
    overlay = None
    if layer == "public":
        public.write_text(reference, encoding="utf-8")
    else:
        overlay = reference.encode()

    with pytest.raises(StorefrontLayerError) as refused:
        _settings(defaults, StorefrontLayers(public=(public,), overlay=overlay))

    assert "@read_file" in str(refused.value)
    assert "CANARY" not in str(refused.value)


@pytest.mark.parametrize(
    "line",
    [
        'secrets_for_dynaconf = "/nowhere/CANARY"',
        'core_loaders_for_dynaconf = ["JSON"]',
        "environments_for_dynaconf = true",
    ],
)
def test_named_layers_refuse_a_loader_control_stated_in_a_layer(defaults, tmp_path, line) -> None:
    public = _public(tmp_path)
    public.write_text(line + "\n", encoding="utf-8")

    with pytest.raises(StorefrontLayerError) as refused:
        _settings(defaults, StorefrontLayers(public=(public,)))

    assert line.split(" ")[0] in str(refused.value)
    assert "CANARY" not in str(refused.value)


@pytest.mark.parametrize(
    "where",
    ["layer", "environment"],
)
def test_named_layers_refuse_an_escaped_file_reference(
    defaults, tmp_path, monkeypatch, where
) -> None:
    public = _public(tmp_path)
    if where == "layer":
        public.write_text('agent_id = "\\u0040read_file /nowhere/CANARY"\n', encoding="utf-8")
    else:
        monkeypatch.setenv(f"{PREFIX}_AGENT_ID", '@json "\\u0040read_file /nowhere/CANARY"')

    with pytest.raises(StorefrontLayerError) as refused:
        _settings(defaults, StorefrontLayers(public=(public,)))

    assert "CANARY" not in str(refused.value)


def test_a_comment_mentioning_a_file_reference_is_read(defaults, tmp_path) -> None:
    public = _public(tmp_path)
    public.write_text('# never use @read_file\nagent_id = "operator"\n', encoding="utf-8")

    assert _settings(defaults, StorefrontLayers(public=(public,))).agent_id == "operator"


def test_named_layers_refuse_a_file_reference_continued_over_a_line(
    defaults, tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv(f"{PREFIX}_AGENT_ID", '"""@read_\\\nfile /nowhere/CANARY"""')

    with pytest.raises(StorefrontLayerError) as refused:
        _settings(defaults, StorefrontLayers(public=(_public(tmp_path),)))

    assert f"{PREFIX}_AGENT_ID" in str(refused.value)
    assert "CANARY" not in str(refused.value)
