"""A toy authority, over a real SQLite database, and a signing caller.

The toy holds one integer per item. ``POST /items/{item}/set`` sets it outright
and is recorded; ``POST /items/{item}/raise`` raises it to at least the value
sent and re-runs, since an old retry of it changes nothing; ``GET /items/{item}``
reads it. ``POST /items`` publishes an item named in its body, an operation with
no target, recorded, and keeps the request's record and body as evidence. ``POST
/claims`` claims the item its body names, its resource taken from the body. ``POST
/fail`` and ``POST /fail-again`` raise after writing, recorded and re-run. ``POST
/slow`` waits for the test before answering, and ``POST /hold`` holds the
database's write lock until the test lets it commit. ``POST /admin/time`` sets the
injected time and re-runs. ``/items/{item}/raise`` and ``POST /items`` keep the
account each admitted request authenticated, for a test of the core's account
authentication. ``GET /descriptor`` is a public operation, answering the
toy's name. ``GET /health`` is unauthenticated. Every write counts its dispatches.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Awaitable, Callable, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import injected_time
from fastapi import FastAPI, Request
from market_identity import (
    AccountIssuer,
    AccountView,
    Ed25519Signer,
    MarketRequest,
    RequestBinding,
    Signer,
    TrustedIdentitySet,
    build_public_request,
    sign_market_request,
    verify_market_response,
)
from market_schema_migrations import Chain, Floor, Migration, SqliteMigrationConnection, migrate
from sqlalchemy import create_engine

from market_authenticated_requests import (
    SQLITE_REPLAY_TABLE_MIGRATION,
    AdmissionCore,
    Admitted,
    AuthenticatedRequestsSettings,
    ServiceRoutes,
    SignedOutcome,
    Trust,
    install_service,
    read_specification,
    sqlite_replay_store,
)
from market_authenticated_requests.fixtures.small_specification import signed, small_specification
from market_authenticated_requests.sqlalchemy_support import sqlalchemy_replay_store

START = 1_800_000_000
SKEW = 300
LEASE = 30
RETENTION = 3_600

# Well-known deterministic development keys, never for a public network.
AUTHORITY_SEED = bytes(range(32))
ROTATED_AUTHORITY_SEED = bytes(range(1, 33))
STRANGER_SEED = bytes(range(2, 34))

#: The toy's public operation, ``GET /descriptor``.
DESCRIPTOR_PATH = "/descriptor"
DESCRIPTOR_OPERATION = "toy.descriptor.read"


def _create_items(connection: sqlite3.Connection) -> None:
    connection.execute("CREATE TABLE items (item TEXT PRIMARY KEY, value INTEGER NOT NULL)")


def migrated_database(path: Path) -> Path:
    """A database built by a chain composing the kit's replay-table migration."""

    chain = Chain(
        service="toy authority",
        command="toy-migrate",
        baselines=(Migration("toy_0001_items", _create_items),),
        migrations=(SQLITE_REPLAY_TABLE_MIGRATION,),
        floor=Floor("0.0.0"),
    )
    connection = sqlite3.connect(path)
    try:
        migrate(chain, SqliteMigrationConnection(connection))
    finally:
        connection.close()
    return path


@dataclass
class Toy:
    """The toy's domain: its database, and the test's controls over its handlers."""

    database: Path
    dispatches: dict[str, int] = field(default_factory=dict)
    slow_started: asyncio.Event = field(default_factory=asyncio.Event)
    slow_finish: asyncio.Event = field(default_factory=asyncio.Event)
    hold_started: asyncio.Event = field(default_factory=asyncio.Event)
    hold_commit: asyncio.Event = field(default_factory=asyncio.Event)
    hold_committed: asyncio.Event = field(default_factory=asyncio.Event)
    hold_finish: asyncio.Event = field(default_factory=asyncio.Event)
    retries: list[bool] = field(default_factory=list)
    kept: list[Admitted] = field(default_factory=list)
    accounts: list[AccountView | None] = field(default_factory=list)
    engines: list[Any] = field(default_factory=list)

    def count(self, operation: str) -> None:
        self.dispatches[operation] = self.dispatches.get(operation, 0) + 1

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.database)

    def write(self, item: str, value: int, *, at_least: bool) -> int:
        with self.connect() as connection:
            row = connection.execute("SELECT value FROM items WHERE item = ?", (item,)).fetchone()
            current = None if row is None else int(row[0])
            new = max(current or 0, value) if at_least else value
            connection.execute("INSERT OR REPLACE INTO items (item, value) VALUES (?, ?)", (item, new))
        return new

    def read(self, item: str) -> int | None:
        with self.connect() as connection:
            row = connection.execute("SELECT value FROM items WHERE item = ?", (item,)).fetchone()
        return None if row is None else int(row[0])

    def items(self) -> dict[str, int]:
        with self.connect() as connection:
            return {str(item): int(value) for item, value in connection.execute("SELECT item, value FROM items")}


