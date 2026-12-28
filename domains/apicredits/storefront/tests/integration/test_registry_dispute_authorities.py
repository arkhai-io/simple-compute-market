"""What an API-credit storefront takes from its registry's recommended dispute authority.

This storefront composes a listing's settlement options when the listing is
created, so that is where it reads again a registry whose recommended dispute
authorities it could not read. The real app and lifespan compose the storefront
from configuration, as ``test_alkahest_release_conditions`` does, with Arkhai
payments beside Alkahest and no local dispute entry: the payments option relies
on the registry's recommendation alone. The registry is a double standing
where ``MultiRegistryClient`` wraps it, whose descriptor read fails until the
test gives it the registry's descriptor. A payments option's rule system and
window come from the recommended entry too.

Every account, key and address here is a deterministic development value; none
may be used on a public network.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
from core_storefront import multi_registry_client
from market_core import RegistryDescriptor
from market_identity import Ed25519Signer
from storefront_client.client import StorefrontClientError

from tests.integration.credit_negotiation import PAYEE_ACCOUNT, payment_authority
from tests.integration.test_alkahest_release_conditions import (  # noqa: F401
    ALKAHEST_CLAUSE,
    _replaced,
    _settlement,
    _started,
    # The started storefront's configuration and database, as a fixture.
    storefront,
)

pytestmark = pytest.mark.asyncio

_PAYMENTS = "arkhai.payments.v1"
_PAYMENTS_SERVICE = Ed25519Signer(bytes(range(1, 33)))
_REGISTRY_SIGNER = Ed25519Signer(b"\x5c" * 32)
# A reserved name that resolves nowhere; the double stands where its client would.
_REGISTRY_URL = "http://registry.invalid"
_CLAUSE = {
    "mechanism": _PAYMENTS,
    "asset": "USD/6",
    "rate": "1000",
    "per": "token",
    "mechanism_input": {
        "payee_account": PAYEE_ACCOUNT,
        "asset": "USD/6",
        "window": "P7D",
        "dispute_window_seconds": 1296000,
    },
}


def _payments_settlement() -> dict:
    return {
        **_settlement(),
        "priority": ["alkahest.v1", _PAYMENTS],
        "arkhai_payments": {
            "enabled": True,
            "service_url": "http://127.0.0.1:9",
            "service_identity": _PAYMENTS_SERVICE.identity.model_dump(mode="json"),
            "fee_bps": 250,
            "development_auth": True,
        },
    }


def _descriptor(url: str, **facts: object) -> RegistryDescriptor:
    """The registry's descriptor, as its client returns it once verified,
    recommending the payments authority with the dispute ``facts`` given."""
    return RegistryDescriptor.model_validate({
        "access": {"posture": "public"},
        "authority": {
            "name": "registry",
            "principals": [_REGISTRY_SIGNER.identity.model_dump(mode="json")],
        },
        "baseUrl": url,
        "displayName": "Test Registry",
        "operatorIdentity": "Test Operator",
        "schema": {"id": "api_credits.market", "version": "1"},
        "accountIssuers": [],
        "writeAdmission": {"gated": False},
        "rfqs": {"offered": False},
        "recommendedDisputeAuthorities": [{**payment_authority(), **facts}],
    })


class _Registry:
    """The configured registries' client: each descriptor read returns what
    ``descriptors`` holds, ``None`` for a read that fails; ``descriptor_reads``
    records the registries each read selected. Every publication it is sent
    succeeds; the create's result is read from the storefront itself."""

    def __init__(self, urls: list[str]) -> None:
        self.urls = urls
        self.descriptors: dict[str, RegistryDescriptor | None] = {url: None for url in urls}
        self.descriptor_reads: list[list[str]] = []

    def __call__(self, *_args, **_kwargs) -> "_Registry":
        return self

    async def __aenter__(self) -> "_Registry":
        return self

    async def __aexit__(self, *_exc) -> bool:
        return False

    async def get_descriptors(self, registries=None):
        selected = [url for url in self.urls if registries is None or url in registries]
        self.descriptor_reads.append(selected)
        return {url: self.descriptors[url] for url in selected}

    async def publish_listing_per_registry(self, *, payloads):
        return [{"registry_url": url, "success": True, "response": {"ok": True}}
                for url in payloads]


def _request(*clauses: dict) -> dict:
    return {
        "resource_id": "svc-quota",
        "service_name": "Acme Inference",
        "settlement_clauses": [dict(clause) for clause in clauses or (_CLAUSE,)],
    }


@contextlib.contextmanager
def _publishing_to(registry: _Registry) -> Iterator[None]:
    """The storefront configured to publish to, and read, ``registry``'s URLs.
    It reads its registries only while it publishes to them."""
    with patch.object(multi_registry_client, "MultiRegistryClient", registry), _replaced(
        enable_registry_discovery=True,
        registry={
            "urls": registry.urls,
            "authorities": {url: {
                "authority": "registry",
                "identities": [_REGISTRY_SIGNER.identity.model_dump(mode="json")],
            } for url in registry.urls},
            "discovery_timeout": 1.0,
            "auth": {},
        },
    ):
        yield


