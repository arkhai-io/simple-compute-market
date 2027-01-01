"""The authority's own evidence of a filing: how it reads the filed Agreement's terms.

The contract's ruling traces hold one envelope of the authority's own in each filed
entry, produced by its account at the instant it recorded the filing; none shows where it
stands beside a filer's items, and the double puts it last. Its bytes are the
contract's ``MappingCheck``: the terms every payment part must carry under the
Agreement, or the term it could not read, and the parts that differ from them. The
double maps the terms as the contract's vectors do and compares no part, so it states
no mismatch.
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any
from uuid import UUID

#: The kind of the authority's mapping envelope.
MAPPING_EVIDENCE = "arkhai.mediation.mapping.v1"


class _Unreadable(Exception):
    """A term of the Agreement the mapping needs and cannot read, by its path."""


def _term(agreement: Mapping[str, Any], path: str, read: Callable[[Any], Any]) -> Any:
    value: Any = agreement
    for name in path.split("."):
        if not isinstance(value, Mapping) or name not in value:
            raise _Unreadable(path)
        value = value[name]
    try:
        return read(value)
    except (TypeError, ValueError, OverflowError) as malformed:
        raise _Unreadable(path) from malformed


def _seconds(value: Any) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("not a whole number of seconds")
    return value


def _capped_seconds(value: Any) -> int | None:
    return None if value is None else _seconds(value)


def _boundary(value: Any) -> int:
    """The payment boundary of an instant: a whole second, the first no earlier."""

    instant = datetime.fromisoformat(value)
    if instant.tzinfo is None:
        raise ValueError("no offset")
    return int(instant.replace(microsecond=0).timestamp()) + (instant.microsecond > 0)


def _account(value: Any) -> str:
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError("not an account id")
    return value


def mapped_terms(agreement: Mapping[str, Any]) -> dict[str, Any]:
    """The contract's ``MappingResult`` of ``agreement``: its expected payment terms,
    or ``unreadable`` naming the first term missing or malformed."""

    adjudication = "settlement.lifecycle.adjudication"
    try:
        duration = _term(agreement, "duration_seconds", _seconds)
        start = _term(agreement, "start_utc", _boundary)
        window = _term(agreement, f"{adjudication}.dispute_window_seconds", _seconds)
        hold = _term(agreement, f"{adjudication}.case_hold_max_seconds", _capped_seconds)
        account = _term(agreement, f"{adjudication}.dispute.account", _account)
    except _Unreadable as unreadable:
        path = str(unreadable)
        return {"status": "unreadable",
                "issues": [{"path": path, "reason": f"No readable {path}"}]}
    return {"status": "mapped", "expected": {
        "end": start + duration,
        "hold": {"afterStop": f"PT{window}S"},
        "maxHoldExtension": None if hold is None else f"PT{hold}S",
        "authorities": {
            "stop": [{"account": account, "notice": "PT0S", "partialPeriod": "chosen"}],
            "reverse": [account], "extend": [account]},
    }}


def mapping_evidence(agreement: Mapping[str, Any], *, account: str, at: int) -> dict[str, Any]:
    """The envelope the authority ``account`` adds to a filing it recorded at ``at``."""

    # Compact JSON in the contract's member order, as the authority writes it.
    body = json.dumps({"mapping": mapped_terms(agreement), "mismatches": []},
                      separators=(",", ":")).encode()
    return {"kind": MAPPING_EVIDENCE, "producer": account, "at": at,
            "sha256": hashlib.sha256(body).hexdigest(),
            "bytes": base64.urlsafe_b64encode(body).decode().rstrip("=")}
