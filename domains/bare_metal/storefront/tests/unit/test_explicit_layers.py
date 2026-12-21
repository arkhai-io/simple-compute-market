"""The bare-metal storefront's settings over configuration files named explicitly.

Named files, with the secret overlay as a file or held in memory, give the
settings the storefront reads from its fixed files holding the same bytes, a
list stated in two layers and an environment value included. Every value
below is a development fixture and must never be used on a public network.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from market_config.explicit_layers import StorefrontLayers

from arkhai_bare_metal_storefront.config import load_storefront_settings, settings_source
from storefront_configuration import (
    REGISTRY_URL,
    publishable_configuration,
    write_configuration,
)

CONNECTION = "sc_01JF8Q2W7KEXAMPLE"
REGISTRY_TOKEN = "rk_development_fixture"
OPERATOR_TOML = 'agent_id = "operator-file"\n\n[[DisputeCredential]]\nlabel = "public"\n'
OVERLAY = (
    "[registry.auth]\n"
    f'"{REGISTRY_URL}" = "{REGISTRY_TOKEN}"\n\n'
    "[[DisputeCredential]]\n"
    'label = "overlay"\n\n'
    "[StorefrontConnection.installed]\n"
    f'connection = "{CONNECTION}"\n'
    'case = "introductions"\n'
    "owns = [\n"
    f'  {{ setting = \'registry.auth."{REGISTRY_URL}"\', sha256 = "{"0" * 64}" }},\n'
    "]\n"
)


@pytest.fixture
def fixed_files(monkeypatch, tmp_path) -> Path:
    """The storefront's fixed files, and an environment value over them."""
    directory = write_configuration(
        monkeypatch,
        tmp_path,
        publishable_configuration(tmp_path / "storefront.db"),
        toml=OPERATOR_TOML,
        secrets=OVERLAY,
    )
    monkeypatch.setenv("STOREFRONT_BASE_URL", "http://environment:8000")
    return directory


def _named(fixed: Path, tmp_path: Path) -> Path:
    named = tmp_path / "named"
    named.mkdir()
    for name in ("storefront.toml", "storefront.json", "storefront.secrets.toml"):
        shutil.copyfile(fixed / name, named / name)
    return named


def _away_from_fixed_files(monkeypatch, tmp_path) -> None:
    empty = tmp_path / "empty-xdg"
    (empty / "arkhai").mkdir(parents=True)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(empty))


@pytest.mark.parametrize("overlay_form", ["in memory", "file"])
def test_named_files_give_the_settings_the_fixed_files_do(
    monkeypatch, tmp_path, fixed_files, overlay_form
):
    fixed = settings_source()
    named = _named(fixed_files, tmp_path)
    overlay_path = named / "storefront.secrets.toml"
    overlay = overlay_path.read_bytes() if overlay_form == "in memory" else overlay_path
    _away_from_fixed_files(monkeypatch, tmp_path)

    explicit = settings_source(
        StorefrontLayers(
            public=(named / "storefront.toml", named / "storefront.json"),
            overlay=overlay,
        )
    )

    assert explicit.as_dict() == fixed.as_dict()


def test_named_files_validate_to_the_settings_the_fixed_files_do(monkeypatch, tmp_path):
    fixed_directory = write_configuration(
        monkeypatch,
        tmp_path,
        publishable_configuration(tmp_path / "storefront.db"),
        secrets=OVERLAY.replace('[[DisputeCredential]]\nlabel = "overlay"\n\n', ""),
    )
    fixed = load_storefront_settings()
    named = _named_public_and_overlay(fixed_directory, tmp_path)
    _away_from_fixed_files(monkeypatch, tmp_path)

    explicit = load_storefront_settings(
        settings_source(
            StorefrontLayers(
                public=(named / "storefront.json",),
                overlay=(named / "storefront.secrets.toml").read_bytes(),
            )
        )
    )

    assert explicit == fixed
    assert explicit.storefrontconnection.connection == CONNECTION
    assert explicit.registry.auth == {REGISTRY_URL: REGISTRY_TOKEN}


def _named_public_and_overlay(fixed: Path, tmp_path: Path) -> Path:
    named = tmp_path / "named"
    named.mkdir()
    for name in ("storefront.json", "storefront.secrets.toml"):
        shutil.copyfile(fixed / name, named / name)
    return named
