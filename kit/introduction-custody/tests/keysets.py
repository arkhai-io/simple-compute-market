"""Keysets for the tests, built and rotated with Tink's own keyset builder, as an
operator builds and rotates them with Tinkey: a test never writes key material by
hand."""

from __future__ import annotations

from keyset_aead import Keyset, Primitive
from tink import aead, json_proto_keyset_format, secret_key_access
from tink.testing import keyset_builder


class TestKeysets:
    """One keyset an operator keeps over time: created, rotated, and pruned."""

    __test__ = False

    def __init__(self) -> None:
        self._builder = keyset_builder.new_keyset_builder()
        self.first_key_id = self._builder.add_new_key(aead.aead_key_templates.AES256_GCM)
        self._builder.set_primary_key(self.first_key_id)

    def text(self) -> str:
        """The keyset as the cleartext JSON a host's setting holds."""
        return json_proto_keyset_format.serialize(self._builder.keyset_handle(), secret_key_access.TOKEN)

    def keyset(self) -> Keyset:
        return Keyset.load(self.text())

    def primitive(self) -> Primitive:
        """Tink's own AEAD primitive over the keyset, with no policy applied."""
        primitive: Primitive = self._builder.keyset_handle().primitive(aead.Aead)
        return primitive

    def rotate(self) -> int:
        """Add a key and make it primary, as `tinkey add-key` then `promote-key` do."""
        key_id = self._builder.add_new_key(aead.aead_key_templates.AES256_GCM)
        self._builder.set_primary_key(key_id)
        return key_id

    def remove(self, key_id: int) -> None:
        """Remove a key, as `tinkey delete-key` does."""
        self._builder.delete_key(key_id)
