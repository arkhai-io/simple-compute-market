"""The introduction routes under the admission core, over real SQLite tables.

A test binding stands in for a storefront's: each route admits through the
admission core under the kit's declaration, and the composition reveals from
introduction custody in a migrated storefront database, so an exact replay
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
from fastapi import Depends, FastAPI, HTTPException
from market_authenticated_requests import (
    SQLITE_REPLAY_TABLE_MIGRATION,
    Admitted,
    AdmissionCore,
    RouteAdmission,
    install,
    path_resource,
    sqlite_replay_store,
)
from market_contact_exchange import (
    INTRODUCTION_END_OPERATION,
    INTRODUCTION_START_OPERATION,
    ContactSettlementConfig,
    IntroductionEnd,
    IntroductionStart,
    contact_accepted_obligation_builder,
)
from market_contact_exchange_storefront import (
    INTRODUCTION_ROUTES,
    AuthorizedIntroductionRequest,
    ContactExchangeComposition,
    CustodyIntroductionStore,
    IntroductionAgreement,
    IntroductionRouteError,
    SQLiteSellerDispatchClaims,
)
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

    async def register_plan(self, **_: Any) -> None: ...

    async def materialize(self, **_: Any) -> None: ...

    async def bind_fulfillment(self, *_: Any, **__: Any) -> None: ...

    async def check(self, **_: Any) -> None: ...

    async def collect(self, **_: Any) -> None:
        if self.world.collect_failures:
            self.world.collect_failures -= 1
            raise RuntimeError("settlement store unavailable")


def _app(world: World) -> tuple[Any, str]:
    plan, ref = _plan(world)

    async def load_thread(*, negotiation_id: str) -> Mapping[str, Any] | None:
        return {"terminal_state": "success", "settlement_plan": plan} if negotiation_id == NEGOTIATION else None

    async def load_obligation(obligation_ref: str) -> Mapping[str, Any] | None:
        return None

    async def load_origin(negotiation_id: str) -> str | None:
        return "dc-west"

    composition = ContactExchangeComposition(
        config=world.config,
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

    async def authorize(
        admitted: Admitted,
        operation: str,
        resource_id: str,
        allowed: tuple[Identity, ...],
        body: Mapping[str, Any] | None,
    ) -> AuthorizedIntroductionRequest:
        if admitted.request.principal not in allowed:
            raise IntroductionRouteError(403, "caller is not an introduction party")
        return AuthorizedIntroductionRequest(principal=admitted.request.principal)

    service = composition.reveal_service(authorize)
    assert service is not None
    start_route = INTRODUCTION_ROUTES[INTRODUCTION_START_OPERATION]

    def obligation_in_body(path_params: dict[str, str], body: bytes) -> str:
        return str(json.loads(body)[start_route.resource_field])

    app = FastAPI()

    @app.post(start_route.path)
    async def start(
        body: IntroductionStart,
        admitted: Admitted = Depends(
            RouteAdmission(
                core,
                operation=start_route.operation,
                roles=start_route.roles,
                exact_retry=start_route.exact_retry,
                resource=obligation_in_body,
            )
        ),
    ) -> Mapping[str, Any]:
        try:
            return await service.start(admitted, body)
        except IntroductionRouteError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    read_route = INTRODUCTION_ROUTES["introduction_read"]

    @app.get(read_route.path)
    async def read(
        obligation_ref: str,
        admitted: Admitted = Depends(
            RouteAdmission(
                core,
                operation=read_route.operation,
                roles=read_route.roles,
                exact_retry=read_route.exact_retry,
                resource=path_resource(read_route.resource_field),
            )
        ),
    ) -> Mapping[str, Any]:
        try:
            return await service.read(admitted, obligation_ref)
        except IntroductionRouteError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    end_route = INTRODUCTION_ROUTES[INTRODUCTION_END_OPERATION]

    @app.post(end_route.path)
    async def end(
        obligation_ref: str,
        body: IntroductionEnd,
        admitted: Admitted = Depends(
            RouteAdmission(
                core,
                operation=end_route.operation,
                roles=end_route.roles,
                exact_retry=end_route.exact_retry,
                resource=path_resource(end_route.resource_field),
            )
        ),
    ) -> Mapping[str, Any]:
        try:
            return await service.end(admitted, obligation_ref, body)
        except IntroductionRouteError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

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


async def _start(app: Any, ref: str, *, request_id: str) -> httpx.Response:
    """Send the buyer's start under ``request_id``, signed now; an exact replay
    reuses the request ID and origin, re-signed."""

    body = json.dumps(
        {
            "negotiation_id": NEGOTIATION,
            "obligation_ref": ref,
            "contact_payload": {"email": "buyer@example.com"},
        }
    ).encode()
    request = MarketRequest(
        method="POST",
        role="buyer",
        operation=INTRODUCTION_START_OPERATION,
        resource=ref,
        request_id=request_id,
        origin=NOW,
    )
    signed = sign_market_request(
        signer=BUYER,
        request=request,
        body=body,
        created=NOW,
        audience=TrustedIdentitySet(identities=(STOREFRONT.identity,)),
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://storefront") as http:
        response = await http.post(
            "/api/v1/introductions",
            content=body,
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


async def _end(app: Any, ref: str, *, signer: Ed25519Signer, role: str, request_id: str) -> httpx.Response:
    """Send a party's end under ``request_id``, signed now; an exact replay
    reuses the request ID and origin, re-signed."""

    body = json.dumps({"negotiation_id": NEGOTIATION}).encode()
    request = MarketRequest(
        method="POST",
        role=role,
        operation=INTRODUCTION_END_OPERATION,
        resource=ref,
        request_id=request_id,
        origin=NOW,
    )
    signed = sign_market_request(
        signer=signer,
        request=request,
        body=body,
        created=NOW,
        audience=TrustedIdentitySet(identities=(STOREFRONT.identity,)),
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://storefront") as http:
        response = await http.post(
            f"/api/v1/introductions/{ref}/end",
            content=body,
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


async def test_an_end_replayed_exactly_answers_the_deleted_outcome_and_records_nothing(world) -> None:
    app, ref = _app(world)
    started = await _start(app, ref, request_id=uuid.uuid4().hex)
    assert started.status_code == 200
    request_id = uuid.uuid4().hex

    ended = await _end(app, ref, signer=BUYER, role="buyer", request_id=request_id)
    replayed = await _end(app, ref, signer=BUYER, role="buyer", request_id=request_id)

    assert (ended.status_code, replayed.status_code) == (200, 200)
    assert ended.json()["code"] == "introduction_payloads_deleted"
    assert replayed.json() == ended.json()
    assert world.replay_bodies() == [None, None]


async def test_a_start_replayed_exactly_after_an_end_answers_the_deleted_outcome(world) -> None:
    app, ref = _app(world)
    request_id = uuid.uuid4().hex
    first = await _start(app, ref, request_id=request_id)
    assert first.status_code == 200
    ended = await _end(app, ref, signer=BUYER, role="buyer", request_id=uuid.uuid4().hex)
    assert ended.status_code == 200

    replayed = await _start(app, ref, request_id=request_id)

    assert replayed.status_code == 410
    assert replayed.json()["detail"] == ended.json()
    assert "counterparty_contact" not in replayed.text
