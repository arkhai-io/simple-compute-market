"""The bare-metal approval hook's terms documents and holds, unit.

The settlement composition is a double at its boundary: the real clause
registry, programmed readiness, a real rate servicing declaration, and a real
dispute policy over a registry client that answers as programmed. No database
is read beyond a listing's binding, which the double storefront answers.
"""

from __future__ import annotations

from types import SimpleNamespace
from contextlib import nullcontext
from typing import Any

import pytest
from market_core.schemas import RateValue, SettlementPrice, derive_settlement_option_id
from market_settlement_runtime import MechanismReadiness, ReadinessBlocker
from market_settlement_runtime.rate_servicing import RateServicing
from market_storefront_kit.dispute_configuration import RegistryDisputePolicy

from arkhai_bare_metal_storefront.publication_approval import (
    BareMetalPublicationApproval,
)
from arkhai_bare_metal_storefront.publication_terms import ConfiguredTerms
from arkhai_bare_metal_storefront.settlement_composition import (
    build_bare_metal_settlement_registry,
)

pytestmark = pytest.mark.asyncio

ALKAHEST = "alkahest.v1"
PAYMENTS = "arkhai.payments.v1"
REGISTRY_URL = "https://registry.example"

RESOURCE = {
    "kind": "bare_metal.v2",
    "offering_mode": "bare_metal",
    "capacity_backing": "backed",
    "region": "us-west",
    "gpu_count": 8,
    "gpu_model": "H200",
}


def _ready(mechanism: str) -> MechanismReadiness:
    return MechanismReadiness(
        mechanism=mechanism, configured=True, enabled=True,
        ready=True,
    )


def _blocked(mechanism: str, kind: str) -> MechanismReadiness:
    return MechanismReadiness(
        mechanism=mechanism, configured=True, enabled=True,
        ready=False,
        blockers=[ReadinessBlocker(code=f"{mechanism}.x", message="blocked", kind=kind)],
    )


def _option(mechanism: str, *, dispute: bool = False, rate: bool = False) -> dict:
    price = SettlementPrice(
        asset="USD/6", rates=[RateValue(field="amount", per="hour", value=2)]
    )
    settlement: dict = {"schema": mechanism}
    if rate:
        settlement["period"] = "hour"
    lifecycle = {"adjudication": {"dispute": {"origin": "x"}}} if dispute else {}
    return {
        "option_id": derive_settlement_option_id(
            settlement=settlement, price=price, lifecycle=lifecycle
        ),
        "price": price.model_dump(mode="json"),
        "settlement": settlement,
        "lifecycle": lifecycle,
    }


class _Registry:
    """A registry client whose descriptor read fails."""

    urls = [REGISTRY_URL]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    async def get_descriptors(self, registries=None):
        return {REGISTRY_URL: None}


class _Composition:
    def __init__(self, *readiness: MechanismReadiness, disputes=None) -> None:
        self.registry = build_bare_metal_settlement_registry()
        self.rate_servicing = RateServicing()
        self.disputes = disputes or RegistryDisputePolicy.from_document({})
        self.config = SimpleNamespace(mechanism_config=lambda _key: None)
        self._readiness = readiness

    async def readiness(self, *, clauses):
        return self._readiness


class _Bindings:
    async def load_listing_binding(self, *, listing_id: str):
        return SimpleNamespace(site_id="site-a")


def _hook(composition: _Composition) -> BareMetalPublicationApproval:
    async def republish(_listing_id):
        raise AssertionError("classification publishes nothing")

    return BareMetalPublicationApproval(
        composition=lambda: composition,
        sqlite_client=_Bindings(),
        republish=republish,
        listing_state=lambda _listing_id: nullcontext(),
        site_view=lambda _site_id: pytest.fail("classification reads no site"),
        configured=ConfiguredTerms(),
    )


def _listing(*options: dict) -> dict[str, Any]:
    return {
        "listing_id": "l-1",
        "listing_resource": RESOURCE,
        "accepted_escrows": [],
        "demands": [],
        "settlement_options": list(options),
        "publication_clauses": [],
        "max_duration_seconds": 3600,
        "available_until_utc": None,
    }


async def test_one_unknown_and_one_ruled_out_mechanism():
    composition = _Composition(
        _blocked(ALKAHEST, "reachability"), _blocked(PAYMENTS, "configuration")
    )
    listing = _listing(_option(ALKAHEST), _option(PAYMENTS))

    approved = await _hook(composition).approved_terms(listing)

    assert approved.hold == "settlement_mechanism_unknown"
    assert approved.detail == {"mechanisms": [ALKAHEST]}
    assert approved.ruled_out == (listing["settlement_options"][1]["option_id"],)
    assert approved.remaining_options == 1
    assert approved.withdraws


async def test_a_rate_treatment_the_declaration_does_not_service_is_withdrawn():
    composition = _Composition(_ready(PAYMENTS))
    listing = _listing(_option(PAYMENTS), _option(PAYMENTS, rate=True))

    approved = await _hook(composition).approved_terms(listing)

    assert approved.hold is None
    assert approved.ruled_out == (listing["settlement_options"][1]["option_id"],)


async def test_an_unread_registry_holds_only_options_that_carry_a_dispute_authority():
    disputes = RegistryDisputePolicy.from_document({})
    await disputes.refresh(_Registry)
    composition = _Composition(_ready(PAYMENTS), disputes=disputes)
    hook = _hook(composition)

    plain = await hook.approved_terms(_listing(_option(PAYMENTS)))
    disputed = await hook.approved_terms(_listing(_option(PAYMENTS, dispute=True)))
    fresh = await hook.candidate_terms(
        resource=RESOURCE,
        terms={"settlement_options": [_option(PAYMENTS, dispute=True)]},
        clauses=[],
    )

    assert plain.hold is None
    assert disputed.hold == fresh.hold == "dispute_authorities_unread"
    assert disputed.detail["registries"][0]["registry"] == REGISTRY_URL


async def test_the_fresh_document_keeps_a_published_listings_identity():
    composition = _Composition(_ready(PAYMENTS))
    listing = _listing(_option(PAYMENTS))
    stored = {**listing, "listing_resource": {**RESOURCE, "region": "us-west"}}

    fresh = await _hook(composition).candidate_terms(
        resource={**RESOURCE, "host_id": "machine-1"},
        terms={**listing, "settlement_options": listing["settlement_options"]},
        clauses=[],
        stored=stored,
    )
    approved = await _hook(composition).approved_terms(stored)

    assert fresh.terms.digest == approved.approved.digest
