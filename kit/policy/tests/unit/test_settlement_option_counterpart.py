"""Which current settlement option stands for the one an opening selected.

A change of rate numbers alone keeps an option's counterpart; every other
change, and any ambiguity, leaves none.
"""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest
from market_core.schemas import derive_settlement_option_id

from market_policy.scalar_policies import settlement_option_counterpart

_MECHANISM = "alkahest.v1"


def _rate(value: int, field: str = "amount", per: str = "hour") -> dict[str, Any]:
    return {"field": field, "per": per, "value": str(value)}


def _identified(option: dict[str, Any]) -> dict[str, Any]:
    option.pop("option_id", None)
    return {
        "option_id": derive_settlement_option_id(
            settlement=option["settlement"],
            price=option.get("price"),
            lifecycle=option.get("lifecycle"),
        ),
        **option,
    }


def _option(*rates: dict[str, Any], **settlement: Any) -> dict[str, Any]:
    """An escrow option, whose settlement repeats its rates with integer values."""
    rates = rates or (_rate(100),)
    return _identified(
        {
            "price": {"asset": "USD/6", "rates": [dict(rate) for rate in rates]},
            "settlement": {
                "schema": _MECHANISM,
                "accepted_escrow": {
                    "chain_name": "anvil",
                    "escrow_address": "0x" + "11" * 20,
                    "literal_fields": {"token": "0x" + "aa" * 20},
                    "rates": [{**rate, "value": int(rate["value"])} for rate in rates],
                    "demand": {"arbiter": "0x" + "22" * 20},
                },
                "payee_account": "acct_1",
                "setup_amount": "5",
                "window": "PT15M",
                **settlement,
            },
            "lifecycle": {"cancel": "none"},
        }
    )


def _changed(option: dict[str, Any], change) -> dict[str, Any]:
    altered = copy.deepcopy(option)
    change(altered)
    return _identified(altered)


def _listing(*options: Any) -> dict[str, Any]:
    return {"settlement_options": list(options)}


def _selection(option: dict[str, Any]) -> dict[str, Any]:
    return {
        "option_id": option["option_id"],
        "settlement": {"schema": option["settlement"]["schema"]},
    }


def _counterpart(opened: list[Any], current: list[Any], selected: dict[str, Any]):
    opening_listing, current_listing = _listing(*opened), _listing(*current)
    before = copy.deepcopy((opening_listing, current_listing))

    found = settlement_option_counterpart(
        opening_listing, current_listing, _selection(selected)
    )

    assert (opening_listing, current_listing) == before
    return found


def _reprice(*values: int):
    def change(option: dict[str, Any]) -> None:
        for index, value in enumerate(values):
            option["price"]["rates"][index]["value"] = str(value)
            option["settlement"]["accepted_escrow"]["rates"][index]["value"] = value

    return change


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(_reprice(200), id="first rate"),
        pytest.param(_reprice(100, 9), id="second rate"),
        pytest.param(_reprice(200, 9), id="both rates"),
        pytest.param(
            lambda option: option["price"]["rates"][0].update(value="200"),
            id="price rate",
        ),
        pytest.param(
            lambda option: option["settlement"]["accepted_escrow"]["rates"][0].update(
                value=200
            ),
            id="mirrored escrow rate",
        ),
    ],
)
def test_a_change_of_rate_numbers_alone_keeps_the_counterpart(change) -> None:
    opened = _option(_rate(100), _rate(5, field="nativeAmount"))
    current = _changed(opened, change)

    assert current["option_id"] != opened["option_id"]
    assert _counterpart([opened], [current], opened) == current


def _escrow(option: dict[str, Any]) -> dict[str, Any]:
    return option["settlement"]["accepted_escrow"]


def _both_rates(option: dict[str, Any], **values: str) -> None:
    option["price"]["rates"][0].update(values)
    _escrow(option)["rates"][0].update(values)


def _add_rate(option: dict[str, Any]) -> None:
    option["price"]["rates"].append(_rate(1, field="nativeAmount"))
    _escrow(option)["rates"].append(_rate(1, field="nativeAmount"))


