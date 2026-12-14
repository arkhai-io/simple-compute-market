"""The projection of a value into the column RFQ search keeps it in.

Unit: the pure maps from a value a filter reads, or a query bound, to the text,
number or instant column, from a text to the key the text column is indexed
by, and from a published RFQ body to its search rows, with no database. A search narrowed by the rows keeps every RFQ the evaluator passes
only because the number map never decreases, so that is proven over a generated
sequence spanning binary64's range and beyond it, under a fixed seed.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import sys
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from core_registry.api.filter_spec import FilterDecl
from core_registry.rfq_declaration import current_rfq_declaration
from core_registry.rfq_search import project_instant, project_number, project_value, search_rows, text_key

#: The generated sequence's seed, fixed so a failure reproduces.
SEED = 20261213
LARGEST = sys.float_info.max


def _generated_numbers() -> list[int | float | Decimal]:
    """Integers, floats and decimals spanning binary64's range and beyond it,
    with the values beside its edges, where rounding meets overflow."""

    rng = random.Random(SEED)
    found: list[int | float | Decimal] = []
    for _ in range(400):
        exponent = rng.randint(-330, 330)
        mantissa = rng.uniform(-10, 10)
        found.append(Decimal(f"{mantissa:.25f}").scaleb(exponent))
        found.append(rng.choice([-1, 1]) * rng.randint(0, 10 ** rng.randint(0, 320)))
        try:
            found.append(mantissa * 10.0**exponent)
        except OverflowError:
            found.append(math.copysign(math.inf, mantissa))
    edge = int(LARGEST)
    # The integers either side of where converting one stops rounding to the
    # largest float and overflows instead.
    overflow = 2**1024 - 2**970
    for value in (edge, edge + 1, overflow - 1, overflow, overflow + 1, 2**1024, 10**309):
        found.extend((value, -value))
    found.extend((LARGEST, -LARGEST, math.inf, -math.inf, 0, 0.0, -0.0, Decimal("0"), True, False))
    found.extend((Decimal("1e400"), Decimal("-1e400"), Decimal("Infinity"), Decimal("-Infinity")))
    found.extend((Decimal("18.000000000000000001"), Decimal("18"), 18, 18.0, 2**64 + 1, 2**53 + 1))
    return found


def test_the_number_map_never_decreases() -> None:
    ordered = sorted(_generated_numbers())
    projected = [project_number(value) for value in ordered]

    assert None not in projected
    for (low, high), (low_projected, high_projected) in zip(
        zip(ordered, ordered[1:]), zip(projected, projected[1:])
    ):
        assert low_projected <= high_projected, (low, high)
        if low == high:
            assert low_projected == high_projected, (low, high)


@pytest.mark.parametrize("value", [10**309, Decimal("1e400"), 2**1024], ids=["10**309", "1e400", "2**1024"])
def test_a_magnitude_beyond_binary64_is_an_infinity(value) -> None:
    assert project_number(value) == math.inf
    assert project_number(-value) == -math.inf


def test_a_value_within_range_rounds_to_the_nearest_float() -> None:
    assert project_number(2**53 + 1) == float(2**53)
    assert project_number(Decimal("18.000000000000000001")) == 18.0
    assert project_number(int(LARGEST) + 1) == LARGEST


@pytest.mark.parametrize("value", [math.nan, Decimal("NaN"), Decimal("sNaN")], ids=["float", "decimal", "signalling"])
def test_a_nan_is_no_number(value) -> None:
    assert project_number(value) is None


def test_a_boolean_is_one_or_zero() -> None:
    assert project_number(True) == 1.0
    assert project_number(False) == 0.0


@pytest.mark.parametrize("value", ["8", None, [8], {"amount": 8}], ids=["text", "null", "list", "object"])
def test_what_is_not_a_number_is_none(value) -> None:
    assert project_number(value) is None


def test_an_instant_is_naive_utc() -> None:
    assert project_instant("2027-02-01T00:00:00+00:00") == datetime(2027, 2, 1)
    assert project_instant("2027-02-01T00:00:00Z") == datetime(2027, 2, 1)
    assert project_instant(datetime(2027, 2, 1, tzinfo=timezone.utc)) == datetime(2027, 2, 1)


@pytest.mark.parametrize("value", ["2027-02-01T00:00:00+01:00", "2027-02-01T00:00:00", "soon", 1_800_000_000])
def test_what_the_evaluator_reads_as_no_instant_is_none(value) -> None:
    assert project_instant(value) is None


@pytest.mark.parametrize(
    ("value", "value_type", "columns"),
    [
        ("H100", "string", ("H100", None, None)),
        ("DE", "region", ("DE", None, None)),
        (8, "integer", (None, 8.0, None)),
        (99.5, "number", (None, 99.5, None)),
        (True, "boolean", ("true", 1.0, None)),
        (False, "boolean", ("false", 0.0, None)),
        (1, "boolean", (None, 1.0, None)),
        ("18.50", "decimal_text", (None, 18.5, None)),
        ("1" + "0" * 400, "decimal_text", (None, math.inf, None)),
        ("2027-02-01T00:00:00Z", "utc_instant", (None, None, datetime(2027, 2, 1))),
    ],
)
def test_each_value_type_keeps_what_its_filter_compares(value, value_type, columns) -> None:
    assert project_value(value, value_type) == columns


@pytest.mark.parametrize(
    ("value", "value_type"),
    [
        (8, "string"),
        ("8", "integer"),
        ("true", "boolean"),
        (18.5, "decimal_text"),
        ("NaN", "decimal_text"),
        ("2027-02-01", "utc_instant"),
        (8, "region"),
        ("\ud800", "region"),
        ("H1\udfff00", "string"),
    ],
    ids=lambda value: repr(value),
)
def test_a_value_its_filter_cannot_compare_is_kept_nowhere(value, value_type) -> None:
    assert project_value(value, value_type) is None


def test_a_text_utf_8_cannot_encode_yields_no_row_beside_the_text_it_can() -> None:
    body = json.loads('{"regions": ["\\ud800", "DE"], "node_count": 1}')

    rows = search_rows(body, current_rfq_declaration().filters)

    assert sorted(rows, key=repr) == sorted(
        [("$.regions[*]", "DE", None, None), ("$.node_count", None, 1.0, None)], key=repr
    )


def test_a_body_yields_a_row_per_value_each_filter_path_resolves() -> None:
    body = {
        "requirements": {"gpu_model": "H100", "gpu_count": 8, "sla": 99.5, "static_ip": True},
        "node_count": 100,
        "regions": ["DE", "150", "eu-central-1"],
        "start_window": {"earliest": "2027-01-01T00:00:00Z", "latest": "2027-02-01T00:00:00Z"},
        "term_seconds": 15552000,
        "target_rate": {"amount": "18.50", "asset": "USD", "period": "hour"},
        "respond_by": "2026-12-16T09:45:00Z",
    }

    rows = search_rows(body, current_rfq_declaration().filters)

    # Several filters read one path -- a range's bound and its alias, the target
    # rate's two bounds -- and each value is kept once.
    assert sorted(rows, key=repr) == sorted(
        [
            ("$.requirements.gpu_model", "H100", None, None),
            ("$.requirements.gpu_count", None, 8.0, None),
            ("$.requirements.sla", None, 99.5, None),
            ("$.requirements.static_ip", "true", 1.0, None),
            ("$.node_count", None, 100.0, None),
            ("$.regions[*]", "DE", None, None),
            ("$.regions[*]", "150", None, None),
            ("$.regions[*]", "eu-central-1", None, None),
            ("$.start_window.latest", None, None, datetime(2027, 2, 1)),
            ("$.term_seconds", None, 15552000.0, None),
            ("$.target_rate.amount", None, 18.5, None),
            ("$.target_rate.asset", "USD", None, None),
            ("$.target_rate.period", "hour", None, None),
        ],
        key=repr,
    )


def test_a_path_read_under_two_value_types_keeps_each_type_s_rows() -> None:
    filters = [
        FilterDecl(name="as_text", path="$.amount", op="in", value_type="string"),
        FilterDecl(name="as_decimal", path="$.amount", op="range", value_type="decimal_text", alias_kind="lower_bound"),
        FilterDecl(name="as_number", path="$.amount", op="range", value_type="number", alias_kind="lower_bound"),
    ]

    assert search_rows({"amount": "18.50"}, filters) == [("$.amount", "18.50", None, None), ("$.amount", None, 18.5, None)]
    assert search_rows({"amount": 18.5}, filters) == [("$.amount", None, 18.5, None)]
    assert search_rows({"amount": None}, filters) == []


@pytest.mark.parametrize("text", ["", "H100", "\u00e9t\u00e9", "x" * 100_000])
def test_every_text_has_a_key_of_64_hex_digits(text) -> None:
    key = text_key(text)

    assert len(key) == 64 and set(key) <= set("0123456789abcdef")


def test_a_key_is_the_sha_256_of_the_text_s_utf_8_bytes() -> None:
    assert text_key("H100") == hashlib.sha256(b"H100").hexdigest()
    assert text_key("\u00e9t\u00e9") == hashlib.sha256("\u00e9t\u00e9".encode("utf-8")).hexdigest()
