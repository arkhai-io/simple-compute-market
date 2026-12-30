"""A service whose routes are its specification's, admitted by the core.

Library integration over the shelf service of ``market_authenticated_requests.fixtures``
and a real SQLite replay store. ``Reached`` is how its requests reach it: with no root
path, or under ``/x`` as a server gives one, as the application states one behind a
gateway that strips it, or behind one that does not.
"""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import injected_time
import pytest
from fastapi import FastAPI
from market_identity import Ed25519Signer, Signer, TrustedIdentitySet
from market_identity.fixtures.accounts import (
    DEVELOPMENT_SUBJECT,
    build_account_certificate,
    development_account_issuer,
)

from market_authenticated_requests import install_service
from market_authenticated_requests.fixtures.shelf_service import ShelfService, load_shelf_specification
from tests.integration.conftest import CALLER_ED25519_SEED
from tests.integration.support import LEASE, Caller, Toy, advance, authority_signer, make_core, migrated_database


@dataclass(frozen=True)
class Reached:
    """The root path the server and the application each state, and the prefix a
    caller's path arrives with."""

    server: str = ""
    application: str = ""
    prefix: str = ""


UNDER_NONE = Reached()
UNDER_THE_SERVERS = Reached(server="/x", prefix="/x")
BEHIND_A_STRIPPING_GATEWAY = Reached(application="/x")
BEHIND_A_PASSING_GATEWAY = Reached(application="/x", prefix="/x")
EVERY_WAY = [UNDER_NONE, UNDER_THE_SERVERS, BEHIND_A_STRIPPING_GATEWAY, BEHIND_A_PASSING_GATEWAY]


@dataclass
class Shelf:
    """The composed service, and how a test talks to it."""

    service: ShelfService
    app: Any
    reached: Reached
    signer: Signer

    def run(self, scenario: Callable[[Caller], Awaitable[None]]) -> None:
        async def main() -> None:
            transport = httpx.ASGITransport(app=self.app, root_path=self.reached.server)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://authority.test" + self.reached.prefix,
                # The framework parses a typed body only under its media type.
                headers={"content-type": "application/json"},
            ) as client:
                await scenario(
                    Caller(
                        client=client,
                        signer=self.signer,
                        authority=TrustedIdentitySet(identities=(authority_signer().identity,)),
                    )
                )

        asyncio.run(main())


@pytest.fixture
def compose(tmp_path: Path, caller_signer: Signer) -> Callable[..., Shelf]:
    def compose(
        reached: Reached = UNDER_NONE,
        *,
        admitted: bool = True,
        signer: Signer = caller_signer,
        core: dict[str, Any] | None = None,
        **conditions: bool,
    ) -> Shelf:
        service = ShelfService()
        admission = None
        if admitted:
            toy = Toy(migrated_database(tmp_path / "shelf.sqlite3"))
            admission = make_core(toy, caller=signer, authority=authority_signer(), **(core or {}))
        app = install_service(
            FastAPI(root_path=reached.application), service.routes(**conditions), admission=admission
        )
        return Shelf(service, app, reached, signer)

    return compose


@pytest.mark.parametrize("reached", EVERY_WAY)
def test_a_signed_request_is_admitted_under_its_routes_declaration_whatever_its_root_path(
    compose: Callable[..., Shelf], reached: Reached
) -> None:
    shelf = compose(reached)

    async def scenario(caller: Caller) -> None:
        created = await caller.send(
            "POST", "/items", operation="item.create", resource="a", body={"item": "a", "value": 1}
        )
        read = await caller.send("GET", "/items/a", operation="item.read", resource="a", request_id="request-2")
        entry = await caller.send(
            "GET", "/shelves/entry", operation="shelf.entry.read", resource="s%2F1/gpu%20%28east%29",
            query="?shelf=s%2F1&item=gpu%20%28east%29", request_id="request-3",
        )

        assert created.status_code == 201 and read.json() == created.json() == {"item": "a", "value": 1, "note": None}
        assert caller.verified(created, method="POST", operation="item.create", resource="a")
        assert caller.verified(read, method="GET", operation="item.read", resource="a", request_id="request-2")
        assert entry.json() == {"shelf": "s/1", "item": "gpu (east)"}

    shelf.run(scenario)
    assert [admitted.binding.operation for admitted in shelf.service.admitted] == [
        "item.create", "item.read", "shelf.entry.read",
    ]


def test_a_request_is_refused_by_the_declaration_of_the_route_serving_it(compose: Callable[..., Shelf]) -> None:
    shelf = compose()

    async def scenario(caller: Caller) -> None:
        other = await caller.send("GET", "/items/a", operation="item.read", resource="b")
        assert other.status_code == 400 and other.json()["bound"] == {"operation": "item.read", "resource": "a"}
        role = await caller.send("GET", "/items/a", operation="item.read", resource="a", role="admin")
        assert role.status_code == 403
        assert caller.verified(role, method="GET", operation="item.read", resource="a")

    shelf.run(scenario)
    assert shelf.service.dispatched == []


