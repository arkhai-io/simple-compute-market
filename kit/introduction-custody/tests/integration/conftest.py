"""Custody's conformance suite: every requirement test runs against an engine per dialect.

Library integration: custody's store and workers over a real database whose
schema custody's own statements built, with the process time source injected
and keysets built with Tink's keyset builder. Every test reaches the database
through the ``engine`` fixture, so every test runs on each dialect in
``DIALECTS``. The tests that reach past custody into the database itself give
each dialect's form: those reading what the database stores, and those dropping
a trigger to edit a stored ciphertext directly.

The PostgreSQL variant runs against the server ``ARKHAI_TEST_POSTGRES_URL``
names, in a database of its own created for each test and dropped after it. With
the URL unset it is skipped, and under ``POSTGRES_REQUIRED=1`` it fails instead,
so the gate running it (``make test-registry-postgres``) cannot pass on a skip.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import injected_time
import pytest
from injected_time import InjectedTime
from keysets import TestKeysets
from market_introduction_custody import IntroductionCustody, schema_statements
from sqlalchemy import Engine, create_engine, make_url

from .values import START

POSTGRES_URL = "ARKHAI_TEST_POSTGRES_URL"
POSTGRES_REQUIRED = "POSTGRES_REQUIRED"


def _sqlite(directory: Path) -> Iterator[Engine]:
    made = create_engine(f"sqlite:///{directory / 'custody.db'}")
    yield made
    made.dispose()


def _postgresql(directory: Path) -> Iterator[Engine]:
    server = os.environ.get(POSTGRES_URL)
    if not server:
        if os.environ.get(POSTGRES_REQUIRED) == "1":
            pytest.fail(f"{POSTGRES_URL} is unset, and {POSTGRES_REQUIRED}=1 refuses to skip the PostgreSQL variant")
        pytest.skip(f"{POSTGRES_URL} is unset")
    # The driver is named, since SQLAlchemy's default for a bare ``postgresql``
    # URL differs between its releases; psycopg2 is the one the dev group holds.
    url = make_url(server).set(drivername="postgresql+psycopg2")
    name = f"custody_{uuid.uuid4().hex}"
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
        made = create_engine(url.set(database=name))
        try:
            yield made
        finally:
            made.dispose()
            with admin.connect() as conn:
                conn.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')
    finally:
        admin.dispose()


#: The dialects the suite runs on, each with how to make a fresh, empty engine
#: and remove it after the test. The PostgreSQL variant carries the
#: ``postgresql`` mark, which the gate selects.
DIALECTS: dict[str, Callable[[Path], Iterator[Engine]]] = {
    "postgresql": _postgresql,
    "sqlite": _sqlite,
}


@pytest.fixture(
    params=[pytest.param(name, marks=[pytest.mark.postgresql] if name == "postgresql" else []) for name in sorted(DIALECTS)]
)
def engine(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Engine]:
    """An engine over a fresh database holding custody's schema, built from its statements."""
    with contextmanager(DIALECTS[request.param])(tmp_path) as made:
        with made.begin() as conn:
            for statement in schema_statements(made.dialect.name):
                conn.exec_driver_sql(statement)
        yield made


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
