"""A keyring credential provider over a dictionary, for the provider registry a
credential resolution is given.

It answers as the kit's keyring provider does: a missing entry and an existing
one at generation are refused as ``CredentialProviderError``, and it generates
Ed25519 seeds only. It is hand-written rather than a ``MagicMock`` because it
holds state: what one call generates, a later call loads.
"""

from __future__ import annotations

import base64
import secrets

from market_identity import (
    CredentialProviderError,
    CredentialProviderKind,
    CredentialReference,
    IdentityScheme,
)


class DictionaryKeyring:
    kind = CredentialProviderKind.KEYRING

    def __init__(self, entries: dict[str, str] | None = None) -> None:
        self.entries: dict[str, str] = dict(entries or {})

    def load(self, reference: CredentialReference) -> bytes:
        value = self.entries.get(reference.locator)
        if not value:
            raise CredentialProviderError(reference, "load", "entry is missing")
        return value.encode("utf-8")

    def generate(self, reference: CredentialReference, *, scheme: IdentityScheme) -> None:
        if scheme is not IdentityScheme.ED25519:
            raise CredentialProviderError(
                reference, "generate", "only Ed25519 generation is supported"
            )
        if reference.locator in self.entries:
            raise CredentialProviderError(reference, "generate", "entry already exists")
        self.entries[reference.locator] = (
            base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
        )

    def delete(self, reference: CredentialReference) -> None:
        self.entries.pop(reference.locator, None)

    def store(
        self, reference: CredentialReference, secret: bytes, *, replace: bool = False
    ) -> None:
        if reference.locator in self.entries and not replace:
            raise CredentialProviderError(reference, "store", "entry already exists")
        self.entries[reference.locator] = secret.decode("utf-8")
