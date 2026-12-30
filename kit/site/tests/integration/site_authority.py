"""A site authority composed as a hosting service composes it, over real storage.

The site's handlers over a real ledger, served from a small specification through
``kit/authenticated-requests``' admission core with
:meth:`market_site.identity.SiteIdentity.trust` as its trust. The ledger is a SQLite file
its chain built from the site's own baseline and migrations; the replay store is another
SQLite file, built by a chain composing the admission core's replay-table migration. A test
calls the authority through :class:`SiteCaller`, and signs a raw request only for a
rejection path or a hosting service's own route.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import injected_time
from market_authenticated_requests import (
    SQLITE_REPLAY_TABLE_MIGRATION,
    AdmissionCore,
    sqlite_replay_store,
)
from market_identity import (
    Ed25519Signer,
    MarketRequest,
    RequestBinding,
    Signer,
    TrustedIdentitySet,
    sign_market_request,
    verify_market_response,
)
from market_schema_migrations import Chain, Floor, SqliteMigrationConnection, migrate
from market_schema_migrations.sqlalchemy_adapter import SqlAlchemyMigrationConnection
from market_signed_http import SigningTransport, request_identity
from market_site.fixtures.application import site_application, site_document
from market_site.identity import SiteIdentity
from market_site.ledger import CapacityLedgerService
from market_site.migrations import BASELINE as SITE_BASELINE
from market_site.migrations import MIGRATIONS as SITE_MIGRATIONS
from pool_facts_double import PoolFactsDouble
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

BASE_URL = "http://site.test"
MAX_SKEW = 300

# Well-known deterministic development keys, never for a public network: each
# seed is a run of consecutive byte values.
AUTHORITY = Ed25519Signer(bytes(range(0, 32)))
SELLER = Ed25519Signer(bytes(range(1, 33)))
OPERATOR = Ed25519Signer(bytes(range(2, 34)))
GATED = Ed25519Signer(bytes(range(3, 35)))
IMPOSTOR = Ed25519Signer(bytes(range(4, 36)))

AUTHORITY_TRUST = TrustedIdentitySet(identities=(AUTHORITY.identity,))

#: The callers the authority trusts, by role: the storefront selling its inventory
#: as `seller`, the operator as `admin`, and a component holding a role no capacity
#: route admits.
TRUSTED_PRINCIPALS: Mapping[str, list[str]] = {
    "seller": [SELLER.identity.identifier],
    "admin": [OPERATOR.identity.identifier],
    "service": [GATED.identity.identifier],
}

POOL_ID = "pool-a"
HOST_ID = "host-a"

#: A claim the seeded pool can place.
CLAIM: Mapping[str, Any] = {"units": 1, "offering_mode": "vm"}


def migrated_replay_database(path: Path) -> Path:
    """A replay database built by a chain composing the core's replay-table
    migration."""

    chain = Chain(
        service="the site authority's replay store",
        command="site-replay-migrate",
        baselines=(SQLITE_REPLAY_TABLE_MIGRATION,),
        floor=Floor("0.0.0"),
    )
    connection = sqlite3.connect(path)
    try:
        migrate(chain, SqliteMigrationConnection(connection))
    finally:
        connection.close()
    return path


def migrated_ledger(path: Path) -> CapacityLedgerService:
    """A ledger over a database its chain built from the site's baseline and
    later migrations, reading one pool that places virtual machines.

    The pool is the composition's: the site reads Resource Pool facts through
    its port, which the test's double answers.
    """

    chain = Chain(
        service="the site authority's ledger",
        command="site-ledger-migrate",
        baselines=(SITE_BASELINE,),
        migrations=SITE_MIGRATIONS,
        floor=Floor("0.0.0"),
    )
    engine = create_engine(f"sqlite:///{path}", poolclass=NullPool)
    with engine.connect() as connection:
        migrate(chain, SqlAlchemyMigrationConnection(connection))
    return open_ledger(path)


def open_ledger(path: Path) -> CapacityLedgerService:
    """A ledger over a database already built, as a process starting over it
    opens it, reading the one pool that places virtual machines."""

    pools = PoolFactsDouble()
    pools.declare(POOL_ID, ("vm",))
    return CapacityLedgerService(
        sessionmaker(bind=create_engine(f"sqlite:///{path}", poolclass=NullPool)),
        pool_facts=pools,
    )


def site_identity(trusted_principals: Mapping[str, Iterable[str]] = TRUSTED_PRINCIPALS) -> SiteIdentity:
    return SiteIdentity(
        credential=bytes(range(0, 32)),
        trusted_principals={role: list(entries) for role, entries in trusted_principals.items()},
        expected_principal=AUTHORITY.identity,
    )


def admission_core(
    replay_database: Path,
    identity: SiteIdentity,
    *,
    time_setting_operation: str | None = None,
) -> AdmissionCore:
    """The core over the replay database, signing as the site and trusting whom
    its identity configures."""

    return AdmissionCore(
        signer=identity.require_signer,
        trust=identity.trust,
        store=sqlite_replay_store(lambda: sqlite3.connect(replay_database)),
        max_skew_seconds=MAX_SKEW,
        time_setting_operation=time_setting_operation,
    )


class SiteCaller:
    """Calls the site's operations by the names its specification gives them, through the
    transport a service's generated client signs and verifies with.

    A site has no client of its own: each hosting service's client is generated from that
    service's specification.
    """

    def __init__(self, transport: httpx.AsyncBaseTransport, *, signer: Signer, role: str) -> None:
        document = site_document()
        self._operations = {
            operation["operationId"]: (method.upper(), path)
            for path, methods in document["paths"].items()
            for method, operation in methods.items()
        }
        self._transport = SigningTransport(
            transport,
            document=document,
            base_url=BASE_URL,
            signer=signer,
            role=role,
            trusted=AUTHORITY_TRUST,
        )

    async def call(self, operation_id: str, *, request_id: str | None = None, **values: Any) -> Any:
        """The verified answer to one operation. ``values`` fill the operation's path; the
        others are a read's query, or the body of any other request."""

        method, template = self._operations[operation_id]
        in_path = {name: value for name, value in values.items() if f"{{{name}}}" in template}
        others = {name: value for name, value in values.items() if name not in in_path}
        async with httpx.AsyncClient(transport=self._transport, base_url=BASE_URL) as http:
            answer = await http.request(
                method,
                template.format(**in_path),
                headers=request_identity(request_id=request_id),
                **({"params": others} if method == "GET" else {"json": others}),
            )
        return answer.json()


