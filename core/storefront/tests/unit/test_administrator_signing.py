"""The signers a compute storefront's CLI sends administrator and seller
commands with."""

from __future__ import annotations

import base64

import pytest
from market_identity import (
    CredentialProviderRegistry,
    CredentialReference,
    Ed25519Signer,
    Eip191Signer,
    EnvironmentCredentialProvider,
    IdentityScheme,
    SecretFileCredentialProvider,
    TrustedIdentitySet,
)

from core_storefront.administrator_signing import (
    AdministratorConfig,
    AdministratorSigningError,
    administrator_config,
    administrator_signing,
    refuse_seller_command,
    seller_signer,
)
from core_storefront.identity_config import IdentityConfig
from keyring_provider import DictionaryKeyring

# Deterministic development seeds; never used on any network.
_STOREFRONT_SEED = bytes(range(32))
_OPERATOR_SEED = bytes(range(64, 96))
_STOREFRONT = Ed25519Signer(_STOREFRONT_SEED)
_OPERATOR = Ed25519Signer(_OPERATOR_SEED)
_EIP191_OPERATOR_KEY = bytes(range(96, 128))
_EIP191_OPERATOR = Eip191Signer(_EIP191_OPERATOR_KEY)


def _operator_config(reference: CredentialReference, scheme: str = "ed25519"):
    return AdministratorConfig(scheme=scheme, credential=reference)


def _encoded(seed: bytes) -> str:
    return base64.urlsafe_b64encode(seed).rstrip(b"=").decode()


def _registry(*, keyring: dict[str, str] | None = None, environ=None):
    return CredentialProviderRegistry(
        (
            DictionaryKeyring(keyring),
            SecretFileCredentialProvider(),
            EnvironmentCredentialProvider(environ or {}),
        )
    )


@pytest.fixture
def storefront(tmp_path) -> IdentityConfig:
    path = tmp_path / "storefront.key"
    path.write_text(_encoded(_STOREFRONT_SEED) + "\n", encoding="utf-8")
    return IdentityConfig(
        scheme=_STOREFRONT.identity.scheme,
        identifier=_STOREFRONT.identity.identifier,
        credential_file=str(path),
    )


def _operator_file(tmp_path) -> CredentialReference:
    path = tmp_path / "operator" / "administrator.key"
    path.parent.mkdir(mode=0o700)
    path.write_text(_encoded(_OPERATOR_SEED) + "\n", encoding="utf-8")
    path.chmod(0o600)
    return CredentialReference(provider="secret_file.v1", locator=str(path))


def _references(tmp_path):
    return {
        "secret_file.v1": (_operator_file(tmp_path), _registry()),
        "keyring.v1": (
            CredentialReference(provider="keyring.v1", locator="arkhai/operator"),
            _registry(keyring={"arkhai/operator": _encoded(_OPERATOR_SEED)}),
        ),
        "environment.v1": (
            CredentialReference(provider="environment.v1", locator="ARKHAI_OPERATOR_KEY"),
            _registry(environ={"ARKHAI_OPERATOR_KEY": _encoded(_OPERATOR_SEED)}),
        ),
    }


@pytest.mark.parametrize("provider", ["secret_file.v1", "keyring.v1", "environment.v1"])
def test_an_operator_credential_signs_administrator_commands_expecting_the_storefront(
    storefront, tmp_path, provider
) -> None:
    reference, registry = _references(tmp_path)[provider]

    signing = administrator_signing(
        storefront, _operator_config(reference), registry=registry
    )

    assert signing.signer.identity == _OPERATOR.identity
    assert signing.expected_publishers == TrustedIdentitySet(
        identities=(_STOREFRONT.identity,)
    )
    assert signing.operator_reference == reference


def test_an_eip191_operator_credential_signs_in_the_scheme_its_configuration_states(
    storefront,
) -> None:
    reference = CredentialReference(provider="keyring.v1", locator="arkhai/operator")
    registry = _registry(keyring={"arkhai/operator": _EIP191_OPERATOR_KEY.hex()})

    signing = administrator_signing(
        storefront, _operator_config(reference, "eip191"), registry=registry
    )

    assert signing.signer.identity == _EIP191_OPERATOR.identity


def test_a_key_not_of_the_stated_scheme_is_refused_naming_the_scheme(storefront) -> None:
    reference = CredentialReference(provider="keyring.v1", locator="arkhai/operator")
    registry = _registry(keyring={"arkhai/operator": _EIP191_OPERATOR_KEY.hex()})

    with pytest.raises(AdministratorSigningError) as refused:
        administrator_signing(storefront, _operator_config(reference), registry=registry)

    assert "valid ed25519 secret" in str(refused.value)
    assert "[Administrator]" in str(refused.value)
    assert _EIP191_OPERATOR_KEY.hex() not in str(refused.value)


