"""Render the VM seller stack, ``compose/seller.yml``, and read its storefront's secret overlay.

The storefront reads its secret overlay at ``/etc/arkhai/storefront.secrets.toml``
(its image sets ``XDG_CONFIG_HOME=/etc``). The stack mounts it read-only from the
file ``SELLER_SECRETS_FILE`` names, a copy of the committed
``storefront.secrets.toml.example``, through a long-form bind that never creates a
missing source: Docker would otherwise create a directory there, which the
storefront would not read as its overlay. The variable has no default, so a stack
started without it is refused, naming it. The ``.example`` itself holds no value,
so a copy left as it is starts the storefront as no overlay would.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml


REPO_ROOT = Path(__file__).resolve().parents[2]
STACK = "compose/seller.yml"
EXAMPLE = REPO_ROOT / "storefront.secrets.toml.example"
OVERLAY_TARGET = "/etc/arkhai/storefront.secrets.toml"
SECRETS_VARIABLE = "SELLER_SECRETS_FILE"
# A commented-out table header, or a commented-out key with its empty value.
_COMMENTED_FIELD = re.compile(r'^# (\[\[?[^\]\s]+( [^\]\s]+)?\]\]?|[A-Za-z_"][^\s=]* = .*)$')

# The variables naming the files the stack mounts, each required.
FILE_VARIABLES = (
    "SELLER_CONFIG_PATH",
    "SELLER_SSH_PRIVKEY",
    "SELLER_HOST_DEFINITIONS",
    "SELLER_IDENTITY_CREDENTIAL_FILE",
    "SELLER_PROVISIONING_IDENTITY_CREDENTIAL_FILE",
    SECRETS_VARIABLE,
)
# The public principals the provisioning service pins, each required. The values
# are placeholders: rendering reads them as text and verifies nothing.
PRINCIPAL_VARIABLES = {
    "SELLER_IDENTITY_SCHEME": "ed25519",
    "SELLER_IDENTITY_IDENTIFIER": "render-placeholder",
    "SELLER_PROVISIONING_IDENTITY_SCHEME": "ed25519",
    "SELLER_PROVISIONING_IDENTITY_IDENTIFIER": "render-placeholder",
    "SELLER_PROVISIONING_ADMIN_IDENTITY_SCHEME": "ed25519",
    "SELLER_PROVISIONING_ADMIN_IDENTITY_IDENTIFIER": "render-placeholder",
}


def _compose() -> list[str]:
    binary = os.environ.get("E2E_COMPOSE_BINARY")
    command = [binary] if binary else ["docker", "compose"]
    if not shutil.which(command[0]):
        # CI's packaging job sets COMPOSE_REQUIRED=1, where a skip is a failure.
        if os.environ.get("COMPOSE_REQUIRED") == "1":
            pytest.fail("Docker Compose is required for deployment rendering")
        pytest.skip("Docker Compose is required for deployment rendering")
    return command


def _environment(tmp_path: Path, *, without: str | None = None) -> dict[str, str]:
    """The environment with every variable the stack reads set, each file one in
    ``tmp_path``, but ``without``; none of the caller's own ``SELLER_`` values."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("SELLER_")}
    for variable in FILE_VARIABLES:
        path = tmp_path / variable.lower()
        path.write_text("", encoding="utf-8")
        env[variable] = str(path)
    env.update(PRINCIPAL_VARIABLES)
    if without is not None:
        del env[without]
    return env


def _render(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*_compose(), "-p", "seller-render", "-f", STACK, "config", "--format", "json"],
        cwd=REPO_ROOT, capture_output=True, text=True, env=env,
    )


def test_the_overlay_is_mounted_read_only_from_the_named_file_never_created(tmp_path):
    env = _environment(tmp_path)
    result = _render(env)
    assert result.returncode == 0, result.stderr
    storefront = json.loads(result.stdout)["services"]["seller-storefront"]

    [overlay] = [v for v in storefront["volumes"] if v["target"] == OVERLAY_TARGET]
    assert overlay["type"] == "bind"
    assert overlay["source"] == env[SECRETS_VARIABLE]
    assert overlay["read_only"] is True
    # Compose renders a false `create_host_path` by omitting it, as it renders an
    # unset one, so the committed file is read for the explicit setting too.
    assert overlay.get("bind", {}).get("create_host_path", False) is False
    committed = yaml.safe_load((REPO_ROOT / STACK).read_text(encoding="utf-8"))
    [declared] = [
        v for v in committed["services"]["seller-storefront"]["volumes"]
        if isinstance(v, dict) and v.get("target") == OVERLAY_TARGET
    ]
    assert declared["bind"] == {"create_host_path": False}
    assert declared["source"].startswith("${" + SECRETS_VARIABLE + ":?")


def test_a_stack_without_the_overlay_variable_is_refused_naming_it(tmp_path):
    result = _render(_environment(tmp_path, without=SECRETS_VARIABLE))

    assert result.returncode != 0
    assert SECRETS_VARIABLE in result.stderr
    assert "storefront.secrets.toml.example" in result.stderr


def test_the_example_overlay_holds_no_value():
    overlay = tomllib.loads(EXAMPLE.read_text(encoding="utf-8"))

    # Every field is commented out: no table and no key reaches the storefront.
    assert overlay == {}


def test_the_example_names_every_field_the_overlay_may_hold():
    # The commented-out fields, read back as TOML with their comment marks removed:
    # each line that is a whole table header or a key's assignment, not prose.
    text = EXAMPLE.read_text(encoding="utf-8")
    uncommented = "\n".join(
        line[2:] for line in text.splitlines() if _COMMENTED_FIELD.match(line)
    )
    named = tomllib.loads(uncommented.replace("<sink name>", "sink"))

    # This test's own list of the settings the VM storefront marks secret, and the
    # connection marker: a setting newly marked secret does not fail it.

    assert set(named["registry"]["auth"]) == {"https://registry.example.com"}
    assert set(named["Wallet"]) == {"private_key"}
    assert set(named["Settlement"]["arkhai_payments"]) == {"api_key"}
    [credential] = named["DisputeCredential"]
    assert set(credential) == {
        "interface", "origin", "account", "record_key", "api_key", "ca_bundle_path",
    }
    assert set(named["introduction_custody"]) == {"keyset"}
    assert set(named["Delivery"]["sink"]) == {"password", "url", "headers", "urls"}
    assert set(named["StorefrontConnection"]["installed"]) == {"connection", "case", "owns"}
    # Even uncommented, each field is empty: the example states a shape, never a value.
    assert all(leaf in ("", [], {}) for leaf in _leaves(named))


def _leaves(value: object) -> list[object]:
    if isinstance(value, dict):
        if not value:
            return [value]
        return [leaf for item in value.values() for leaf in _leaves(item)]
    if isinstance(value, list):
        if not value:
            return [value]
        return [leaf for item in value for leaf in _leaves(item)]
    return [value]
