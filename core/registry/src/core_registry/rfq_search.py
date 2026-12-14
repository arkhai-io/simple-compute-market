"""RFQ search narrowed in the database by values kept beside each RFQ.

For each path the RFQ declaration's filters read, ``rfq_search_values`` holds the
values the filter evaluator's own path resolution yields from an RFQ's published
body (:func:`core_registry.api.filter_eval.path_values`), each projected into the
column its filter's value type compares it in. The table names no field and no
domain: a new requirement, field or listing schema adds rows, never columns.

The evaluator is the one definition of what a filter means. These values are
derived from it and decide nothing, so they may be approximate: a number is a
binary64 float, rounded to the nearest; one beyond binary64's range is an
infinity; a boolean is also ``1.0`` or ``0.0``. A filtered search narrows by
them to its candidates, a superset of the open RFQs its filters pass, and the
evaluator decides each candidate over its published body. The superset is the
one property the values owe, and it holds because every value a filter could
pass is kept, and a stored value and a query bound are projected by one map that
never decreases (:func:`project_number`), so a range compared inclusively at the
float column, its exclusive bounds included, keeps every value the evaluator
passes. How the database reaches the candidates is its engine's plan, with an
index on each column by path for it. Text is indexed by its key
(:func:`text_key`), a digest a PostgreSQL index entry holds whatever the text's
length, and a member is matched by its key and its text both. A text UTF-8
cannot encode is kept nowhere, since no search can name it
(:func:`project_value`).

Every value is written in the transaction that creates its RFQ, which never
changes what a filter reads afterwards. ``rfq_search_state`` names the
declaration the values were built under, and :meth:`RfqSearch.rebuild_if_stale`
rebuilds every stored RFQ's values in one transaction when it names another. A
registry offering RFQs runs it at startup, under the declaration it derives and
before any route is served, so every search narrows by values built under the
declaration it serves, for every stored RFQ.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from market_core import parse_utc_instant
from sqlalchemy import and_, delete, insert, or_, select, update
from sqlalchemy.orm import Session

from core_registry.api.filter_eval import Criterion, path_values, resolved_decimal, resolves_per_option
from core_registry.api.filter_spec import FilterDecl
from core_registry.db.models import Rfq, RfqSearchState, RfqSearchValue
from core_registry.regions import region_table
from core_registry.rfq_declaration import RfqDeclaration

__all__ = [
    "RfqSearch",
    "SearchRow",
    "project_instant",
    "project_number",
    "project_value",
    "search_rows",
    "text_key",
]

_values = RfqSearchValue.__table__
_state = RfqSearchState.__table__

#: The one row of ``rfq_search_state``, which the revision seeds.
_STATE_ROW = 1
#: How many rows a rebuild inserts in one statement.
_INSERT_BATCH = 1_000

#: A search value as its row holds it: ``(path, text_value, number_value, instant_value)``.
SearchRow = tuple[str, str | None, float | None, datetime | None]

#: The value types whose filters compare in the text column.
_TEXT_TYPES = ("string", "address", "region")
#: The value types whose filters compare in the number column.
_NUMBER_TYPES = ("boolean", "integer", "number", "decimal_text")


def text_key(text: str) -> str:
    """The key ``text`` is indexed by: the SHA-256 hex digest of its UTF-8 bytes.

    A text value has no bound, and a PostgreSQL B-tree entry holds about 2.7 KB,
    so the text column is indexed by this fixed-length key instead. Two texts
    sharing a key would only add a candidate, which the evaluator decides."""

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _encodable(text: str) -> bool:
    """Whether UTF-8 encodes ``text``: whether it holds no lone surrogate."""

    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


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

    A text UTF-8 cannot encode, one holding a lone surrogate that JSON's escapes
    admit, is kept nowhere. A create refuses one, but a stored body may still
    hold one; neither database can store it, and no search can name it, since no
    member a query parameter carries holds a lone surrogate: its percent-escapes
    are decoded as UTF-8, invalid bytes replaced.
    """

    if value_type in _TEXT_TYPES:
        return (value, None, None) if isinstance(value, str) and _encodable(value) else None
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
    current declaration: it writes an RFQ's search values, rebuilds them under
    the current declaration, and narrows a search to its candidates. A write
    runs in the caller's transaction; the rebuild commits its own."""

    def __init__(self, db: Session, declaration: RfqDeclaration) -> None:
        self.db = db
        self.declaration = declaration
        self._declared = {declared.name: declared for declared in declaration.filters}
        self._types = _types_by_path(declaration.filters)

    def candidates(self, criteria: Sequence[Criterion], now: datetime) -> list[str]:
        """The ids of the RFQs open at ``now`` that the search values cannot rule
        out under ``criteria``, newest first with the RFQ id breaking ties: a
        superset of those every criterion passes, never omitting one.

        Each criterion narrows by ``rfq_id IN`` the RFQs holding a value it could
        pass at its path, the same SQL on every database. One that passes an RFQ
        with no usable value at its path admits those holding none there too. A
        criterion the values cannot narrow -- an op or a value type they keep
        nothing for -- narrows nothing, and the evaluator alone decides it.
        """

        query = select(Rfq.rfq_id).where(Rfq.open_at(now))
        for criterion in criteria:
            narrowing = self._narrowing(criterion)
            if narrowing is not None:
                query = query.where(narrowing)
        return list(self.db.scalars(query.order_by(Rfq.created_at.desc(), Rfq.rfq_id)))

    def _narrowing(self, criterion: Criterion) -> Any:
        declared = self._declared.get(criterion.name)
        # A settlement option's lifecycle field or asset resolves per option, not
        # by its path, so its values are not the ones kept here; and the evaluator
        # decides every criterion on an option's path against one and the same
        # option when such a criterion is in the search: one option may pass
        # where values gathered across every option say another fails, so
        # neither is narrowed.
        if declared is None or criterion.option_scoped or resolves_per_option(criterion.name):
            return None
        holding = _holding(criterion)
        if holding is None:
            return None
        at_path = _values.c.path == declared.path
        matching = Rfq.rfq_id.in_(select(_values.c.rfq_id).where(at_path, holding))
        if criterion.on_missing == "fail":
            return matching
        # The evaluator passes this criterion where it finds no usable value at
        # the path. An RFQ holding no row there has none; one holding a row has
        # one only where every row at the path is of this criterion's type, so a
        # path another value type reads too is not narrowed.
        if self._types[declared.path] != [criterion.value_type]:
            return None
        return or_(matching, Rfq.rfq_id.not_in(select(_values.c.rfq_id).where(at_path)))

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


