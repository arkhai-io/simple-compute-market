"""Authenticated encryption with associated data under a Tink keyset.

What this adds to Tink is what Tink's Python package leaves to its user: a policy
over the keysets it admits, reading a ciphertext's key id from its prefix without
decrypting, verified re-encryption under the primary key, and errors that name
the problem and never carry key material or plaintext.
"""

from __future__ import annotations

from typing import Protocol

import tink
from tink import aead, cleartext_keyset_handle
from tink.proto import aes_gcm_pb2, tink_pb2

aead.register()

_AES_GCM_TYPE_URL = "type.googleapis.com/google.crypto.tink.AesGcmKey"
_AES_256_KEY_BYTES = 32

# Tink's TINK output prefix: one start byte, then the writing key's id as four
# big-endian bytes. Only keys with this prefix are admitted, so every ciphertext
# a loaded keyset writes begins with it.
_PREFIX_START = 0x01
_PREFIX_BYTES = 5


class KeysetError(Exception):
    """A keyset was refused. The message says why, and never carries the keyset's
    text or any key material."""


class DecryptionError(Exception):
    """A ciphertext was refused: it was moved, forged, written under associated
    data other than that given, written under a key the keyset does not hold, or
    is not a ciphertext a keyset of this component writes. The message names no
    value and no key material."""


class ReencryptionError(Exception):
    """A re-encrypted ciphertext did not decrypt, or decrypted to another value
    than the one it was made from, so nothing was returned to store. The value
    it was made from did decrypt, which tells this apart from a
    `DecryptionError`."""


class Primitive(Protocol):
    """The authenticated-encryption operations a `Keyset` performs, which Tink's
    AEAD primitive answers."""

    def encrypt(self, plaintext: bytes, associated_data: bytes) -> bytes: ...

    def decrypt(self, ciphertext: bytes, associated_data: bytes) -> bytes: ...


class Keyset:
    """A loaded keyset: it encrypts under its primary key, and decrypts under
    whichever of its enabled keys a ciphertext names."""

    def __init__(self, primitive: Primitive, primary_key_id: int, key_ids: frozenset[int]) -> None:
        self._primitive = primitive
        self._primary_key_id = primary_key_id
        self._key_ids = key_ids

    @classmethod
    def load(cls, text: str) -> Keyset:
        """Load a cleartext keyset in Tink's JSON format, refusing one this
        component does not admit with a `KeysetError` saying which rule it broke.

        Every key holding key material is judged, whatever its status, since
        enabling it is an edit of the keyset text alone; a destroyed key whose
        material is gone decrypts nothing, so it is held to nothing.
        """
        if not text.strip():
            raise KeysetError("the keyset text is empty")
        try:
            keyset = tink.JsonKeysetReader(text).read()
        except tink.TinkError:
            # Tink's message quotes the text it could not parse.
            raise KeysetError("the keyset text is not a Tink JSON keyset") from None
        if not keyset.key:
            raise KeysetError("the keyset holds no keys")
        for key in keyset.key:
            if key.status != tink_pb2.DESTROYED or key.HasField("key_data"):
                _admit_key(key)
        key_ids = frozenset(key.key_id for key in keyset.key if key.status == tink_pb2.ENABLED)
        if keyset.primary_key_id not in key_ids:
            raise KeysetError("the keyset has no enabled primary key")
        primitive = cleartext_keyset_handle.from_keyset(keyset).primitive(aead.Aead)
        return cls(primitive, keyset.primary_key_id, key_ids)

    @property
    def primary_key_id(self) -> int:
        """The id of the key every new ciphertext is written under."""
        return self._primary_key_id

    @property
    def key_ids(self) -> frozenset[int]:
        """The ids of the keys a ciphertext may be decrypted under."""
        return self._key_ids

    def encrypt(self, plaintext: bytes, associated_data: bytes) -> bytes:
        """Encrypt `plaintext` under the primary key, bound to `associated_data`.

        Ciphertexts are randomized: encrypting one value twice gives two different
        ciphertexts, so equal values are compared after decryption.
        """
        return self._primitive.encrypt(plaintext, associated_data)

    def decrypt(self, ciphertext: bytes, associated_data: bytes) -> bytes:
        """Decrypt `ciphertext` under the key it names, given the associated data
        it was written with."""
        try:
            return self._primitive.decrypt(ciphertext, associated_data)
        except tink.TinkError:
            raise DecryptionError("the ciphertext could not be decrypted") from None

    def key_id_of(self, ciphertext: bytes) -> int:
        """The id of the key `ciphertext` was written under, read from its prefix
        without decrypting it; the key need not be one this keyset holds."""
        if len(ciphertext) < _PREFIX_BYTES or ciphertext[0] != _PREFIX_START:
            raise DecryptionError("the ciphertext does not begin with a key id")
        return int.from_bytes(ciphertext[1:_PREFIX_BYTES], "big")

    def reencrypt(self, ciphertext: bytes, associated_data: bytes) -> bytes | None:
        """A ciphertext of the same value under the primary key, or `None` when
        `ciphertext` is already under it.

        The new ciphertext is returned only once it has been decrypted and found
        equal to the original value, so a caller replacing a stored ciphertext
        with it never replaces a readable value with an unreadable or different
        one.
        """
        if self.key_id_of(ciphertext) == self._primary_key_id:
            return None
        plaintext = self.decrypt(ciphertext, associated_data)
        replacement = self.encrypt(plaintext, associated_data)
        try:
            verified = self.decrypt(replacement, associated_data) == plaintext
        except DecryptionError:
            verified = False
        if not verified:
            raise ReencryptionError("the re-encrypted ciphertext does not decrypt to the original value")
        return replacement


def _admit_key(key: tink_pb2.Keyset.Key) -> None:
    """Refuse a key this component does not admit."""
    if (key.key_data.type_url != _AES_GCM_TYPE_URL
            or key.key_data.key_material_type != tink_pb2.KeyData.SYMMETRIC):
        raise KeysetError(f"key {key.key_id} is not an AES-256-GCM AEAD key")
    if key.output_prefix_type == tink_pb2.RAW:
        raise KeysetError(
            f"key {key.key_id} has a raw output prefix: its ciphertexts would name no key")
    if key.output_prefix_type != tink_pb2.TINK:
        raise KeysetError(
            f"key {key.key_id} has a {tink_pb2.OutputPrefixType.Name(key.output_prefix_type)} "
            "output prefix: only keys whose ciphertexts begin with Tink's prefix are admitted")
    # Tink validates a key's material only when it builds a primitive over it as
    # an enabled key, so the key is judged alone, enabled, whatever its status.
    alone = tink_pb2.Keyset(primary_key_id=key.key_id)
    alone.key.add().CopyFrom(key)
    alone.key[0].status = tink_pb2.ENABLED
    try:
        cleartext_keyset_handle.from_keyset(alone).primitive(aead.Aead)
    except tink.TinkError:
        raise KeysetError(f"key {key.key_id} does not hold valid AES-GCM key material") from None
    # Tink's AES-GCM accepts 128-bit keys too; the material has just been
    # validated, so it parses.
    if len(aes_gcm_pb2.AesGcmKey.FromString(key.key_data.value).key_value) != _AES_256_KEY_BYTES:
        raise KeysetError(f"key {key.key_id} is not an AES-256-GCM key")
