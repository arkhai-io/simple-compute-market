"""The credits service's own composition, over its canonical clients.

`kit/authenticated-requests` covers the admission core against a toy authority.
This covers *this service*: the real application, its own and the site's route
tables composed into one core, and its identity module resolving a credential
and trust sets from configuration.

Application integration: the composed service under injected time, driven
through the canonical clients -- the storefront's `AuthorityClient`, the
gated application's `TokensClient` and `kit/site-client`'s capacity clients --
so a client that signs what the service does not verify fails here. Raw
requests appear only on rejection paths no typed client constructs, each signed
by `kit/identity`'s profile over the exact bytes it carries, asserting the
status and the answer's signature.
"""

from __future__ import annotations

import importlib
from datetime import datetime, timezone
from pathlib import Path

import httpx
import injected_time
import pytest
from arkhai_api.issuance import fulfillment_id
from arkhai_api_authority import IncompatibleDatabase
from arkhai_api_client import AuthorityAuthenticationError, AuthorityError
from arkhai_api_contracts.models import ConsumeOutcome, ConsumeRefusal, VerifyResponse
from arkhai_api_contracts.refusals import CONSUME_REFUSALS
from market_identity import build_public_request, canonical_json
from market_resource_pools_contracts import BACKED, read_site_declarations

from .composition import (
    BASE_URL,
    BUYER,
    GATED_SIGNER,
    IMPOSTOR_SIGNER,
    OPERATOR_SIGNER,
    START,
    STOREFRONT_SIGNER,
    STRANGER,
    Service,
    capacity_client,
    compose,
    configure,
    credit_request,
    forget_modules,
    gated_client,
    seed_quota,
    send_signed,
    seller_client,
    signed_by_authority,
)


def _fulfillment_id(negotiation_id: str) -> str:
    return fulfillment_id(importlib.import_module("apicredits_service.config").ISSUANCE_LABEL, negotiation_id)


def test_the_service_refuses_to_start_on_a_database_it_has_not_migrated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The composition's startup checks the database before building anything,
    and leaves no file where none was migrated."""
    database = configure(tmp_path, monkeypatch, with_identity=False)
    forget_modules()
    try:
        container = importlib.import_module("apicredits_service.container")
        with pytest.raises(IncompatibleDatabase) as refused:
            container.init()
    finally:
        forget_modules()

    assert "`apicredits-service-migrate`" in str(refused.value)
    assert container.resolved_keys_service is None
    assert not database.exists()


async def test_the_storefronts_quota_registration_is_served(service: Service) -> None:
    """The storefront's demo seed declares its quota at startup through the
    capacity administration client; the answer is signed and verifies."""
    declared = await capacity_client(service.app).register_resource(
        "weather-quota", total_units=100, resource_type="api.credits", pool_id="default"
    )

    assert declared["resource_id"] == "weather-quota"


async def test_the_capacity_event_feed_is_served_to_the_storefront(service: Service) -> None:
    """The feed the storefront's poller reads to reconcile its derived listings,
    its `after` and `limit` covered by the signature as sent."""
    await seed_quota(service.app)

    events, latest = await capacity_client(service.app, admin=False).events_after(0, limit=1)

    assert len(events) == 1 and latest >= 1


async def test_an_unsigned_request_naming_itself_is_refused_with_a_signed_refusal(service: Service) -> None:
    """Rejection path: a request stating its identity and carrying no signature,
    which no typed client sends, is refused as under no supported profile, signed
    over the identity it states."""
    public = build_public_request(method="GET", operation="capacity_snapshot")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=service.app), base_url=BASE_URL) as raw:
        response = await raw.get("/api/v1/capacity/snapshot", headers=public.headers)

    assert response.status_code == 400
    assert signed_by_authority(response, public.binding)


@pytest.mark.parametrize(
    ("path", "allowed"),
    (
        ("/api/v1/capacity/snapshot", "GET"),
        ("/api/v1/keys/key-1/revoke", "POST"),
    ),
    ids=("site-route", "credits-route"),
)
async def test_a_known_path_under_another_method_answers_405(service: Service, path: str, allowed: str) -> None:
    """Rejection path: the typed clients never send a method a contract lacks.
    The site's table and the credits table answer alike, since one core reads both."""
    answer = await send_signed(
        service.app, method="DELETE", path=path, operation="unserved", resource=None,
        signer=STOREFRONT_SIGNER, role="seller",
    )

    assert answer.status == 405
    assert answer.response.headers["Allow"] == allowed
    assert answer.signed


