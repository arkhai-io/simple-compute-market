# Keyed Encryption Architecture

The [normative contract](spec.md) states what the keyed-encryption component provides. This
document explains why it is a standalone component, what it adds to Tink and why, what it
leaves to the packages that use it, and why keysets are edited with Tinkey. Its operations,
errors and the keysets it admits are its interface, its
[README](../../../tools/keyset-aead/README.md).

## A standalone component

Encrypting values at rest under a rotatable key is generic infrastructure, not anything the
market knows, so it is a standalone component under `tools/` rather than part of a market
package ([`implementation.md`, "Generic infrastructure is a standalone component"](../../../docs/guidance/engineering/implementation.md#generic-infrastructure-is-a-standalone-component)):
`tools/keyset-aead`, published as `arkhai-keyset-aead` and imported as `keyset_aead`. It
depends on Tink alone, names no market concept, and carries its own licence, semantic version
and structure test, so it can be lifted into a repository of its own as it stands;
`tools/injected-time` is its precedent ([injected time, "The component"](../injected-time/architecture.md#the-component)).
The architecture check skips `tools/`, so the structure test holds what that check would: the
component imports only the standard library and Tink, and its source names none of the
market's concepts.

Its users consume it as a wheel. [Introduction custody](../introduction-custody/architecture.md)
encrypts every contact through it, and since it knows nothing of custody, any other package
encrypting values under a rotatable key consumes it the same way. It is no foundation kit, because a kit is a market package,
which generic infrastructure is not however few packages use it; and it is not part of
`kit/config`, beside the Fernet helper `market_config.secret_at_rest`, because encryption at
rest is a persistence concern rather than configuration, and a module there would give Tink to
every one of `kit/config`'s dependents.

## What it adds to Tink

Tink holds the cryptography: the AES-256-GCM primitive, the keyset and its prefix naming each
ciphertext's key. The component holds only what Tink's Python package leaves to its user:

- **A ciphertext's key id.** `key_id_of` reads the id from the ciphertext's five-byte prefix
  without decrypting it, the key need not be one the keyset holds, and `key_ids` and
  `primary_key_id` report the keyset's side. Tink's Python package keeps its prefix handling
  private and offers no public way to read the id. A user counts what each key still holds from it, and names the keys its keyset lacks.
- **A keyset policy.** `Keyset.load` reads a cleartext Tink JSON keyset and refuses one that
  is empty or malformed, one holding a key that is not an AES-GCM AEAD key or whose material is
  not valid, an AES-GCM key of 128 bits, one with no enabled primary key, and any key whose
  output prefix is not Tink's own. A `RAW` key's ciphertexts carry no prefix, so they would
  name no key; a `LEGACY` or `CRUNCHY` key names its key behind another start byte, which
  `key_id_of` refuses, so either would leave ciphertexts the user could not count or attribute.
  Every key holding key material is judged whatever its status, since enabling a disabled key
  is an edit of the keyset's text alone.
- **Verified re-encryption.** `reencrypt` decrypts a ciphertext not under the primary key,
  encrypts the value under the primary key with the same associated data, decrypts the result
  and compares it with the original, and returns the new ciphertext only on a match, raising
  `ReencryptionError` otherwise, and returns `None` for a ciphertext already under the primary.
  A user replacing a stored ciphertext with what it returns never replaces a readable value with
  an unreadable or different one, which is the part of an integrity guarantee over encrypted
  data that a database cannot observe
  ([`persistence.md`, "An integrity guarantee over encrypted data is stated over its decrypted value"](../../../docs/guidance/engineering/persistence.md#an-integrity-guarantee-over-encrypted-data-is-stated-over-its-decrypted-value)).
- **Errors that name the problem.** `KeysetError`, `DecryptionError` and `ReencryptionError`
  say which rule was broken, and none carries a keyset's text, key material or a value, nor
  chains the Tink error it replaces, whose message may quote the text it could not read.

## What stays with its users

The component knows nothing of where a value is stored. What a ciphertext is bound to — the
layout of its associated data — is its user's, as are the tables holding ciphertexts, the
counts over them grouped by key, the workers that re-encrypt them, and the refusal at startup
that names the user's own setting. Introduction custody's are its associated-data layout,
tables, per-key counts and re-encryption worker
([introduction custody, "Rotation re-encrypts"](../introduction-custody/architecture.md#rotation-re-encrypts)).
The associated data is not stored in a ciphertext, so a user binding a value to where it is kept
passes the same associated data to every decryption and re-encryption of it.

## Cleartext keysets only

`Keyset.load` reads only a cleartext keyset; its user supplies it from wherever it keeps its
secrets. A keyset wrapped by a key management service, which Tink supports as an optional extra,
would need a loading path here and a master-key setting in every host that uses it.

## Keysets are edited with Tinkey

Keysets are generated, extended and promoted with Tinkey, Tink's own tool, whose `AES256_GCM`
template makes keys the component admits, and the component has no keyset-editing command:
Tinkey already does it, rotation is rare, and a JVM on the operator's machine is its only cost.
A rotation adds a key and promotes it, so new ciphertexts are written under it while the former
primary still decrypts what it wrote; the user re-encrypts its stored ciphertexts, and a key is
deleted once nothing it holds remains. Tests that rotate build keysets with Tink's own helpers,
as an operator does with Tinkey.

## Related contracts

- [Introduction custody](../introduction-custody/spec.md)
- [Injected time](../injected-time/spec.md)
