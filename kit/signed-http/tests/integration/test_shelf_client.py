"""A generated client, the signing transport and the real admission core together.

The client is generated from the shelf service's specification, and the service is the
one ``market_authenticated_requests.fixtures`` composes from it, over a real SQLite
replay store. The answer check sits beneath the transport throughout.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from market_authenticated_requests import (
    SQLITE_REPLAY_TABLE_MIGRATION,
    AdmissionCore,
    AuthenticatedRequestsSettings,
    install_service,
    sqlite_replay_store,
)
from market_authenticated_requests.fixtures.shelf_service import TIME_SETTING_OPERATION, ShelfService
from market_identity import CapturedEnvelope, RequestRecord, Signer, TrustedIdentitySet
from market_identity.fixtures.messages import development_authority, development_signer

from market_signed_http import RefusalError, SigningTransport, Unverified
from market_signed_http.fixtures.answer_check import AnswerCheck
from tests.shelf_client.generated import ApiClient, Configuration, DefaultApi
from tests.shelf_client.generated.models.item import Item
from tests.shelf_client.generated.models.item_create import ItemCreate

BASE_URL = "http://shelf.test"


class Tampering(httpx.AsyncBaseTransport):
    """Changes each answer's body on its way, where the test asks it to."""

    def __init__(self, inner: httpx.AsyncBaseTransport) -> None:
        self._inner = inner
        self.tampers = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        answer = await self._inner.handle_async_request(request)
        content = await answer.aread()
        if self.tampers:
            content = json.dumps({**json.loads(content), "value": 1_000}).encode()
        headers = {name: value for name, value in answer.headers.items() if name != "content-length"}
        return httpx.Response(answer.status_code, headers=headers, content=content)


@dataclass
class Shelf:
    """The running service, its signers, and a client of it in one form."""

    form: str
    service: ShelfService
    authority: list[Signer]
    trusted: list[TrustedIdentitySet]
    way: Tampering
    client: DefaultApi
    captured: list[CapturedEnvelope] = field(default_factory=list)

    def call(self, operation: str, *arguments: Any, headers: dict[str, str] | None = None) -> Any:
        if self.form == "asynchronous":
            return asyncio.run(getattr(self.client, operation)(*arguments, _headers=headers))
        return getattr(self.client, f"{operation}_sync")(*arguments, _headers=headers)


def _trust(*signers: Signer) -> TrustedIdentitySet:
    return TrustedIdentitySet(identities=tuple(signer.identity for signer in signers))


@pytest.fixture(params=["asynchronous", "synchronous"])
def shelf(request: pytest.FixtureRequest, tmp_path: Path, scheme: str) -> Shelf:
    database = tmp_path / "shelf.sqlite3"
    with sqlite3.connect(database) as connection:
        SQLITE_REPLAY_TABLE_MIGRATION.apply(connection)
    caller, service = development_signer(scheme), ShelfService()
    authority, captured = [development_authority(scheme)], []
    trusted = [_trust(*authority)]
    core = AdmissionCore(
        signer=lambda: authority[-1],
        trust=lambda role: _trust(caller),
        store=sqlite_replay_store(lambda: sqlite3.connect(database)),
        settings=AuthenticatedRequestsSettings(),
        max_skew_seconds=300,
        lease_seconds=30,
        time_setting_operation=TIME_SETTING_OPERATION,
    )
    app = install_service(FastAPI(), service.routes(), admission=core)
    document = json.loads(resources.files("tests.shelf_client.generated").joinpath("openapi.json").read_bytes())
    way = Tampering(AnswerCheck(httpx.ASGITransport(app), document, BASE_URL))
    api = ApiClient(Configuration(host=BASE_URL))
    api.rest_client.pool_manager = httpx.AsyncClient(
        transport=SigningTransport(
            way, document=document, base_url=BASE_URL, signer=caller, role="seller",
            trusted=lambda: trusted[-1], capture=captured.append,
        )
    )
    return Shelf(str(request.param), service, authority, trusted, way, DefaultApi(api), captured)


def test_a_signed_request_is_admitted_and_its_answer_read(shelf: Shelf) -> None:
    created = shelf.call("create_item", ItemCreate(item="a/1", value=2**60 + 1))

    assert isinstance(created, Item)
    assert (created.item, created.value) == ("a/1", 2**60 + 1)
    (admitted,) = shelf.service.admitted
    assert (admitted.binding.operation, admitted.binding.resource) == ("item.create", "a/1")
    assert shelf.call("describe_search").fields == ["item", "value"]
    assert shelf.call("list_items").total == 1


def test_a_refusal_carries_the_services_status_and_verified_body(shelf: Shelf) -> None:
    with pytest.raises(RefusalError) as refused:
        shelf.call("read_item", "absent")

    assert (refused.value.operation_id, refused.value.status) == ("read_item", 404)
    assert refused.value.body == {"detail": "no such item"} and refused.value.unverified is None


def test_a_request_repeated_under_its_id_and_origin_is_answered_from_its_record(shelf: Shelf) -> None:
    body = ItemCreate(item="a", value=1)
    first = shelf.call("create_item", body)
    (_, request) = shelf.captured
    assert isinstance(request.envelope, RequestRecord)
    identity = {
        "Market-Request-ID": request.envelope.request_id,
        "Market-Request-Origin": str(request.envelope.origin),
    }

    repeated = shelf.call("create_item", body, headers=identity)

    # A second dispatch would find the item there and answer 409, as a new request does.
    assert repeated == first
    assert shelf.service.dispatched == ["create_item"]
    with pytest.raises(RefusalError) as refused:
        shelf.call("create_item", body)
    assert refused.value.status == 409


def test_an_answer_altered_on_the_way_builds_no_class(shelf: Shelf, monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[Any] = []
    from_dict: Callable[[Any], Item] = Item.from_dict

    def building(stated: Any) -> Item:
        built.append(stated)
        return from_dict(stated)

    shelf.call("create_item", ItemCreate(item="a", value=1))
    monkeypatch.setattr(Item, "from_dict", building)
    assert shelf.call("read_item", "a").value == 1
    assert len(built) == 1

    shelf.way.tampers = True
    with pytest.raises(RefusalError) as refused:
        shelf.call("read_item", "a")

    assert refused.value.unverified is Unverified.PROOF_FAILED
    assert len(built) == 1


def test_a_changed_trusted_principal_takes_effect_on_the_next_request(shelf: Shelf, scheme: str) -> None:
    shelf.call("create_item", ItemCreate(item="a", value=1))
    rotated = development_signer(scheme, index=2)
    shelf.authority.append(rotated)
    shelf.trusted.append(_trust(rotated))

    # The service holds the rotated principal alone, and refuses a request addressed to another.
    assert shelf.call("read_item", "a").value == 1
    answer, request = shelf.captured[-2:]
    assert answer.expected_principals == _trust(rotated)
    assert isinstance(request.envelope, RequestRecord)
    assert request.envelope.audience == (f"{scheme}:{rotated.identity.identifier}",)