async def test_the_gated_application_may_consume_but_not_issue(service: Service) -> None:
    """The gated application spends credits while the storefront mints them.
    Its issuance is a raw request, since its client has no issuance; its
    consume reaches the handler, which knows no such key."""
    body = canonical_json({"fulfillment_id": "f-1"})
    issue = await send_signed(
        service.app, method="POST", path="/api/v1/issuance", operation="credits_issue", resource="f-1",
        signer=GATED_SIGNER, role="service", body=body,
    )
    consumed = await gated_client(service.app).consume(key_id="key-1", amount=1)

    assert issue.status == 403 and issue.signed
    assert (consumed.ok, consumed.reason) == (False, "key_not_found")


async def test_the_storefront_may_not_consume_credits(service: Service) -> None:
    """And the converse, so the split is not one-directional."""
    answer = await send_signed(
        service.app, method="POST", path="/api/v1/keys/key-1/consume", operation="credits_key_consume",
        resource="key-1", signer=STOREFRONT_SIGNER, role="seller",
        body=canonical_json({"amount": 1, "idempotency_key": "i-1"}),
    )

    assert answer.status == 403 and answer.signed


async def test_an_untrusted_principal_in_a_valid_role_is_refused(service: Service) -> None:
    answer = await send_signed(
        service.app, method="GET", path="/api/v1/capacity/snapshot", operation="capacity_snapshot",
        resource=None, signer=IMPOSTOR_SIGNER, role="seller",
    )

    assert answer.status == 403 and answer.signed


async def test_the_operator_role_reaches_a_seller_route(service: Service) -> None:
    """`admin` is admitted on every route, whatever roles the route names."""
    answer = await send_signed(
        service.app, method="GET", path="/api/v1/capacity/snapshot", operation="capacity_snapshot",
        resource=None, signer=OPERATOR_SIGNER, role="admin",
    )

    assert answer.status == 200 and answer.signed


async def test_the_operator_role_reaches_a_credits_route_naming_the_seller(service: Service) -> None:
    """The key list, whose contract names only `seller`, answers the credits
    client signing under `admin`, and the client verifies the signed answer."""
    operator = seller_client(service.app, signer=OPERATOR_SIGNER, role="admin")

    listed = await operator.list_keys(owner_id=BUYER)

    assert listed["keys"] == []


def test_a_deployment_without_an_identity_keeps_the_shared_secret_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A service holding trust sets but no credential could verify a request and
    answer it unsigned, which no signing client can read, so both halves are
    required before signed authentication engages; without them the
    shared-secret gate guards the application and no admission core wraps it."""
    main = compose(tmp_path, monkeypatch, with_identity=False)
    try:
        assert not main.signed_authentication_enabled()
        mounted = [middleware.cls.__name__ for middleware in main.api.user_middleware]
        assert "AdminKeyAuthMiddleware" in mounted, mounted
        assert main.app is main.api
    finally:
        forget_modules()


async def test_the_canonical_clients_transact_against_this_service(service: Service) -> None:
    """The seller issues and the gated application spends, each through its
    canonical client against the one composed authority."""
    await seed_quota(service.app, resource_id="weather-quota", units=100)
    issued = await seller_client(service.app).submit_issuance(
        credit_request("neg-1", 5, resource_id="weather-quota")
    )

    assert issued.quantity == 5 and issued.balance == 5

    gated = gated_client(service.app)
    spent = await gated.consume(key_id=issued.key_id, amount=2, idempotency_key="i-1")
    again = await gated.consume(key_id=issued.key_id, amount=2, idempotency_key="i-1")

    assert spent.ok is True and spent.balance == 3, spent
    # A consumption repeated under its idempotency key is charged once.
    assert again.duplicate is True and again.balance == 3, again


async def test_a_grant_and_its_spending_hold_the_injected_instant(service: Service) -> None:
    """Issued at the injected instant and spent a minute later, every time the
    service stores is the source's, never the wall clock's or the database's."""
    await seed_quota(service.app)
    issued = await seller_client(service.app).submit_issuance(credit_request("neg-injected", 5))
    at = datetime.fromtimestamp(START, timezone.utc)

    def stored(query: str, *args: object) -> list[datetime]:
        # SQLite returns stored times as written, with no zone.
        return [
            datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
            for row in service.rows(query, *args)
            for value in row
        ]

    assert stored("SELECT granted_at FROM credit_grants WHERE key_id = ?", issued.key_id) == [at]
    assert stored("SELECT created_at, updated_at FROM api_keys WHERE key_id = ?", issued.key_id) == [at, at]

    service.advance(60)
    spent = await gated_client(service.app).consume(key_id=issued.key_id, amount=1, idempotency_key="injected-1")

    later = datetime.fromtimestamp(START + 60, timezone.utc)
    assert spent.ok is True, spent
    assert stored("SELECT occurred_at FROM consumption_events WHERE key_id = ?", issued.key_id) == [later]
    assert stored("SELECT created_at, updated_at FROM api_keys WHERE key_id = ?", issued.key_id) == [at, later]


