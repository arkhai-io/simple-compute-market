"""VM's publication approval hook: each approved option classified against the
storefront's composition, the terms narrowed to the options it still admits,
and what holds a change.

Driven over a fake composition at the seam the hook reads it through, with real
settlement options, so the classification and the narrowing are the code's own.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from market_contact_exchange import MECHANISM as CONTACT_MECHANISM
from market_contact_exchange import ContactSettlementConfig
from market_core.schemas import derive_settlement_option_id
from market_settlement_runtime import MechanismReadiness, ReadinessBlocker
from market_settlement_runtime.rate_servicing import RateServicing

from market_capacity_publication import SettlementChoices

from market_storefront.services.publication_approval import (
    VmPublicationApproval,
    selected_chains,
)
from tests.publication_app import SITE

pytestmark = pytest.mark.asyncio

_RESOURCE = {"offering_mode": "vm", "pool_id": "pool-a", "gpu_model": "H100", "gpu_count": 1}
_UNREACHED = ReadinessBlocker(code="x.unreachable", message="not probed", kind="reachability")
_RULED_OUT = ReadinessBlocker(code="x.invalid", message="invalid", kind="configuration")


def _option(
    mechanism: str, option_id: str, *, lifecycle: dict | None = None, **settlement: Any
) -> dict[str, Any]:
    """An option whose ID derives from its terms, ``label`` among them."""
    body = {"schema": mechanism, "label": option_id, **settlement}
    return {
        "option_id": derive_settlement_option_id(settlement=body, lifecycle=lifecycle),
        "settlement": body,
        **({"lifecycle": lifecycle} if lifecycle is not None else {}),
    }


def _readiness(mechanism: str, *blockers: ReadinessBlocker) -> MechanismReadiness:
    return MechanismReadiness(
        mechanism=mechanism,
        configured=True,
        enabled=True,
        ready=not blockers,
        blockers=blockers,
    )


class _Disputes:
    def __init__(self, *, unread: bool = False, enabled: bool = True) -> None:
        self.config = SimpleNamespace(use_registry_dispute_authorities=enabled)
        self._unread = unread

    def unread_registries(self):
        if not self._unread:
            return ()
        return (SimpleNamespace(public=lambda: {"registry": "http://registry.test"}),)


class _Composition:
    def __init__(
        self, statuses: list[MechanismReadiness], *, disputes=None, servicing=None,
        contact=None,
    ):
        self.settlement_config = SimpleNamespace(mechanism_config=lambda _key: contact)
        self._statuses = statuses
        self.disputes = disputes or _Disputes()
        self.rate_servicing = servicing or RateServicing()

    async def readiness(self, *, chains=()):
        return tuple(self._statuses)


class _Db:
    def __init__(self) -> None:
        self.updates: list[dict[str, Any]] = []

    async def load_listing_binding(self, *, listing_id: str) -> Any:
        return SimpleNamespace(site_id="site-a")

    async def update_listing(self, **fields: Any) -> None:
        self.updates.append(fields)


def _hook(composition: _Composition, db: _Db | None = None, published=None) -> VmPublicationApproval:
    async def republish(listing_id: str) -> dict[str, Any]:
        (published if published is not None else []).append(listing_id)
        return {"status": "published"}

    return VmPublicationApproval(
        composition=lambda: composition,
        sqlite_client=db or _Db(),
        republish=republish,
        held_projection=dict,
        hint_resolution=lambda: None,
        shape_feasible=None,
    )


def _listing(options: list[dict[str, Any]], *, escrows: bool = False, clauses=None) -> dict:
    return {
        "listing_id": "lst-1",
        "listing_resource": dict(_RESOURCE),
        "accepted_escrows": [{"chain_name": "anvil"}] if escrows else [],
        "demands": [{"chain_name": "anvil"}] if escrows else [],
        "settlement_options": options,
        "publication_clauses": clauses or [],
        "max_duration_seconds": 3600,
        "available_until_utc": None,
        "rate_structure": None,
    }


async def test_a_listing_whose_mechanisms_are_ready_is_kept_whole():
    composition = _Composition([_readiness("a.v1"), _readiness("b.v1")])

    approved = await _hook(composition).approved_terms(
        _listing([_option("a.v1", "o1"), _option("b.v1", "o2")])
    )

    assert approved.narrowed.digest == approved.approved.digest
    assert not approved.withdraws
    assert (approved.remaining_options, approved.hold) == (2, None)


async def test_one_unknown_mechanism_holds_and_a_ruled_out_one_is_withdrawn():
    composition = _Composition(
        [_readiness("a.v1"), _readiness("b.v1", _UNREACHED), _readiness("c.v1", _RULED_OUT)]
    )
    options = [_option("a.v1", "o1"), _option("b.v1", "o2"), _option("c.v1", "o3")]

    approved = await _hook(composition).approved_terms(_listing(options))

    assert approved.withdraws
    assert approved.ruled_out == (options[2]["option_id"],)
    assert approved.payload.settlement_options == options[:2]
    assert approved.remaining_options == 2
    assert approved.hold == "settlement_mechanism_unknown"
    assert approved.detail == {"mechanisms": ["b.v1"]}


async def test_a_mechanism_the_storefront_does_not_compose_is_ruled_out():
    options = [_option("a.v1", "o1"), _option("gone.v1", "o2")]
    approved = await _hook(_Composition([_readiness("a.v1")])).approved_terms(_listing(options))

    assert approved.ruled_out == (options[1]["option_id"],)
    assert approved.remaining_options == 1


async def test_a_listing_with_no_option_left_withdraws_to_none():
    approved = await _hook(_Composition([_readiness("a.v1", _RULED_OUT)])).approved_terms(
        _listing([_option("a.v1", "o1")])
    )

    assert approved.withdraws
    assert approved.remaining_options == 0


async def test_an_alkahest_escrow_is_withdrawn_with_its_demands_when_ruled_out():
    composition = _Composition([_readiness("alkahest.v1", _RULED_OUT), _readiness("a.v1")])

    approved = await _hook(composition).approved_terms(
        _listing([_option("a.v1", "o1")], escrows=True)
    )

    assert approved.ruled_out == ("accepted_escrows",)
    assert approved.payload.accepted_escrows == [] and approved.payload.demands == []
    assert approved.remaining_options == 1


async def test_a_rate_option_whose_treatment_is_no_longer_serviced_is_withdrawn_while_ready():
    composition = _Composition([_readiness("a.v1")])  # an empty declaration services nothing
    rate = _option("a.v1", "rate", period="PT15M", reserve_ahead_seconds=1800)
    once = _option("a.v1", "once")
    clauses = [
        {"mechanism": "a.v1", "recurring": {"period": "PT15M"}},
        {"mechanism": "a.v1"},
    ]

    approved = await _hook(composition).approved_terms(_listing([rate, once], clauses=clauses))

    assert approved.ruled_out == (rate["option_id"],)
    assert approved.payload.settlement_options == [once]
    assert approved.payload.publication_clauses == [{"mechanism": "a.v1"}]


async def test_a_rate_option_is_withdrawn_beside_an_unknown_mechanism():
    composition = _Composition([_readiness("a.v1", _UNREACHED)])
    rate = _option("a.v1", "rate", period="PT15M", reserve_ahead_seconds=1800)
    once = _option("a.v1", "once")

    approved = await _hook(composition).approved_terms(_listing([rate, once]))

    assert approved.ruled_out == (rate["option_id"],)
    assert approved.hold == "settlement_mechanism_unknown"


async def test_an_unread_registry_holds_a_listing_whose_options_carry_dispute_authorities():
    composition = _Composition(
        [_readiness("a.v1")], disputes=_Disputes(unread=True)
    )
    disputed = _option("a.v1", "o1", lifecycle={"dispute": {"interface": "x", "origin": "y"}})

    held = await _hook(composition).approved_terms(_listing([disputed]))
    plain = await _hook(composition).approved_terms(_listing([_option("a.v1", "o2")]))

    assert held.hold == "dispute_authorities_unread"
    assert held.detail == {"registries": [{"registry": "http://registry.test"}]}
    assert plain.hold is None


async def test_an_unread_registry_holds_nothing_while_registry_authorities_are_off():
    composition = _Composition(
        [_readiness("a.v1")], disputes=_Disputes(unread=True, enabled=False)
    )
    disputed = _option("a.v1", "o1", lifecycle={"dispute": {"interface": "x"}})

    approved = await _hook(composition).approved_terms(_listing([disputed]))

    assert approved.hold is None


async def test_the_narrowed_write_stores_the_narrowed_options_and_republishes():
    db, published = _Db(), []
    composition = _Composition([_readiness("a.v1"), _readiness("b.v1", _RULED_OUT)])
    hook = _hook(composition, db, published)
    options = [_option("a.v1", "o1"), _option("b.v1", "o2")]
    approved = await hook.approved_terms(_listing(options))

    await hook.write_narrowed("lst-1", approved)

    (update,) = db.updates
    assert update["listing_id"] == "lst-1"
    assert update["settlement_options"] == options[:1]
    assert published == ["lst-1"]


@pytest.mark.parametrize(
    ("origin", "ruled_out"),
    [("site-a", False), ("site-b", True)],
    ids=["origin-configured", "origin-without-contact"],
)
async def test_a_contact_option_is_withdrawn_when_its_origin_has_no_contact(
    origin, ruled_out
):
    """Exchange builds no option for an origin with no seller contact, so the
    stored one is ruled out, while another mechanism's option is kept."""
    # A reserved address: a development value never for a public network.
    contact = ContactSettlementConfig.model_validate({
        "enabled": True,
        "origins": {origin: {"contact_payload": {"email": "sales@seller.invalid"}}},
        "profiles": {"default": {"channel": "email", "terms": "Introduction."}},
    })
    composition = _Composition(
        [_readiness(CONTACT_MECHANISM), _readiness("a.v1")], contact=contact
    )
    options = [_option(CONTACT_MECHANISM, "o1"), _option("a.v1", "o2")]

    approved = await _hook(composition).approved_terms(_listing(options))

    assert approved.ruled_out == ((options[0]["option_id"],) if ruled_out else ())
    assert approved.payload.settlement_options == (options[1:] if ruled_out else options)


