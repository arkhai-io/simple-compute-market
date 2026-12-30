"""The calls the shared compute stages make, over each compute lane's storefront client.

Integration across a real boundary: a loopback HTTP server answers in the storefront's place,
signed as it signs, with no stack. Every key is a deterministic offline fixture, never used on
a public network.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import injected_time
import pytest
from market_identity import TrustedIdentitySet, create_signer, sign_market_response, verify_market_request

from tests.e2e.roles.helpers.recurring_purchase_stages import seller_deal
from tests.helpers.bare_metal_storefront import SharedStageStorefrontClient
from tests.helpers.loopback import serving
from tests.helpers.storefront import checked_storefront_client, lifecycle_read, open_negotiation

CALLER = create_signer("eip191", "0x" + "11" * 32)
STOREFRONT = create_signer("eip191", "0x" + "22" * 32)
TRUSTED = TrustedIdentitySet(identities=(STOREFRONT.identity,))
PRINCIPAL = CALLER.identity.model_dump(mode="json")
OPTION = "ab" * 32


@contextmanager
def _vm_client(url: str, role: str) -> Iterator[Any]:
    with checked_storefront_client(url, signer=CALLER, role=role, trusted=TRUSTED) as client:
        yield client


@contextmanager
def _bare_metal_client(url: str, role: str) -> Iterator[Any]:
    client = SharedStageStorefrontClient(
        url, CALLER, caller_role=role, expected_publishers=TRUSTED)
    try:
        yield client
    finally:
        client.close()


LANES = pytest.mark.parametrize(
    "client_of", [_vm_client, _bare_metal_client], ids=["vm", "bare-metal"])


@pytest.fixture(autouse=True)
def ignore_ambient_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("no_proxy", "*")


class Storefront:
    """Answers each request with what ``answer`` returns for it, signed; keeps what it read."""

    def __init__(self, answer: Callable[[httpx.Request], dict[str, Any]]) -> None:
        self._answer = answer
        self.read: list[tuple[str, str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        query = "?" + request.url.query.decode("ascii") if request.url.query else ""
        signed = verify_market_request(
            method=request.method, headers=request.headers, body=request.content, query=query,
        ).request
        assert signed is not None and signed.principal == CALLER.identity
        body = json.loads(request.content) if request.content else None
        self.read.append((request.method, request.url.path, body))
        content = json.dumps(self._answer(request)).encode()
        answer = sign_market_response(
            signer=STOREFRONT, status=200, body=content, request=signed.binding,
            created=injected_time.now())
        return httpx.Response(200, content=content, headers={
            "content-type": "application/json", **answer.headers})


def _deal(negotiation_id: str) -> dict[str, Any]:
    return {
        "negotiation_id": negotiation_id, "commitment_ref": "txn-1", "domain": "compute.v1",
        "mechanism": "arkhai.payments.v1", "entitlements": {}, "state": "ending",
        "ending": ["filing_unanswered"], "deadline": None, "parts": [],
        "has_open_extension": False, "open_cases": [],
        "filings": [{"intent_ref": "filing-1",
                     "outcome": {"status": "unknown", "reason": "no answer"}}],
    }


@LANES
def test_an_opening_states_its_escrow_and_its_amount_as_digits(client_of) -> None:
    storefront = Storefront(lambda _request: {
        "negotiation_id": "negotiation-1", "buyer_principal": PRINCIPAL,
        "seller_principal": PRINCIPAL, "action": "counter"})
    terms = {"kind": "compute.v1", "version": 1, "payload": {"duration_seconds": 3600}}
    demand = {"chain_name": "anvil", "arbiter": "0x" + "66" * 20,
              "demand_data": {"recipient": "0x" + "77" * 20}}

    with serving(storefront) as url, client_of(url, "buyer") as buyer:
        opened = open_negotiation(
            buyer, listing_id="listing-1", provision_terms=terms, initial_amount=10**24,
            escrow_address="0x" + "33" * 20, token="0x" + "44" * 20,
            literal_fields={"arbiter": "0x" + "55" * 20}, demands=[demand],
            escrow_expiration_unix=2_000_000_000)

    assert (opened["negotiation_id"], opened["action"]) == ("negotiation-1", "counter")
    ((method, path, body),) = storefront.read
    assert (method, path) == ("POST", "/api/v1/negotiate/new")
    assert (body["listing_id"], body["buyer_principal"]) == ("listing-1", PRINCIPAL)
    assert body["provision_terms"] == terms
    assert body["proposal"] == {
        "chain_name": "anvil", "escrow_address": "0x" + "33" * 20,
        "fields": {"amount": str(10**24)},
        "literal_fields": {"token": "0x" + "44" * 20, "arbiter": "0x" + "55" * 20},
        "expiration_unix": 2_000_000_000, "demands": [demand],
    }


@LANES
def test_an_opening_for_a_mechanism_without_an_escrow_names_none(client_of) -> None:
    storefront = Storefront(lambda _request: {
        "negotiation_id": "negotiation-1", "buyer_principal": PRINCIPAL,
        "seller_principal": PRINCIPAL, "action": "accept"})

    with serving(storefront) as url, client_of(url, "buyer") as buyer:
        open_negotiation(
            buyer, listing_id="listing-1", initial_amount=1_000_000,
            provision_terms={"kind": "compute.v1", "version": 1, "payload": {}},
            settlement_selection={
                "option_id": OPTION, "settlement": {"schema": "arkhai.payments.v1"},
                "expiration_unix": 2_000_000_000})

    ((_method, _path, body),) = storefront.read
    assert body["proposal"] == {"fields": {"amount": "1000000"}}
    assert body["settlement_selection"]["option_id"] == OPTION


@LANES
def test_a_deal_on_a_later_page_of_the_sellers_list_is_read(client_of) -> None:
    def page(request: httpx.Request) -> dict[str, Any]:
        if request.url.params.get("continuation") is None:
            return {"deals": [_deal("negotiation-1")], "continuation": "after-1"}
        return {"deals": [_deal("negotiation-2")], "continuation": None}

    with serving(Storefront(page)) as url, client_of(url, "admin") as administrator:
        deal = seller_deal(administrator, "negotiation-2")

    assert (deal.negotiation_id, deal.ending) == ("negotiation-2", ["filing_unanswered"])
    assert deal.filings[0].outcome.status == "unknown"


def test_a_vm_deals_lifecycle_is_read_with_an_outcome_that_is_not_accepted() -> None:
    storefront = Storefront(lambda _request: {
        "negotiation_id": "negotiation-1", "commitment_ref": None,
        "authority": {"outcome": {"status": "pending", "reason": "payment unconfirmed"},
                      "payouts": None, "state": None, "events": [], "parts": [], "disputes": []},
        "delivery": {"recorded_end": None, "progress": "unstarted", "site_reports": []},
        "filings": []})

    with serving(storefront) as url, _vm_client(url, "buyer") as buyer:
        read = lifecycle_read(buyer, "negotiation-1")

    assert (read.authority.outcome.status, read.delivery.progress) == ("pending", "unstarted")
