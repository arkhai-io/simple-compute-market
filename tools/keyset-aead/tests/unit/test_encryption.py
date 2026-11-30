"""Values are encrypted under a keyset with associated data, and a ciphertext's key
id is readable without decrypting."""

from __future__ import annotations

import pytest

from keyset_aead import DecryptionError, Keyset
from tests.keysets import AES256_GCM, key_values, new_builder, text_of

VALUE = b"a value no error may carry"
ASSOCIATED = b'{"record": "first", "slot": "a"}'


def assert_carries_nothing_of(error: DecryptionError, keyset_text: str) -> None:
    """The refusal names neither the value nor any key's material, and hides the
    Tink error it was raised from."""
    message = str(error)
    assert VALUE.decode() not in message
    assert VALUE.hex() not in message
    for form in key_values(keyset_text):
        assert form not in message
    assert error.__cause__ is None
    assert error.__context__ is None or error.__suppress_context__


def test_a_value_round_trips_under_its_associated_data() -> None:
    keyset = Keyset.load(text_of(new_builder()[0]))

    ciphertext = keyset.encrypt(VALUE, ASSOCIATED)

    assert VALUE not in ciphertext
    assert keyset.decrypt(ciphertext, ASSOCIATED) == VALUE


def test_encrypting_a_value_twice_gives_two_ciphertexts() -> None:
    keyset = Keyset.load(text_of(new_builder()[0]))

    assert keyset.encrypt(VALUE, ASSOCIATED) != keyset.encrypt(VALUE, ASSOCIATED)


@pytest.mark.parametrize("other", [b'{"record": "first", "slot": "b"}', b""])
def test_a_ciphertext_presented_with_other_associated_data_is_refused(other: bytes) -> None:
    text = text_of(new_builder()[0])
    keyset = Keyset.load(text)
    ciphertext = keyset.encrypt(VALUE, ASSOCIATED)

    with pytest.raises(DecryptionError) as raised:
        keyset.decrypt(ciphertext, other)

    assert str(raised.value) == "the ciphertext could not be decrypted"
    assert_carries_nothing_of(raised.value, text)


def test_a_forged_ciphertext_is_refused() -> None:
    text = text_of(new_builder()[0])
    keyset = Keyset.load(text)
    ciphertext = bytearray(keyset.encrypt(VALUE, ASSOCIATED))
    ciphertext[-1] ^= 0x01

    with pytest.raises(DecryptionError) as raised:
        keyset.decrypt(bytes(ciphertext), ASSOCIATED)

    assert_carries_nothing_of(raised.value, text)


def test_a_ciphertext_written_under_a_retained_former_primary_decrypts() -> None:
    builder, former = new_builder()
    ciphertext = Keyset.load(text_of(builder)).encrypt(VALUE, ASSOCIATED)
    builder.set_primary_key(builder.add_new_key(AES256_GCM))

    rotated = Keyset.load(text_of(builder))

    assert rotated.primary_key_id != former
    assert former in rotated.key_ids
    assert rotated.decrypt(ciphertext, ASSOCIATED) == VALUE


def test_a_ciphertext_written_under_a_removed_key_is_refused() -> None:
    builder, former = new_builder()
    ciphertext = Keyset.load(text_of(builder)).encrypt(VALUE, ASSOCIATED)
    builder.set_primary_key(builder.add_new_key(AES256_GCM))
    builder.delete_key(former)
    text = text_of(builder)

    with pytest.raises(DecryptionError) as raised:
        Keyset.load(text).decrypt(ciphertext, ASSOCIATED)

    assert_carries_nothing_of(raised.value, text)


def test_a_ciphertext_names_the_key_it_was_written_under() -> None:
    builder, first = new_builder()
    second = builder.add_new_key(AES256_GCM)
    keyset = Keyset.load(text_of(builder))

    assert keyset.primary_key_id == first
    assert keyset.key_ids == frozenset({first, second})
    assert keyset.key_id_of(keyset.encrypt(VALUE, ASSOCIATED)) == first


def test_a_stored_ciphertext_names_a_key_the_keyset_lacks() -> None:
    builder, former = new_builder()
    ciphertext = Keyset.load(text_of(builder)).encrypt(VALUE, ASSOCIATED)
    builder.set_primary_key(builder.add_new_key(AES256_GCM))
    builder.delete_key(former)

    keyset = Keyset.load(text_of(builder))

    assert keyset.key_id_of(ciphertext) == former
    assert former not in keyset.key_ids


@pytest.mark.parametrize("ciphertext", [
    b"",
    b"\x01\x00\x00",
    b"\x00\x12\x34\x56\x78" + b"\x00" * 28,
    b"\x02\x12\x34\x56\x78" + b"\x00" * 28,
], ids=["empty", "too-short", "legacy-start-byte", "unknown-start-byte"])
def test_a_token_that_does_not_begin_with_a_key_id_is_refused(ciphertext: bytes) -> None:
    keyset = Keyset.load(text_of(new_builder()[0]))

    with pytest.raises(DecryptionError, match="^the ciphertext does not begin with a key id$"):
        keyset.key_id_of(ciphertext)
