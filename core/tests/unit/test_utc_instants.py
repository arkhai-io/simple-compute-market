from __future__ import annotations

from datetime import datetime, timezone

import pytest

from market_core import format_utc_instant, parse_utc_instant


@pytest.mark.parametrize("text", ["2027-01-15T00:00:00Z", "2027-01-15T00:00:00+00:00", "2027-01-15T00:00:00.000+00:00"])
def test_a_zero_offset_instant_is_read(text) -> None:
    assert parse_utc_instant(text) == datetime(2027, 1, 15, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "text", ["2027-01-15T00:00:00", "2027-01-15T02:00:00+02:00", "2027-01-15", "next tuesday", "", 1768435200, None]
)
def test_a_value_without_a_zero_utc_offset_is_not_an_instant(text) -> None:
    assert parse_utc_instant(text) is None


def test_an_instant_is_written_in_utc_with_a_z_suffix() -> None:
    assert format_utc_instant(datetime(2027, 1, 15, 1, tzinfo=timezone.utc)) == "2027-01-15T01:00:00Z"
