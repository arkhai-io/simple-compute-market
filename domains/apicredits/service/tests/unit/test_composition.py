"""The service composes the site ledger over the pool authority's reader.

The ledger learns every pool fact from the reader it is built with. This
service delivers quotas through no host, so its reader carries no host
requirement and no pool needs a host: a requirement here would refuse every
quota declaration, which names none. Its provider declares no default delivery
deadline either, so a quota pool stating none of its own resolves none.

Its configuration takes the admin key from its own settings alone, never from the
storefront configuration file its environment names.
"""

from __future__ import annotations

import runpy
from pathlib import Path

import pytest
from market_resource_pools import ResourcePoolFacts
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from apicredits_service.container import build_capacity_ledger


def test_the_ledger_reads_pools_through_a_reader_with_no_host_requirement():
    session_factory = sessionmaker(bind=create_engine("sqlite://"))

    ledger = build_capacity_ledger(session_factory)

    assert isinstance(ledger._pool_facts, ResourcePoolFacts)
    assert ledger._pool_facts.host_requirement is None
    assert ledger._session_factory is session_factory


def test_the_ledgers_reader_supplies_no_provider_delivery_deadline():
    ledger = build_capacity_ledger(sessionmaker(bind=create_engine("sqlite://")))

    assert ledger._pool_facts.delivery_deadlines is None


def test_a_storefront_file_the_environment_names_gives_the_service_no_admin_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    storefront = tmp_path / "storefront.toml"
    storefront.write_text('admin_api_key = "synthetic-storefront-key"\n', encoding="utf-8")
    monkeypatch.setenv("STOREFRONT_TOML_PATH", str(storefront))
    monkeypatch.setenv("CONFIG_DIRECTORY", str(tmp_path))
    # Dynaconf looks for its dotenv files here, never in the runner's own directories.
    monkeypatch.setenv("ROOT_PATH_FOR_DYNACONF", str(tmp_path))
    for name in (
        "ACTIVE_PROFILES",
        "APICREDITS_STOREFRONT_ADMIN_KEY",
        "APICREDITS_STOREFRONT_ADMIN_KEY_FILE",
    ):
        monkeypatch.delenv(name, raising=False)

    # The module resolves its secrets as it is imported, so it runs afresh here.
    configured = runpy.run_module("apicredits_service.config")

    assert configured["settings"].storefront_admin_key == ""
