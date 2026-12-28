"""The settings the committed stack profiles give the service, read by its loader.

``dev-env/apicredits/`` holds the profile every stack loads and the one the
end-to-end lane loads after it, which names only the role it adds: Dynaconf
merges the two ``trusted_principals`` tables.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from apicredits_service.config import Settings
from apicredits_service.settings_source import load_settings_source

PROFILES = Path(__file__).resolve().parents[5] / "dev-env" / "apicredits"
SELLER = [{"scheme": "eip191", "identifier": "0x90f79bf6eb2c4f870365e785982e1f101e93b906"}]
SERVICE = [{"scheme": "ed25519", "identifier": "w75DsOFODAFDR0gVcITNTSeEvG_SRQU9GyTulF2w7IM"}]
ADMIN = [{"scheme": "eip191", "identifier": "0xa0ee7a142d267c1f36714e4a8f75612f20a79720"}]


def _loaded(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, profiles: str) -> Settings:
    """The settings under ``profiles``, with nothing in the override layer: no
    variable and, Dynaconf looking for them in an empty directory, no dotenv file."""
    for name in [name for name in os.environ if name.startswith("APICREDITS_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("CONFIG_DIRECTORY", str(PROFILES))
    monkeypatch.setenv("ACTIVE_PROFILES", profiles)
    monkeypatch.setenv("ROOT_PATH_FOR_DYNACONF", str(tmp_path))
    return Settings(load_settings_source())


def _roles(settings: Settings) -> dict[str, list[dict[str, str]]]:
    return {
        role: [dict(principal) for principal in principals]
        for role, principals in settings.trusted_principals.items()
    }


def test_the_stack_profile_states_the_stacks_settings(monkeypatch, tmp_path) -> None:
    settings = _loaded(monkeypatch, tmp_path, "stack")

    assert settings.database_url == "sqlite:////app/data/apicredits.db"
    assert settings.storefront_admin_key_file == "/run/secrets/arkhai/api-credits-admin-key"
    assert settings.site_signing_key_file == "/run/secrets/arkhai/api-credits-service/credential"
    assert _roles(settings) == {"seller": SELLER, "service": SERVICE, "admin": []}
    assert settings.configured_time_source is None


def test_the_lane_profile_adds_its_operator_and_injected_time(monkeypatch, tmp_path) -> None:
    settings = _loaded(monkeypatch, tmp_path, "stack,lane-time")

    assert _roles(settings) == {"seller": SELLER, "service": SERVICE, "admin": ADMIN}
    assert settings.configured_time_source == "injected"
    assert settings.database_url == "sqlite:////app/data/apicredits.db"
