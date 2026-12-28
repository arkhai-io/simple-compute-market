"""What custody binds into each ciphertext, the form of its timestamps, and its dialects.

Unit: the layout functions alone.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from market_introduction_custody import SCHEMA_STATEMENTS, format_timestamp, schema_statements
from market_introduction_custody.store import (
    held_associated_data,
    parse_timestamp,
    slot_associated_data,
)


def test_a_slots_associated_data_binds_the_introduction_slot_and_role_and_nothing_that_changes() -> None:
    assert slot_associated_data("intro-1", "a", "buyer") == (
        b'{"introduction_id":"intro-1","protocol":"arkhai.introduction-custody.v1","role":"buyer","slot":"a"}'
    )


def test_a_held_contacts_associated_data_binds_its_identifier_role_and_stage() -> None:
    assert held_associated_data("held-1", "respondent") == (
        b'{"held_id":"held-1","protocol":"arkhai.introduction-custody.v1","role":"respondent","stage":"held"}'
    )


def test_a_timestamp_is_utc_at_second_precision_in_one_width() -> None:
    instant = datetime(2026, 11, 29, 11, 0, 5, tzinfo=timezone(timedelta(hours=1)))
    assert format_timestamp(instant) == "2026-11-29T10:00:05Z"
    assert parse_timestamp("2026-11-29T10:00:05Z") == instant


def test_a_naive_instant_is_refused_rather_than_read_as_local_time() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        format_timestamp(datetime(2026, 11, 29, 10, 0, 5))


def test_a_dialect_custody_has_no_schema_for_is_refused_by_name() -> None:
    with pytest.raises(ValueError, match="no schema for the 'oracle' dialect; it supports postgresql, sqlite"):
        schema_statements("oracle")


@pytest.mark.parametrize("dialect", sorted(SCHEMA_STATEMENTS))
def test_no_statement_holds_a_bind_parameter(dialect: str) -> None:
    """A host's migration may pass each statement through SQLAlchemy's ``text``,
    which reads ``:name`` as a bind parameter, so no statement holds a colon."""
    for statement in schema_statements(dialect):
        assert ":" not in statement
