"""Re-encryption is verified."""

from __future__ import annotations

import pytest
from tink import aead

from keyset_aead import DecryptionError, Keyset, ReencryptionError
from tests.keysets import AES256_GCM, new_builder, text_of

VALUE = b"a retained value"
ASSOCIATED = b'{"record": "first", "slot": "a"}'


def test_a_ciphertext_under_a_retired_primary_is_reencrypted_under_the_primary() -> None:
    builder, former = new_builder()
    ciphertext = Keyset.load(text_of(builder)).encrypt(VALUE, ASSOCIATED)
    builder.set_primary_key(builder.add_new_key(AES256_GCM))
    rotated = Keyset.load(text_of(builder))

    replacement = rotated.reencrypt(ciphertext, ASSOCIATED)

    assert replacement is not None
    assert rotated.key_id_of(ciphertext) == former
    assert rotated.key_id_of(replacement) == rotated.primary_key_id
    assert rotated.decrypt(replacement, ASSOCIATED) == VALUE


def test_the_reencrypted_ciphertext_is_bound_to_the_same_associated_data() -> None:
    builder, _ = new_builder()
    ciphertext = Keyset.load(text_of(builder)).encrypt(VALUE, ASSOCIATED)
    builder.set_primary_key(builder.add_new_key(AES256_GCM))
    rotated = Keyset.load(text_of(builder))

    replacement = rotated.reencrypt(ciphertext, ASSOCIATED)

    assert replacement is not None
    with pytest.raises(DecryptionError):
        rotated.decrypt(replacement, b'{"record": "first", "slot": "b"}')


def test_a_ciphertext_already_under_the_primary_needs_nothing() -> None:
    keyset = Keyset.load(text_of(new_builder()[0]))

    assert keyset.reencrypt(keyset.encrypt(VALUE, ASSOCIATED), ASSOCIATED) is None


def test_a_ciphertext_under_a_removed_key_is_refused_rather_than_reencrypted() -> None:
    builder, former = new_builder()
    ciphertext = Keyset.load(text_of(builder)).encrypt(VALUE, ASSOCIATED)
    builder.set_primary_key(builder.add_new_key(AES256_GCM))
    builder.delete_key(former)

    with pytest.raises(DecryptionError):
        Keyset.load(text_of(builder)).reencrypt(ciphertext, ASSOCIATED)


class CorruptingPrimitive:
    """Tink's primitive, but writing a value other than the one it is given: a
    re-encryption through it produces a ciphertext that decrypts, to the wrong
    value."""

    def __init__(self, primitive: aead.Aead) -> None:
        self._primitive = primitive

    def encrypt(self, plaintext: bytes, associated_data: bytes) -> bytes:
        return bytes(self._primitive.encrypt(plaintext + b"!", associated_data))

    def decrypt(self, ciphertext: bytes, associated_data: bytes) -> bytes:
        return bytes(self._primitive.decrypt(ciphertext, associated_data))


def test_a_reencryption_that_does_not_decrypt_to_the_original_value_returns_nothing() -> None:
    builder, former = new_builder()
    ciphertext = Keyset.load(text_of(builder)).encrypt(VALUE, ASSOCIATED)
    primary = builder.add_new_key(AES256_GCM)
    builder.set_primary_key(primary)
    keyset = Keyset(CorruptingPrimitive(builder.keyset_handle().primitive(aead.Aead)),
                    primary, frozenset({former, primary}))

    with pytest.raises(ReencryptionError, match="does not decrypt to the original value"):
        keyset.reencrypt(ciphertext, ASSOCIATED)


class UnreadablePrimitive:
    """Tink's primitive, but writing ciphertexts no key decrypts."""

    def __init__(self, primitive: aead.Aead) -> None:
        self._primitive = primitive

    def decrypt(self, ciphertext: bytes, associated_data: bytes) -> bytes:
        return bytes(self._primitive.decrypt(ciphertext, associated_data))

    def encrypt(self, plaintext: bytes, associated_data: bytes) -> bytes:
        written = bytearray(self._primitive.encrypt(plaintext, associated_data))
        written[-1] ^= 0x01
        return bytes(written)


def test_a_reencryption_that_does_not_decrypt_returns_nothing_and_is_not_a_decryption_error() -> None:
    builder, former = new_builder()
    ciphertext = Keyset.load(text_of(builder)).encrypt(VALUE, ASSOCIATED)
    primary = builder.add_new_key(AES256_GCM)
    builder.set_primary_key(primary)
    keyset = Keyset(UnreadablePrimitive(builder.keyset_handle().primitive(aead.Aead)),
                    primary, frozenset({former, primary}))

    with pytest.raises(ReencryptionError, match="does not decrypt to the original value") as raised:
        keyset.reencrypt(ciphertext, ASSOCIATED)

    assert not isinstance(raised.value, DecryptionError)