async def test_the_storefront_reads_its_quota_pools_declarations(service: Service) -> None:
    """The projection a storefront binds a credit listing from, as it reads it:
    the pool's declarations reach it through the pool directory this service
    hands its capacity router."""
    await seed_quota(service.app, resource_id="weather-quota")

    projection = await capacity_client(service.app, admin=False).resource_pool_projection()
    pools = projection["resource_pools"]
    holding = [
        pool["pool_id"]
        for pool in pools
        if any(member.get("physical_resource_id") == "weather-quota" for member in pool.get("resources") or ())
    ]
    declarations = read_site_declarations(pools)

    assert holding == ["default"]
    assert not declarations.unresolvable
    pool = declarations.resolved["default"]
    assert pool.backing is BACKED
    assert pool.enabled and pool.advertises("api_credits")


async def test_the_authority_answers_the_gate_in_the_declared_shapes(service: Service) -> None:
    """Every body the gate parses is one the contracts declare, read off the real authority.

    The gate parses leniently, so a renamed field would reach it as a default
    rather than an error; validating what this service actually sends against
    `arkhai_api_contracts`, which the gate's own parity test holds the gate to,
    closes the loop from both sides.
    """
    await seed_quota(service.app)
    issued = await seller_client(service.app).submit_issuance(credit_request("neg-shapes", 3))
    answered: list = []

    async def record(response: httpx.Response) -> None:
        await response.aread()
        answered.append((response.request.url.path, response.status_code, response.json()))

    gated = gated_client(service.app)
    gated._http.event_hooks["response"].append(record)
    assert (await gated.verify(key_id=issued.key_id, secret=issued.secret)).valid
    assert (await gated.consume(key_id=issued.key_id, amount=1, idempotency_key="s-1")).ok
    assert (await gated.consume(key_id=issued.key_id, amount=1, idempotency_key="s-1")).duplicate
    await gated.consume_batch(
        [
            {"key_id": issued.key_id, "amount": 1, "idempotency_key": "s-2"},
            {"key_id": "ak_missing", "amount": 1, "idempotency_key": "s-3"},
        ]
    )
    assert not (await gated.consume(key_id=issued.key_id, amount=5, idempotency_key="s-4")).ok

    (verify, accepted, duplicate, batch, refused) = answered
    assert verify[0].endswith("/verify") and verify[1] == 200
    assert VerifyResponse.model_validate(verify[2]) == VerifyResponse(valid=True, status="active", balance=3)
    for path, status, body in (accepted, duplicate):
        assert path.endswith("/consume") and status == 200
        assert ConsumeOutcome.model_validate(body).ok
    assert ConsumeOutcome.model_validate(duplicate[2]).duplicate
    assert batch[0].endswith("/consume-batch") and batch[1] == 200
    outcomes = [ConsumeOutcome.model_validate(item) for item in batch[2]["results"]]
    assert [o.ok for o in outcomes] == [True, False] and outcomes[1].reason in CONSUME_REFUSALS
    assert refused[1] == 402
    assert ConsumeRefusal.model_validate(refused[2]).error in CONSUME_REFUSALS


