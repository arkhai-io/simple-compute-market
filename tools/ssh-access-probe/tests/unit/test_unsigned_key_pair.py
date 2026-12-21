"""The key pair the probe hands the SSH client: the public half, and no signature."""

from __future__ import annotations

import asyncio

import pytest

from ssh_access_probe.probe import _UnsignedKeyPair, _Withheld
from tests.keys import new_key


@pytest.mark.parametrize("algorithm", ["ssh-ed25519", "ecdsa-sha2-nistp256", "ssh-rsa"])
def test_the_pair_carries_the_public_half_alone(algorithm: str) -> None:
    key = new_key(algorithm)

    pair = _UnsignedKeyPair(key, asyncio.Event())

    assert pair.public_data == key.public_data
    assert pair.algorithm == key.algorithm


def test_signing_records_that_the_server_accepted_the_key_and_produces_no_signature() -> None:
    accepted = asyncio.Event()
    pair = _UnsignedKeyPair(new_key(), accepted)
    assert not accepted.is_set()

    with pytest.raises(_Withheld):
        pair.sign(b"the data a signature would cover")

    assert accepted.is_set()


def test_the_refusal_to_sign_is_what_the_client_treats_as_an_unusable_key() -> None:
    assert issubclass(_Withheld, ValueError)
