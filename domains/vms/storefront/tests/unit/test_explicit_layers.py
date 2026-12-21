"""The VM storefront's settings over configuration files named explicitly.

Named files, with the secret overlay as a file or held in memory, give the
settings the storefront reads from its fixed files holding the same bytes, a
list stated in two layers and an environment value included. Every value
below is a development fixture and must never be used on a public network.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from market_config.explicit_layers import StorefrontLayers

from market_storefront.settings_source import settings_source
from market_storefront.utils.config import storefront_connection

CONNECTION = "sc_01JF8Q2W7KEXAMPLE"
REGISTRY_URL = "http://registry.test:8080"
FILES = ("storefront.toml", "storefront.json", "storefront.secrets.toml")
OPERATOR_TOML = (
    'agent_id = "operator-file"\n\n'
    "[registry]\n"
    f'urls = ["{REGISTRY_URL}"]\n\n'
    "[[DisputeCredential]]\n"
    'label = "public"\n'
)
RENDERED_JSON = {
    "base_url": "http://seller:8000",
    "StorefrontConnection": {"environment": "prod"},
}
OVERLAY = (
    "[registry.auth]\n"
    f'"{REGISTRY_URL}" = "rk_development_fixture"\n\n'
    "[[DisputeCredential]]\n"
    'label = "overlay"\n\n'
    "[StorefrontConnection.installed]\n"
    f'connection = "{CONNECTION}"\n'
    'case = "paid"\n'
)


@pytest.fixture
def fixed_files(monkeypatch, tmp_path) -> Path:
    """The storefront's fixed files, and an environment value over them."""
    directory = tmp_path / "xdg" / "arkhai"
    directory.mkdir(parents=True)
    (directory / "storefront.toml").write_text(OPERATOR_TOML, encoding="utf-8")
    (directory / "storefront.json").write_text(json.dumps(RENDERED_JSON), encoding="utf-8")
    (directory / "storefront.secrets.toml").write_text(OVERLAY, encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(directory.parent))
    monkeypatch.setenv("STOREFRONT_AGENT_ID", "environment")
    return directory


@pytest.mark.parametrize("overlay_form", ["in memory", "file"])
def test_named_files_give_the_settings_the_fixed_files_do(
    monkeypatch, tmp_path, fixed_files, overlay_form
):
    fixed = settings_source()
    named = tmp_path / "named"
    named.mkdir()
    for name in FILES:
        shutil.copyfile(fixed_files / name, named / name)
    overlay_path = named / "storefront.secrets.toml"
    overlay = overlay_path.read_bytes() if overlay_form == "in memory" else overlay_path
    empty = tmp_path / "empty-xdg"
    (empty / "arkhai").mkdir(parents=True)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(empty))

    explicit = settings_source(
        StorefrontLayers(
            public=(named / "storefront.toml", named / "storefront.json"),
            overlay=overlay,
        )
    )

    assert explicit.as_dict() == fixed.as_dict()
    assert storefront_connection(explicit) == storefront_connection(fixed)
    assert storefront_connection(explicit).connection == CONNECTION
