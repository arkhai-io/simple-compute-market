"""The introduction routes under the admission core, over real SQLite tables.

The kit's handlers are mounted as a storefront mounts them: each route admits
through the admission core under the kit's declaration, and the composition reveals
from introduction custody in a migrated storefront database, so an exact replay
reaches the route service as the core dispatches it. Requests are signed with ``kit/identity``'s version 3
profile; the storefront clients are the storefronts' to exercise.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import httpx
import injected_time
import pytest
from fastapi import Depends, FastAPI
from market_authenticated_requests import (
    SQLITE_REPLAY_TABLE_MIGRATION,
    AdmissionCore,
    RouteAdmission,
    install,
    path_resource,
    sqlite_replay_store,
)
from market_contact_exchange import (
    DELETE_INTRODUCTION_PAYLOADS_OPERATION,
    INTRODUCTION_END_OPERATION,
    INTRODUCTION_READ_OPERATION,
    INTRODUCTION_START_OPERATION,
    ContactSettlementConfig,
    contact_accepted_obligation_builder,
)
from market_contact_exchange_storefront import (
    INTRODUCTION_ROUTES,
    ContactExchangeComposition,
    CustodyIntroductionStore,
    IntroductionAgreement,
    IntroductionRoute,
    SQLiteSellerDispatchClaims,
)
from market_contact_exchange_storefront.handlers import introduction_handlers
from market_core.schemas import SettlementPlan, derive_settlement_option_id
from market_identity import (
    Ed25519Signer,
    Identity,
    MarketRequest,
    TrustedIdentitySet,
    sign_market_request,
    verify_market_response,
)
from market_introduction_custody import IntroductionCustody, load_keyset
from market_settlement_runtime import derive_obligation_ref
from sqlalchemy import Engine, create_engine

from .custody_fixtures import build_storefront_database, keyset_text

# Well-known deterministic development keys, never for a public network.
STOREFRONT = Ed25519Signer(bytes(range(32)))
BUYER = Ed25519Signer(bytes(range(1, 33)))
STRANGER = Ed25519Signer(bytes(range(2, 34)))
SELLER = STOREFRONT.identity
NEGOTIATION = "neg-1"
NOW = 1_800_000_000


class AnyVerifiedPrincipal:
    def allows(self, identity: Identity) -> bool:
        return True


class World:
    """The storefront's configuration, its tables, and what it dispatched."""

    def __init__(self, db_path: Path, engine: Engine) -> None:
        self.db_path = db_path
        self.engine = engine
        self.seller_contact = {"email": "ops@west.example"}
        self.delivered: list[tuple[Mapping[str, Any], IntroductionAgreement]] = []
        self.collect_failures = 0
        self.registered = False
        self.enabled = True

    def config(self) -> ContactSettlementConfig:
        return ContactSettlementConfig.model_validate(
            {
                "enabled": True,
                "origins": {"dc-west": {"contact_payload": dict(self.seller_contact)}},
                "profiles": {"default": {"channel": "email", "terms": "Quoted per engagement."}},
            }
        )

    def replay_bodies(self) -> list[Any]:
        with sqlite3.connect(self.db_path) as connection:
            return [
                row[0]
                for row in connection.execute(
                    "SELECT outcome_body FROM authenticated_request_replay"
                )
            ]


def _plan(world: World) -> tuple[dict[str, Any], str]:
    params = {
        "profile": "default",
        "channel": "email",
        "terms": "Quoted per engagement.",
        "claimant_principal": SELLER.model_dump(mode="json"),
    }
    settlement = {"schema": "contact-exchange.v1", **params}
    option = {
        "option_id": derive_settlement_option_id(settlement=settlement),
        "settlement": settlement,
    }
    artifacts = contact_accepted_obligation_builder(
        world.config(),
        option,
        {
            "buyer_principal": BUYER.identity,
            "seller_principal": SELLER,
            "expiration_unix": 4_000_000_000,
        },
    )
    validated = SettlementPlan.model_validate(
        {"obligations": [artifacts.obligation], "service_terms": dict(artifacts.service_terms)}
    )
    ref = derive_obligation_ref(NEGOTIATION, 0, validated.obligations[0].model_dump(mode="json"))
    return validated.model_dump(mode="json"), ref


