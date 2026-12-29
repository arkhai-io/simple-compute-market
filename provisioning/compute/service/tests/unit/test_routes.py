"""What the service refuses to compose its routes from.

Unit: the composition's own checks, over the specification the package ships. That each
operation of it is served, and answered as it states, is the integration suite's.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from market_authenticated_requests import Access, ServiceRoutes, ServiceRoutesError

from compute_provisioning_service.routes import (
    CONTRIBUTIONS,
    HANDLERS,
    SPECIFICATION,
    AdministratorRefused,
    provisioning_routes,
    require_administrator,
)


def test_a_condition_the_service_does_not_state_refuses_the_routes_naming_it() -> None:
    with pytest.raises(ServiceRoutesError, match="does not state: mock-profile"):
        provisioning_routes({"injected-time": False})


def test_two_contributions_naming_one_operation_are_refused_naming_it() -> None:
    conditions = dict.fromkeys(SPECIFICATION.conditions, False)

    with pytest.raises(ServiceRoutesError, match="create_vm is given two handlers"):
        ServiceRoutes(
            SPECIFICATION, HANDLERS, *CONTRIBUTIONS, {"create_vm": lambda: None}, conditions=conditions
        )


def test_no_component_s_handler_stands_in_for_the_service_s_own() -> None:
    """The components' operations are theirs alone: none is defined by the service too."""
    contributed = [name for contribution in CONTRIBUTIONS for name in contribution]

    assert len(contributed) == len(set(contributed))
    assert not set(contributed) & set(HANDLERS)
    assert set(contributed) | set(HANDLERS) == {each.operation_id for each in SPECIFICATION.operations}


def test_a_signed_operation_that_omits_the_administrator_is_refused_naming_it() -> None:
    signed = next(each for each in SPECIFICATION.operations if each.access is Access.SIGNED)
    omitting = replace(signed, roles=frozenset({"seller"}))
    altered = replace(
        SPECIFICATION,
        operations=tuple(omitting if each is signed else each for each in SPECIFICATION.operations),
    )

    require_administrator(SPECIFICATION)
    with pytest.raises(AdministratorRefused, match=rf"do not admit admin: {signed.operation_id}$"):
        require_administrator(altered)
