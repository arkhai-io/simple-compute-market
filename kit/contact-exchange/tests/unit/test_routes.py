"""The introduction route contract lives in one module, and its reference type is exact."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import get_args

import pytest
from market_introduction_custody_contracts import INTRODUCTION_PAYLOADS_DELETED
from pydantic import ValidationError

import market_contact_exchange
from market_contact_exchange import (
    admin_client,
    buyer_client,
    direct_calls,
    introductions,
    routes,
    seller_client,
)
from market_contact_exchange.routes import (
    IntroductionDeletedOutcome,
    IntroductionStart,
    validate_obligation_ref,
)

_WELL_FORMED = "0123456789abcdef" * 4


def test_a_reference_of_64_lowercase_hexadecimal_characters_is_admitted() -> None:
    assert validate_obligation_ref(_WELL_FORMED) == _WELL_FORMED


@pytest.mark.parametrize(
    "reference",
    [
        pytest.param(_WELL_FORMED[:63], id="63 characters"),
        pytest.param(_WELL_FORMED + "0", id="65 characters"),
        pytest.param(_WELL_FORMED.upper(), id="uppercase"),
        pytest.param("g" + _WELL_FORMED[1:], id="non-hexadecimal"),
        pytest.param(_WELL_FORMED + "\n", id="trailing newline"),
        pytest.param("", id="empty"),
        pytest.param("../" + _WELL_FORMED[3:], id="path traversal"),
    ],
)
def test_a_malformed_reference_is_refused(reference: str) -> None:
    with pytest.raises(ValidationError):
        validate_obligation_ref(reference)


def test_the_start_model_binds_the_same_type() -> None:
    start = {"negotiation_id": "neg-1", "contact_payload": {"email": "b@example.test"}}

    assert IntroductionStart(**start, obligation_ref=_WELL_FORMED).obligation_ref == _WELL_FORMED
    with pytest.raises(ValidationError):
        IntroductionStart(**start, obligation_ref=_WELL_FORMED.upper())


def test_the_deleted_outcome_names_custodys_one_code() -> None:
    (code,) = get_args(IntroductionDeletedOutcome.model_fields["code"].annotation)
    assert code == INTRODUCTION_PAYLOADS_DELETED


def test_every_route_constant_and_model_is_the_one_modules() -> None:
    """Each name ``routes`` exports is that object wherever the kit exposes it."""

    users = (
        market_contact_exchange, admin_client, buyer_client, direct_calls, introductions, seller_client,
    )
    for name in routes.__all__:
        contract = getattr(routes, name)
        assert getattr(market_contact_exchange, name) is contract, name
        for module in users:
            assert getattr(module, name, contract) is contract, (module.__name__, name)
        if isinstance(contract, type):
            assert contract.__module__ == routes.__name__, name


def test_no_other_module_spells_a_route_path() -> None:
    package = Path(routes.__file__).parent
    spelled = sorted(
        module.name
        for module in package.glob("*.py")
        if module.name != "routes.py" and "/api/v1/" in module.read_text("utf-8")
    )
    assert spelled == []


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


def test_no_other_module_defines_a_name_of_the_contract() -> None:
    """Identity alone cannot show this for interned strings such as operation names."""

    package = Path(routes.__file__).parent
    defined = {
        (module.name, name)
        for module in package.glob("*.py")
        if module.name != "routes.py"
        for name in _module_level_names(module.read_text("utf-8")) & set(routes.__all__)
    }
    assert defined == set()
    assert {"INTRODUCTION_READ_OPERATION", "IntroductionStart"} <= _module_level_names(
        Path(routes.__file__).read_text("utf-8")
    )
