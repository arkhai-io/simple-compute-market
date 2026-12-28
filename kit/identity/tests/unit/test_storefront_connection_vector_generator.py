"""The committed vectors are what their generator writes, byte for byte."""

from __future__ import annotations

from build_connection_vectors import TARGET, build


def test_the_generator_writes_the_committed_vectors_every_time() -> None:
    committed = TARGET.read_bytes()
    assert build().encode() == committed
    assert build().encode() == committed