SELLER = ("seller",)
_ITEM = "{$request.path.item}"

#: How a request to each of the toy's routes is admitted. The function handling a route is
#: the method of :class:`Handlers` its first member names.
ROUTES: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {
    ("post", "/items/{item}/set"): (
        "item_set", signed("item_set", roles=("seller", "admin"), recorded=True, resource=_ITEM)
    ),
    ("post", "/items/{item}/raise"): ("item_raise", signed("item_raise", roles=SELLER, resource=_ITEM)),
    ("get", "/items/{item}"): ("item_read", signed("item_read", roles=SELLER, resource=_ITEM)),
    ("post", "/fail"): ("fail", signed("fail_recorded", roles=SELLER, recorded=True)),
    ("post", "/fail-again"): ("fail_again", signed("fail_rerun", roles=SELLER)),
    ("post", "/slow"): ("slow", signed("slow_recorded", roles=SELLER, recorded=True)),
    ("post", "/admin/time"): ("set_time", signed("time_set", roles=("admin",))),
    ("post", "/items"): ("item_publish", signed("item_publish", roles=SELLER, recorded=True)),
    ("post", "/claims"): ("item_claim", signed("item_claim", roles=SELLER, resource="{$request.body#/item}")),
    ("post", "/hold"): ("hold", signed("hold_recorded", roles=SELLER, recorded=True)),
    ("get", DESCRIPTOR_PATH): ("descriptor", {"access": "public", "signed_operation": DESCRIPTOR_OPERATION}),
    ("get", "/health"): ("health", {"access": "unsigned"}),
}


def _admitted(request: Request) -> Any:
    """The admitted request, which the wrapper leaves in the request's state."""

    return request.state.authenticated_request


class Handlers:
    """The toy's handlers, each named by its operation."""

    def __init__(self, toy: Toy) -> None:
        self._toy = toy

    async def item_set(self, item: str, request: Request) -> dict[str, Any]:
        self._toy.count("item_set")
        value = json.loads(await request.body())["value"]
        return {"item": item, "value": self._toy.write(item, value, at_least=False)}

    async def item_raise(self, item: str, request: Request) -> dict[str, Any]:
        admission = _admitted(request)
        self._toy.count("item_raise")
        self._toy.retries.append(admission.exact_retry)
        self._toy.accounts.append(admission.account)
        value = json.loads(await request.body())["value"]
        return {"item": item, "value": self._toy.write(item, value, at_least=True)}

    async def item_read(self, item: str) -> dict[str, Any]:
        return {"item": item, "value": self._toy.read(item)}

    async def fail(self) -> dict[str, Any]:
        self._toy.count("fail_recorded")
        self._toy.write("failed", 1, at_least=True)
        raise LookupError("a secret detail of the failure")

    async def fail_again(self) -> dict[str, Any]:
        self._toy.count("fail_rerun")
        raise LookupError("a secret detail of the failure")

    async def slow(self) -> dict[str, Any]:
        self._toy.count("slow_recorded")
        self._toy.slow_started.set()
        await self._toy.slow_finish.wait()
        return {"slow": "done"}

    async def set_time(self, request: Request) -> dict[str, Any]:
        self._toy.count("time_set")
        return injected_time.TimeRouteService(injected_time.installed()).set_time(await request.body())

    async def item_publish(self, request: Request) -> dict[str, Any]:
        admission = _admitted(request)
        self._toy.count("item_publish")
        self._toy.kept.append(admission)
        self._toy.accounts.append(admission.account)
        document = json.loads(await request.body())
        return {"item": document["item"], "value": self._toy.write(document["item"], document["value"], at_least=False)}

    async def item_claim(self, request: Request) -> dict[str, Any]:
        self._toy.count("item_claim")
        return {"claimed": _admitted(request).binding.resource}

    async def hold(self) -> dict[str, Any]:
        self._toy.count("hold_recorded")
        with closing(sqlite3.connect(self._toy.database, isolation_level=None)) as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("INSERT OR REPLACE INTO items (item, value) VALUES ('held', 1)")
            self._toy.hold_started.set()
            await self._toy.hold_commit.wait()
            connection.execute("COMMIT")
        self._toy.hold_committed.set()
        await self._toy.hold_finish.wait()
        return {"held": "done"}

    async def descriptor(self, request: Request) -> dict[str, str]:
        return {"name": "toy", "request_id": _admitted(request).binding.request_id}

    async def health(self) -> dict[str, str]:
        return {"status": "ok"}


