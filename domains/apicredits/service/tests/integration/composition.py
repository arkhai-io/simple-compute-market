"""The credits service composed as it starts, and the callers that talk to it.

The service's configuration, identity and admission core resolve at import, so
an unreadable credential or a refused setting fails while an operator is
watching. A test therefore states its environment before the first import, and
the modules are imported fresh for each composition; a second composition over
the same directory is the service restarted over the same database.

The callers are the canonical clients: the family's `AuthorityClient`, the
storefront's (seller, or the operator's admin), the gate's `TokensClient`
(service), and `kit/site-client`'s capacity clients. Each takes a request ID, and
a call under one it already signed is the exact retry, signed again with that
request's origin. A client reaches the service through :class:`ServiceTransport`,
which follows it across a restart, so one client's retry reaches the restarted
service. Raw requests, signed by the profile over the exact bytes they carry, are
for rejection paths alone (:func:`send_signed`).

Keys and principals are deterministic development fixtures, never used on a
public network.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import sqlite3
import sys
from base64 import b64decode, b64encode, urlsafe_b64encode
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import injected_time
import pytest
from arkhai_api.issuance import IssuanceRequest, KeyDisposition, issuance_request
from arkhai_api_authority import create_db_engine, migrate_database
from arkhai_api_client import AuthorityClient
from arkhai_api_gate.client import TokensClient
from arkhai_api_gate.signing import AuthoritySigning, build_trusted_authorities
from injected_time import InjectedTime
from market_authenticated_requests import REPLAY_TABLE
from market_identity import (
    Ed25519Signer,
    Identity,
    MarketRequest,
    RequestBinding,
    Signer,
    TrustedIdentitySet,
    sign_market_request,
    verify_market_response,
)
from market_site_client.client import SiteCapacityAdminClient, SiteCapacityClient

from apicredits_service.migrate import CHAIN

AUTHORITY_SEED = b"credits-authority-seed-32-byte!!"
AUTHORITY_SIGNER = Ed25519Signer(AUTHORITY_SEED)
STOREFRONT_SIGNER = Ed25519Signer(b"credits-storefront-seed-32-byte!")
GATED_SIGNER = Ed25519Signer(b"credits-gatedapp-seed-32-bytes!!")
OPERATOR_SIGNER = Ed25519Signer(b"credits-operator-seed-32-bytes!!")
IMPOSTOR_SIGNER = Ed25519Signer(b"credits-impostor-seed-32-bytes!!")
AUTHORITY = TrustedIdentitySet(identities=(AUTHORITY_SIGNER.identity,))

#: The instant a composition's injected source starts at.
START = 1_800_000_000
#: The service's configured signing skew.
SKEW = 300

BUYER = "0xabcdef0000000000000000000000000000000001"
STRANGER = "0x9999000000000000000000000000000000000003"

#: Every module that resolves configuration, identity or the admission core at
#: import, each imported fresh for a composition.
MODULES = (
    "apicredits_service.main",
    "apicredits_service.admission",
    "apicredits_service.identity",
    "apicredits_service.config",
    "apicredits_service.container",
)

BASE_URL = "http://credits-service"


def forget_modules() -> None:
    for name in MODULES:
        sys.modules.pop(name, None)


#: The roles the service trusts, each by its one principal.
ROLES = {
    "seller": [STOREFRONT_SIGNER.identity.identifier],
    "service": [GATED_SIGNER.identity.identifier],
    "admin": [OPERATOR_SIGNER.identity.identifier],
}


def configure(
    directory: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    with_identity: bool,
    roles: dict[str, list[str]] = ROLES,
) -> Path:
    """State the service's environment for a composition in ``directory``, and
    answer its database file."""

    seed_file = directory / "site.ed25519"
    # Unpadded with a trailing newline, and left world-readable: that is how a
    # committed dev identity arrives as a read-only bind mount.
    seed_file.write_bytes(urlsafe_b64encode(AUTHORITY_SEED).rstrip(b"=") + b"\n")
    seed_file.chmod(0o644)
    database = directory / "credits.db"
    monkeypatch.setenv("CONFIG_DIRECTORY", str(directory))
    monkeypatch.setenv("APICREDITS_DATABASE_URL", f"sqlite:///{database}")
    if with_identity:
        monkeypatch.setenv("APICREDITS_SITE_SIGNING_KEY_FILE", str(seed_file))
        monkeypatch.setenv("APICREDITS_TRUSTED_PRINCIPALS", "@json " + json.dumps(roles))
    else:
        monkeypatch.delenv("APICREDITS_SITE_SIGNING_KEY_FILE", raising=False)
        monkeypatch.delenv("APICREDITS_TRUSTED_PRINCIPALS", raising=False)
    return database


def compose(
    directory: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    with_identity: bool = True,
    roles: dict[str, list[str]] = ROLES,
) -> ModuleType:
    """The service composed fresh from the environment, over its database in
    ``directory``, migrated as its migration command migrates it."""

    database = configure(directory, monkeypatch, with_identity=with_identity, roles=roles)
    forget_modules()
    main = importlib.import_module("apicredits_service.main")
    engine = create_db_engine(f"sqlite:///{database}", is_sqlite=True)
    migrate_database(engine, CHAIN)
    engine.dispose()
    # `main` imports the container under an alias, so the module is reached
    # directly rather than through it. The lifespan, which an ASGI transport
    # does not run, would initialise it.
    importlib.import_module("apicredits_service.container").init()
    return main


@dataclass
class Service:
    """The service under injected time: composed by :meth:`start`, and started
    again over the same database by a further call, as after a restart. The
    composition installs the source its configuration names, so the test's own
    source is installed again after each."""

    directory: Path
    monkeypatch: pytest.MonkeyPatch
    time: InjectedTime = field(default_factory=lambda: InjectedTime(START))
    main: ModuleType | None = None

    def start(self) -> ModuleType:
        self.main = compose(self.directory, self.monkeypatch)
        injected_time.install(self.time)
        return self.main

    @property
    def app(self) -> Any:
        assert self.main is not None
        return self.main.app

    @property
    def container(self) -> ModuleType:
        return importlib.import_module("apicredits_service.container")

    @property
    def identity(self) -> ModuleType:
        return importlib.import_module("apicredits_service.identity")

    @property
    def database(self) -> Path:
        return self.directory / "credits.db"

    def advance(self, seconds: int) -> None:
        self.time.set(self.time.now() + seconds)

    def rows(self, query: str, *args: Any) -> list[tuple[Any, ...]]:
        with sqlite3.connect(self.database) as connection:
            return [tuple(row) for row in connection.execute(query, args)]

    def replay_rows(self) -> list[tuple[Any, ...]]:
        return self.rows(f"SELECT * FROM {REPLAY_TABLE} ORDER BY request_id")


class ServiceTransport(httpx.AsyncBaseTransport):
    """The transport to whichever application the service now runs, so a
    client built before a restart reaches the service after it."""

    def __init__(self, service: Service) -> None:
        self._service = service

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await httpx.ASGITransport(app=self._service.app).handle_async_request(request)


# ---------------------------------------------------------------------------
# The canonical clients
# ---------------------------------------------------------------------------


def seller_client(
    app: Any,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    signer: Signer = STOREFRONT_SIGNER,
    role: str = "seller",
    result_versions: tuple[int, ...] | None = None,
) -> AuthorityClient:
    # Read after the composition, which imports the configuration module afresh.
    label = importlib.import_module("apicredits_service.config").ISSUANCE_LABEL
    return AuthorityClient(
        BASE_URL,
        label=label,
        transport=transport or httpx.ASGITransport(app=app),
        signer=signer,
        expected_authorities=AUTHORITY,
        caller_role=role,
        result_versions=result_versions,
    )


def gated_client(app: Any, *, transport: httpx.AsyncBaseTransport | None = None) -> TokensClient:
    return TokensClient(
        service_url=BASE_URL,
        http=httpx.AsyncClient(transport=transport or httpx.ASGITransport(app=app), base_url=BASE_URL),
        signing=AuthoritySigning(
            signer=GATED_SIGNER,
            expected_authorities=build_trusted_authorities(
                [{"scheme": AUTHORITY_SIGNER.identity.scheme.value, "identifier": AUTHORITY_SIGNER.identity.identifier}]
            ),
            authority_label="credits-service",
        ),
    )


def capacity_client(app: Any, *, admin: bool = True) -> SiteCapacityAdminClient | SiteCapacityClient:
    """The operator's capacity administration client, or the seller's reader:
    only the operator declares capacity."""

    if admin:
        return SiteCapacityAdminClient(
            BASE_URL,
            signer=OPERATOR_SIGNER,
            expected_authorities=AUTHORITY,
            transport=httpx.ASGITransport(app=app),
            caller_role="admin",
        )
    return SiteCapacityClient(
        BASE_URL,
        signer=STOREFRONT_SIGNER,
        expected_authorities=AUTHORITY,
        transport=httpx.ASGITransport(app=app),
    )


async def seed_quota(app: Any, resource_id: str = "svc-quota", units: int = 1000) -> Any:
    """Declare the quota an issuance draws on, through the capacity client:
    credits are backed by declared capacity, never minted on demand."""

    return await capacity_client(app).register_resource(
        resource_id,
        total_units=units,
        resource_type="api.credits",
        attributes={"service": "weather-api"},
        pool_id="default",
    )


def credit_request(
    negotiation_id: str,
    quantity: int,
    *,
    owner: str = BUYER,
    existing_key: str | None = None,
    resource_id: str = "svc-quota",
    service: str = "weather-api",
) -> IssuanceRequest:
    """An issuance for an eip191 buyer, of a new key or a top-up of an existing one."""

    key = KeyDisposition(mode="existing", key_id=existing_key) if existing_key else KeyDisposition(mode="new")
    return issuance_request(
        importlib.import_module("apicredits_service.config").ISSUANCE_LABEL,
        negotiation_id=negotiation_id,
        owner=Identity(scheme="eip191", identifier=owner),
        service=service,
        resource_id=resource_id,
        quantity=quantity,
        key=key,
    )


@dataclass(frozen=True)
class Answer:
    """A raw request's signed answer, and the binding it is signed over."""

    response: httpx.Response
    binding: RequestBinding

    @property
    def status(self) -> int:
        return self.response.status_code

    @property
    def signed(self) -> bool:
        return signed_by_authority(self.response, self.binding)


