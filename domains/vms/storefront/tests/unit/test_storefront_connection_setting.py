"""`[StorefrontConnection]` as the VM storefront's settings state it.

Read from a Dynaconf source as the storefront's loader builds one: absent, the
storefront has no connection; stated, its marker is the connection it loads. A
malformed marker's refusal is the shared model's, and startup refusing on it is
tests/integration/test_storefront_connection_status.py's.
"""

from __future__ import annotations

from dynaconf import Dynaconf

from market_storefront.utils.config import storefront_connection

CONNECTION = "sc_01JF8Q2W7KEXAMPLE"


def _source(section: dict | None = None) -> Dynaconf:
    source = Dynaconf(environments=False)
    if section is not None:
        source.set("StorefrontConnection", section)
    return source


def test_a_storefront_with_no_section_loads_no_connection() -> None:
    assert storefront_connection(_source()).connection is None


def test_the_marker_names_the_connection_the_storefront_loads() -> None:
    config = storefront_connection(
        _source({"Installed": {"Connection": CONNECTION, "Case": "paid"}})
    )

    assert config.connection == CONNECTION
    assert config.installed is not None and config.installed.case == "paid"

