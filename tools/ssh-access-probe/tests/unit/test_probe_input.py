"""What the probe refuses before it connects."""

from __future__ import annotations

import pytest

from ssh_access_probe import Endpoint, KeyFormatError, probe
from tests.keys import new_key, public_line

ENDPOINT = Endpoint(address="127.0.0.1", port=22, user="tenant")


async def test_no_pinned_key_is_refused() -> None:
    with pytest.raises(KeyFormatError):
        await probe(ENDPOINT, [], public_line(new_key()))


@pytest.mark.parametrize("line", ["", "not a key", "ssh-ed25519 AAAA"])
async def test_a_pin_that_is_not_a_public_key_line_is_refused(line: str) -> None:
    with pytest.raises(KeyFormatError):
        await probe(ENDPOINT, [line], public_line(new_key()))


async def test_a_queried_key_that_is_not_a_public_key_line_is_refused() -> None:
    with pytest.raises(KeyFormatError):
        await probe(ENDPOINT, [public_line(new_key())], "not a key")


async def test_a_private_key_is_not_a_queried_public_key() -> None:
    private = new_key().export_private_key("openssh").decode("ascii")

    with pytest.raises(KeyFormatError):
        await probe(ENDPOINT, [public_line(new_key())], private)
