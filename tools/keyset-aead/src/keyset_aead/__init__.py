"""Authenticated encryption with associated data under a Tink keyset.

Ciphertexts name the key they were written under, so a keyset holding a former
primary key still reads what that key wrote, a caller can count what each key
holds without decrypting, and verified re-encryption moves a value under the
primary key. Keysets are generated and edited with Tinkey, Tink's own tool.
"""

from keyset_aead.keyset import DecryptionError, Keyset, KeysetError, Primitive, ReencryptionError

__all__ = ["DecryptionError", "Keyset", "KeysetError", "Primitive", "ReencryptionError"]
