"""The registry's stored instants: written as UTC, read back naive UTC on every database."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.dialects import postgresql, sqlite

from core_registry.db.models import UtcDateTime

INSTANT = datetime(2026, 12, 9, 20, 0, 0)
BERLIN = timezone(timedelta(hours=1))


def test_a_naive_value_is_written_as_utc() -> None:
    written = UtcDateTime().process_bind_param(INSTANT, postgresql.dialect())
    assert written == INSTANT.replace(tzinfo=timezone.utc)


def test_an_aware_value_is_written_in_utc() -> None:
    written = UtcDateTime().process_bind_param(datetime(2026, 12, 9, 21, 0, 0, tzinfo=BERLIN), postgresql.dialect())
    assert written == INSTANT.replace(tzinfo=timezone.utc)
    assert written.utcoffset() == timedelta(0)


def test_an_aware_value_is_read_back_naive_utc() -> None:
    read = UtcDateTime().process_result_value(datetime(2026, 12, 9, 21, 0, 0, tzinfo=BERLIN), postgresql.dialect())
    assert read == INSTANT and read.tzinfo is None


def test_a_naive_value_is_read_back_as_stored() -> None:
    assert UtcDateTime().process_result_value(INSTANT, sqlite.dialect()) == INSTANT


def test_no_value_stays_none() -> None:
    assert UtcDateTime().process_bind_param(None, sqlite.dialect()) is None
    assert UtcDateTime().process_result_value(None, postgresql.dialect()) is None
