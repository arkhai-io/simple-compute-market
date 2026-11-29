"""Rewriting the outcomes recorded for exact retry, as a storefront chain composes it.

Library integration: a real SQLite database migrated through core's chain, its
outcomes recorded through the client's own replay operations, then a chain
with one migration more, built by ``rewrite_recorded_outcomes``, applied by
the migration engine in its own transaction.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from market_identity import Ed25519Signer, ReplayIdentity, ReplayReservation
from market_schema_migrations import Migration, SqliteMigrationConnection, migrate

from core_database import CORE_CHAIN, core_database
from core_storefront.migrations import rewrite_recorded_outcomes
from core_storefront.sqlite_client import SQLiteClient

#: A development key, never used on a public network.
_SIGNER = Ed25519Signer(b"\x63" * 32)
_REWRITE_ID = "29990101_001_recorded_outcomes_rewritten"


class _DropSecret:
    """Removes ``secret`` from a body whose ``kind`` is ``reveal``; records every
    body it is given."""

    def __init__(self) -> None:
        self.given: list[Any] = []

    def __call__(self, body: Any) -> Any:
        self.given.append(body)
        if isinstance(body, dict) and body.get("kind") == "reveal":
            return {key: value for key, value in body.items() if key != "secret"}
        return body


def _reservation(request_id: str) -> ReplayReservation:
    return ReplayReservation(
        identity=ReplayIdentity(principal=_SIGNER.identity, request_id=request_id),
        request_hash=hashlib.sha256(request_id.encode()).hexdigest(),
    )


async def _record(client: SQLiteClient, request_id: str, body: Any) -> None:
    """Record ``body`` as one request's outcome, as an authenticated route does."""
    reservation = _reservation(request_id)
    claim = await client.claim_replay(reservation, now=1_000, lease_seconds=30)
    assert claim.attempt_token is not None
    await client.record_replay_outcome(
        reservation, status=200, body=body, attempt_token=claim.attempt_token
    )


async def _reserve(client: SQLiteClient, request_id: str) -> None:
    """Reserve one request still running: its outcome is not yet recorded."""
    claim = await client.claim_replay(_reservation(request_id), now=1_000, lease_seconds=30)
    assert claim.state == "dispatch"


def _store_raw(path: Path, request_id: str, stored: str) -> None:
    """Store ``stored`` as one completed outcome's body, exactly as given."""
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "INSERT INTO auth_replay_reservations (principal_scheme, principal_identifier, "
            "request_id, request_hash, response_status, response_body, created_at) "
            "VALUES (?, ?, ?, ?, 200, ?, 't')",
            (
                _SIGNER.identity.scheme.value,
                _SIGNER.identity.identifier,
                request_id,
                hashlib.sha256(request_id.encode()).hexdigest(),
                stored,
            ),
        )
    connection.close()


def _rewrite(path: Path, rewrite: _DropSecret) -> sqlite3.Connection:
    """Apply the rewrite as a chain's later migration; the chain's open connection."""
    chain = dataclasses.replace(
        CORE_CHAIN,
        migrations=(
            *CORE_CHAIN.migrations,
            Migration(_REWRITE_ID, rewrite_recorded_outcomes(rewrite)),
        ),
    )
    connection = sqlite3.connect(path)
    report = migrate(chain, SqliteMigrationConnection(connection))
    assert report.applied == (_REWRITE_ID,)
    return connection


def _rows(path: Path) -> dict[str, tuple]:
    connection = sqlite3.connect(path)
    try:
        return {
            row[2]: row
            for row in connection.execute("SELECT * FROM auth_replay_reservations")
        }
    finally:
        connection.close()


@pytest.fixture
def database(tmp_path) -> Path:
    return Path(core_database(tmp_path / "storefront.db"))


