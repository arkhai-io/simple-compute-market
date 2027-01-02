"""The credits buyer's calls to its storefront, as the shared buyer loop states them."""

from __future__ import annotations

import inspect

import core_buyer
import httpx
import injected_time
import pytest
from apicredits_storefront_client import specification
from core_buyer.storefront_calls import StorefrontCalls
from market_identity import Ed25519Signer, TrustedIdentitySet
from market_signed_http import RefusalError
from market_signed_http.fixtures.hand_made_calls import hand_made_calls

import arkhai_apicredits_buyer
from arkhai_apicredits_buyer.escrow_client import looks_like_propagation_lag
from arkhai_apicredits_buyer.storefront_calls import CreditsStorefrontCalls

# Deterministic development identities; never use these keys on a public network.
_BUYER = Ed25519Signer(bytes([17]) * 32)
_SELLER_TRUST = TrustedIdentitySet(identities=(Ed25519Signer(bytes([34]) * 32).identity,))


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


def test_a_repeated_request_states_the_time_it_was_first_sent() -> None:
    sent: list[tuple[str, str]] = []

    def lost(request: httpx.Request) -> httpx.Response:
        sent.append((request.headers["market-request-id"], request.headers["market-request-origin"]))
        raise httpx.ConnectError("the answer was lost", request=request)

    calls = CreditsStorefrontCalls(
        "http://seller:8001", signer=_BUYER, trusted=lambda: _SELLER_TRUST, transport=httpx.MockTransport(lost)
    )
    body = {"negotiation_id": "neg-1", "buyer_principal": _BUYER.identity.model_dump(mode="json")}
    before = injected_time.installed()
    source = injected_time.install(injected_time.InjectedTime(1_800_000_000))
    try:
        for request_id in ("settle-1", "settle-1", "settle-2"):
            with pytest.raises(httpx.ConnectError):
                calls.settle_escrow("0xescrow", body, request_id=request_id)
            source.set(1_800_000_060)
    finally:
        injected_time.install(before)

    assert sent == [("settle-1", "1800000000"), ("settle-1", "1800000000"), ("settle-2", "1800000060")]


@pytest.mark.parametrize("package", [core_buyer, arkhai_apicredits_buyer], ids=lambda package: package.__name__)
def test_every_request_to_a_storefront_is_its_client_s(package) -> None:
    assert hand_made_calls(package, specification()) == []
