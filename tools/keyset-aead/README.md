# keyset-aead

Authenticated encryption with associated data under a
[Tink](https://developers.google.com/tink) keyset. A value is encrypted under the
keyset's primary key and bound to the associated data its caller gives; every
ciphertext names the key it was written under, so a keyset that still holds a former
primary key reads what that key wrote, a caller can count what each key holds
without decrypting anything, and a value is moved under the primary key by a
re-encryption that is checked before it is returned.

The component depends on Tink alone, Python 3.10 or later, and imports as
`keyset_aead`. This README is its interface: the operations, their errors, and the
keysets it admits. Keysets are generated and edited with Tinkey, Tink's own tool,
never by this component.

## Operations

```python
from keyset_aead import Keyset, KeysetError, DecryptionError, ReencryptionError

keyset = Keyset.load(text)                              # KeysetError
ciphertext = keyset.encrypt(value, associated_data)     # bytes under the primary key
keyset.decrypt(ciphertext, associated_data)             # the value; DecryptionError
keyset.key_id_of(ciphertext)                            # int, without decrypting; DecryptionError
keyset.primary_key_id                                   # int
keyset.key_ids                                          # frozenset[int]
keyset.reencrypt(ciphertext, associated_data)           # bytes, or None; DecryptionError, ReencryptionError
```

| Operation | What it does |
|---|---|
| `Keyset.load(text)` | Reads a cleartext keyset in Tink's JSON format, refusing one the policy below does not admit |
| `encrypt(plaintext, associated_data)` | Encrypts under the primary key, bound to `associated_data`. Ciphertexts are randomized, so one value encrypted twice gives two ciphertexts, and equal values are compared after decryption |
| `decrypt(ciphertext, associated_data)` | Decrypts under the key `ciphertext` names, given the associated data it was written with |
| `key_id_of(ciphertext)` | The id of the key `ciphertext` was written under, read from its prefix without decrypting; the key need not be one the keyset holds |
| `primary_key_id` | The id of the key every new ciphertext is written under |
| `key_ids` | The ids of the keyset's enabled keys: those a ciphertext may be decrypted under |
| `reencrypt(ciphertext, associated_data)` | `None` when `ciphertext` is already under the primary key; otherwise decrypts it, encrypts the value under the primary key with the same associated data, decrypts the result and compares it with the original value, and returns the new ciphertext only when they are equal |

`Keyset(primitive, primary_key_id, key_ids)` composes the operations over any
object with Tink's AEAD `encrypt` and `decrypt` (`Primitive`), with no keyset policy
applied; `Keyset.load` is how a keyset's text is read.

A ciphertext is Tink's: a five-byte prefix — the start byte `0x01` and the writing
key's id as four big-endian bytes — then the AES-256-GCM nonce, ciphertext and tag.
The associated data is not stored in it, so a caller that binds a value to where it
is kept passes the same associated data to every `decrypt` and `reencrypt` of it.

## Errors

| Error | Raised when | Message |
|---|---|---|
| `KeysetError` | `Keyset.load` refuses the text | Which rule the keyset broke, naming the key id where one key broke it |
| `DecryptionError` | A ciphertext does not decrypt: it was moved, forged, written under other associated data, or written under a key the keyset does not hold; or, from `key_id_of`, it does not begin with a key id | `the ciphertext could not be decrypted`, or `the ciphertext does not begin with a key id` |
| `ReencryptionError` | A re-encrypted ciphertext does not decrypt, or decrypts to another value than the one it was made from; the original did decrypt, which tells this apart from a `DecryptionError` | `the re-encrypted ciphertext does not decrypt to the original value` |

No error carries a keyset's text, any key material, or a value, and none chains the
Tink error it replaces, whose message may quote the text it could not read.

## The keysets it admits

`Keyset.load` reads only a cleartext keyset. It refuses, with a `KeysetError`
saying which:

| The keyset | Message |
|---|---|
| Text that is empty or only whitespace | `the keyset text is empty` |
| Text that is not a Tink JSON keyset | `the keyset text is not a Tink JSON keyset` |
| A keyset holding no keys | `the keyset holds no keys` |
| A key that is not an AES-GCM AEAD key | `key <id> is not an AES-256-GCM AEAD key` |
| A key with a `RAW` output prefix | `key <id> has a raw output prefix: its ciphertexts would name no key` |
| A key with any other prefix but `TINK` | `key <id> has a <prefix> output prefix: only keys whose ciphertexts begin with Tink's prefix are admitted` |
| A key whose material is not valid AES-GCM key material | `key <id> does not hold valid AES-GCM key material` |
| An AES-GCM key of 128 bits | `key <id> is not an AES-256-GCM key` |
| No primary key among the enabled keys | `the keyset has no enabled primary key` |

A `RAW` key is refused because its ciphertexts carry no prefix: a ciphertext would
name no key, so `key_id_of` could not report it, a caller could not count what the
key holds or name a key a keyset lacks, and decrypting would mean trying every key.
A `LEGACY` or `CRUNCHY` key names its key behind another start byte, which
`key_id_of` refuses, so it is refused too.

Every key holding key material is judged, whatever its status, since enabling it
is an edit of the keyset's text alone. A destroyed key whose material is gone, as
`tinkey destroy-key` leaves it, decrypts nothing, so the policy holds it to nothing. `key_ids` lists only the enabled keys,
since only they decrypt.

A keyset wrapped by a key management service is not read: a caller supplies the
cleartext keyset from wherever it keeps its secrets.

## Editing a keyset with Tinkey

Keysets are generated, extended and promoted with
[Tinkey](https://developers.google.com/tink/tinkey-overview), whose `AES256_GCM`
template makes keys this component admits:

```text
tinkey create-keyset --key-template AES256_GCM --out-format json --out keyset.json
tinkey add-key --key-template AES256_GCM --in keyset.json --in-format json --out-format json --out added.json
tinkey promote-key --key-id <new key id> --in added.json --in-format json --out-format json --out promoted.json
tinkey list-keyset --in promoted.json --in-format json
```

A rotation adds a key and promotes it, so new ciphertexts are written under it while
the former primary still decrypts what it wrote; `reencrypt` then moves each stored
ciphertext under the new primary, and `key_id_of` counts what each key still holds.
A key is removed with `tinkey delete-key` once no stored ciphertext names it: a
ciphertext naming a key its keyset lacks no longer decrypts.

## Development

- `make test` type-checks the package and runs its unit tests, the structure test
  holding its boundary among them: it imports only Tink and the standard library,
  and names no concept of the system that uses it.
- `make build` builds its wheel into its own `dist/`, or into `DIST_DIR`.
