"""The registry signs only with the credential its configured file holds.

The lifespan is entered directly over the suite's migrated database, with the
registry's own startup configuration, so the refusal is the one a deployment
whose mounted credential holds another key meets: before the registry binds
its signer or serves anything, naming the file and the configured principal,
never the credential.
"""

from __future__ import annotations

import base64

import pytest
from market_identity.credential_file import CredentialFileError

from core_registry.config import settings
from core_registry.main import api, lifespan
from tests.integration.conftest import configure_startup


async def test_a_credential_file_holding_another_key_refuses_startup(
    tmp_path, monkeypatch, registry_database, registry_authority
) -> None:
    configure_startup(tmp_path, monkeypatch, registry_database, registry_authority)
    other = base64.urlsafe_b64encode(bytes([7]) * 32).rstrip(b"=").decode()
    credential_file = tmp_path / "another-credential"
    credential_file.write_text(other, encoding="utf-8")
    monkeypatch.setattr(settings, "registry_authority_credential_file", str(credential_file))

    with pytest.raises(CredentialFileError, match="another principal") as refused:
        async with lifespan(api):
            pass

    message = str(refused.value)
    assert str(credential_file) in message
    assert registry_authority.identity.identifier in message
    assert other not in message