def signed_by_authority(response: httpx.Response, binding: RequestBinding) -> bool:
    return verify_market_response(
        status=response.status_code,
        headers=response.headers,
        body=response.content,
        request=binding,
        expected_principals=AUTHORITY,
        now=injected_time.now(),
        max_skew=SKEW,
    ).verified


async def send_signed(
    app: Any,
    *,
    method: str,
    path: str,
    operation: str,
    resource: str | None,
    signer: Signer,
    role: str,
    body: bytes = b"",
    request_id: str = "raw-request",
    origin: int | None = None,
    forged: bool = False,
) -> Answer:
    """A request no typed client sends, signed now by the profile over the
    exact bytes it carries, for a rejection path; ``origin`` is a reused
    request ID's first signing instant, and a ``forged`` request's proof has
    one byte changed."""

    now = injected_time.now()
    request = MarketRequest(
        method=method, role=role, operation=operation, resource=resource, request_id=request_id,
        origin=now if origin is None else origin,
    )
    signed = sign_market_request(signer=signer, request=request, body=body, created=now, audience=AUTHORITY)
    headers = dict(signed.headers)
    if forged:
        headers["Signature"] = _forged_proof(headers["Signature"])
    if body:
        headers["Content-Type"] = "application/json"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE_URL) as raw:
        response = await raw.request(method, path, content=body or None, headers=headers)
    return Answer(response=response, binding=request.binding)


def _forged_proof(signature: str) -> str:
    label, _, value = signature.partition("=:")
    proof = bytearray(b64decode(value.rstrip(":")))
    proof[0] ^= 0xFF
    return f"{label}=:{b64encode(bytes(proof)).decode()}:"


# ---------------------------------------------------------------------------
# A sleep the test steps
# ---------------------------------------------------------------------------

#: How long a stepped wait may take to arrive before the test fails.
STEP_BOUND = 5


class SteppedSleep:
    """A sleep whose every wait ends only when the test steps it, for the
    admission core's lease renewal."""

    def __init__(self) -> None:
        self.asked: list[float] = []
        self._waits: asyncio.Queue[asyncio.Future[None]] = asyncio.Queue()
        self._pending: asyncio.Future[None] | None = None

    async def __call__(self, seconds: float) -> None:
        self.asked.append(seconds)
        waiting: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waits.put_nowait(waiting)
        await waiting

    async def step(self) -> None:
        """End the renewal's wait, and return once it waits again."""

        if self._pending is None:
            self._pending = await asyncio.wait_for(self._waits.get(), STEP_BOUND)
        self._pending.set_result(None)
        self._pending = await asyncio.wait_for(self._waits.get(), STEP_BOUND)
