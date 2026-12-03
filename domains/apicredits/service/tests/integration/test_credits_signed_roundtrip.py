"""Both credits clients' signed calls are admitted by the service's route table.

Parity between the clients' operation tables and the service's is necessary but
not sufficient: a request must also carry the role its route admits, state the
resource the route binds or none for an operation with no target, digest the
bytes it sends, and cover the query it sends. Each of those fails as a refusal
a table comparison cannot see.

So this drives the real `TokensClient` and `AuthorityClient` over an ASGI
transport against the admission core in its middleware form, over the
authority's adapted route contracts, a replay store on a temporary SQLite database, and
the committed development identities, so a rotation that forgot the trust
entries fails here too. Only the handler bodies are stand-ins.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import injected_time
import pytest
from arkhai_api_authority import site_route_contracts
from arkhai_api_client import AuthorityClient
from arkhai_api_gate.client import TokensClient
from arkhai_api_gate.signing import AuthoritySigning, build_signer, build_trusted_authorities
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from injected_time import InjectedTime
from market_authenticated_requests import (
    AdmissionCore,
    Unauthenticated,
    install,
    replay_table_statements,
    sqlite_replay_store,
)
from market_identity import Identity, Signer, TrustedIdentitySet, create_signer
from market_site.auth import SiteRouteTable

from apicredits_service.config import ISSUANCE_LABEL

#: The monorepo root, five levels up from this file, for the committed dev
#: identities.
_REPO = Path(__file__).resolve().parents[5]
_IDENTITIES = _REPO / "dev-env/identities"
_START = 1_800_000_000


def _seed(name: str) -> str:
    return (_IDENTITIES / f"{name}.ed25519").read_text(encoding="utf-8").strip()


@pytest.fixture(autouse=True)
def held_time() -> Iterator[InjectedTime]:
    before = injected_time.installed()
    source = injected_time.install(InjectedTime(_START))
    yield source
    injected_time.install(before)


@pytest.fixture(scope="module")
def signers() -> dict[str, Signer]:
    return {
        "authority": create_signer("ed25519", _seed("api-credits-service")),
        "gated_app": create_signer("ed25519", _seed("api-credits-gated-app")),
        "seller": create_signer("ed25519", _seed("api-credits-registry")),
    }


def _only(role: str, identity: Identity) -> Callable[[str], TrustedIdentitySet]:
    """Trust admitting exactly one identity in exactly one role."""

    trusted = TrustedIdentitySet(identities=(identity,))
    nobody = TrustedIdentitySet(identities=(Identity(scheme="ed25519", identifier="A" * 43),))
    return lambda requested: trusted if requested == role else nobody


def _authority(app: FastAPI, database: Path, authority: Signer, trust: Callable[[str], TrustedIdentitySet]):
    with sqlite3.connect(database) as connection:
        for statement in replay_table_statements("sqlite"):
            connection.execute(statement)
    core = AdmissionCore(
        signer=lambda: authority,
        trust=trust,
        store=sqlite_replay_store(lambda: sqlite3.connect(database)),
    )
    return install(app, core, routes=SiteRouteTable(site_route_contracts()), unauthenticated=Unauthenticated.of())


def _gated_stand_in() -> FastAPI:
    app = FastAPI()
    seen: list[dict] = []
    app.state.seen = seen

    @app.post("/api/v1/keys/{key_id}/verify")
    async def verify(key_id: str) -> dict:
        return {"valid": True, "status": "active", "balance": 41}

    @app.post("/api/v1/keys/{key_id}/consume")
    async def consume(key_id: str, request: Request) -> dict:
        seen.append(await request.json())
        return {"ok": True, "balance": 40, "consumed": 1, "duplicate": False}

    @app.post("/api/v1/keys/consume-batch")
    async def consume_batch(request: Request) -> dict:
        body = await request.json()
        seen.append(body)
        return {"results": [{"ok": True, "balance": 39, "consumed": 1} for _ in body.get("items", [])]}

    return app


def _gated_client(app, authority: Signer) -> TokensClient:
    signing = AuthoritySigning(
        signer=build_signer(_seed("api-credits-gated-app")),
        expected_authorities=build_trusted_authorities(
            [{"scheme": "ed25519", "identifier": authority.identity.identifier}]
        ),
        authority_label="credits-service",
    )
    return TokensClient(
        service_url="http://credits-service",
        http=httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://credits-service"),
        signing=signing,
    )


@pytest.fixture
def gated_stand_in() -> FastAPI:
    return _gated_stand_in()


@pytest.fixture
def gated_app_client(gated_stand_in: FastAPI, signers, tmp_path: Path) -> TokensClient:
    authority = signers["authority"]
    app = _authority(gated_stand_in, tmp_path / "replay.db", authority, _only("service", signers["gated_app"].identity))
    return _gated_client(app, authority)


async def test_verify_is_admitted_and_its_answer_verified(gated_app_client: TokensClient) -> None:
    result = await gated_app_client.verify(key_id="key-1", secret="s3cret")

    assert result.valid is True and result.balance == 41


async def test_consume_carries_an_idempotency_key_and_is_admitted(
    gated_app_client: TokensClient, gated_stand_in: FastAPI
) -> None:
    result = await gated_app_client.consume(key_id="key-1", amount=1)

    assert result.ok is True and result.consumed == 1, result
    (sent,) = gated_stand_in.state.seen
    assert sent["amount"] == 1 and sent["idempotency_key"]


async def test_consume_batch_states_no_resource_and_is_admitted(
    gated_app_client: TokensClient, gated_stand_in: FastAPI
) -> None:
    """The one gated route whose operation has no target."""
    results = await gated_app_client.consume_batch(
        [{"key_id": "key-1", "amount": 1}, {"key_id": "key-2", "amount": 1}]
    )

    assert [result.ok for result in results] == [True, True], results
    (sent,) = gated_stand_in.state.seen
    assert all(item["idempotency_key"] for item in sent["items"])


async def test_an_untrusted_gated_app_is_refused(signers, tmp_path: Path) -> None:
    """A signature from an identity outside the trust set does not pass, and
    the refusal is signed, so the client reads it as a denial rather than as an
    unauthenticated answer. Guards the cases above against being vacuous."""
    authority = signers["authority"]
    app = _authority(_gated_stand_in(), tmp_path / "replay.db", authority, _only("service", authority.identity))

    result = await _gated_client(app, authority).verify(key_id="key-1", secret="s3cret")

    assert result.valid is False


@pytest.fixture
def storefront_client(signers, tmp_path: Path) -> AuthorityClient:
    """The storefront's half of the boundary, signing as `seller`."""
    authority = signers["authority"]
    app = FastAPI()

    @app.get("/api/v1/keys")
    async def list_keys(request: Request) -> dict:
        return {"keys": [], "total": 0, "query": dict(request.query_params)}

    @app.get("/api/v1/keys/{key_id}")
    async def get_key(key_id: str) -> dict:
        return {"key_id": key_id, "status": "active", "balance": 7}

    @app.post("/api/v1/keys/{key_id}/revoke")
    async def revoke(key_id: str) -> dict:
        return {"key_id": key_id, "status": "revoked"}

    @app.post("/api/v1/keys/{key_id}/adjust")
    async def adjust(key_id: str, request: Request) -> dict:
        body = await request.json()
        return {"key_id": key_id, "balance": 7 + int(body["delta"])}

    @app.get("/api/v1/issuance/{fulfillment_id}")
    async def get_issuance(fulfillment_id: str) -> JSONResponse:
        return JSONResponse({"error": "not_found"}, status_code=404)

    wrapped = _authority(app, tmp_path / "replay.db", authority, _only("seller", signers["seller"].identity))
    return AuthorityClient(
        "http://credits-service",
        label=ISSUANCE_LABEL,
        transport=httpx.ASGITransport(app=wrapped),
        signer=signers["seller"],
        expected_authorities=TrustedIdentitySet(identities=(authority.identity,)),
    )


