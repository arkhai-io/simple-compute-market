"""Fixtures the buyer's integration tests share."""

from __future__ import annotations

from collections.abc import Iterator

import keyring
import pytest

from account_double import MemoryKeyring


@pytest.fixture
def memory_keyring() -> Iterator[MemoryKeyring]:
    before = keyring.get_keyring()
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    yield backend
    keyring.set_keyring(before)
