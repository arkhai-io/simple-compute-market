"""A dependency-form route serving two operations on one method and path, its
contract binding each request's operation and resource from the query."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

import httpx
from fastapi import Depends, FastAPI
from market_identity import ExactRetry, Signer, TrustedIdentitySet

from market_authenticated_requests import (
    Admitted,
    AuthenticatedApplication,
    BoundRequest,
    ContractAdmission,
    ResourceUnbound,
    RouteBinding,
    Unauthenticated,
    install,
)
from tests.integration.support import Caller, Toy, authority_signer, make_core, migrated_database


def bind_entries(request: BoundRequest) -> RouteBinding:
    """``GET /entries?item=a`` reads one item; ``GET /entries`` lists them; an item
    named twice binds nothing."""

    items = [value for key, value in parse_qsl(request.query.removeprefix("?")) if key == "item"]
    if len(items) > 1:
        raise ResourceUnbound("an entry read names one item")
    if items:
        return RouteBinding("entry_read", items[0], frozenset({"seller"}), ExactRetry.RERUN)
    return RouteBinding("entry_list", None, frozenset({"seller"}), ExactRetry.RERUN)


def build(tmp_path: Path, caller: Signer) -> tuple[Toy, Any, list[str]]:
    toy = Toy(migrated_database(tmp_path / "contract.sqlite3"))
    core = make_core(toy, caller=caller, authority=authority_signer())
    app = FastAPI()
    served: list[str] = []

    @app.get("/entries")
    async def entries(admitted: Admitted = Depends(ContractAdmission(core, bind=bind_entries, label="entries"))) -> dict[str, Any]:
        served.append(admitted.binding.operation)
        return {"operation": admitted.binding.operation, "resource": admitted.binding.resource}

    return toy, install(app, core, unauthenticated=Unauthenticated.of()), served


def run(app: Any, caller: Signer, scenario: Any) -> None:
    async def main() -> None:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://authority.test") as client:
            await scenario(
                Caller(client=client, signer=caller, authority=TrustedIdentitySet(identities=(authority_signer().identity,)))
            )

    asyncio.run(main())


def test_each_request_admits_as_the_operation_its_contract_binds(tmp_path: Path, caller_signer: Signer) -> None:
    _, app, served = build(tmp_path, caller_signer)

    async def scenario(caller: Caller) -> None:
        read = await caller.send("GET", "/entries", operation="entry_read", resource="a", query="?item=a")
        listed = await caller.send("GET", "/entries", operation="entry_list", request_id="request-2")

        assert read.json() == {"operation": "entry_read", "resource": "a"}
        assert caller.verified(read, method="GET", operation="entry_read", resource="a")
        assert listed.json() == {"operation": "entry_list", "resource": None}
        assert caller.verified(listed, method="GET", operation="entry_list", request_id="request-2")

    run(app, caller_signer, scenario)
    assert served == ["entry_read", "entry_list"]


def test_a_request_stating_another_binding_than_its_contracts_is_a_signed_mismatch(
    tmp_path: Path, caller_signer: Signer
) -> None:
    _, app, served = build(tmp_path, caller_signer)

    async def scenario(caller: Caller) -> None:
        response = await caller.send("GET", "/entries", operation="entry_list", query="?item=a")

        assert response.status_code == 400 and response.json()["code"] == "operation_mismatch"
        assert caller.verified(response, method="GET", operation="entry_read", resource="a")

    run(app, caller_signer, scenario)
    assert served == []


def test_a_request_its_contract_cannot_bind_is_a_signed_400(tmp_path: Path, caller_signer: Signer) -> None:
    _, app, served = build(tmp_path, caller_signer)

    async def scenario(caller: Caller) -> None:
        response = await caller.send("GET", "/entries", operation="entry_read", resource="a", query="?item=a&item=b")

        assert response.status_code == 400 and response.json() == {"detail": "an entry read names one item"}
        assert caller.verified(response, method="GET", operation="entry_read", resource="a")

    run(app, caller_signer, scenario)
    assert served == []


def test_the_inventory_counts_a_contract_admitted_route_as_declared(tmp_path: Path, caller_signer: Signer) -> None:
    # ``install`` refuses an application with an undeclared route, so building it
    # is the proof.
    _, app, _ = build(tmp_path, caller_signer)

    assert isinstance(app, AuthenticatedApplication)
