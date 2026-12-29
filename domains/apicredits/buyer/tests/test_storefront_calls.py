"""The credits buyer's calls to its storefront, as the shared buyer loop states them."""

from __future__ import annotations

import inspect

import httpx
import pytest
from core_buyer.storefront_calls import StorefrontCalls
from market_signed_http import RefusalError

from arkhai_apicredits_buyer.escrow_client import looks_like_propagation_lag
from arkhai_apicredits_buyer.storefront_calls import CreditsStorefrontCalls


@pytest.mark.parametrize("name", [name for name in vars(StorefrontCalls) if not name.startswith("_")])
def test_the_calls_fit_what_the_shared_loop_states(name) -> None:
    assert inspect.signature(getattr(CreditsStorefrontCalls, name)) == inspect.signature(
        getattr(StorefrontCalls, name)
    )


def _refused(status: int, body: object) -> RefusalError:
    return RefusalError(
        f"settle_escrow was refused with HTTP {status}", operation_id="settle_escrow", status=status, body=body
    )


@pytest.mark.parametrize(
    ("failure", "lagging"),
    [
        (_refused(400, {"detail": "Failed to read escrow 0xee: buffer overrun"}), True),
        (_refused(400, {"detail": "escrow pays another recipient"}), False),
        (_refused(409, {"detail": "Failed to read escrow 0xee"}), False),
        (_refused(400, None), False),
        (httpx.ConnectError("Failed to read escrow"), False),
    ],
    ids=["unread-escrow", "another-refusal", "another-status", "no-body", "no-answer"],
)
def test_only_an_escrow_the_seller_s_node_has_not_read_is_settled_again(failure, lagging) -> None:
    assert looks_like_propagation_lag(failure) is lagging
