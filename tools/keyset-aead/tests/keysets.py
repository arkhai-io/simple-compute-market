"""Keysets for the tests, built with Tink's own keyset builder, as an operator's
keysets are built with Tinkey: a test never writes key material by hand."""

from __future__ import annotations

import base64
import json
from typing import Any

from tink import aead, json_proto_keyset_format, secret_key_access
from tink.proto import aes_gcm_pb2, tink_pb2
from tink.testing import keyset_builder

AES256_GCM = aead.aead_key_templates.AES256_GCM
AES_GCM_TYPE_URL = "type.googleapis.com/google.crypto.tink.AesGcmKey"


def new_builder(template: tink_pb2.KeyTemplate = AES256_GCM) -> tuple[keyset_builder.KeysetBuilder, int]:
    """A builder holding one enabled primary key made from `template`, and its id."""
    builder = keyset_builder.new_keyset_builder()
    key_id = builder.add_new_key(template)
    builder.set_primary_key(key_id)
    return builder, key_id


def text_of(builder: keyset_builder.KeysetBuilder) -> str:
    """The builder's keyset as the cleartext JSON an operator's Secret holds."""
    return json_proto_keyset_format.serialize(builder.keyset_handle(), secret_key_access.TOKEN)


def edited(text: str, edit: Any) -> str:
    """The keyset `text` with `edit` applied to its parsed JSON document, for a
    keyset no builder will make, such as one naming a primary it does not hold."""
    document = json.loads(text)
    edit(document)
    return json.dumps(document)


def key_values(text: str) -> list[str]:
    """Every key's material in each form a message could carry it: as the keyset
    text carries it, base64-encoded, and, for an AES-GCM key, its raw key bytes in
    hex and base64; none when the text is not a keyset document."""
    try:
        keys = [(key["keyData"]["typeUrl"], key["keyData"]["value"]) for key in json.loads(text)["key"]]
    except (ValueError, KeyError, TypeError):
        return []
    forms = []
    for type_url, value in keys:
        forms += [value, base64.b64decode(value).hex()]
        if type_url == AES_GCM_TYPE_URL:
            raw = aes_gcm_pb2.AesGcmKey.FromString(base64.b64decode(value)).key_value
            forms += [raw.hex(), base64.b64encode(raw).decode()]
    return forms
