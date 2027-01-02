"""The storefront configuration the vLLM seller cookbook gives starts a storefront.

Application integration: the cookbook's two TOML blocks are read as the storefront's own
file and its secret overlay, and the real application starts from them, its loops included.
What the cookbook mounts, the credential, the address book and the database, is supplied from
this checkout; nothing the configuration names is reachable.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from unittest.mock import patch

import pytest
from market_alkahest.dev_chain import anvil_address_book_path
from market_config.config_loader import chains_from_config

import apicredits_storefront.container as container
from apicredits_storefront.utils import config as storefront_config
from apicredits_storefront.utils import sqlite_client as sqlite_module
from apicredits_storefront.utils.migrations import migrate_storefront_database
from tests.integration.test_alkahest_release_conditions import _app, _replaced

ROOT = Path(__file__).resolve().parents[5]
COOKBOOK = ROOT / "docs/cookbooks/vllm-apicredits-seller.md"
IDENTITIES = ROOT / "dev-env/identities"


def _documented() -> tuple[dict, dict]:
    """The storefront's file and its secret overlay, in the section that gives them."""

    section = COOKBOOK.read_text(encoding="utf-8").split("\n## Storefront config\n")[1].split("\n## ")[0]
    stated, overlay = re.findall(r"^```toml\n(.*?)^```$", section, re.DOTALL | re.MULTILINE)
    return tomllib.loads(stated), tomllib.loads(overlay)


@pytest.fixture
def documented(tmp_path, monkeypatch) -> dict:
    stated, overlay = _documented()
    stated.update(overlay)
    stated["db_path"] = str(tmp_path / "storefront.db")
    stated["identity"]["credential_file"] = str(IDENTITIES / "api-credits.eip191")
    stated["settlement"]["alkahest"]["address_books"]["anvil"] = str(anvil_address_book_path())
    # The process's database client is made by the first startup.
    monkeypatch.setattr(sqlite_module, "_sqlite_client", None)
    return stated


async def test_the_cookbooks_configuration_starts_a_storefront(documented):
    chains = chains_from_config({"chains": documented["chains"]})
    with _replaced(**documented), patch.dict(storefront_config.CHAINS, chains, clear=True):
        migrate_storefront_database(documented["db_path"])
        app = _app()
        async with app.router.lifespan_context(app):
            assert container.resolved_marketplace_signer.identity.identifier == documented["identity"]["identifier"]


def test_the_cookbook_shares_no_key_with_its_credits_service():
    assert "ADMIN_KEY" not in COOKBOOK.read_text(encoding="utf-8")
    assert set(_documented()[0]["credits"]) == {"service_url", "expected_authorities"}
