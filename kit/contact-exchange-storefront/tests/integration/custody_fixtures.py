"""A storefront's database with its introductions in custody, for library integration.

The database is built as a storefront chain builds it: the kit's baseline, then
the migration moving introductions into custody. Custody's keyset is built with
Tink's own keyset builder, as an operator builds one with Tinkey; no test writes
key material by hand.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import injected_time
import pytest
from injected_time import InjectedTime
from market_contact_exchange_storefront import (
    CustodyIntroductionStore,
    SQLiteSellerDispatchClaims,
)
from market_contact_exchange_storefront.migrations import BASELINE, INTRODUCTIONS_INTO_CUSTODY
from market_introduction_custody import IntroductionCustody, load_keyset
from sqlalchemy import Engine, create_engine
from tink import aead, json_proto_keyset_format, secret_key_access
from tink.testing import keyset_builder

#: The instant every custody test starts at: 2026-11-16T12:30:00Z.
START = 1794832200


def keyset_text() -> str:
    """A fresh AES-256-GCM keyset, as the cleartext JSON a storefront's setting holds."""
    builder = keyset_builder.new_keyset_builder()
    key_id = builder.add_new_key(aead.aead_key_templates.AES256_GCM)
    builder.set_primary_key(key_id)
    return json_proto_keyset_format.serialize(builder.keyset_handle(), secret_key_access.TOKEN)


def build_storefront_database(path: Path) -> Path:
    """A storefront database at ``path`` whose introductions are held in custody."""
    conn = sqlite3.connect(path)
    try:
        BASELINE.apply(conn)
        INTRODUCTIONS_INTO_CUSTODY.apply(conn)
        conn.commit()
    finally:
        conn.close()
    return path


@pytest.fixture
def clock() -> Iterator[InjectedTime]:
    """The process time source, injected at ``START``; a test sets it forward."""
    before = injected_time.installed()
    source = InjectedTime(start=START)
    injected_time.install(source)
    yield source
    injected_time.install(before)


@pytest.fixture
def database(tmp_path: Path, clock: InjectedTime) -> Path:
    return build_storefront_database(tmp_path / "storefront.db")


@pytest.fixture
def engine(database: Path) -> Iterator[Engine]:
    # A file database, so connections pool across the threads the adapter
    # runs custody on.
    made = create_engine(f"sqlite:///{database}")
    yield made
    made.dispose()


@pytest.fixture
def custody() -> IntroductionCustody:
    return IntroductionCustody(load_keyset(keyset_text(), setting="test keyset"))


@pytest.fixture
def custody_store(engine: Engine, custody: IntroductionCustody) -> CustodyIntroductionStore:
    return CustodyIntroductionStore(engine, custody)


@pytest.fixture
def claims(database: Path) -> SQLiteSellerDispatchClaims:
    return SQLiteSellerDispatchClaims(database)
