from __future__ import annotations

import base64

import pytest
from market_identity import Ed25519Signer

from core_storefront.identity_config import IdentityConfig, resolve_storefront_signer

# Deterministic development seeds; never used on any network.
EXPECTED = Ed25519Signer(bytes(range(32)))
OTHER_SEED = bytes(range(1, 33))


def _credential(seed: bytes) -> str:
    return base64.urlsafe_b64encode(seed).rstrip(b"=").decode()


def _config(credential_file: str | None) -> IdentityConfig:
    return IdentityConfig(
        scheme=EXPECTED.identity.scheme,
        identifier=EXPECTED.identity.identifier,
        credential_file=credential_file,
    )


def test_the_signer_is_built_from_the_named_file(tmp_path) -> None:
    path = tmp_path / "credential"
    path.write_text(_credential(bytes(range(32))) + "\n", encoding="utf-8")
    config = _config(str(path))

    signer = resolve_storefront_signer(config)

    assert signer.identity == EXPECTED.identity
    assert _credential(bytes(range(32))) not in repr(config)
    assert _credential(bytes(range(32))) not in config.model_dump_json()


def test_a_file_holding_another_key_is_refused_naming_the_principal(tmp_path) -> None:
    path = tmp_path / "credential"
    path.write_text(_credential(OTHER_SEED), encoding="utf-8")

    with pytest.raises(ValueError, match="another principal") as refused:
        resolve_storefront_signer(_config(str(path)))

    assert EXPECTED.identity.identifier in str(refused.value)
    assert _credential(OTHER_SEED) not in str(refused.value)


def test_a_configuration_naming_no_credential_file_is_refused_naming_the_setting() -> None:
    with pytest.raises(ValueError, match=r"Identity\.credential_file is required"):
        resolve_storefront_signer(_config(None))
