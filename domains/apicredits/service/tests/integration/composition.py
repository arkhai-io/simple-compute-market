"""The credits service composed as it starts, and the callers that talk to it.

The service's configuration, identity and admission core resolve at import, so
an unreadable credential or a refused setting fails while an operator is
watching. A test therefore states its environment before the first import, and
the modules are imported fresh for each composition; a second composition over
the same directory is the service restarted over the same database.

The callers use the service's generated client, signing as the storefront
(seller), the gated application (service) or the operator (admin). A call given an
earlier request's ID and origin (:func:`repeating`) is its exact retry. Every answer
is held to the service's specification (:func:`served`). A client reaches the service
through :class:`ServiceTransport`, which follows it across a restart, so one client's
retry reaches the restarted service. Raw requests, signed by the profile over the exact
bytes they carry, are for rejection paths alone (:func:`send_signed`).

Keys and principals are deterministic development fixtures, never used on a
public network.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import sqlite3
import sys
from base64 import urlsafe_b64encode
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import injected_time
import pytest
from apicredits_service_client import CreditsServiceClient, request_identity, signed_client
from arkhai_apicredits.settlement.credits_client import CreditIssuanceRequest, CreditKeyTarget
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
from market_signed_http.fixtures.answer_check import AnswerCheck, rejection_test

from apicredits_service.db.database import create_db_engine, migrate_database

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
#: import, or reads one that does, each imported fresh for a composition.
MODULES = (
    "apicredits_service.main",
    "apicredits_service.admission",
    "apicredits_service.identity",
    "apicredits_service.config",
    "apicredits_service.container",
    "apicredits_service.controllers.keys_controller",
)

BASE_URL = "http://credits-service"

#: The service's specification.
DOCUMENT = json.loads(resources.files("apicredits_service").joinpath("openapi.json").read_bytes())


def served(app: Any) -> AnswerCheck:
    """The transport to an application in this process, holding each answer to the
    specification."""

    return AnswerCheck(httpx.ASGITransport(app=app), DOCUMENT)


def forget_modules() -> None:
    for name in MODULES:
        if sys.modules.pop(name, None) is not None:
            # `from package import module` answers the package's attribute before it
            # imports anything.
            package, _, module = name.rpartition(".")
            vars(sys.modules[package]).pop(module, None)


def _roles() -> str:
    return json.dumps(
        {
            "seller": [STOREFRONT_SIGNER.identity.identifier],
            "service": [GATED_SIGNER.identity.identifier],
            "admin": [OPERATOR_SIGNER.identity.identifier],
        }
    )


def configure(
    directory: Path, monkeypatch: pytest.MonkeyPatch, *, with_credential: bool, with_principals: bool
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
    if with_credential:
        monkeypatch.setenv("APICREDITS_SITE_SIGNING_KEY_FILE", str(seed_file))
    else:
        monkeypatch.delenv("APICREDITS_SITE_SIGNING_KEY_FILE", raising=False)
    if with_principals:
        monkeypatch.setenv("APICREDITS_TRUSTED_PRINCIPALS", "@json " + _roles())
    else:
        monkeypatch.delenv("APICREDITS_TRUSTED_PRINCIPALS", raising=False)
    return database


def compose(
    directory: Path, monkeypatch: pytest.MonkeyPatch, *, with_credential: bool = True, with_principals: bool = True
) -> ModuleType:
    """The service composed fresh from the environment, over its database in
    ``directory``, migrated as its migration command migrates it. It has an identity
    given both a credential and the principals it trusts."""

    database = configure(directory, monkeypatch, with_credential=with_credential, with_principals=with_principals)
    forget_modules()
    main = importlib.import_module("apicredits_service.main")
    engine = create_db_engine(f"sqlite:///{database}", is_sqlite=True)
    migrate_database(engine)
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
        return await served(self._service.app).handle_async_request(request)


# ---------------------------------------------------------------------------
# The callers
# ---------------------------------------------------------------------------


def client_of(
    app: Any, signer: Signer, role: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> CreditsServiceClient:
    return signed_client(
        BASE_URL, transport=transport or served(app), signer=signer, role=role, trusted=AUTHORITY
    )


def seller_client(app: Any, *, transport: httpx.AsyncBaseTransport | None = None) -> CreditsServiceClient:
    """The storefront, which issues credits and holds quota."""

    return client_of(app, STOREFRONT_SIGNER, "seller", transport=transport)


def gated_client(app: Any) -> CreditsServiceClient:
    """The gated application, which verifies and spends."""

    return client_of(app, GATED_SIGNER, "service")


def operator_client(app: Any) -> CreditsServiceClient:
    return client_of(app, OPERATOR_SIGNER, "admin")


def repeating(request_id: str, origin: int = START) -> dict[str, Any]:
    """The keyword arguments of a call that is one request, sent once or again, first
    signed at ``origin``."""

    return {"_headers": request_identity(request_id=request_id, origin=origin)}


async def seed_quota(app: Any, resource_id: str = "svc-quota", units: int = 1000) -> Any:
    """Declare the quota an issuance draws on, as the storefront does:
    credits are backed by declared capacity, never minted on demand."""

    return await seller_client(app).register_resource(
        resource_id,
        {
            "total_units": units,
            "resource_type": "api.credits",
            "attributes": {"service": "weather-api"},
            "pool_id": "default",
        },
    )


def credit_request(
    negotiation_id: str,
    quantity: int,
    *,
    owner: str = BUYER,
    existing_key: str | None = None,
    resource_id: str = "svc-quota",
) -> dict[str, Any]:
    """An issuance, as the storefront builds it, for an eip191 buyer: of a new key, or a
    top-up of an existing one."""

    key = CreditKeyTarget(mode="existing", key_id=existing_key) if existing_key else CreditKeyTarget(mode="new")
    return CreditIssuanceRequest.create(
        negotiation_id=negotiation_id,
        owner=Identity(scheme="eip191", identifier=owner),
        service="weather-api",
        resource_id=resource_id,
        quantity=quantity,
        key=key,
    ).model_dump(mode="json")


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
    rejected: tuple[int, str | None] | None = None,
) -> Answer:
    """A request no typed client sends, signed now by the profile over the
    exact bytes it carries, for a rejection path; ``origin`` is a reused
    request ID's first signing instant, and ``rejected`` the status and code of a
    refusal the specification does not declare of an operation."""

    now = injected_time.now()
    request = MarketRequest(
        method=method, role=role, operation=operation, resource=resource, request_id=request_id,
        origin=now if origin is None else origin,
    )
    signed = sign_market_request(signer=signer, request=request, body=body, created=now, audience=AUTHORITY)
    headers = dict(signed.headers)
    if body:
        headers["Content-Type"] = "application/json"
    async with httpx.AsyncClient(transport=served(app), base_url=BASE_URL) as raw:
        response = await raw.request(method, path, content=body or None, headers=headers,
                                     extensions=rejection_test(*rejected) if rejected else None)
    return Answer(response=response, binding=request.binding)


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