def _remove_rate(option: dict[str, Any]) -> None:
    del option["price"]["rates"][1]
    del _escrow(option)["rates"][1]


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(
            lambda option: option["settlement"].update(schema="payments.v1"),
            id="mechanism",
        ),
        pytest.param(lambda option: option["price"].update(asset="EUR/6"), id="asset"),
        pytest.param(
            lambda option: _both_rates(option, field="nativeAmount"), id="rate field"
        ),
        pytest.param(lambda option: _both_rates(option, per="day"), id="rate unit"),
        pytest.param(_add_rate, id="rate added"),
        pytest.param(_remove_rate, id="rate removed"),
        pytest.param(
            lambda option: _escrow(option)["demand"].update(arbiter="0x" + "33" * 20),
            id="release condition",
        ),
        pytest.param(
            lambda option: _escrow(option)["literal_fields"].update(
                token="0x" + "cc" * 20
            ),
            id="token",
        ),
        pytest.param(
            lambda option: option["settlement"].update(payee_account="acct_2"),
            id="payee",
        ),
        pytest.param(
            lambda option: option["settlement"].update(setup_amount="6"),
            id="setup amount",
        ),
        pytest.param(
            lambda option: option["settlement"].update(window="PT30M"), id="period"
        ),
        pytest.param(
            lambda option: option["lifecycle"].update(cancel="buyer"), id="lifecycle"
        ),
        pytest.param(lambda option: option.pop("lifecycle"), id="lifecycle removed"),
        pytest.param(lambda option: option.pop("price"), id="price removed"),
    ],
)
def test_a_change_of_anything_else_leaves_no_counterpart(change) -> None:
    opened = _option(_rate(100), _rate(5, field="erc20Amounts[0]"))
    current = _changed(opened, change)

    assert _counterpart([opened], [current], opened) is None


def test_the_selected_id_is_kept_beside_a_sibling_differing_in_rate_alone() -> None:
    opened, sibling = _option(_rate(100)), _option(_rate(200))

    assert _counterpart([opened, sibling], [sibling, opened], opened) == opened


def test_the_selected_option_removed_beside_such_a_sibling_has_none() -> None:
    opened, sibling = _option(_rate(100)), _option(_rate(200))

    assert _counterpart([opened, sibling], [sibling], opened) is None


@pytest.mark.parametrize(
    "current",
    [
        pytest.param([_option(_rate(300)), _option(_rate(400))], id="both repriced"),
        pytest.param([_option(_rate(300))], id="one repriced, its sibling withdrawn"),
    ],
)
def test_options_differing_in_rate_alone_cannot_be_told_apart(current) -> None:
    opened, sibling = _option(_rate(100)), _option(_rate(200))

    assert _counterpart([opened, sibling], current, opened) is None


def test_two_current_options_of_the_opening_terms_are_ambiguous() -> None:
    opened = _option(_rate(100))

    assert (
        _counterpart([opened], [_option(_rate(300)), _option(_rate(400))], opened)
        is None
    )


def test_an_option_of_other_terms_changes_nothing() -> None:
    opened, current = _option(_rate(100)), _option(_rate(300))
    other = _option(_rate(100), payee_account="acct_2")

    assert _counterpart([opened, other], [current], opened) == current


def test_listings_stored_as_json_text_are_read() -> None:
    opened, current = _option(_rate(100)), _option(_rate(300))

    assert (
        settlement_option_counterpart(
            {"settlement_options": json.dumps([opened])},
            {"settlement_options": json.dumps([current])},
            _selection(opened),
        )
        == current
    )


@pytest.mark.parametrize(
    "unreadable",
    [
        pytest.param("not an option", id="no mapping"),
        pytest.param({"option_id": "x", "settlement": "none"}, id="settlement"),
        pytest.param(
            {**_option(), "option_id": "x", "price": {"rates": "none"}}, id="rates"
        ),
        pytest.param(
            {**_option(), "option_id": "x", "price": {"rates": [1]}}, id="a rate"
        ),
        pytest.param(
            {**_option(), "option_id": "x", "price": {"rates": [{"value": "1"}]}},
            id="a rate naming no field",
        ),
    ],
)
def test_terms_nobody_can_read_give_no_counterpart(unreadable) -> None:
    opened, current = _option(_rate(100)), _option(_rate(300))

    assert _counterpart([opened], [current, unreadable], opened) is None
    assert _counterpart([opened, unreadable], [current], opened) is None


@pytest.mark.parametrize("options", [None, "not json", {"option": 1}])
def test_a_listing_whose_options_cannot_be_read_gives_none(options) -> None:
    opened, current = _option(_rate(100)), _option(_rate(300))

    assert (
        settlement_option_counterpart(
            {"settlement_options": options}, _listing(current), _selection(opened)
        )
        is None
    )
    assert (
        settlement_option_counterpart(
            _listing(opened), {"settlement_options": options}, _selection(opened)
        )
        is None
    )