async def test_a_rewritten_outcome_is_stored_as_outcomes_are_recorded(database) -> None:
    client = SQLiteClient(str(database))
    await _record(client, "reveal", {"kind": "reveal", "secret": "s3cret", "note": "café"})
    # The same body without its secret, recorded by the client for comparison.
    await _record(client, "expected", {"kind": "reveal", "note": "café"})
    # A body stored in another JSON form is stored in the recorded one once rewritten.
    _store_raw(database, "spaced", '{ "secret": "s3cret",  "kind": "reveal", "note": "café" }')
    before = _rows(database)

    _rewrite(database, _DropSecret()).close()

    after = _rows(database)
    assert json.loads(after["reveal"][5]) == {"kind": "reveal", "note": "café"}
    assert after["reveal"][5] == after["spaced"][5] == before["expected"][5]
    # Only the body changes: its status, hash and every other column are kept.
    for request_id in ("reveal", "spaced"):
        assert after[request_id][:5] == before[request_id][:5]
        assert after[request_id][6:] == before[request_id][6:]


async def test_outcomes_the_rewrite_keeps_and_bodies_not_json_are_untouched(database) -> None:
    client = SQLiteClient(str(database))
    await _record(client, "accepted", {"action": "accept", "kind": "negotiation"})
    await _record(client, "listed", [{"listing_id": "L1"}, {"listing_id": "L2"}])
    _store_raw(database, "spaced", '{ "kind": "other",  "secret": "kept" }')
    _store_raw(database, "text", "not a JSON body {")
    before = _rows(database)
    rewrite = _DropSecret()

    _rewrite(database, rewrite).close()

    assert _rows(database) == before
    # Every JSON body was offered to the rewrite; the text one never was.
    assert sorted(map(repr, rewrite.given)) == sorted(
        map(
            repr,
            [
                {"action": "accept", "kind": "negotiation"},
                [{"listing_id": "L1"}, {"listing_id": "L2"}],
                {"kind": "other", "secret": "kept"},
            ],
        )
    )


async def test_a_reservation_with_no_recorded_outcome_is_skipped(database) -> None:
    client = SQLiteClient(str(database))
    await _reserve(client, "running")
    before = _rows(database)
    assert before["running"][5] is None
    rewrite = _DropSecret()

    _rewrite(database, rewrite).close()

    assert _rows(database) == before
    assert rewrite.given == []


@pytest.mark.parametrize("setting", [0, 1, 2], ids=["off", "on", "fast"])
async def test_the_connections_secure_delete_is_restored(database, setting) -> None:
    client = SQLiteClient(str(database))
    await _record(client, "reveal", {"kind": "reveal", "secret": "s3cret"})
    chain = dataclasses.replace(
        CORE_CHAIN,
        migrations=(
            *CORE_CHAIN.migrations,
            Migration(_REWRITE_ID, rewrite_recorded_outcomes(_DropSecret())),
        ),
    )
    connection = sqlite3.connect(database)
    try:
        # FAST is set by name: SQLite reads `= 2` as on.
        connection.execute(f"PRAGMA secure_delete = {'FAST' if setting == 2 else setting}")

        migrate(chain, SqliteMigrationConnection(connection))

        assert connection.execute("PRAGMA secure_delete").fetchone() == (setting,)
        assert json.loads(
            connection.execute("SELECT response_body FROM auth_replay_reservations").fetchone()[0]
        ) == {"kind": "reveal"}
    finally:
        connection.close()


async def test_the_space_a_shortened_outcome_frees_is_overwritten(database) -> None:
    """Rows sharing one page, each losing a member: with ``secure_delete`` off,
    a shortened row leaves its removed bytes in the page's free space."""
    client = SQLiteClient(str(database))
    for index in range(3):
        await _record(
            client,
            f"reveal-{index}",
            {"kind": "reveal", "note": "k" * 50, "secret": f"removed-{index}-" + "z" * 200},
        )
    assert b"removed-0-" in database.read_bytes()

    _rewrite(database, _DropSecret()).close()

    assert b"removed-" not in database.read_bytes()
    assert {json.loads(row[5])["note"] for row in _rows(database).values()} == {"k" * 50}
