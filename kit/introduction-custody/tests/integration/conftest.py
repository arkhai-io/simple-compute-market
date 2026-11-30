"""Custody's conformance suite: every requirement test runs against an engine per dialect.

Library integration: custody's store and workers over a real database whose
schema custody's own statements built, with the process time source injected
and keysets built with Tink's keyset builder. Every test reaches the database
through the ``engine`` fixture, so a dialect custody comes to support joins
``DIALECTS`` with the engine it runs on. The tests that reach past custody into
the database itself are the ones to give that dialect's form as it joins: those
reading the database file, dropping a trigger to edit a stored ciphertext
directly, and expecting the driver's integrity error from a trigger's refusal.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import injected_time
import pytest
from injected_time import InjectedTime
from keysets import TestKeysets
from market_introduction_custody import IntroductionCustody, schema_statements
from sqlalchemy import Engine, create_engine

from .values import START

#: The dialects the suite runs on, each with how to make a fresh, empty engine.
DIALECTS: dict[str, Callable[[Path], Engine]] = {
    "sqlite": lambda directory: create_engine(f"sqlite:///{directory / 'custody.db'}"),
}


@pytest.fixture(params=sorted(DIALECTS))
def engine(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Engine]:
    """An engine over a fresh database holding custody's schema, built from its statements."""
    made = DIALECTS[request.param](tmp_path)
    with made.begin() as conn:
        for statement in schema_statements(made.dialect.name):
            conn.exec_driver_sql(statement)
    yield made
    made.dispose()


@pytest.fixture(autouse=True)
def clock() -> Iterator[InjectedTime]:
    """The process time source, injected at ``START``; a test sets it forward."""
    before = injected_time.installed()
    source = InjectedTime(start=START)
    injected_time.install(source)
    yield source
    injected_time.install(before)


@pytest.fixture
def keysets() -> TestKeysets:
    return TestKeysets()


@pytest.fixture
def custody(keysets: TestKeysets) -> IntroductionCustody:
    return IntroductionCustody(keysets.keyset())
