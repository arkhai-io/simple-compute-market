"""``administrator create-key``: an operator's administrator key, generated
exclusively, of which only the principal is returned."""

from __future__ import annotations

import stat

import pytest
from market_identity import (
    CredentialProviderRegistry,
    EnvironmentCredentialProvider,
    SecretFileCredentialProvider,
)

from core_storefront.administrator_key import (
    AdministratorKeyError,
    create_administrator_key,
    parse_credential_reference,
)
from core_storefront.administrator_signing import (
    GENERATED_ADMINISTRATOR_SCHEME,
    operator_signer,
)
from keyring_provider import DictionaryKeyring


def _directory(tmp_path):
    directory = tmp_path / "operator"
    directory.mkdir(mode=0o700)
    return directory


def test_a_key_is_created_owner_only_in_a_file_and_only_its_principal_returned(
    tmp_path,
) -> None:
    path = _directory(tmp_path) / "administrator.key"
    reference = parse_credential_reference(f"secret_file.v1:{path}")

    created = create_administrator_key(reference)

    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert created.principal == operator_signer(reference, GENERATED_ADMINISTRATOR_SCHEME).identity
    assert created.administrator_entry == {
        "principals": [created.principal.model_dump(mode="json")]
    }
    secret = path.read_text(encoding="utf-8").strip()
    assert secret not in repr(created)
    assert secret not in str(created.administrator_entry)


def _keyring_registry(keyring: DictionaryKeyring) -> CredentialProviderRegistry:
    return CredentialProviderRegistry(
        (keyring, SecretFileCredentialProvider(), EnvironmentCredentialProvider({}))
    )


def test_a_key_is_created_in_the_keyring() -> None:
    keyring = DictionaryKeyring()
    registry = _keyring_registry(keyring)
    reference = parse_credential_reference("keyring.v1:arkhai/operator")

    created = create_administrator_key(reference, registry=registry)

    assert created.principal == operator_signer(
        reference, GENERATED_ADMINISTRATOR_SCHEME, registry=registry
    ).identity
    assert keyring.entries["arkhai/operator"] not in repr(created)


def test_an_existing_keyring_entry_is_refused_and_left_untouched() -> None:
    keyring = DictionaryKeyring({"arkhai/operator": "an operator's existing key"})
    reference = parse_credential_reference("keyring.v1:arkhai/operator")

    with pytest.raises(AdministratorKeyError) as refused:
        create_administrator_key(reference, registry=_keyring_registry(keyring))

    assert keyring.entries == {"arkhai/operator": "an operator's existing key"}
    assert reference.fingerprint in str(refused.value)


def test_an_existing_file_is_refused_and_left_untouched(tmp_path) -> None:
    path = _directory(tmp_path) / "administrator.key"
    path.write_text("an operator's existing key\n", encoding="utf-8")
    path.chmod(0o600)
    reference = parse_credential_reference(f"secret_file.v1:{path}")

    with pytest.raises(AdministratorKeyError) as refused:
        create_administrator_key(reference)

    assert path.read_text(encoding="utf-8") == "an operator's existing key\n"
    assert reference.fingerprint in str(refused.value)


def test_the_environment_provider_is_refused_as_read_only(monkeypatch) -> None:
    monkeypatch.delenv("ARKHAI_OPERATOR_KEY", raising=False)
    reference = parse_credential_reference("environment.v1:ARKHAI_OPERATOR_KEY")

    with pytest.raises(AdministratorKeyError) as refused:
        create_administrator_key(reference)

    assert "environment.v1" in str(refused.value)
    assert "read-only" in str(refused.value)
    assert reference.fingerprint in str(refused.value)


@pytest.mark.parametrize(
    "text",
    ["/srv/operator/administrator.key", "plaintext.v1:/srv/key", "secret_file.v1:relative"],
    ids=["no-provider", "unknown-provider", "relative-path"],
)
def test_a_malformed_reference_is_refused(text) -> None:
    with pytest.raises(AdministratorKeyError, match="credential reference"):
        parse_credential_reference(text)
