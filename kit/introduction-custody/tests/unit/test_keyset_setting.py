"""Loading the host's keyset from its setting.

Unit: ``load_keyset`` over keyset text alone; the startup check against stored
ciphertexts is library integration (``tests/integration/test_keys.py``).
"""

from __future__ import annotations

import pytest
from keysets import TestKeysets
from market_introduction_custody import KeysetConfigurationError, load_keyset

SETTING = "[introduction_custody] keyset"


def test_an_absent_setting_is_refused_naming_the_setting() -> None:
    with pytest.raises(KeysetConfigurationError) as refused:
        load_keyset(None, setting=SETTING)
    assert str(refused.value) == "the introduction custody keyset [introduction_custody] keyset is not set"


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", "the keyset text is empty"),
        ('{"secret": "not a keyset"}', "the keyset text is not a Tink JSON keyset"),
    ],
)
def test_a_malformed_keyset_is_refused_naming_the_setting_and_never_its_value(text: str, reason: str) -> None:
    with pytest.raises(KeysetConfigurationError) as refused:
        load_keyset(text, setting=SETTING)
    assert str(refused.value) == f"the introduction custody keyset {SETTING} is not usable: {reason}"
    assert refused.value.__cause__ is None


def test_a_usable_keyset_loads() -> None:
    keysets = TestKeysets()
    assert load_keyset(keysets.text(), setting=SETTING).primary_key_id == keysets.first_key_id
