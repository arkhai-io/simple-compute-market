"""Read the committed ``storefront.secrets.toml.example``.

The VM storefront's secret overlay is copied from it. It holds no value, so a copy
left as it is starts the storefront as no overlay would, and it names every field
the overlay may hold.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = REPO_ROOT / "storefront.secrets.toml.example"
# A commented-out table header, or a commented-out key with its empty value.
_COMMENTED_FIELD = re.compile(r'^# (\[\[?[^\]\s]+( [^\]\s]+)?\]\]?|[A-Za-z_"][^\s=]* = .*)$')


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