async def test_a_composition_that_is_not_composed_is_an_error_not_a_pass():
    hook = VmPublicationApproval(
        composition=lambda: None,
        sqlite_client=_Db(),
        republish=None,
        held_projection=dict,
        hint_resolution=lambda: None,
        shape_feasible=None,
    )

    with pytest.raises(RuntimeError, match="composition"):
        await hook.approved_terms(_listing([_option("a.v1", "o1")]))


# -- the chains readiness is judged over --------------------------------------


def _escrow(chain: str) -> dict[str, Any]:
    return {"chain_name": chain}


def _clause(chain: str | None) -> dict[str, Any]:
    return {
        "mechanism": "alkahest.v1",
        "mechanism_input": {} if chain is None else {"chain": chain},
    }


@pytest.mark.parametrize(
    "clauses, escrows, chains",
    [
        ([_clause("a")], ["a"], ("a",)),
        ([_clause("a"), _clause("b")], ["a"], ("a", "b")),
        ([], ["b", "b"], ("b",)),
        ([], [], ()),
        ([_clause(None)], ["a"], None),
        ([_clause("a")], ["b"], None),
        ([{"mechanism": "arkhai.payments.v1"}], ["a"], None),
        ([], [None], None),
    ],
    ids=[
        "clause", "two-clauses", "stored-escrows", "no-chain",
        "clause-names-none", "contradicts", "no-alkahest-clause", "escrow-names-none",
    ],
)
async def test_the_chains_a_listing_settles_on(clauses, escrows, chains):
    listing = {"accepted_escrows": [_escrow(chain) for chain in escrows]}

    assert selected_chains(clauses, listing) == chains


