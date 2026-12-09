"""The admission core authenticates the signer's account from a ``Market-Account``
certificate, on every route alike, before it reserves the request.

Library integration: the toy authority's real application, in the middleware and the
dependency form, over a real SQLite database its chain migrated, reached through
httpx's in-process transport with requests signed under the version 3 profile and
certificates from the identity kit's contract fixture. The clock is injected time.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from market_identity import AccountIssuer, AccountView, Ed25519Signer, Eip191Signer, Signer
from market_identity.fixtures.accounts import (
    DEVELOPMENT_ISSUER,
    DEVELOPMENT_SUBJECT,
    ISSUANCE_SECONDS,
    build_account_certificate,
    development_account_issuer,
    development_issuer_key,
)

from market_authenticated_requests import REPLAY_TABLE
from tests.integration.conftest import CALLER_ED25519_SEED, CALLER_EIP191_KEY
from tests.integration.support import START, Caller, World, advance, make_world

# Another caller's key, to which a certificate can be bound: a deterministic
# development key, never for a public network.
OTHER_SEED = bytes(range(4, 36))
PUBLISH = {"method": "POST", "path": "/items", "operation": "item_publish"}


def _world(tmp_path: Path, form: str, signer: Signer, *, trusting: bool = True) -> World:
    issuers = (development_account_issuer(),) if trusting else ()
    return make_world(tmp_path, form, signer, account_issuers=issuers)


@pytest.fixture
def caller_key() -> Ed25519Signer:
    return Ed25519Signer(CALLER_ED25519_SEED)


@pytest.fixture
def world(tmp_path: Path, form: str, caller_key: Ed25519Signer) -> World:
    return _world(tmp_path, form, caller_key)


def _replay_rows(world: World) -> int:
    with closing(sqlite3.connect(world.toy.database)) as connection:
        return int(connection.execute(f"SELECT COUNT(*) FROM {REPLAY_TABLE}").fetchone()[0])


async def _publish(caller: Caller, *, account: str | None, request_id: str = "request-1",
                   origin: int | None = None) -> httpx.Response:
    return await caller.send(
        PUBLISH["method"], PUBLISH["path"], operation=PUBLISH["operation"], body={"item": "a", "value": 1},
        account=account, request_id=request_id, origin=origin,
    )


def test_a_bound_certificate_is_admitted_with_its_account(world: World, caller_key: Ed25519Signer) -> None:
    certificate = build_account_certificate(caller_key.identity, now=START)

    async def scenario(caller: Caller) -> None:
        response = await _publish(caller, account=certificate)

        assert response.status_code == 200
        assert caller.verified(response, method="POST", operation="item_publish")

    world.run(scenario)
    assert world.toy.accounts == [
        AccountView(
            issuer=DEVELOPMENT_ISSUER,
            subject=DEVELOPMENT_SUBJECT,
            principal=caller_key.identity,
            expires_at=START + ISSUANCE_SECONDS,
        )
    ]
    assert world.toy.kept[0].record.account == certificate


def test_a_request_with_no_certificate_is_admitted_with_no_account(world: World) -> None:
    async def scenario(caller: Caller) -> None:
        assert (await _publish(caller, account=None)).status_code == 200

    world.run(scenario)
    assert world.toy.accounts == [None]


REFUSALS = {
    "malformed": lambda key: build_account_certificate(key.identity, now=START, omit=("cnf",)),
    "issuer_not_trusted": lambda key: build_account_certificate(
        key.identity, now=START, claims={"iss": "https://accounts.example.org"}
    ),
    "signature": lambda key: build_account_certificate(
        key.identity, now=START, key=development_issuer_key("development-unlisted")
    ),
    "audience": lambda key: build_account_certificate(key.identity, now=START, claims={"aud": "urn:example:other"}),
    "expired": lambda key: build_account_certificate(key.identity, now=START, issued_at=START - ISSUANCE_SECONDS),
    "lifetime": lambda key: build_account_certificate(key.identity, now=START, expires_at=START + 7200),
    "not_bound": lambda key: build_account_certificate(Ed25519Signer(OTHER_SEED).identity, now=START),
}


@pytest.mark.parametrize("check", list(REFUSALS))
def test_each_failed_check_is_refused_signed_before_any_replay_row(
    world: World, caller_key: Ed25519Signer, check: str
) -> None:
    certificate = REFUSALS[check](caller_key)

    async def scenario(caller: Caller) -> None:
        response = await _publish(caller, account=certificate)

        assert response.status_code == 401
        assert response.json() == {"code": "account_certificate_refused", "check": check}
        assert caller.verified(response, method="POST", operation="item_publish")

    world.run(scenario)
    assert world.toy.dispatches == {}
    assert _replay_rows(world) == 0


def test_a_certificate_presented_by_an_eip191_signer_is_refused(tmp_path: Path, form: str) -> None:
    signer = Eip191Signer(CALLER_EIP191_KEY)
    world = _world(tmp_path, form, signer)
    certificate = build_account_certificate(Ed25519Signer(CALLER_ED25519_SEED).identity, now=START)

    async def scenario(caller: Caller) -> None:
        response = await _publish(caller, account=certificate)

        assert response.status_code == 401
        assert response.json() == {"code": "account_certificate_refused", "check": "principal_scheme"}
        assert caller.verified(response, method="POST", operation="item_publish")

    world.run(scenario)
    assert world.toy.dispatches == {}
    assert _replay_rows(world) == 0


def test_an_authority_trusting_no_issuer_refuses_a_valid_certificate(
    tmp_path: Path, form: str, caller_key: Ed25519Signer
) -> None:
    world = _world(tmp_path, form, caller_key, trusting=False)
    certificate = build_account_certificate(caller_key.identity, now=START)

    async def scenario(caller: Caller) -> None:
        response = await _publish(caller, account=certificate)

        assert response.status_code == 401
        assert response.json() == {"code": "account_certificate_refused", "check": "issuer_not_trusted"}
        assert caller.verified(response, method="POST", operation="item_publish")
        assert (await _publish(caller, account=None, request_id="request-2")).status_code == 200

    world.run(scenario)
    assert world.toy.dispatches == {"item_publish": 1}
    assert world.toy.accounts == [None]


def test_issuers_given_as_a_callable_are_read_at_each_admission(
    tmp_path: Path, form: str, caller_key: Ed25519Signer
) -> None:
    # An authority binding its issuers at startup, after its core is built, passes
    # a callable: what it gives when a request arrives is what the core trusts.
    bound: list[AccountIssuer] = []
    world = make_world(tmp_path, form, caller_key, account_issuers=lambda: tuple(bound))
    certificate = build_account_certificate(caller_key.identity, now=START)

    async def scenario(caller: Caller) -> None:
        refused = await _publish(caller, account=certificate)
        assert refused.status_code == 401
        assert refused.json() == {"code": "account_certificate_refused", "check": "issuer_not_trusted"}
        bound.append(development_account_issuer())
        assert (await _publish(caller, account=certificate, request_id="request-2")).status_code == 200

    world.run(scenario)
    assert [account.subject if account else None for account in world.toy.accounts] == [DEVELOPMENT_SUBJECT]


def test_a_recorded_retry_with_a_refreshed_certificate_or_none_is_answered_from_its_outcome(
    world: World, caller_key: Ed25519Signer
) -> None:
    """The first certificate expires before the retry; the retry, re-signed with a
    refreshed certificate, and again with none, is the same request and answered
    from its recorded outcome, never as changed reuse; one carrying the expired
    certificate is refused, since every arrival's certificate is verified."""

    first = build_account_certificate(caller_key.identity, now=START)

    async def scenario(caller: Caller) -> None:
        original = await _publish(caller, account=first, origin=START)
        assert original.status_code == 200

        advance(ISSUANCE_SECONDS + 100)
        refreshed = build_account_certificate(caller_key.identity, now=START + ISSUANCE_SECONDS + 100)
        with_refreshed = await _publish(caller, account=refreshed, origin=START)
        with_none = await _publish(caller, account=None, origin=START)
        with_expired = await _publish(caller, account=first, origin=START)

        for retry in (with_refreshed, with_none):
            assert retry.status_code == 200 and retry.json() == original.json()
            assert caller.verified(retry, method="POST", operation="item_publish")
        assert with_expired.status_code == 401
        assert with_expired.json() == {"code": "account_certificate_refused", "check": "expired"}

    world.run(scenario)
    assert world.toy.dispatches == {"item_publish": 1}


def test_a_rerun_retry_is_verified_again_under_its_current_certificate(
    world: World, caller_key: Ed25519Signer
) -> None:
    first = build_account_certificate(caller_key.identity, now=START)

    async def scenario(caller: Caller) -> None:
        async def raise_item(account: str | None) -> httpx.Response:
            return await caller.send(
                "POST", "/items/a/raise", operation="item_raise", resource="a", body={"value": 3},
                account=account, origin=START,
            )

        assert (await raise_item(first)).status_code == 200
        advance(ISSUANCE_SECONDS + 100)
        refreshed = build_account_certificate(caller_key.identity, now=START + ISSUANCE_SECONDS + 100)
        assert (await raise_item(refreshed)).status_code == 200
        expired = await raise_item(first)
        assert expired.status_code == 401
        assert expired.json() == {"code": "account_certificate_refused", "check": "expired"}

    world.run(scenario)
    assert world.toy.dispatches == {"item_raise": 2}
    assert world.toy.retries == [False, True]
    assert [account.expires_at for account in world.toy.accounts if account is not None] == [
        START + ISSUANCE_SECONDS,
        START + 2 * ISSUANCE_SECONDS + 100,
    ]
