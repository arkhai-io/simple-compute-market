"""Only keysets whose ciphertexts name their key are admitted."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable
from typing import Any

import pytest
from tink import aead, mac
from tink.proto import aes_gcm_pb2, tink_pb2
from tink.testing import keyset_builder

from keyset_aead import Keyset, KeysetError
from tests.keysets import AES256_GCM, edited, key_values, new_builder, text_of

mac.register()


def refusal(text: str) -> KeysetError:
    with pytest.raises(KeysetError) as raised:
        Keyset.load(text)
    return raised.value


def assert_carries_nothing_of(error: KeysetError, text: str) -> None:
    """The refusal neither echoes the text nor carries a key's material, and
    hides any Tink error it was raised from, whose message may quote the text."""
    message = str(error)
    assert text.strip() == "" or text not in message
    for form in key_values(text):
        assert form not in message
    assert error.__cause__ is None
    assert error.__context__ is None or error.__suppress_context__


def test_a_keyset_of_enabled_aes_256_gcm_keys_with_tink_prefixes_loads() -> None:
    builder, first = new_builder()
    second = builder.add_new_key(AES256_GCM)

    keyset = Keyset.load(text_of(builder))

    assert keyset.primary_key_id == first
    assert keyset.key_ids == frozenset({first, second})


@pytest.mark.parametrize("text", ["", "  \n\t"])
def test_empty_text_is_refused(text: str) -> None:
    error = refusal(text)

    assert str(error) == "the keyset text is empty"
    assert_carries_nothing_of(error, text)


@pytest.mark.parametrize("text", [
    "this is not a keyset",
    '{"key": "secret-looking-value"}',
    '{"primaryKeyId": "abc", "key": []}',
])
def test_malformed_keyset_text_is_refused_without_echoing_it(text: str) -> None:
    error = refusal(text)

    assert str(error) == "the keyset text is not a Tink JSON keyset"
    assert_carries_nothing_of(error, text)


@pytest.mark.parametrize("text", ['{"primaryKeyId": 1, "key": []}', "{}"])
def test_a_keyset_holding_no_keys_is_refused(text: str) -> None:
    error = refusal(text)

    assert str(error) == "the keyset holds no keys"
    assert_carries_nothing_of(error, text)


@pytest.mark.parametrize("template", [
    aead.aead_key_templates.AES256_GCM_SIV,
    aead.aead_key_templates.XCHACHA20_POLY1305,
    aead.aead_key_templates.AES256_CTR_HMAC_SHA256,
    mac.mac_key_templates.HMAC_SHA256_256BITTAG,
], ids=["aes-gcm-siv", "xchacha20-poly1305", "aes-ctr-hmac", "hmac"])
def test_a_key_that_is_not_an_aes_gcm_aead_key_is_refused(template: tink_pb2.KeyTemplate) -> None:
    builder, key_id = new_builder(template)
    text = text_of(builder)

    error = refusal(text)

    assert str(error) == f"key {key_id} is not an AES-256-GCM AEAD key"
    assert_carries_nothing_of(error, text)


def test_an_aes_128_gcm_key_is_refused() -> None:
    builder, _ = new_builder()
    weaker = builder.add_new_key(aead.aead_key_templates.AES128_GCM)
    text = text_of(builder)

    error = refusal(text)

    assert str(error) == f"key {weaker} is not an AES-256-GCM key"
    assert_carries_nothing_of(error, text)


def test_a_keyset_holding_a_key_with_no_prefix_is_refused() -> None:
    builder, _ = new_builder()
    raw = builder.add_new_key(aead.aead_key_templates.AES256_GCM_RAW)
    text = text_of(builder)

    error = refusal(text)

    assert str(error) == f"key {raw} has a raw output prefix: its ciphertexts would name no key"
    assert_carries_nothing_of(error, text)


def test_a_key_with_another_prefix_than_tinks_is_refused() -> None:
    builder, _ = new_builder()
    legacy = builder.add_new_key(keyset_builder.legacy_template(AES256_GCM))
    text = text_of(builder)

    error = refusal(text)

    assert str(error) == (f"key {legacy} has a LEGACY output prefix: only keys whose ciphertexts "
                          "begin with Tink's prefix are admitted")
    assert_carries_nothing_of(error, text)


def _name_an_absent_primary(document: dict[str, Any]) -> None:
    document["primaryKeyId"] = max(key["keyId"] for key in document["key"]) + 1


def _drop_the_primary(document: dict[str, Any]) -> None:
    del document["primaryKeyId"]


def _disable_the_primary(document: dict[str, Any]) -> None:
    for key in document["key"]:
        if key["keyId"] == document["primaryKeyId"]:
            key["status"] = "DISABLED"


@pytest.mark.parametrize("edit", [_name_an_absent_primary, _drop_the_primary, _disable_the_primary],
                         ids=["absent", "unnamed", "disabled"])
def test_a_keyset_with_no_enabled_primary_key_is_refused(edit: Callable[[dict[str, Any]], None]) -> None:
    builder, _ = new_builder()
    builder.add_new_key(AES256_GCM)
    text = edited(text_of(builder), edit)

    error = refusal(text)

    assert str(error) == "the keyset has no enabled primary key"
    assert_carries_nothing_of(error, text)


def _truncate_key(index: int) -> Callable[[dict[str, Any]], None]:
    truncated = base64.b64encode(aes_gcm_pb2.AesGcmKey(key_value=b"\x07" * 7).SerializeToString()).decode()

    def truncate(document: dict[str, Any]) -> None:
        document["key"][index]["keyData"]["value"] = truncated

    return truncate


@pytest.mark.parametrize("status", ["ENABLED", "DISABLED"])
def test_a_key_whose_material_is_not_aes_gcm_key_material_is_refused(status: str) -> None:
    builder, _ = new_builder()
    other = builder.add_new_key(AES256_GCM)

    def disable_or_not(document: dict[str, Any]) -> None:
        _truncate_key(1)(document)
        document["key"][1]["status"] = status

    text = edited(text_of(builder), disable_or_not)

    error = refusal(text)

    assert str(error) == f"key {other} does not hold valid AES-GCM key material"
    assert_carries_nothing_of(error, text)


def test_an_aes_gcm_key_whose_material_is_not_symmetric_is_refused() -> None:
    builder, key_id = new_builder()

    def mislabel(document: dict[str, Any]) -> None:
        document["key"][0]["keyData"]["keyMaterialType"] = "REMOTE"

    text = edited(text_of(builder), mislabel)

    error = refusal(text)

    assert str(error) == f"key {key_id} is not an AES-256-GCM AEAD key"
    assert_carries_nothing_of(error, text)


def test_a_disabled_key_is_not_a_key_to_decrypt_under() -> None:
    builder, primary = new_builder()
    disabled = builder.add_new_key(AES256_GCM)
    builder.disable_key(disabled)

    keyset = Keyset.load(text_of(builder))

    assert keyset.key_ids == frozenset({primary})


def test_a_disabled_key_with_no_prefix_is_refused() -> None:
    builder, _ = new_builder()
    raw = builder.add_new_key(aead.aead_key_templates.AES256_GCM_RAW)
    builder.disable_key(raw)
    text = text_of(builder)

    error = refusal(text)

    assert str(error) == f"key {raw} has a raw output prefix: its ciphertexts would name no key"
    assert_carries_nothing_of(error, text)


def test_a_destroyed_key_holds_nothing_to_judge_and_is_not_a_key_to_decrypt_under() -> None:
    builder, primary = new_builder()
    destroyed = builder.add_new_key(aead.aead_key_templates.AES256_GCM_RAW)

    def destroy(document: dict[str, Any]) -> None:
        # As `tinkey destroy-key` leaves a key: its material removed.
        for key in document["key"]:
            if key["keyId"] == destroyed:
                key["status"] = "DESTROYED"
                del key["keyData"]

    keyset = Keyset.load(edited(text_of(builder), destroy))

    assert keyset.key_ids == frozenset({primary})


def test_a_destroyed_key_still_holding_material_is_judged() -> None:
    builder, _ = new_builder()
    raw = builder.add_new_key(aead.aead_key_templates.AES256_GCM_RAW)

    def destroy_keeping_material(document: dict[str, Any]) -> None:
        for key in document["key"]:
            if key["keyId"] == raw:
                key["status"] = "DESTROYED"

    text = edited(text_of(builder), destroy_keeping_material)

    error = refusal(text)

    assert str(error) == f"key {raw} has a raw output prefix: its ciphertexts would name no key"
    assert_carries_nothing_of(error, text)
