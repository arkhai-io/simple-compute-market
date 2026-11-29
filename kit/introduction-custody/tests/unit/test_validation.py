"""Every bound custody holds what a host hands it to.

Unit: the validator functions alone.
"""

from __future__ import annotations

import json

import pytest
from market_introduction_custody import (
    canonical_json,
    validate_contact_payload,
    validate_context,
    validate_role,
)
from market_introduction_custody.validation import MAX_CONTEXT_BYTES


class TestContactPayload:
    def test_sixteen_entries_are_admitted(self) -> None:
        payload = {f"k{index}": "value" for index in range(16)}
        assert validate_contact_payload(payload) == payload

    def test_seventeen_entries_are_refused(self) -> None:
        with pytest.raises(ValueError, match="at most 16 entries"):
            validate_contact_payload({f"k{index}": "value" for index in range(17)})

    def test_an_empty_payload_is_a_contact(self) -> None:
        assert validate_contact_payload({}) == {}

    @pytest.mark.parametrize("key", ["k", "k" * 64])
    def test_keys_of_one_to_sixty_four_characters_are_admitted(self, key: str) -> None:
        assert validate_contact_payload({key: "value"}) == {key: "value"}

    @pytest.mark.parametrize("key", ["", "k" * 65, 7])
    def test_a_key_empty_too_long_or_not_text_is_refused(self, key: object) -> None:
        with pytest.raises(ValueError, match="keys must be short and non-empty"):
            validate_contact_payload({key: "value"})  # type: ignore[dict-item]

    def test_a_blank_key_is_admitted(self) -> None:
        assert validate_contact_payload({" ": "value"}) == {" ": "value"}

    def test_a_value_of_five_hundred_twelve_characters_is_admitted(self) -> None:
        assert validate_contact_payload({"k": "v" * 512}) == {"k": "v" * 512}

    @pytest.mark.parametrize("value", ["", "   ", "v" * 513, 7])
    def test_a_value_blank_too_long_or_not_text_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="values must be non-blank and bounded"):
            validate_contact_payload({"k": value})  # type: ignore[dict-item]


class TestRole:
    @pytest.mark.parametrize("role", ["r", "r" * 64, "respondent"])
    def test_a_role_of_one_to_sixty_four_characters_is_admitted(self, role: str) -> None:
        assert validate_role(role) == role

    @pytest.mark.parametrize("role", ["", "  ", "r" * 65, None])
    def test_a_role_blank_too_long_or_not_text_is_refused(self, role: object) -> None:
        with pytest.raises(ValueError, match="role label must be non-blank and at most 64 characters"):
            validate_role(role)  # type: ignore[arg-type]


class TestContext:
    def test_no_context_is_an_empty_one(self) -> None:
        assert validate_context(None) == {}

    def test_a_json_object_is_admitted(self) -> None:
        context = {"listing": "l-1", "terms": {"channel": "email", "seconds": 30}, "tags": ["a"]}
        assert validate_context(context) == context

    def test_a_context_at_the_bound_is_admitted(self) -> None:
        overhead = len(canonical_json({"pad": ""}))
        context = {"pad": "x" * (MAX_CONTEXT_BYTES - overhead)}
        assert len(canonical_json(context)) == MAX_CONTEXT_BYTES
        assert validate_context(context) == context

    def test_a_context_past_the_bound_is_refused(self) -> None:
        overhead = len(canonical_json({"pad": ""}))
        with pytest.raises(ValueError, match="at most 65536 bytes"):
            validate_context({"pad": "x" * (MAX_CONTEXT_BYTES - overhead + 1)})

    def test_the_bound_counts_utf8_bytes_not_characters(self) -> None:
        overhead = len(canonical_json({"pad": ""}))
        # Each "é" is two bytes in UTF-8.
        with pytest.raises(ValueError, match="at most 65536 bytes"):
            validate_context({"pad": "é" * ((MAX_CONTEXT_BYTES - overhead) // 2 + 1)})

    @pytest.mark.parametrize(
        "context",
        [
            ["not", "an", "object"],
            "text",
            {1: "a key that is not text"},
            {"value": float("nan")},
            {"value": ("a", "tuple")},
            {"value": object()},
        ],
    )
    def test_anything_but_a_json_object_is_refused(self, context: object) -> None:
        with pytest.raises(ValueError, match="must be a JSON object"):
            validate_context(context)  # type: ignore[arg-type]


def test_canonical_json_sorts_keys_and_drops_insignificant_space() -> None:
    assert canonical_json({"b": 1, "a": {"d": [1, 2], "c": "é"}}) == '{"a":{"c":"é","d":[1,2]},"b":1}'.encode()
    assert json.loads(canonical_json({"b": 1})) == {"b": 1}
