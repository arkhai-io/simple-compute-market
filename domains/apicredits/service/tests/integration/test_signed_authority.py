"""The credits service's own composition, over its generated client.

`kit/authenticated-requests` covers the admission core against a toy authority.
This covers *this service*: the real application, serving its specification, and
its identity module resolving a credential and trust sets from configuration.

Application integration: the composed service under injected time, driven
through the service's generated client as the storefront, the gated application and
the operator, so a client that signs what the service does not verify fails here. Raw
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
from apicredits_service_client import RefusalError
from arkhai_apicredits.settlement.credits_client import derive_credit_fulfillment_id
from market_identity import build_public_request, canonical_json
from market_resource_pools_contracts import BACKED, read_site_declarations

from apicredits_service.db.database import IncompatibleDatabase

from .composition import (
    BASE_URL,
    BUYER,
    IMPOSTOR_SIGNER,
    START,
    STOREFRONT_SIGNER,
    STRANGER,
    Service,
    client_of,
    configure,
    credit_request,
    forget_modules,
    gated_client,
    operator_client,
    seed_quota,
    seller_client,
    send_signed,
    served,
    signed_by_authority,
)


def test_the_service_refuses_to_start_on_a_database_it_has_not_migrated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The composition's startup checks the database before building anything,
    and leaves no file where none was migrated."""
    database = configure(tmp_path, monkeypatch, with_credential=False, with_principals=False)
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
    """The storefront's demo seed declares its quota at startup; the answer is
    signed and verifies."""
    declared = await seller_client(service.app).register_resource(
        "weather-quota", {"total_units": 100, "resource_type": "api.credits", "pool_id": "default"}
    )

    assert (declared.resource_id, declared.capacity) == ("weather-quota", {"units": 100})


async def test_the_capacity_event_feed_is_served_to_the_storefront(service: Service) -> None:
    """The feed the storefront's poller reads to reconcile its derived listings,
    its `after` and `limit` covered by the signature as sent."""
    await seed_quota(service.app)

    page = await seller_client(service.app).events_after(after=0, limit=1)

    assert len(page.events) == 1 and page.latest_version >= 1


async def test_an_unsigned_request_naming_itself_is_refused_with_a_signed_refusal(service: Service) -> None:
    """Rejection path: a request stating its identity and carrying no signature,
    which no typed client sends, is refused as under no supported profile, signed
    over the identity it states."""
    public = build_public_request(method="GET", operation="capacity_snapshot")
    async with httpx.AsyncClient(transport=served(service.app), base_url=BASE_URL) as raw:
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
    """Rejection path: the generated client never sends a method its operations lack."""
    answer = await send_signed(
        service.app, method="DELETE", path=path, operation="unserved", resource=None,
        signer=STOREFRONT_SIGNER, role="seller", rejected=(405, "operation_not_served"),
    )

    assert answer.status == 405
    assert answer.response.headers["Allow"] == allowed
    assert answer.signed


async def test_the_gated_application_may_consume_but_not_issue(service: Service) -> None:
    """The gated application spends credits while the storefront mints them: its consume
    reaches the handler, which knows no such key."""
    gated = gated_client(service.app)

    with pytest.raises(RefusalError) as issue:
        await gated.submit_credit_issuance(credit_request("neg-gated", 1))
    with pytest.raises(RefusalError) as consumed:
        await gated.consume("key-1", {"amount": 1, "idempotency_key": "i-1"})

    assert (issue.value.status, issue.value.unverified) == (403, None)
    assert (consumed.value.status, consumed.value.code) == (404, "key_not_found")


async def test_the_storefront_may_not_consume_credits(service: Service) -> None:
    """And the converse, so the split is not one-directional."""
    with pytest.raises(RefusalError) as consumed:
        await seller_client(service.app).consume("key-1", {"amount": 1, "idempotency_key": "i-1"})

    assert (consumed.value.status, consumed.value.unverified) == (403, None)


async def test_an_untrusted_principal_in_a_valid_role_is_refused(service: Service) -> None:
    with pytest.raises(RefusalError) as refused:
        await client_of(service.app, IMPOSTOR_SIGNER, "seller").snapshot()

    assert (refused.value.status, refused.value.unverified) == (403, None)


async def test_the_operator_role_reaches_a_credits_operation_the_seller_calls(service: Service) -> None:
    """`api-credits`' "The administrator reads a credits route"."""
    listed = await operator_client(service.app).list_keys(owner_id=BUYER)

    assert (listed.keys, listed.total) == ([], 0)


