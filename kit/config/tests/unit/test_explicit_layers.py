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