class Runtime:
    def __init__(self, world: World) -> None:
        self.world = world

    async def register_plan(self, **_: Any) -> None:
        self.world.registered = True

    async def materialize(self, **_: Any) -> None: ...

    async def bind_fulfillment(self, *_: Any, **__: Any) -> None: ...

    async def check(self, **_: Any) -> None: ...

    async def collect(self, **_: Any) -> None:
        if self.world.collect_failures:
            self.world.collect_failures -= 1
            raise RuntimeError("settlement store unavailable")


def _obligation_in_body(path_params: dict[str, str], body: bytes) -> str:
    return str(json.loads(body)["obligation_ref"])


def _mounted(handlers: Mapping[str, Any]) -> list[tuple[IntroductionRoute, Any]]:
    """Each operation's declaration beside the kit's handler of it."""

    return [
        (INTRODUCTION_ROUTES[INTRODUCTION_START_OPERATION], handlers["start_introduction"]),
        (INTRODUCTION_ROUTES[INTRODUCTION_READ_OPERATION], handlers["read_introduction"]),
        (INTRODUCTION_ROUTES[INTRODUCTION_END_OPERATION], handlers["end_introduction"]),
        (INTRODUCTION_ROUTES[DELETE_INTRODUCTION_PAYLOADS_OPERATION], handlers["delete_introduction_payloads"]),
    ]


def _app(world: World) -> tuple[Any, str]:
    plan, ref = _plan(world)

    async def load_thread(*, negotiation_id: str) -> Mapping[str, Any] | None:
        return {"terminal_state": "success", "settlement_plan": plan} if negotiation_id == NEGOTIATION else None

    async def load_obligation(obligation_ref: str) -> Mapping[str, Any] | None:
        # The obligation exists once a start's completion registered its plan.
        if obligation_ref != ref or not world.registered:
            return None
        return {
            "obligation_ref": ref,
            "agreement_ref": NEGOTIATION,
            "obligation_index": 0,
            "obligation_hash": "0" * 64,
            "obligation": plan["obligations"][0],
        }

    async def load_origin(negotiation_id: str) -> str | None:
        return "dc-west"

    composition = ContactExchangeComposition(
        config=lambda: world.config() if world.enabled else None,
        custody=CustodyIntroductionStore(
            world.engine, IntroductionCustody(load_keyset(keyset_text(), setting="test keyset"))
        ),
        claims=SQLiteSellerDispatchClaims(world.db_path),
        load_thread=load_thread,
        load_obligation=load_obligation,
        load_origin=load_origin,
        settlement_runtime=Runtime(world),
        known_origins=("dc-west",),
        deliver=lambda projection, agreement: world.delivered.append((projection, agreement)),
    )

    def connect() -> sqlite3.Connection:
        return sqlite3.connect(world.db_path, isolation_level=None)

    core = AdmissionCore(
        signer=lambda: STOREFRONT,
        trust=lambda role: AnyVerifiedPrincipal(),
        store=sqlite_replay_store(connect),
        clock=lambda: NOW,
    )

    app = FastAPI()
    for route, handler in _mounted(introduction_handlers(lambda: composition)):
        resource = _obligation_in_body if route.resource_in_body else path_resource(route.resource_field)
        admission = RouteAdmission(
            core, operation=route.operation, roles=route.roles, exact_retry=route.exact_retry, resource=resource
        )
        app.add_api_route(route.path, handler, methods=[route.method], dependencies=[Depends(admission)])

    return install(app, core), ref


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    db_path = build_storefront_database(tmp_path / "storefront.db")
    connection = sqlite3.connect(db_path)
    try:
        SQLITE_REPLAY_TABLE_MIGRATION.apply(connection)
        connection.commit()
    finally:
        connection.close()
    # A file database, so connections pool across the threads the custody
    # adapter runs on.
    engine = create_engine(f"sqlite:///{db_path}")
    yield World(db_path, engine)
    engine.dispose()