async def test_the_storefront_and_the_gated_application_transact(service: Service) -> None:
    """The seller issues and the gated application spends, against the one composed
    authority."""
    await seed_quota(service.app, resource_id="weather-quota", units=100)
    issued = await seller_client(service.app).submit_credit_issuance(
        credit_request("neg-1", 5, resource_id="weather-quota")
    )

    assert issued.quantity == 5 and issued.balance == 5

    gated = gated_client(service.app)
    spent = await gated.consume(issued.key_id, {"amount": 2, "idempotency_key": "i-1"})
    again = await gated.consume(issued.key_id, {"amount": 2, "idempotency_key": "i-1"})

    assert spent.ok is True and spent.balance == 3, spent
    # A consumption repeated under its idempotency key is charged once.
    assert again.duplicate is True and again.balance == 3, again


async def test_a_grant_and_its_spending_hold_the_injected_instant(service: Service) -> None:
    """Issued at the injected instant and spent a minute later, every time the
    service stores is the source's, never the wall clock's or the database's."""
    await seed_quota(service.app)
    issued = await seller_client(service.app).submit_credit_issuance(credit_request("neg-injected", 5))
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
    spent = await gated_client(service.app).consume(
        issued.key_id, {"amount": 1, "idempotency_key": "injected-1"}
    )

    later = datetime.fromtimestamp(START + 60, timezone.utc)
    assert spent.ok is True, spent
    assert stored("SELECT occurred_at FROM consumption_events WHERE key_id = ?", issued.key_id) == [later]
    assert stored("SELECT created_at, updated_at FROM api_keys WHERE key_id = ?", issued.key_id) == [at, later]


async def test_the_storefront_reads_its_quota_pools_declarations(service: Service) -> None:
    """The projection a storefront binds a credit listing from, as it reads it:
    the pool's declarations reach it through the pool directory this service
    hands its capacity router."""
    await seed_quota(service.app, resource_id="weather-quota")

    projection = await seller_client(service.app).resource_pool_projection()
    pools = projection.to_dict()["resource_pools"]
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


async def test_the_seller_reads_back_what_it_issued(service: Service) -> None:
    """`get_key` and `get_credit_issuance` over the same signed boundary."""
    await seed_quota(service.app)
    seller = seller_client(service.app)
    issued = await seller.submit_credit_issuance(credit_request("neg-2", 7))

    key = await seller.get_key(issued.key_id)
    grant = await seller.get_credit_issuance(derive_credit_fulfillment_id("neg-2"))

    assert key.balance == 7
    assert (grant.key_id, grant.secret, grant.already_issued) == (issued.key_id, None, True)


async def test_a_route_failing_after_authentication_answers_a_signed_500(
    service: Service, caplog: pytest.LogCaptureFixture
) -> None:
    """The seller client verifies the answer and reports a failure, not missing
    authentication. The failure is a committed grant whose key row is gone,
    which no route can produce, so the row is removed directly as
    service-internal setup."""
    await seed_quota(service.app)
    seller = seller_client(service.app)
    issued = await seller.submit_credit_issuance(credit_request("neg-broken", 5))
    service.rows("DELETE FROM api_keys WHERE key_id = ?", issued.key_id)

    with caplog.at_level("ERROR"), pytest.raises(RefusalError) as failed:
        await seller.get_credit_issuance(derive_credit_fulfillment_id("neg-broken"))

    assert (failed.value.status, failed.value.unverified) == (500, None)
    assert "missing API key" not in str(failed.value.body)
    assert "missing API key" in caplog.text