def test_with_no_operator_credential_both_signers_are_the_storefronts(storefront) -> None:
    administrator = administrator_config(None)

    signing = administrator_signing(storefront, administrator)
    seller = seller_signer(storefront, administrator, command="market-storefront escrow claim")

    assert signing.signer.identity == _STOREFRONT.identity
    assert signing.expected_publishers == TrustedIdentitySet(
        identities=(_STOREFRONT.identity,)
    )
    assert signing.operator_reference is None
    assert seller.identity == _STOREFRONT.identity


def test_a_seller_command_is_refused_in_operator_mode_naming_it_and_its_pod(
    storefront, tmp_path
) -> None:
    reference = _operator_file(tmp_path)

    with pytest.raises(AdministratorSigningError) as refused:
        seller_signer(
            storefront,
            _operator_config(reference),
            command="market-storefront escrow claim",
        )

    message = str(refused.value)
    assert "market-storefront escrow claim" in message
    assert "storefront's pod" in message
    assert reference.fingerprint in message
    assert reference.locator not in message


def test_a_seller_command_doing_other_work_first_is_refused_in_operator_mode_alone(
    tmp_path,
) -> None:
    command = "market-storefront settlement contact redeliver"

    refuse_seller_command(AdministratorConfig(), command=command)
    with pytest.raises(AdministratorSigningError, match="storefront's pod") as refused:
        refuse_seller_command(
            _operator_config(_operator_file(tmp_path)), command=command
        )

    assert command in str(refused.value)


def test_a_missing_operator_credential_is_refused_naming_its_fingerprint(
    storefront, tmp_path
) -> None:
    reference = CredentialReference(
        provider="secret_file.v1", locator=str(tmp_path / "absent.key")
    )

    with pytest.raises(AdministratorSigningError) as refused:
        administrator_signing(storefront, _operator_config(reference))

    assert reference.fingerprint in str(refused.value)
    assert "[Administrator.credential]" in str(refused.value)


def test_an_operator_credential_that_is_no_key_is_refused_without_its_secret(
    storefront,
) -> None:
    secret = "not-a-key-but-a-secret-all-the-same"
    reference = CredentialReference(provider="environment.v1", locator="ARKHAI_OPERATOR_KEY")

    with pytest.raises(AdministratorSigningError) as refused:
        administrator_signing(
            storefront,
            _operator_config(reference),
            registry=_registry(environ={"ARKHAI_OPERATOR_KEY": secret}),
        )

    assert reference.fingerprint in str(refused.value)
    assert secret not in str(refused.value)
    assert refused.value.__cause__ is None


@pytest.mark.parametrize(
    "keys",
    [
        ("scheme", "credential", "provider", "locator"),
        ("Scheme", "Credential", "PROVIDER", "Locator"),
    ],
    ids=["lower", "mixed"],
)
def test_the_section_is_read_as_a_cli_states_it_in_any_case(tmp_path, keys) -> None:
    scheme, credential, provider, locator_key = keys
    locator = str(tmp_path / "administrator.key")

    config = administrator_config(
        {scheme: "eip191", credential: {provider: "secret_file.v1", locator_key: locator}}
    )

    assert config.scheme is IdentityScheme.EIP191
    assert config.credential == CredentialReference(provider="secret_file.v1", locator=locator)


@pytest.mark.parametrize(
    "raw",
    [
        {"scheme": "ed25519", "credential": {"provider": "plaintext.v1", "locator": "/srv/key"}},
        {"scheme": "ed25519", "credential": {"provider": "secret_file.v1", "locator": "relative/key"}},
        {"scheme": "ed25519", "credential": {"provider": "secret_file.v1"}},
        {"key": "/srv/key"},
        {"credential": {"provider": "secret_file.v1", "locator": "/srv/key"}},
        {"scheme": "ed25519"},
        {"scheme": "rsa", "credential": {"provider": "secret_file.v1", "locator": "/srv/key"}},
    ],
    ids=[
        "unknown-provider", "relative-path", "no-locator", "unknown-key",
        "credential-without-scheme", "scheme-without-credential", "unknown-scheme",
    ],
)
def test_a_malformed_section_is_refused_naming_it(raw) -> None:
    with pytest.raises(AdministratorSigningError, match=r"\[Administrator\] is malformed"):
        administrator_config(raw)


def test_a_credential_named_without_a_scheme_is_refused_saying_what_to_state() -> None:
    with pytest.raises(AdministratorSigningError) as refused:
        administrator_config({"credential": {"provider": "secret_file.v1", "locator": "/srv/key"}})

    assert str(refused.value) == (
        "[Administrator] is malformed: credential is named without scheme: "
        "state the operator key's scheme, ed25519 or eip191"
    )


def test_a_credential_without_a_scheme_never_falls_back_to_the_storefront(
    storefront, tmp_path
) -> None:
    unvalidated = AdministratorConfig.model_construct(
        scheme=None, credential=_operator_file(tmp_path)
    )

    with pytest.raises(AdministratorSigningError, match=r"without \[Administrator\] scheme"):
        administrator_signing(storefront, unvalidated)
