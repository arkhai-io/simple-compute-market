"""Invalid Alkahest model lists refuse startup before persistence or workers."""

from __future__ import annotations

import pytest
from market_settlement_runtime import SettlementConfigurationError
from market_identity import Ed25519Signer

import market_storefront.server as server
from market_storefront import lifecycle
from market_storefront.domain_runtime import (
    build_vm_storefront_domain,
    build_vm_storefront_registry,
)
from market_storefront.utils import sqlite_client as sqlite_module
from tests._settings_overrides import replaced_setting
from tests.credential_files import credential_file

# A deterministic development key; never used on any network.
SEED = b"\x75" * 32
SIGNER = Ed25519Signer(SEED)


@pytest.mark.parametrize("enabled", [True, False])
async def test_duplicate_release_models_refuse_startup(
    tmp_path, monkeypatch, enabled
):
    # The process's database client is created by the first startup; this test
    # starts from none and leaves none behind.
    monkeypatch.setattr(sqlite_module, "_sqlite_client", None)
    db_path = tmp_path / "storefront.db"
    app = server.build_vm_storefront_app(
        registry=build_vm_storefront_registry(build_vm_storefront_domain())
    )
    settlement = {
        "schema_version": 1,
        "priority": ["alkahest.v1"] if enabled else [],
        "alkahest": {
            "enabled": enabled,
            "release_models": ["recipient", "recipient"],
            # A development address; never used on a public network.
        },
    }
    with (
        replaced_setting("settlement", settlement),
        replaced_setting("db_path", str(db_path)),
        replaced_setting(
            "identity.principal", SIGNER.identity.model_dump(mode="json")
        ),
        replaced_setting("identity.credential_file", credential_file(tmp_path, SEED)),
    ):
        with pytest.raises(SettlementConfigurationError, match="Settlement.alkahest"):
            async with app.router.lifespan_context(app):
                pass

    assert getattr(app.state, "storefront_container", None) is None
    assert sqlite_module._sqlite_client is None
    assert not db_path.exists()
    assert lifecycle.loop_states() == {}