async def test_a_deal_issues_spends_tops_up_and_guards_its_key(service: Service) -> None:
    """The credit lifecycle, driven end to end through the generated client.

    Issuance commits quota, the gated application verifies and spends the key
    to exhaustion, a second deal tops the same key up, a stranger cannot top
    it up, and the key's detail carries its ownership claim but no secret.
    """
    await seed_quota(service.app)
    seller, gated = seller_client(service.app), gated_client(service.app)

    request = credit_request("neg-deal1", 3)
    issued = await seller.submit_credit_issuance(request)
    assert issued.secret and issued.balance == 3

    # A repeated issuance converges on the committed grant; an unused key's
    # secret is rotated so the repeat can deliver it, and a read never returns one.
    replay = await seller.submit_credit_issuance(request)
    assert replay.key_id == issued.key_id and replay.already_issued
    assert replay.balance == 3 and replay.secret and replay.secret != issued.secret
    found = await seller.get_credit_issuance(request["fulfillment_id"])
    assert found.key_id == issued.key_id and found.secret is None

    (quota,) = (await seller.snapshot()).resources
    assert (quota.resource_id, quota.available_units) == ("svc-quota", 997)

    verified = await gated.verify(issued.key_id, {"secret": replay.secret})
    assert verified.valid is True

    for i in range(3):
        spent = await gated.consume(issued.key_id, {"amount": 1, "idempotency_key": f"req-{i}"})
        assert spent.ok is True, spent
    with pytest.raises(RefusalError) as exhausted:
        await gated.consume(issued.key_id, {"amount": 1, "idempotency_key": "req-4"})
    assert exhausted.value.status == 402
    assert exhausted.value.body == {"error": "insufficient_credits", "balance": 0}

    # A consumed key's secret is never rotated by a repeated issuance.
    used_replay = await seller.submit_credit_issuance(request)
    assert used_replay.secret is None and used_replay.balance == 3

    topped = await seller.submit_credit_issuance(credit_request("neg-deal2", 2, existing_key=issued.key_id))
    assert topped.balance == 2 and topped.secret is None
    spent = await gated.consume(issued.key_id, {"amount": 1, "idempotency_key": "req-5"})
    assert spent.ok is True and spent.balance == 1

    # Every accepted purchase uses the same authorization; nothing in it names
    # the settlement mechanism that paid for it.
    another = await seller.submit_credit_issuance(
        credit_request("neg-deal-payment", 2, existing_key=issued.key_id)
    )
    assert another.balance == 3 and another.secret is None

    with pytest.raises(RefusalError) as refusal:
        await seller.submit_credit_issuance(
            credit_request("neg-deal3", 1, owner=STRANGER, existing_key=issued.key_id)
        )
    assert (refusal.value.status, refusal.value.code) == (403, "key_not_owned")

    # Changed reuse of an accepted negotiation conflicts and mutates nothing.
    with pytest.raises(RefusalError) as conflict:
        await seller.submit_credit_issuance(credit_request("neg-deal1", 4))
    assert (conflict.value.status, conflict.value.code) == (409, "fulfillment_conflict")
    key = await seller.get_key(issued.key_id)
    assert key.balance == 3
    (quota,) = (await seller.snapshot()).resources
    assert quota.available_units == 993
    assert (await seller.list_key_grants(issued.key_id)).total == 3
    assert key.owner_scheme == "eip191"
    assert "secret" not in key.to_dict() and "secret_hash" not in key.to_dict()


async def test_batch_consumption_and_the_key_administration_surface(service: Service) -> None:
    """Batch spending, then every key-administration read and write the seller holds."""
    await seed_quota(service.app)
    seller, gated = seller_client(service.app), gated_client(service.app)
    issued = await seller.submit_credit_issuance(credit_request("neg-deal4", 5))

    batch = await gated.consume_batch(
        {
            "items": [
                {"key_id": issued.key_id, "amount": 2, "idempotency_key": "b1"},
                {"key_id": issued.key_id, "amount": 2, "idempotency_key": "b1"},
                {"key_id": "ak_missing", "amount": 1, "idempotency_key": "b2"},
            ]
        }
    )
    assert [outcome.to_dict() for outcome in batch.results] == [
        {"ok": True, "consumed": 2, "balance": 3},
        {"ok": True, "consumed": 0, "duplicate": True, "balance": 3},
        {"ok": False, "reason": "key_not_found", "balance": 0},
    ]

    adjusted = await seller.adjust_key_balance(issued.key_id, {"delta": 10, "reason": "goodwill"})
    assert adjusted.balance == 13

    listed = await seller.list_keys(owner_id=BUYER)
    assert issued.key_id in {key.key_id for key in listed.keys}
    assert (await seller.list_key_grants(issued.key_id)).total == 2
    assert (await seller.list_key_usage(issued.key_id)).total == 1

    revoked = await seller.revoke_key(issued.key_id)
    assert revoked.status == "revoked"
    with pytest.raises(RefusalError) as refused:
        await gated.consume(issued.key_id, {"amount": 1, "idempotency_key": "b3"})
    assert refused.value.code == "key_revoked"


async def test_issuance_refuses_mechanism_payloads_and_tampered_digests(service: Service) -> None:
    """Rejection path: only the neutral authorization is accepted, and its digest
    binds every field; the storefront builds neither of these bodies."""
    payload = credit_request("neg-rejected", 1)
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