async def test_issuance_onto_a_revoked_key_is_refused_as_served(service: Service) -> None:
    await seed_quota(service.app)
    seller = seller_client(service.app)
    issued = await seller.submit_issuance(credit_request("neg-revoked-1", 2))
    await seller.revoke_key(issued.key_id)

    with pytest.raises(AuthorityError) as refused:
        await seller.submit_issuance(credit_request("neg-revoked-2", 1, existing_key=issued.key_id))

    assert (refused.value.status_code, refused.value.reason) == (409, "key_revoked")
    assert refused.value.detail == f"key {issued.key_id!r} is revoked"
    assert (await seller.get_key(issued.key_id))["balance"] == 2


async def test_the_seller_client_reads_back_what_it_issued(service: Service) -> None:
    """`get_key` and `get_issuance` over the same signed boundary."""
    await seed_quota(service.app)
    seller = seller_client(service.app)
    issued = await seller.submit_issuance(credit_request("neg-2", 7))

    key = await seller.get_key(issued.key_id)
    grant = await seller.get_issuance(_fulfillment_id("neg-2"))

    assert key is not None and key["balance"] == 7
    assert grant is not None and grant.key_id == issued.key_id


async def test_a_route_failing_after_authentication_answers_a_signed_500(
    service: Service, caplog: pytest.LogCaptureFixture
) -> None:
    """The seller client verifies the answer and reports a failure, not missing
    authentication. The failure is a committed grant whose key row is gone,
    which no route can produce, so the row is removed directly as
    service-internal setup."""
    await seed_quota(service.app)
    seller = seller_client(service.app)
    issued = await seller.submit_issuance(credit_request("neg-broken", 5))
    service.rows("DELETE FROM api_keys WHERE key_id = ?", issued.key_id)

    with caplog.at_level("ERROR"), pytest.raises(AuthorityError) as failed:
        await seller.get_issuance(_fulfillment_id("neg-broken"))

    assert not isinstance(failed.value, AuthorityAuthenticationError)
    assert failed.value.status_code == 500
    assert "missing API key" not in str(failed.value)
    assert "missing API key" in caplog.text