@pytest.mark.parametrize(
    ("request_parts", "detail"),
    [
        (("POST", "/items", "item.create", "", {"value": 1}), "the request body names no item"),
        (("GET", "/shelves/entry", "shelf.entry.read", "?shelf=s&item=a&item=b", None),
         "the request query names item more than once"),
    ],
)
def test_a_request_whose_resource_cannot_be_derived_is_a_signed_400_naming_the_field(
    compose: Callable[..., Shelf], request_parts: tuple[str, str, str, str, Any], detail: str
) -> None:
    method, path, operation, query, body = request_parts
    shelf = compose()

    async def scenario(caller: Caller) -> None:
        response = await caller.send(method, path, operation=operation, resource="a", query=query, body=body)

        assert response.status_code == 400 and response.json() == {"detail": detail}
        assert caller.verified(response, method=method, operation=operation, resource="a")

    shelf.run(scenario)
    assert shelf.service.dispatched == []


@pytest.mark.parametrize("reached", EVERY_WAY)
def test_an_unsigned_write_is_refused_on_a_path_whose_read_is_open(
    compose: Callable[..., Shelf], reached: Reached
) -> None:
    shelf = compose(reached)

    async def scenario(caller: Caller) -> None:
        read = await caller.client.get("/items")
        write = await caller.client.post("/items", json={"item": "a", "value": 1})

        assert read.status_code == 200 and read.json() == {"items": [], "total": 0}
        assert "signature" not in read.headers
        assert write.status_code == 400 and write.json()["code"] == "unsupported_protocol"
        assert "signature" not in write.headers

    shelf.run(scenario)
    assert shelf.service.dispatched == ["list_items"] and shelf.service.items == {}


def test_a_public_operation_is_answered_signed_to_an_unsigned_request(compose: Callable[..., Shelf]) -> None:
    shelf = compose()

    async def scenario(caller: Caller) -> None:
        response, binding = await caller.send_public("GET", "/items/search", operation="search.describe")

        assert response.status_code == 200 and response.json() == {"fields": ["item", "value"]}
        assert caller.verified_binding(response, binding)

    shelf.run(scenario)


@pytest.mark.parametrize("reached", EVERY_WAY)
def test_an_operation_whose_condition_does_not_hold_is_answered_as_unserved(
    compose: Callable[..., Shelf], reached: Reached
) -> None:
    shelf = compose(reached)

    async def scenario(caller: Caller) -> None:
        signed = await caller.send("GET", "/archive", operation="archive.read")
        plain = await caller.client.get("/archive")

        assert signed.status_code == 404
        assert signed.json() == {"code": "operation_not_served", "operation": "archive.read"}
        assert caller.verified(signed, method="GET", operation="archive.read")
        assert plain.status_code == 404 and plain.json() == {"detail": "Not Found"}
        assert "signature" not in plain.headers

    shelf.run(scenario)
    assert shelf.service.dispatched == []


def test_an_operation_whose_condition_holds_is_served(compose: Callable[..., Shelf]) -> None:
    shelf = compose(archive=True, time_is_injected=True)

    async def scenario(caller: Caller) -> None:
        archive = await caller.send("GET", "/archive", operation="archive.read")
        # Setting the time is exempt from freshness because the clock is injected, which
        # the core decides and no specification states.
        ahead = injected_time.now() + 900
        moved = await caller.send(
            "POST", "/admin/time", operation="time_set", body={"now": ahead}, role="admin", origin=ahead,
            created=ahead, request_id="request-2",
        )

        assert archive.status_code == 200
        assert moved.status_code == 200 and moved.json()["now"] == ahead

    shelf.run(scenario)


def test_a_method_a_path_is_not_served_under_is_answered_with_every_one_it_is(compose: Callable[..., Shelf]) -> None:
    shelf = compose()

    async def scenario(caller: Caller) -> None:
        response = await caller.send("PUT", "/items", operation="item.create", resource="a")

        assert response.status_code == 405 and response.headers["allow"] == "GET, POST"
        assert caller.verified(response, method="PUT", operation="item.create", resource="a")

    shelf.run(scenario)


def test_a_path_with_a_trailing_slash_is_answered_as_unserved(compose: Callable[..., Shelf]) -> None:
    shelf = compose()

    async def scenario(caller: Caller) -> None:
        signed = await caller.send("GET", "/items/", operation="item.list")
        plain = await caller.client.get("/items/")

        assert signed.status_code == 404 and signed.json()["code"] == "operation_not_served"
        assert plain.status_code == 404

    shelf.run(scenario)
    assert shelf.service.dispatched == []


