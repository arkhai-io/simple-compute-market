"""The literals hosts answer and read on the wire keep the values releases shipped.

Unit: a storefront's deleted outcome, its disclosure and its retention key carry
these values, and parties already installed compare against them, so a changed
literal is an incompatible wire change rather than a rename.
"""

from __future__ import annotations

from market_introduction_custody_contracts import (
    DISCLOSURE_BASIS,
    DISCLOSURE_SCOPE,
    INDEFINITE_RETENTION,
    INTRODUCTION_PAYLOADS_DELETED,
)


def test_the_deleted_outcome_keeps_its_code() -> None:
    assert INTRODUCTION_PAYLOADS_DELETED == "introduction_payloads_deleted"


def test_the_disclosure_keeps_its_basis_and_scope() -> None:
    assert (DISCLOSURE_BASIS, DISCLOSURE_SCOPE) == ("current_policy", "introduction_record")


def test_the_indefinite_window_keeps_its_literal() -> None:
    assert INDEFINITE_RETENTION == "indefinite"