async def test_a_storefront_that_started_before_its_registry_offers_payments_once_it_answers(
    storefront,
):
    """Spec scenario "A storefront starts before its registry": the first
    create after the registry answers reads it and publishes the payments
    option its authority allows, with no restart."""
    urls = [_REGISTRY_URL]
    registry = _Registry(urls)
    with _publishing_to(registry):
        async with _started(_payments_settlement()) as (listings, public, admin):
            with pytest.raises(StorefrontClientError) as refused:
                await listings.publish_from_quota(_request())
            status = await admin.get_system_status()

            for url in urls:
                registry.descriptors[url] = _descriptor(url)
            created = await listings.publish_from_quota(_request())
            listing = await public.get_listing(created.listing_id)

    # Unread, the payments clause composes no option, so the create is refused.
    assert refused.value.status_code == 400
    (payments,) = [item for item in status.settlement if item["mechanism"] == _PAYMENTS]
    assert payments["ready"] is True and payments["blockers"] == []
    assert [entry["registry"] for entry in
            payments["public_details"]["dispute_authorities_unread"]] == urls
    assert created.status == "created"
    (option,) = listing.extra["settlement_options"]
    assert option["settlement"]["schema"] == _PAYMENTS
    assert option["lifecycle"]["adjudication"]["dispute"]["account"] == (
        payment_authority()["account"]
    )
    # Startup's read, the refused create's, and the create after the answer.
    assert registry.descriptor_reads == [urls] * 3


def _windowless_clause() -> dict:
    """The payments clause stating no dispute window."""
    return {**_CLAUSE, "mechanism_input": {
        key: value for key, value in _CLAUSE["mechanism_input"].items() if key != "dispute_window_seconds"
    }}


async def test_a_listing_takes_its_rule_system_and_window_from_the_recommended_entry(storefront):
    registry = _Registry([_REGISTRY_URL])
    registry.descriptors[_REGISTRY_URL] = _descriptor(
        _REGISTRY_URL, rule_system="mechanical-only", dispute_window_seconds=1209600,
        case_hold_max_seconds=2592000,
        advertisement={**payment_authority()["advertisement"], "minimum_case_hold_seconds": 0},
    )
    with _publishing_to(registry):
        async with _started(_payments_settlement()) as (listings, public, _admin):
            created = await listings.publish_from_quota(_request(_windowless_clause()))
            listing = await public.get_listing(created.listing_id)

    (option,) = listing.extra["settlement_options"]
    adjudication = option["lifecycle"]["adjudication"]
    assert adjudication["rule_system"] == "mechanical-only"
    assert (adjudication["dispute_window_seconds"], adjudication["case_hold_max_seconds"]) == (1209600, 2592000)


def _token_cache(path: Path) -> str:
    """The token cache an Alkahest clause resolves its asset from, holding
    ``ALKAHEST_CLAUSE``'s on the development chain."""
    tokens = path / "cache" / "arkhai" / "tokens"
    tokens.mkdir(parents=True)
    token = ALKAHEST_CLAUSE["asset"]
    (tokens / "31337.json").write_text(json.dumps({
        token: {"symbol": "USDC", "contract_address": token, "decimals": 6, "chain_id": 31337},
    }))
    return str(path / "cache")


async def test_a_payments_clause_with_no_window_anywhere_is_refused_and_its_peer_publishes(
    storefront, tmp_path,
):
    """Beside an Alkahest clause the listing is created with that clause's escrow
    and no payments option; alone, the payments clause refuses the create, naming
    both places a window can be stated."""
    registry = _Registry([_REGISTRY_URL])
    registry.descriptors[_REGISTRY_URL] = _descriptor(_REGISTRY_URL)
    with _publishing_to(registry), patch.dict("os.environ", {"XDG_CACHE_HOME": _token_cache(tmp_path)}):
        async with _started(_payments_settlement()) as (listings, public, _admin):
            with pytest.raises(StorefrontClientError) as refused:
                await listings.publish_from_quota(_request(_windowless_clause()))
            created = await listings.publish_from_quota(_request(ALKAHEST_CLAUSE, _windowless_clause()))
            listing = await public.get_listing(created.listing_id)

    assert refused.value.status_code == 400
    assert "dispute_window_seconds in the payments clause" in str(refused.value)
    assert "[[Dispute]] entry of" in str(refused.value)
    assert listing.extra["accepted_escrows"]
    assert [option for option in listing.extra.get("settlement_options") or []
            if option["settlement"]["schema"] == _PAYMENTS] == []
