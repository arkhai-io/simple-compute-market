"""The search values kept beside each RFQ in the database.

For each path the RFQ declaration's filters read, ``rfq_search_values`` holds the
values the filter evaluator's own path resolution yields from an RFQ's published
body (:func:`core_registry.api.filter_eval.path_values`), each projected into the
column its filter's value type compares it in. The table names no field and no
domain: a new requirement, field or listing schema adds rows, never columns.

The evaluator is the one definition of what a filter means. These values are
derived from it and decide nothing, so they may be approximate: a number is a
binary64 float, rounded to the nearest; one beyond binary64's range is an
infinity; a boolean is also ``1.0`` or ``0.0``. What they owe is that every value
a filter could pass is kept, in an order the evaluator's comparison keeps: a
stored value and a query bound are projected by one map that never decreases
(:func:`project_number`).

Every value is written in the transaction that creates its RFQ, which never
changes what a filter reads afterwards. ``rfq_search_state`` names the
declaration the values were built under, and :meth:`RfqSearch.rebuild_if_stale`
rebuilds every stored RFQ's values in one transaction when it names another.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from market_core import parse_utc_instant
from sqlalchemy import delete, insert, select, update
from sqlalchemy.orm import Session

from core_registry.api.filter_eval import path_values, resolved_decimal
from core_registry.api.filter_spec import FilterDecl
from core_registry.db.models import Rfq, RfqSearchState, RfqSearchValue
from core_registry.rfq_declaration import RfqDeclaration

__all__ = [
    "RfqSearch",
    "SearchRow",
    "project_instant",
    "project_number",
    "project_value",
    "search_rows",
]

_values = RfqSearchValue.__table__
_state = RfqSearchState.__table__

#: The one row of ``rfq_search_state``, which the revision seeds.
_STATE_ROW = 1
#: How many rows a rebuild inserts in one statement.
_INSERT_BATCH = 1_000

#: A search value as its row holds it: ``(path, text_value, number_value, instant_value)``.
SearchRow = tuple[str, str | None, float | None, datetime | None]


def project_number(value: object) -> float | None:
    """``value`` as the number column holds it, or ``None`` when it is no number.

    The map never decreases across every numeric type a document or a query bound
    carries, so comparing projections keeps every order the evaluator's exact
    comparison finds: a value within binary64's range rounds to the nearest float,
    and an ``int`` or a ``Decimal`` beyond it is ``+inf`` or ``-inf``. An integer
    is compared before it is converted, since converting one past the largest
    float raises rather than rounding. A boolean is ``1.0`` or ``0.0``, as Python
    compares it, so the evaluator's equality of ``True``, ``1`` and ``1.0`` and a
    numeric range passing a boolean both keep their candidates. A NaN, which the
    evaluator never orders, is no number.
    """

    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, int):
        try:
            return float(value)
        except OverflowError:
            return math.inf if value > 0 else -math.inf
    if isinstance(value, float):
        return None if math.isnan(value) else value
    if isinstance(value, Decimal):
        # A Decimal beyond binary64's range converts to an infinity rather than
        # raising, and its own infinities convert to theirs.
        return None if value.is_nan() else float(value)
    return None


def project_instant(value: object) -> datetime | None:
    """``value`` as the instant column holds it, naive UTC as the registry stores
    times, or ``None`` when it is no UTC instant: a document's instant text, read
    as the evaluator reads a ``utc_instant``, or a query bound already parsed."""

    instant = value if isinstance(value, datetime) else parse_utc_instant(value)
    if instant is None or instant.tzinfo is None:
        return None
    return instant.astimezone(timezone.utc).replace(tzinfo=None)


def project_value(value: object, value_type: str) -> tuple[str | None, float | None, datetime | None] | None:
    """The columns a value a filter of ``value_type`` reads is kept in, or ``None``
    when the evaluator finds nothing in it that such a filter compares.

    Each type keeps exactly the values its filter can pass: text for a string, an
    address or a region; a number for an integer or a number, and for the decimal
    text the evaluator parses (never a JSON number, which it drops); an instant for
    the instant text it parses; and for a boolean its JSON spelling with its number,
    and any other number, which the evaluator's equality may find equal to it.
    """

    if value_type in ("string", "address", "region"):
        return (value, None, None) if isinstance(value, str) else None
    if value_type == "boolean":
        if isinstance(value, bool):
            return ("true" if value else "false", project_number(value), None)
        number = project_number(value)
        return None if number is None else (None, number, None)
    if value_type in ("integer", "number"):
        number = project_number(value)
        return None if number is None else (None, number, None)
    if value_type == "decimal_text":
        parsed = resolved_decimal(value)
        return None if parsed is None else (None, project_number(parsed), None)
    if value_type == "utc_instant":
        instant = project_instant(value)
        return None if instant is None else (None, None, instant)
    return None


def _types_by_path(filters: Iterable[FilterDecl]) -> dict[str, list[str]]:
    """Each path the filters read, in the order first read, with every value type
    a filter reads it under."""

    found: dict[str, list[str]] = {}
    for declared in filters:
        types = found.setdefault(declared.path, [])
        if declared.value_type not in types:
            types.append(declared.value_type)
    return found


def search_rows(document: dict[str, Any], filters: Sequence[FilterDecl]) -> list[SearchRow]:
    """The search values of a published RFQ body under ``filters``: for each path
    they read, the values the evaluator's path resolution yields, each projected
    as each value type reading the path keeps it, without repeats."""

    rows: dict[SearchRow, None] = {}
    for path, types in _types_by_path(filters).items():
        for value in path_values(document, path):
            for value_type in types:
                projected = project_value(value, value_type)
                if projected is not None:
                    rows[(path, *projected)] = None
    return list(rows)


class RfqSearch:
    """RFQ search's storage, over the RFQ service's database session and the
    current declaration: it writes an RFQ's search values and rebuilds them under
    the current declaration. A write runs in the caller's transaction; the
    rebuild commits its own."""

    def __init__(self, db: Session, declaration: RfqDeclaration) -> None:
        self.db = db
        self.declaration = declaration

    def project(self, rfq_id: str, published: dict[str, Any]) -> None:
        """Write the search values of the RFQ ``rfq_id``, whose published body is
        ``published``, in the caller's transaction."""

        self._insert(_value_rows(rfq_id, search_rows(published, self.declaration.filters)))

    def rebuild_if_stale(self) -> int | None:
        """Rebuild every stored RFQ's search values, in every state, when they
        were built under a declaration other than the current one, and record the
        current one, in one transaction; answers how many RFQs were rebuilt, or
        ``None`` when the values are current and nothing was written."""

        built_under = self.db.execute(
            select(_state.c.declaration_etag).where(_state.c.id == _STATE_ROW)
        ).scalar_one()
        if built_under == self.declaration.etag:
            return None
        self.db.execute(delete(_values))
        rebuilt = 0
        pending: list[dict[str, Any]] = []
        for rfq in self.db.scalars(select(Rfq).order_by(Rfq.created_at, Rfq.rfq_id)):
            pending.extend(_value_rows(rfq.rfq_id, search_rows(rfq.published_request(), self.declaration.filters)))
            rebuilt += 1
            if len(pending) >= _INSERT_BATCH:
                self._insert(pending)
                pending = []
        self._insert(pending)
        self.db.execute(
            update(_state).where(_state.c.id == _STATE_ROW).values(declaration_etag=self.declaration.etag)
        )
        self.db.commit()
        return rebuilt

    def _insert(self, rows: list[dict[str, Any]]) -> None:
        if rows:
            self.db.execute(insert(_values), rows)


def _value_rows(rfq_id: str, rows: Iterable[SearchRow]) -> list[dict[str, Any]]:
    return [
        {"rfq_id": rfq_id, "path": path, "text_value": text, "number_value": number, "instant_value": instant}
        for path, text, number, instant in rows
    ]
