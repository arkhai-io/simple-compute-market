"""The tests' reach past custody into the database, in each dialect's form."""

from __future__ import annotations

from pathlib import Path

from market_introduction_custody.schema import held_contacts, introductions
from sqlalchemy import Connection, Engine, select


def drop_the_one_way_trigger(conn: Connection) -> None:
    """Drop the trigger refusing every change to an introduction but its
    redaction or re-encryption, standing for a database edited directly."""

    if conn.dialect.name == "postgresql":
        conn.exec_driver_sql("DROP TRIGGER custody_introductions_one_way ON custody_introductions")
    else:
        conn.exec_driver_sql("DROP TRIGGER custody_introductions_one_way")


def stored_bytes(engine: Engine) -> bytes:
    """What the database stores of custody's tables, as bytes.

    On SQLite the database file itself, so nothing a page or a journal keeps
    escapes it. On PostgreSQL, whose files are the server's, every value of
    every row of custody's tables, a ciphertext as the bytes stored and text as
    UTF-8.
    """

    if engine.dialect.name == "sqlite":
        engine.dispose()
        return Path(str(engine.url.database)).read_bytes()
    found = bytearray()
    with engine.connect() as conn:
        for table in (introductions, held_contacts):
            for row in conn.execute(select(table)):
                for value in row:
                    if isinstance(value, (bytes, memoryview)):
                        found += bytes(value)
                    elif value is not None:
                        found += str(value).encode()
    return bytes(found)
