"""UTC instants as the marketplace writes them on the wire.

An instant travels as ISO 8601 text with a zero UTC offset, ``Z`` or
``+00:00``, and is compared as the instant it denotes, never as text, so
``2027-01-15T01:00:00+00:00`` is after ``2027-01-15T00:00:00Z``. A value without
an offset, or with another one, is not a UTC instant: a reader would have to
guess the zone the writer meant.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

_UTC_OFFSET = timedelta(0)


def parse_utc_instant(text: object) -> datetime | None:
    """``text`` as an aware UTC instant, or ``None`` when it is not one."""

    if not isinstance(text, str):
        return None
    # ``Z`` is spelled out because ``fromisoformat`` reads it only from Python
    # 3.11, below this package's supported floor.
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() != _UTC_OFFSET:
        return None
    return parsed.astimezone(timezone.utc)


def format_utc_instant(instant: datetime) -> str:
    """``instant`` in its canonical text: ISO 8601 in UTC, suffixed ``Z``."""

    return instant.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


__all__ = ["format_utc_instant", "parse_utc_instant"]