def _holding(criterion: Criterion) -> Any:
    """The condition a search value holding something ``criterion`` could pass
    meets, or ``None`` when the values cannot say.

    A bound or a member is projected by the map that projects stored values, so
    equal values meet and ordered values keep their order. A range compares its
    bounds inclusively, whether they are inclusive or exclusive; a bound that is
    no number, such as a NaN, which every value passes, bounds nothing. A region
    holds the query's own value, its members and the areas containing it.
    """

    value_type = criterion.value_type
    if criterion.op == "in":
        members = criterion.values or ()
        if value_type == "region":
            table = region_table()
            found = set().union(*(table.matched_by(member) for member in members if isinstance(member, str)))
            return _text_in(sorted(found))
        if value_type in _TEXT_TYPES:
            return _text_in([member for member in members if isinstance(member, str)])
        if value_type in _NUMBER_TYPES:
            projected = (project_number(member) for member in members)
            return _values.c.number_value.in_([number for number in projected if number is not None])
        if value_type == "utc_instant":
            projected_instants = (project_instant(member) for member in members)
            return _values.c.instant_value.in_([instant for instant in projected_instants if instant is not None])
        return None
    bounds = criterion.range_
    if bounds is not None:
        if value_type in _NUMBER_TYPES:
            column, project = _values.c.number_value, project_number
        elif value_type == "utc_instant":
            column, project = _values.c.instant_value, project_instant
        else:
            return None
        conditions = [column.is_not(None)]
        low = None if bounds.min is None else project(bounds.min)
        high = None if bounds.max is None else project(bounds.max)
        if low is not None:
            conditions.append(column >= low)
        if high is not None:
            conditions.append(column <= high)
        return and_(*conditions)
    return None


def _text_in(members: list[str]) -> Any:
    """A text value equal to one of ``members``: by its key, which the index
    holds, and by its text."""

    return and_(
        _values.c.text_key.in_([text_key(member) for member in members]),
        _values.c.text_value.in_(members),
    )


def _value_rows(rfq_id: str, rows: Iterable[SearchRow]) -> list[dict[str, Any]]:
    return [
        {
            "rfq_id": rfq_id,
            "path": path,
            "text_value": text,
            "text_key": None if text is None else text_key(text),
            "number_value": number,
            "instant_value": instant,
        }
        for path, text, number, instant in rows
    ]