class _ByChain(_Composition):
    """Alkahest readiness from the chains asked about, every one when none."""

    def __init__(self, blockers: dict[str, ReadinessBlocker]) -> None:
        super().__init__([])
        self.blockers = blockers

    async def readiness(self, *, chains=()):
        judged = chains or ("used", "unused")
        return (
            _readiness(
                "alkahest.v1",
                *(self.blockers[chain] for chain in judged if chain in self.blockers),
            ),
        )


@pytest.mark.parametrize(
    "blockers, clauses, withdraws, hold",
    [
        ({"unused": _RULED_OUT}, [_clause("used")], False, None),
        ({"unused": _UNREACHED}, [_clause("used")], False, None),
        ({"used": _RULED_OUT}, [_clause("used")], True, None),
        ({"used": _UNREACHED}, [_clause("used")], False, "settlement_mechanism_unknown"),
        ({}, [_clause("unused")], False, "settlement_mechanism_unknown"),
    ],
    ids=["unused-invalid", "unused-unreached", "used-invalid", "used-unreached", "contradicts"],
)
async def test_readiness_is_judged_per_listing(blockers, clauses, withdraws, hold):
    listing = _listing([], escrows=False, clauses=clauses)
    listing["accepted_escrows"] = [_escrow("used")]

    approved = await _hook(_ByChain(blockers)).approved_terms(listing)

    assert (approved.withdraws, approved.hold) == (withdraws, hold)


# -- what a seller's sources state of their settlement choices ----------------


async def test_a_site_holding_no_projection_proves_nothing(tmp_path):
    class _Bound(_Db):
        db_path = str(tmp_path / "unused.db")

        async def load_listing_binding(self, *, listing_id: str) -> Any:
            return SimpleNamespace(site_id=SITE, pool_id="broker-a")

    hook = _hook(_Composition([]), _Bound())

    assert await hook.listing_choices(_listing([])) is SettlementChoices.UNREADABLE