@dataclass
class SiteAuthority:
    """One running authority: its ledger, its replay database, and its application."""

    ledger: CapacityLedgerService
    replay_database: Path
    app: Any

    def transport(self) -> httpx.AsyncBaseTransport:
        return httpx.ASGITransport(app=self.app)

    def caller(
        self,
        *,
        signer: Signer = SELLER,
        role: str = "seller",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> SiteCaller:
        return SiteCaller(transport or self.transport(), signer=signer, role=role)


def start_authority(
    ledger: CapacityLedgerService,
    replay_database: Path,
    *,
    identity: SiteIdentity | None = None,
    get_ledger: Callable[[], CapacityLedgerService] | None = None,
    **options: Any,
) -> SiteAuthority:
    """A fresh core and application over existing databases, as a process
    starting over them builds. ``options`` are ``capacity_handlers``'."""

    core = admission_core(replay_database, identity or site_identity())
    return SiteAuthority(
        ledger=ledger,
        replay_database=replay_database,
        app=site_application(get_ledger or (lambda: ledger), core, **options),
    )


async def declare(caller: SiteCaller, total_units: int, *, request_id: str | None = None) -> Any:
    """Declares the one host the tests place on, with ``total_units`` of capacity."""

    return await caller.call(
        "register_resource",
        resource_id=HOST_ID,
        pool_id=POOL_ID,
        total_units=total_units,
        host_id=HOST_ID,
        request_id=request_id,
    )


async def send_signed(
    app: Any,
    method: str,
    path: str,
    *,
    operation: str,
    request_id: str,
    resource: str | None = None,
    body: Any = None,
    role: str = "seller",
    signer: Signer = SELLER,
    created: int | None = None,
) -> httpx.Response:
    """A request signed under the version 3 profile, for a rejection path or a hosting
    service's own route. ``created`` stands for both the signature's creation and the
    request's origin."""

    payload = b"" if body is None else json.dumps(body).encode()
    instant = injected_time.now() if created is None else created
    headers = dict(
        sign_market_request(
            signer=signer,
            request=MarketRequest(
                method=method,
                operation=operation,
                resource=resource,
                request_id=request_id,
                role=role,
                origin=instant,
            ),
            body=payload,
            created=instant,
            audience=AUTHORITY_TRUST,
        ).headers
    )
    if payload:
        headers["Content-Type"] = "application/json"
    return await send_raw(app, method, path, headers=headers, content=payload)


async def send_raw(
    app: Any, method: str, path: str, *, headers: Mapping[str, str], content: bytes = b""
) -> httpx.Response:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE_URL) as http:
        return await http.request(method, path, headers=dict(headers), content=content)


def signed_by_authority(
    response: httpx.Response,
    *,
    method: str,
    operation: str,
    request_id: str,
    resource: str | None = None,
) -> bool:
    """Whether the answer verifies as the authority's, over the request identity
    named."""

    return verify_market_response(
        status=response.status_code,
        headers=response.headers,
        body=response.content,
        request=RequestBinding(method=method, operation=operation, resource=resource, request_id=request_id),
        expected_principals=AUTHORITY_TRUST,
        now=injected_time.now(),
        max_skew=MAX_SKEW,
    ).verified