async def test_storefront_get_key_is_admitted(storefront_client: AuthorityClient) -> None:
    assert await storefront_client.get_key("key-1") == {"key_id": "key-1", "status": "active", "balance": 7}


async def test_storefront_key_list_covers_its_query(storefront_client: AuthorityClient) -> None:
    """An operation with no target, its query covered by the signature as sent."""
    listed = await storefront_client.list_keys(status="active", owner_id="0xabc")

    assert listed["query"] == {"status": "active", "owner_id": "0xabc"}


async def test_storefront_revoke_is_admitted(storefront_client: AuthorityClient) -> None:
    assert (await storefront_client.revoke_key("key-1"))["status"] == "revoked"


async def test_storefront_adjust_digests_its_body(storefront_client: AuthorityClient) -> None:
    """A body-bearing POST: the bytes digested are the bytes sent."""
    result = await storefront_client.adjust_key_balance("key-1", delta=-3, reason="rollback:test")

    assert result["balance"] == 4


async def test_storefront_issuance_get_refusal_is_signed_and_readable(storefront_client: AuthorityClient) -> None:
    """A signed 404 reads as "no such grant", not as an authentication failure."""
    assert await storefront_client.get_issuance("fulfil-1") is None


async def test_storefront_signing_requires_both_halves() -> None:
    """Signing requests without verifying answers is refused outright: it would
    authenticate the question and accept an unauthenticated answer."""
    signer = create_signer("ed25519", _seed("api-credits-registry"))
    with pytest.raises(ValueError, match="together"):
        AuthorityClient("http://credits-service", label=ISSUANCE_LABEL, signer=signer)
    with pytest.raises(ValueError, match="together"):
        AuthorityClient(
            "http://credits-service",
            label=ISSUANCE_LABEL,
            expected_authorities=TrustedIdentitySet(identities=(signer.identity,)),
        )
