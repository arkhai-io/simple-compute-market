"""Which option of the stored listing an acceptance's selection names.

No bare-metal thread carries a selection past its opening, so the continuation
case is reached here alone.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from market_capacity_publication import AcceptanceJudgement
from market_core.schemas import derive_settlement_option_id

from arkhai_bare_metal_storefront.publication_permissions import _committed, _refusal

_MECHANISM = "arkhai.payments.v1"


def _option(rate: str, payee: str = "acct_1") -> dict[str, Any]:
    price = {"asset": "USD/6", "rates": [{"field": "amount", "per": "hour", "value": rate}]}
    settlement = {"schema": _MECHANISM, "payee_account": payee}
    return {
        "option_id": derive_settlement_option_id(
            settlement=settlement, price=price, lifecycle=None
        ),
        "price": price,
        "settlement": settlement,
    }


_OPENED = {"settlement_options": [_option("100")]}


def _selecting(option: dict[str, Any], *, is_opening: bool) -> Any:
    return SimpleNamespace(
        is_opening=is_opening,
        pinned_proposal={
            "settlement_selection": {
                "option_id": option["option_id"],
                "settlement": {"schema": _MECHANISM},
            }
        },
    )


@pytest.mark.parametrize(
    ("current", "is_opening", "offered"),
    [
        (_option("100"), True, True),
        (_option("250"), True, False),
        (_option("250"), False, True),
        (_option("250", payee="acct_2"), False, False),
    ],
    ids=["opening-by-id", "opening-repriced", "repriced", "other-terms"],
)
def test_a_selection_is_matched_by_id_at_its_opening_and_else_by_counterpart(
    current, is_opening, offered
):
    listing = {"status": "open", "settlement_options": [current]}
    acceptance = _selecting(_OPENED["settlement_options"][0], is_opening=is_opening)
    opened = None if is_opening else _OPENED

    committed = _committed(listing, acceptance, opened)
    refusal = _refusal(AcceptanceJudgement(listing=listing), acceptance, opened)

    assert committed == (current["option_id"] if offered else None)
    assert refusal is None if offered else refusal.startswith("pinned_option_withdrawn")


def test_a_continuation_with_no_recorded_opening_has_no_counterpart():
    listing = {"status": "open", **_OPENED}
    acceptance = _selecting(_OPENED["settlement_options"][0], is_opening=False)

    assert _committed(listing, acceptance, None) is None
    assert _refusal(
        AcceptanceJudgement(listing=listing), acceptance, None
    ).startswith("pinned_option_withdrawn")