@pytest.fixture(autouse=True)
def frozen_time() -> Iterator[None]:
    previous = injected_time.installed()
    injected_time.install(injected_time.InjectedTime(NOW))
    yield
    injected_time.install(previous)


async def _send(
    app: Any,
    ref: str,
    route: IntroductionRoute,
    *,
    request_id: str,
    signer: Ed25519Signer = BUYER,
    role: str = "buyer",
    body: Mapping[str, Any] | None = None,
) -> httpx.Response:
    """Send one request under ``request_id``, signed now, and verify its answer's
    signature; an exact replay reuses the request ID and origin, re-signed."""

    content = json.dumps(body).encode() if body is not None else b""
    request = MarketRequest(
        method=route.method,
        role=role,
        operation=route.operation,
        resource=ref,
        request_id=request_id,
        origin=NOW,
    )
    signed = sign_market_request(
        signer=signer,
        request=request,
        body=content,
        created=NOW,
        audience=TrustedIdentitySet(identities=(STOREFRONT.identity,)),
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://storefront") as http:
        response = await http.request(
            route.method,
            route.path.format(obligation_ref=ref),
            content=content,
            headers={**signed.headers, "Content-Type": "application/json"},
        )
    verification = verify_market_response(
        status=response.status_code,
        headers=response.headers,
        body=response.content,
        request=request.binding,
        expected_principals=TrustedIdentitySet(identities=(STOREFRONT.identity,)),
        now=NOW,
        max_skew=300,
    )
    assert verification.verified, verification.code
    return response


async def _start(app: Any, ref: str, *, request_id: str) -> httpx.Response:
    """The buyer's start of the introduction."""

    return await _send(
        app,
        ref,
        INTRODUCTION_ROUTES[INTRODUCTION_START_OPERATION],
        request_id=request_id,
        body={"negotiation_id": NEGOTIATION, "obligation_ref": ref, "contact_payload": {"email": "buyer@example.com"}},
    )


async def test_a_failed_start_replayed_exactly_completes_the_reveal_and_dispatches_once(world) -> None:
    app, ref = _app(world)
    world.collect_failures = 1
    request_id = uuid.uuid4().hex

    failed = await _start(app, ref, request_id=request_id)
    assert failed.status_code == 503
    assert "starting the introduction again completes it" in failed.json()["detail"]
    assert world.delivered == []

    replayed = await _start(app, ref, request_id=request_id)
    assert replayed.status_code == 200
    assert replayed.json()["counterparty_contact"] == {"email": "ops@west.example"}
    assert len(world.delivered) == 1

    again = await _start(app, ref, request_id=request_id)
    assert again.status_code == 200
    assert len(world.delivered) == 1
    assert world.replay_bodies() == [None]


async def test_a_completed_start_replayed_exactly_dispatches_nothing(world) -> None:
    app, ref = _app(world)
    request_id = uuid.uuid4().hex

    first = await _start(app, ref, request_id=request_id)
    replayed = await _start(app, ref, request_id=request_id)

    assert (first.status_code, replayed.status_code) == (200, 200)
    assert replayed.json() == first.json()
    assert len(world.delivered) == 1
    assert world.replay_bodies() == [None]


async def test_a_completed_start_replayed_after_the_contact_changed_is_answered_from_its_reveal(
    world,
) -> None:
    app, ref = _app(world)
    request_id = uuid.uuid4().hex
    first = await _start(app, ref, request_id=request_id)
    assert first.status_code == 200

    world.seller_contact = {"email": "someone-else@west.example"}
    replayed = await _start(app, ref, request_id=request_id)

    assert replayed.status_code == 200
    assert replayed.json() == first.json()
    assert replayed.json()["counterparty_contact"] == {"email": "ops@west.example"}
    assert len(world.delivered) == 1
    assert world.replay_bodies() == [None]


async def _read(app: Any, ref: str, *, signer: Ed25519Signer = BUYER, role: str = "buyer") -> httpx.Response:
    route = INTRODUCTION_ROUTES[INTRODUCTION_READ_OPERATION]
    return await _send(app, ref, route, request_id=uuid.uuid4().hex, signer=signer, role=role)


async def _end(app: Any, ref: str, *, request_id: str) -> httpx.Response:
    """The buyer's end of the introduction."""

    route = INTRODUCTION_ROUTES[INTRODUCTION_END_OPERATION]
    return await _send(app, ref, route, request_id=request_id, body={"negotiation_id": NEGOTIATION})


async def _delete(app: Any, ref: str) -> httpx.Response:
    """An operator's deletion of the introduction's contacts."""

    route = INTRODUCTION_ROUTES[DELETE_INTRODUCTION_PAYLOADS_OPERATION]
    return await _send(app, ref, route, request_id=uuid.uuid4().hex, signer=STRANGER, role="admin")


async def test_each_party_reads_the_others_contact_and_a_stranger_neither(world) -> None:
    app, ref = _app(world)
    assert (await _start(app, ref, request_id=uuid.uuid4().hex)).status_code == 200

    buyer = await _read(app, ref)
    seller = await _read(app, ref, signer=STOREFRONT, role="seller")
    stranger = await _read(app, ref, signer=STRANGER)

    assert buyer.json()["counterparty_contact"] == {"email": "ops@west.example"}
    assert seller.json()["counterparty_contact"] == {"email": "buyer@example.com"}
    assert (stranger.status_code, stranger.json()) == (403, {"detail": "caller is not an introduction party"})


async def test_an_operators_deletion_leaves_neither_party_a_contact_to_read(world) -> None:
    app, ref = _app(world)
    assert (await _start(app, ref, request_id=uuid.uuid4().hex)).status_code == 200

    deleted = await _delete(app, ref)
    repeated = await _delete(app, ref)

    assert (deleted.status_code, deleted.json()["redacted"]) == (200, True)
    assert (repeated.status_code, repeated.json()["redacted"]) == (200, False)
    assert repeated.json()["payloads_deleted_at"] == deleted.json()["payloads_deleted_at"]
    assert (await _read(app, ref)).status_code == 410


async def test_every_operation_is_not_found_while_the_mechanism_is_disabled(world) -> None:
    app, ref = _app(world)
    world.enabled = False

    answers = [
        await _start(app, ref, request_id=uuid.uuid4().hex),
        await _read(app, ref),
        await _end(app, ref, request_id=uuid.uuid4().hex),
        await _delete(app, ref),
    ]

    assert [(answer.status_code, answer.json()["detail"]) for answer in answers] == [
        (404, "contact exchange is disabled")
    ] * 4


async def test_an_end_replayed_exactly_answers_the_deleted_outcome_and_records_nothing(world) -> None:
    app, ref = _app(world)
    started = await _start(app, ref, request_id=uuid.uuid4().hex)
    assert started.status_code == 200
    request_id = uuid.uuid4().hex

    ended = await _end(app, ref, request_id=request_id)
    replayed = await _end(app, ref, request_id=request_id)

    assert (ended.status_code, replayed.status_code) == (200, 200)
    assert ended.json()["code"] == "introduction_payloads_deleted"
    assert replayed.json() == ended.json()
    assert world.replay_bodies() == [None, None]


async def test_a_start_replayed_exactly_after_an_end_answers_the_deleted_outcome(world) -> None:
    app, ref = _app(world)
    request_id = uuid.uuid4().hex
    first = await _start(app, ref, request_id=request_id)
    assert first.status_code == 200
    ended = await _end(app, ref, request_id=uuid.uuid4().hex)
    assert ended.status_code == 200

    replayed = await _start(app, ref, request_id=request_id)

    assert replayed.status_code == 410
    assert replayed.json()["detail"] == ended.json()
    assert "counterparty_contact" not in replayed.text
