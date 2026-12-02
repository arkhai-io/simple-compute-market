"""The route service answers in the wire models the mechanism's clients read.

The route contract and wire models are ``market_contact_exchange.routes``'s,
and the clients parse every answer with them; the route service shapes those
answers here. This package is the one that sees both, so it holds them equal:
a projection the service writes is a valid reveal, its deleted outcome a valid
deleted outcome, and it binds the contract's objects rather than defining its
own.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from market_contact_exchange import routes
from market_contact_exchange.routes import IntroductionDeletedOutcome, IntroductionReveal

import market_contact_exchange_storefront
from market_contact_exchange_storefront import (
    IntroductionRecord,
    introduction_payloads_deleted_detail,
    introduction_projection,
)
from market_contact_exchange_storefront import introduction_routes

_REF = "ab" * 32
_BUYER_CONTACT = {"email": "buyer@example.test"}
_SELLER_CONTACT = {"email": "seller@example.test"}


def _record() -> IntroductionRecord:
    return IntroductionRecord(
        obligation_ref=_REF,
        agreement_ref="agreement-1",
        buyer_contact=_BUYER_CONTACT,
        seller_contact=_SELLER_CONTACT,
        introduction_package={"listing_id": "listing-1"},
    )


@pytest.mark.parametrize(
    ("role", "counterparty"), [("buyer", _SELLER_CONTACT), ("seller", _BUYER_CONTACT)]
)
@pytest.mark.parametrize("retention", [None, {"seconds": 2592000}])
def test_a_projection_is_a_reveal(role: str, counterparty: dict, retention: dict | None) -> None:
    projection = introduction_projection(_record(), for_role=role, retention=retention)
    reveal = IntroductionReveal.model_validate(projection)
    assert reveal.counterparty_contact == counterparty
    assert reveal.retention == retention


def test_the_deleted_detail_is_the_deleted_outcome() -> None:
    detail = introduction_payloads_deleted_detail("2026-10-01T12:00:00Z")
    outcome = IntroductionDeletedOutcome.model_validate(detail)
    assert outcome.payloads_deleted_at == "2026-10-01T12:00:00Z"


def test_the_route_service_binds_the_contracts_objects() -> None:
    for name in routes.__all__:
        contract = getattr(routes, name)
        assert getattr(introduction_routes, name, contract) is contract, name


def _module_level_names(source: str) -> set[str]:
    """The names a module's top level binds by class, function or assignment."""

    names = set()
    for node in ast.parse(source).body:
        if isinstance(node, ast.ClassDef | ast.FunctionDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names |= {target.id for target in node.targets if isinstance(target, ast.Name)}
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def _modules() -> list[Path]:
    modules = sorted(Path(market_contact_exchange_storefront.__file__).parent.glob("*.py"))
    assert modules
    return modules


def test_no_module_defines_a_name_of_the_contract() -> None:
    """Identity alone cannot show this for interned strings such as operation names."""

    defined = {
        (module.name, name)
        for module in _modules()
        for name in _module_level_names(module.read_text("utf-8")) & set(routes.__all__)
    }
    assert defined == set()


def test_no_module_spells_a_route_path() -> None:
    spelled = [module.name for module in _modules() if "/api/v1/" in module.read_text("utf-8")]
    assert spelled == []
