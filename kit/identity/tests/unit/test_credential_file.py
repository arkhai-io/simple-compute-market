"""A signing service's credential file and the retired credential variable."""

from __future__ import annotations

import base64

import pytest

from market_identity import Ed25519Signer, Eip191Signer
from market_identity.credential_file import (
    RETIRED_CREDENTIAL_VARIABLE,
    CredentialFileError,
    load_credential_file,
    refuse_retired_credential_variable,
)

from conftest import ED25519_SEED, EIP191_KEY

ED25519_TEXT = base64.urlsafe_b64encode(ED25519_SEED).rstrip(b"=").decode()
EIP191_TEXT = "0x" + EIP191_KEY.hex()
OTHER_EIP191_TEXT = "0x" + bytes([0x11] * 32).hex()


@pytest.mark.parametrize(
    ("credential", "principal"),
    (
        (ED25519_TEXT, Ed25519Signer(ED25519_SEED).identity),
        (EIP191_TEXT, Eip191Signer(EIP191_KEY).identity),
    ),
    ids=("ed25519", "eip191"),
)
def test_each_scheme_loads_with_its_trailing_newline(tmp_path, credential, principal) -> None:
    path = tmp_path / "credential"
    path.write_text(credential + "\n", encoding="utf-8")

    signer = load_credential_file(path, principal)

    assert signer.identity == principal


def test_another_keys_file_is_refused_naming_the_configured_principal(tmp_path) -> None:
    principal = Eip191Signer(EIP191_KEY).identity
    path = tmp_path / "credential"
    path.write_text(OTHER_EIP191_TEXT, encoding="utf-8")

    with pytest.raises(CredentialFileError) as refused:
        load_credential_file(path, principal)

    message = str(refused.value)
    assert f"{principal.scheme.value}:{principal.identifier}" in message
    assert str(path) in message
    assert "another principal" in message
    assert OTHER_EIP191_TEXT not in message
    assert OTHER_EIP191_TEXT[2:] not in message


def test_a_missing_file_is_refused_naming_the_path(tmp_path) -> None:
    principal = Eip191Signer(EIP191_KEY).identity
    path = tmp_path / "absent"

    with pytest.raises(CredentialFileError, match="does not exist") as refused:
        load_credential_file(path, principal)

    assert str(path) in str(refused.value)


def test_an_empty_file_is_refused_naming_the_path(tmp_path) -> None:
    principal = Eip191Signer(EIP191_KEY).identity
    path = tmp_path / "credential"
    path.write_text("\n", encoding="utf-8")

    with pytest.raises(CredentialFileError, match="is empty") as refused:
        load_credential_file(path, principal)

    assert str(path) in str(refused.value)


def test_an_unreadable_path_is_refused_naming_it(tmp_path) -> None:
    principal = Eip191Signer(EIP191_KEY).identity

    with pytest.raises(CredentialFileError, match="cannot be read") as refused:
        load_credential_file(tmp_path, principal)

    assert str(tmp_path) in str(refused.value)


def test_a_file_that_is_not_text_is_refused_without_its_bytes(tmp_path) -> None:
    principal = Eip191Signer(EIP191_KEY).identity
    path = tmp_path / "credential"
    path.write_bytes(b"\xff\xfe" + EIP191_KEY)

    with pytest.raises(CredentialFileError, match="cannot be read: UnicodeDecodeError") as refused:
        load_credential_file(path, principal)

    assert str(path) in str(refused.value)
    assert EIP191_KEY.hex() not in str(refused.value)


def test_a_credential_of_the_wrong_scheme_is_refused_without_its_text(tmp_path) -> None:
    principal = Ed25519Signer(ED25519_SEED).identity
    path = tmp_path / "credential"
    path.write_text(EIP191_TEXT, encoding="utf-8")

    with pytest.raises(CredentialFileError, match="does not hold a ed25519 credential") as refused:
        load_credential_file(path, principal)

    assert EIP191_TEXT not in str(refused.value)
    assert refused.value.__cause__ is None
    assert refused.value.__suppress_context__


def test_no_refusal_carries_the_secret(tmp_path) -> None:
    """Every refusal of a file holding a credential leaves the credential out."""

    eip191 = Eip191Signer(EIP191_KEY).identity
    ed25519 = Ed25519Signer(ED25519_SEED).identity
    path = tmp_path / "credential"
    refusals = []
    for content, principal in (
        (OTHER_EIP191_TEXT, eip191),
        (EIP191_TEXT, ed25519),
        (ED25519_TEXT, eip191),
    ):
        path.write_text(content, encoding="utf-8")
        with pytest.raises(CredentialFileError) as refused:
            load_credential_file(path, principal)
        refusals.append((content, str(refused.value)))

    for content, message in refusals:
        assert content not in message
        assert content.removeprefix("0x") not in message


def test_the_retired_variable_set_is_refused_naming_credential_file() -> None:
    secret = "0x" + "ab" * 32

    with pytest.raises(CredentialFileError) as refused:
        refuse_retired_credential_variable({RETIRED_CREDENTIAL_VARIABLE: secret})

    message = str(refused.value)
    assert "credential_file" in message
    assert RETIRED_CREDENTIAL_VARIABLE in message
    assert secret not in message


def test_the_retired_variable_set_empty_is_refused() -> None:
    with pytest.raises(CredentialFileError, match="credential_file"):
        refuse_retired_credential_variable({RETIRED_CREDENTIAL_VARIABLE: ""})


def test_the_retired_variable_unset_passes() -> None:
    refuse_retired_credential_variable({"XDG_CONFIG_HOME": "/etc/arkhai"})


def test_the_process_environment_is_read_by_default(monkeypatch) -> None:
    monkeypatch.delenv(RETIRED_CREDENTIAL_VARIABLE, raising=False)
    refuse_retired_credential_variable()

    monkeypatch.setenv(RETIRED_CREDENTIAL_VARIABLE, "anything")
    with pytest.raises(CredentialFileError, match="credential_file"):
        refuse_retired_credential_variable()
