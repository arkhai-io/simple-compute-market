"""Introduction custody's keysets for the storefront's tests.

Built with Tink's own keyset builder and serialized as the cleartext JSON
``[introduction_custody] keyset`` holds, as an operator builds and rotates one
with Tinkey; no test writes key material by hand.
"""

from __future__ import annotations

from tink import aead, json_proto_keyset_format, secret_key_access
from tink.testing import keyset_builder


class Rotation:
    """One keyset an operator rotates: its text before and after a new primary."""

    def __init__(self) -> None:
        self._builder = keyset_builder.new_keyset_builder()
        self.old_key = self._builder.add_new_key(aead.aead_key_templates.AES256_GCM)
        self._builder.set_primary_key(self.old_key)
        self.before = self._text()
        self.new_key = self._builder.add_new_key(aead.aead_key_templates.AES256_GCM)
        self._builder.set_primary_key(self.new_key)
        self.after = self._text()

    def _text(self) -> str:
        return json_proto_keyset_format.serialize(
            self._builder.keyset_handle(), secret_key_access.TOKEN
        )


def keyset_text() -> str:
    """A fresh AES-256-GCM keyset, as the storefront's setting holds it."""

    return Rotation().before