def build_app(toy: Toy, core: AdmissionCore, handlers: Handlers | None = None) -> Any:
    """The toy's FastAPI application, wrapped by the core."""

    own = handlers or Handlers(toy)
    named = {operation_id: getattr(own, operation_id) for operation_id, _ in ROUTES.values()}
    routes = ServiceRoutes(read_specification(small_specification(ROUTES)), named, conditions={})
    return install_service(FastAPI(), routes, admission=core)


@dataclass
class Caller:
    """A signing caller of the toy, verifying every signed answer it receives."""

    client: httpx.AsyncClient
    signer: Signer
    authority: TrustedIdentitySet

    async def send(
        self,
        method: str,
        path: str,
        *,
        operation: str,
        resource: str | None = None,
        body: Any = None,
        request_id: str = "request-1",
        origin: int | None = None,
        created: int | None = None,
        role: str = "seller",
        audience: TrustedIdentitySet | None = None,
        signer: Signer | None = None,
        raw_body: bytes | None = None,
        query: str = "",
        sent_query: str | None = None,
        account: str | None = None,
    ) -> httpx.Response:
        """Send a signed request covering ``query``, sent with ``sent_query`` where
        a test alters it after signing, else with ``query`` itself, carrying the
        account certificate ``account`` where one is given."""

        payload = raw_body if raw_body is not None else (b"" if body is None else json.dumps(body).encode())
        now = injected_time.now()
        headers = sign_market_request(
            signer=signer or self.signer,
            request=MarketRequest(
                method=method,
                operation=operation,
                resource=resource,
                request_id=request_id,
                role=role,
                origin=now if origin is None else origin,
            ),
            body=payload,
            created=now if created is None else created,
            query=query,
            audience=audience or self.authority,
            account=account,
        ).headers
        target = path + (query if sent_query is None else sent_query)
        return await self.client.request(method, target, content=payload, headers=headers)

    async def send_public(
        self, method: str, path: str, *, operation: str = DESCRIPTOR_OPERATION, extra: dict[str, str] | None = None
    ) -> tuple[httpx.Response, RequestBinding]:
        """Send a public operation's request, with any ``extra`` header, and answer
        the binding its signed answer verifies against."""

        public = build_public_request(method=method, operation=operation)
        response = await self.client.request(method, path, headers={**public.headers, **(extra or {})})
        return response, public.binding

    def verified_binding(self, response: httpx.Response, binding: RequestBinding) -> bool:
        return verify_market_response(
            status=response.status_code,
            headers=response.headers,
            body=response.content,
            request=binding,
            expected_principals=self.authority,
            now=injected_time.now(),
            max_skew=SKEW,
        ).verified

    def verified(
        self, response: httpx.Response, *, method: str, operation: str, resource: str | None = None,
        request_id: str = "request-1",
    ) -> bool:
        return verify_market_response(
            status=response.status_code,
            headers=response.headers,
            body=response.content,
            request=RequestBinding(method=method, operation=operation, resource=resource, request_id=request_id),
            expected_principals=self.authority,
            now=injected_time.now(),
            max_skew=SKEW,
        ).verified


