"""The admission core's replay store, over the authority's own database, as a root resolves it.

External boundary: file-backed SQLite in a temp directory, migrated by the
authority's chain.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from request_replay import ReplayStore

from arkhai_api_authority import ResolvedReplayStore, create_db_engine, migrate_database, replay_store

from tests.integration.profiles import CHAIN


def test_a_step_before_the_store_is_resolved_is_refused():
    with pytest.raises(RuntimeError, match="not resolved"):
        ResolvedReplayStore(lambda: None).get("principal", "request", now=0)


def test_each_step_reads_the_store_resolved_at_that_step(tmp_path: Path):
    engine = create_db_engine(f"sqlite:///{tmp_path / 'authority.db'}", is_sqlite=True)
    migrate_database(engine, CHAIN)
    resolved: list[ReplayStore] = []
    store = ResolvedReplayStore(lambda: resolved[-1] if resolved else None)
    try:
        with pytest.raises(RuntimeError):
            store.sweep_batch(now=0, limit=1)

        resolved.append(replay_store(engine))

        assert store.get("principal", "request", now=0) is None
        assert store.sweep_batch(now=0, limit=1) == 0
    finally:
        engine.dispose()