async def test_a_deal_issues_spends_tops_up_and_guards_its_key(service: Service) -> None:
    """The credit lifecycle, driven end to end through the canonical clients.

    Issuance commits quota, the gated application verifies and spends the key
    to exhaustion, a second deal tops the same key up, a stranger cannot top
    it up, and the key's detail carries its ownership claim but no secret.
    """
    await seed_quota(service.app)
    seller, gated = seller_client(service.app), gated_client(service.app)

    request = credit_request("neg-deal1", 3)
    issued = await seller.submit_issuance(request)
    assert issued.secret and issued.balance == 3
    assert "secret" not in issued.model_dump(mode="json")

    # A repeated issuance converges on the committed grant; an unused key's
    # secret is rotated so the repeat can deliver it, and a read never returns one.
    replay = await seller.submit_issuance(request)
    assert replay.key_id == issued.key_id and replay.already_issued
    assert replay.balance == 3 and replay.secret and replay.secret != issued.secret
    found = await seller.get_issuance(request.fulfillment_id)
    assert found is not None and found.key_id == issued.key_id and found.secret is None

    snapshot = await capacity_client(service.app, admin=False).snapshot()
    quota = next(r for r in snapshot if r["resource_id"] == "svc-quota")
    assert quota["available_units"] == 997

    verified = await gated.verify(key_id=issued.key_id, secret=replay.secret)
    assert verified.valid is True

    for i in range(3):
        spent = await gated.consume(key_id=issued.key_id, amount=1, idempotency_key=f"req-{i}")
        assert spent.ok is True, spent
    refused = await gated.consume(key_id=issued.key_id, amount=1)
    assert (refused.ok, refused.balance, refused.reason) == (False, 0, "insufficient_credits")

    # A consumed key's secret is never rotated by a repeated issuance.
    used_replay = await seller.submit_issuance(request)
    assert used_replay.secret is None and used_replay.balance == 3

    topped = await seller.submit_issuance(credit_request("neg-deal2", 2, existing_key=issued.key_id))
    assert topped.balance == 2 and topped.secret is None
    spent = await gated.consume(key_id=issued.key_id, amount=1)
    assert spent.ok is True and spent.balance == 1

    # Every accepted purchase uses the same authorization; nothing in it names
    # the settlement mechanism that paid for it.
    another = await seller.submit_issuance(
        credit_request("neg-deal-payment", 2, existing_key=issued.key_id)
    )
    assert another.balance == 3 and another.secret is None

    with pytest.raises(AuthorityError) as refusal:
        await seller.submit_issuance(
            credit_request("neg-deal3", 1, owner=STRANGER, existing_key=issued.key_id)
        )
    assert refusal.value.reason == "key_not_owned"

    # Changed reuse of an accepted negotiation conflicts and mutates nothing.
    with pytest.raises(AuthorityError) as conflict:
        await seller.submit_issuance(credit_request(request.negotiation_id, 4))
    assert conflict.value.reason == "fulfillment_conflict"
    key = await seller.get_key(issued.key_id)
    assert key is not None and key["balance"] == 3
    snapshot = await capacity_client(service.app, admin=False).snapshot()
    quota = next(r for r in snapshot if r["resource_id"] == "svc-quota")
    assert quota["available_units"] == 993
    assert (await seller.list_key_grants(issued.key_id))["total"] == 3

    detail = await seller.get_key(issued.key_id)
    assert detail is not None and detail["owner_scheme"] == "eip191"
    assert "secret" not in detail and "secret_hash" not in detail


async def test_batch_consumption_and_the_key_administration_surface(service: Service) -> None:
    """Batch spending, then every key-administration read and write the seller holds."""
    await seed_quota(service.app)
    seller, gated = seller_client(service.app), gated_client(service.app)
    issued = await seller.submit_issuance(credit_request("neg-deal4", 5))

    results = await gated.consume_batch(
        [
            {"key_id": issued.key_id, "amount": 2, "idempotency_key": "b1"},
            {"key_id": issued.key_id, "amount": 2, "idempotency_key": "b1"},
            {"key_id": "ak_missing", "amount": 1},
        ]
    )
    assert results[0].ok is True and results[0].balance == 3
    assert results[1].duplicate is True
    assert results[2].ok is False

    adjusted = await seller.adjust_key_balance(issued.key_id, delta=10, reason="goodwill")
    assert adjusted["balance"] == 13

    listed = await seller.list_keys(owner_id=BUYER)
    assert issued.key_id in {key["key_id"] for key in listed["keys"]}
    assert (await seller.list_key_grants(issued.key_id))["total"] == 2
    assert (await seller.list_key_usage(issued.key_id))["total"] == 1

    revoked = await seller.revoke_key(issued.key_id)
    assert revoked["status"] == "revoked"
    refused = await gated.consume(key_id=issued.key_id, amount=1)
    assert (refused.ok, refused.reason) == (False, "key_revoked")


async def test_issuance_refuses_mechanism_payloads_and_tampered_digests(service: Service) -> None:
    """Rejection path: only the neutral authorization is accepted, and its digest
    binds every field; the typed client builds neither of these bodies."""
    payload = credit_request("neg-rejected", 1).model_dump(mode="json")
    mechanism_shaped = {**payload, "obligation_ref": "esc-old", "mechanism": "alkahest.v1"}
    del mechanism_shaped["negotiation_id"]
    tampered = {**payload, "quantity": 2}
    for index, body in enumerate((mechanism_shaped, tampered)):
        answer = await send_signed(
            service.app, method="POST", path="/api/v1/issuance", operation="credits_issue",
            resource=str(body["fulfillment_id"]), signer=STOREFRONT_SIGNER, role="seller",
            body=canonical_json(body), request_id=f"rejected-{index}",
        )

        assert answer.status == 422, answer.response.text
        assert answer.signed
    assert injected_time.now() == START