def test_a_recorded_operation_answers_its_exact_retry_with_the_recorded_outcome(
    compose: Callable[..., Shelf],
) -> None:
    shelf = compose(UNDER_THE_SERVERS)

    async def scenario(caller: Caller) -> None:
        async def create() -> httpx.Response:
            return await caller.send(
                "POST", "/items", operation="item.create", resource="a", body={"item": "a", "value": 1},
                origin=origin,
            )

        origin = injected_time.now()
        first = await create()
        shelf.service.items["a"]["value"] = 9
        advance(LEASE + 1)
        again = await create()

        assert (again.status_code, again.content) == (first.status_code, first.content) and first.status_code == 201
        assert caller.verified(again, method="POST", operation="item.create", resource="a")

    shelf.run(scenario)
    assert shelf.service.dispatched == ["create_item"]


def test_a_rerun_operation_runs_its_exact_retry_again_told_it_is_a_retry(compose: Callable[..., Shelf]) -> None:
    shelf = compose(UNDER_THE_SERVERS)
    shelf.service.items["a"] = {"item": "a", "value": 1, "note": None}

    async def scenario(caller: Caller) -> None:
        async def raise_to_five() -> httpx.Response:
            return await caller.send("POST", "/items/a/raise", operation="item.raise", resource="a", body={"value": 5})

        for held, raised in ((1, 5), (9, 9)):
            shelf.service.items["a"]["value"] = held
            answer = await raise_to_five()
            assert answer.status_code == 200 and answer.json()["value"] == raised
            assert caller.verified(answer, method="POST", operation="item.raise", resource="a")

    shelf.run(scenario)
    assert [admitted.exact_retry for admitted in shelf.service.admitted] == [False, True]


def test_an_account_certificate_is_authenticated_and_a_failed_one_refused(
    compose: Callable[..., Shelf],
) -> None:
    # A certificate binds an Ed25519 key alone.
    signer = Ed25519Signer(CALLER_ED25519_SEED)
    trusting = compose(UNDER_THE_SERVERS, signer=signer, core={"account_issuers": (development_account_issuer(),)})
    certificate = build_account_certificate(principal=signer.identity, now=injected_time.now())

    async def admitted(caller: Caller) -> None:
        response = await caller.send(
            "POST", "/items", operation="item.create", resource="a", body={"item": "a", "value": 1}, account=certificate
        )
        assert response.status_code == 201
        refused = await caller.send(
            "POST", "/items", operation="item.create", resource="b", body={"item": "b", "value": 1},
            account=certificate[:-4] + "AAAA", request_id="request-2",
        )
        assert refused.status_code == 401
        assert refused.json() == {"code": "account_certificate_refused", "check": "signature"}
        assert caller.verified(
            refused, method="POST", operation="item.create", resource="b", request_id="request-2"
        )

    trusting.run(admitted)
    (only,) = trusting.service.admitted
    assert only.account is not None
    assert (only.account.subject, only.account.principal) == (DEVELOPMENT_SUBJECT, signer.identity)


# -- with no admission core ----------------------------------------------------------


def test_a_service_stating_no_admission_serves_the_same_routes_unverified_and_unsigned(
    compose: Callable[..., Shelf],
) -> None:
    shelf = compose(admitted=False)

    async def scenario(caller: Caller) -> None:
        created = await caller.client.post("/items", json={"item": "a", "value": 1})
        read = await caller.send("GET", "/items/a", operation="item.read", resource="b")
        unserved = await caller.send("GET", "/archive", operation="archive.read")

        assert created.status_code == 201 and read.status_code == 200
        assert unserved.status_code == 404 and unserved.json() == {"detail": "Not Found"}
        assert all("signature" not in response.headers for response in (created, read, unserved))

    shelf.run(scenario)
    assert shelf.service.admitted == [None, None]


# -- the served specification --------------------------------------------------------


@pytest.mark.parametrize("admitted", [True, False])
@pytest.mark.parametrize("reached", EVERY_WAY)
def test_the_packaged_document_is_answered_whole_naming_the_root_path_once(
    compose: Callable[..., Shelf], reached: Reached, admitted: bool
) -> None:
    packaged = copy.deepcopy(dict(load_shelf_specification().document))
    shelf = compose(reached, admitted=admitted)

    async def scenario(caller: Caller) -> None:
        # Twice, since an answer kept between requests could gain the prefix again.
        for _ in range(2):
            answered = (await caller.client.get("/openapi.json")).json()
            servers = answered.pop("servers", None)

            assert servers == (None if reached is UNDER_NONE else [{"url": "/x"}])
            assert answered == packaged

    shelf.run(scenario)


@pytest.mark.parametrize("reached", EVERY_WAY)
def test_the_documentation_page_reads_the_served_document(compose: Callable[..., Shelf], reached: Reached) -> None:
    shelf = compose(reached)

    async def scenario(caller: Caller) -> None:
        page = await caller.client.get("/docs")

        prefix = "" if reached is UNDER_NONE else "/x"
        assert page.status_code == 200 and f"{prefix}/openapi.json" in page.text

    shelf.run(scenario)