def replay_store(toy: Toy, store_kind: str, *, busy_timeout: float) -> Any:
    """The kit's replay store of ``store_kind`` over the toy's database."""

    if store_kind == "sqlite3":
        return sqlite_replay_store(lambda: sqlite3.connect(toy.database, timeout=busy_timeout))
    engine = create_engine(f"sqlite:///{toy.database}", connect_args={"timeout": busy_timeout})
    toy.engines.append(engine)
    return sqlalchemy_replay_store(engine)


def make_core(
    toy: Toy,
    *,
    caller: Signer,
    authority: Signer,
    outcomes: list[SignedOutcome] | None = None,
    sleep: Any = asyncio.sleep,
    wrap_store: Any = lambda store: store,
    store_kind: str = "sqlite3",
    busy_timeout: float = 5.0,
    trust: Callable[[str], Trust] | None = None,
    on_signed_outcome: Callable[[SignedOutcome], None] | None = None,
    account_issuers: Sequence[AccountIssuer] | Callable[[], Sequence[AccountIssuer]] = (),
) -> AdmissionCore:
    trusted = {
        "seller": TrustedIdentitySet(identities=(caller.identity,)),
        "admin": TrustedIdentitySet(identities=(caller.identity,)),
    }
    return AdmissionCore(
        signer=lambda: authority,
        trust=trust or (lambda role: trusted[role]),
        store=wrap_store(replay_store(toy, store_kind, busy_timeout=busy_timeout)),
        settings=AuthenticatedRequestsSettings(recorded_outcome_retention_seconds=RETENTION),
        max_skew_seconds=SKEW,
        lease_seconds=LEASE,
        time_setting_operation="time_set",
        sleep=sleep,
        on_signed_outcome=on_signed_outcome or (outcomes.append if outcomes is not None else None),
        account_issuers=account_issuers,
    )


def authority_signer() -> Ed25519Signer:
    return Ed25519Signer(AUTHORITY_SEED)


def advance(seconds: int) -> None:
    source = injected_time.installed()
    assert isinstance(source, injected_time.InjectedTime)
    source.set(source.now() + seconds)


@dataclass
class World:
    """The toy authority, and how a test talks to it."""

    toy: Toy
    core: AdmissionCore
    app: Any
    caller_signer: Signer
    authority: Signer
    outcomes: list[SignedOutcome] = field(default_factory=list)

    def run(self, scenario: Callable[[Caller], Awaitable[None]]) -> None:
        async def main() -> None:
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://authority.test") as client:
                await scenario(
                    Caller(
                        client=client,
                        signer=self.caller_signer,
                        authority=TrustedIdentitySet(identities=(self.authority.identity,)),
                    )
                )

        try:
            asyncio.run(main())
        finally:
            for engine in self.toy.engines:
                engine.dispose()


def make_world(
    tmp_path: Path,
    caller_signer: Signer,
    *,
    authority: Signer | None = None,
    sleep: Any = asyncio.sleep,
    wrap_store: Callable[[Any], Any] = lambda store: store,
    store_kind: str = "sqlite3",
    busy_timeout: float = 5.0,
    trust: Callable[[str], Trust] | None = None,
    on_signed_outcome: Callable[[SignedOutcome], None] | None = None,
    account_issuers: Sequence[AccountIssuer] | Callable[[], Sequence[AccountIssuer]] = (),
) -> World:
    """The toy over a replay store of ``store_kind``; a test meeting a held write lock
    passes ``busy_timeout=0``."""

    toy = Toy(migrated_database(tmp_path / "toy.sqlite3"))
    signer = authority or authority_signer()
    outcomes: list[SignedOutcome] = []
    core = make_core(
        toy, caller=caller_signer, authority=signer, outcomes=outcomes, sleep=sleep, wrap_store=wrap_store,
        store_kind=store_kind, busy_timeout=busy_timeout, trust=trust, on_signed_outcome=on_signed_outcome,
        account_issuers=account_issuers,
    )
    return World(toy=toy, core=core, app=build_app(toy, core), caller_signer=caller_signer, authority=signer, outcomes=outcomes)
