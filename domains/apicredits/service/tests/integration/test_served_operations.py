"""Every operation of the service's specification, answered as it states.

Application integration: the composed service under injected time, driven through its
generated client, with the answer check beneath each call: each operation called once, and
members a caller may leave out left out. The requests it must refuse unread, those no
operation admits among them, are raw.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from apicredits_service_client import RefusalError
from market_identity import canonical_json

from .composition import (
    BUYER,
    DOCUMENT,
    GATED_SIGNER,
    STOREFRONT_SIGNER,
    Service,
    credit_request,
    gated_client,
    operator_client,
    seed_quota,
    seller_client,
    send_signed,
)

CLAIM = {"offering_mode": "api_credits", "units": 5}


def _operations() -> Iterator[dict[str, Any]]:
    for item in DOCUMENT["paths"].values():
        yield from (stated for method, stated in item.items() if method != "parameters")


async def test_every_operation_is_answered_with_a_success_its_schema_admits(service: Service) -> None:
    seller, gated, operator = seller_client(service.app), gated_client(service.app), operator_client(service.app)
    called: set[str] = set()

    async def call(client: Any, operation: str, *args: Any, **options: Any) -> Any:
        called.add(operation)
        return await getattr(client, operation)(*args, **options)

    for probe in ("check_health", "get_system_health", "get_system_version", "get_system_status"):
        await call(operator, probe)
    await call(seller, "register_resource", "svc-quota", {"pool_id": "default", "capacity": {"units": 100}})
    assert (await call(seller, "list_resources")).total == 1
    assert len((await call(seller, "snapshot")).resources) == 1
    pools = await call(seller, "resource_pool_projection")
    assert (await call(seller, "resource_pool_projection_version")).digest == pools.digest
    (bucket,) = (await call(seller, "capacity_bucket_projection")).capacity_buckets
    assert (bucket.pool_id, bucket.available) == ("default", {"units": 100})
    await call(seller, "capacity_bucket_projection_version")

    assert (await call(seller, "probe", {"claim": CLAIM})).match.allocated_units == 5
    placed = (await call(seller, "reserve", {"placement_key": "placement-1", "claim": CLAIM})).reservation
    held = placed.capacity_reservation_id
    end = "2099-01-01T00:00:00+00:00"
    assert (await call(seller, "commit", held, {"lease_end_utc": end})).reservation.state == "leased"
    assert (await call(seller, "activate_lease", held)).reservation.activated_at_utc is not None
    earlier = "2098-01-01T00:00:00+00:00"
    assert (await call(seller, "truncate_lease", held, {"lease_end_utc": earlier})).reservation is not None
    assert (await call(seller, "get_reservation", held)).reservation.lease_end_utc.startswith("2098")
    assert (await call(seller, "release", {"capacity_reservation_id": held})).reservation.state == "released"
    assert (await call(seller, "list_reservations", state="released")).total == 1
    assert (await call(seller, "events_after")).latest_version >= 1

    issued = await call(seller, "submit_credit_issuance", credit_request("neg-each", 5))
    await call(seller, "get_credit_issuance", issued.fulfillment_id)
    assert (await call(gated, "verify", issued.key_id, {"secret": issued.secret})).valid
    await call(gated, "consume", issued.key_id, {"amount": 1, "idempotency_key": "one"})
    await call(
        gated, "consume_batch", {"items": [{"key_id": issued.key_id, "amount": 1, "idempotency_key": "two"}]}
    )
    await call(seller, "adjust_key_balance", issued.key_id, {"delta": 1, "reason": "goodwill"})
    assert (await call(seller, "list_key_grants", issued.key_id)).total == 2
    assert (await call(seller, "list_key_usage", issued.key_id, after_id=0, limit=1)).total == 1
    assert (await call(seller, "list_keys", status="active", owner_id=BUYER)).total == 1
    assert (await call(seller, "get_key", issued.key_id)).balance == 4
    await call(seller, "revoke_key", issued.key_id)
    await call(operator, "set_time", {"now": service.time.now() + 1})

    assert called == {stated["operationId"] for stated in _operations()}


async def test_a_reservation_the_site_does_not_hold_is_null_or_refused_as_its_operation_states(
    service: Service,
) -> None:
    await seed_quota(service.app, units=1)
    seller = seller_client(service.app)

    assert (await seller.probe({"claim": CLAIM})).match is None
    assert (await seller.reserve({"placement_key": "too-many", "claim": CLAIM})).reservation is None
    assert (await seller.release({"capacity_reservation_id": "unknown"})).reservation is None
    assert (await seller.truncate_lease("unknown", {"lease_end_utc": "2099-01-01T00:00:00Z"})).reservation is None
    for call in (seller.get_reservation("unknown"), seller.commit("unknown", {}), seller.activate_lease("unknown")):
        with pytest.raises(RefusalError) as missing:
            await call
        assert missing.value.status == 404


async def test_what_the_site_does_not_admit_is_a_conflict_or_unreadable(service: Service) -> None:
    await seed_quota(service.app)
    seller = seller_client(service.app)
    await seller.reserve({"placement_key": "placement-1", "claim": CLAIM})

    async def refused(call: Any) -> int:
        with pytest.raises(RefusalError) as refusal:
            await call
        assert isinstance(refusal.value.body["detail"], str)
        return refusal.value.status

    assert await refused(seller.reserve({"placement_key": "placement-1", "claim": {**CLAIM, "units": 6}})) == 409
    assert await refused(seller.probe({"claim": {**CLAIM, "offering_mode": "undeclared"}})) == 409
    assert await refused(seller.register_resource("nowhere", {"pool_id": "missing", "capacity": {"units": 1}})) == 422


async def test_a_member_left_out_reads_as_its_operation_states(service: Service) -> None:
    """Each body's optional members, all left out, or null where they may be."""
    await seed_quota(service.app)
    seller = seller_client(service.app)
    request = credit_request("neg-left-out", 5)
    del request["schema"], request["capacity_reservation_id"], request["key"]["key_id"]

    issued = await seller.submit_credit_issuance(request)
    for body in ({"delta": 1}, {"delta": 1, "reason": None}, {"delta": 1, "reason": ""}):
        await seller.adjust_key_balance(issued.key_id, body)
    grants = (await seller.list_key_grants(issued.key_id)).grants
    placed = (await seller.reserve({"placement_key": "placement-1", "claim": CLAIM})).reservation
    committed = (await seller.commit(placed.capacity_reservation_id, {})).reservation

    assert issued.key_mode == "new"
    assert [grant.reason for grant in grants] == ["issuance", *["admin_adjustment"] * 3]
    assert (placed.hold_expires_at, committed.lease_end_utc, committed.deal_ref) == (None, None, {})
    with pytest.raises(RefusalError) as claimless:
        await seller.probe({})
    assert claimless.value.status == 422


@pytest.mark.parametrize(
    ("method", "path", "operation", "status", "code", "stated"),
    [
        ("GET", "/api/v1/unknown", "unserved", 404, "operation_not_served", None),
        ("PATCH", "/api/v1/keys/key-1", "unserved", 405, "operation_not_served", "GET"),
        ("POST", "/api/v1/issuance", "credits_issue", 400, None, "fulfillment_id"),
        ("POST", "/api/v1/capacity/releases", "capacity_release", 400, None, "capacity_reservation_id"),
    ],
    ids=["unknown-path", "other-method", "issuance-with-no-resource", "release-with-no-resource"],
)
async def test_a_request_no_operation_admits_is_answered_by_what_failed_to_match(
    service: Service, method: str, path: str, operation: str, status: int, code: str | None, stated: str | None
) -> None:
    """Rejection path, `site-capacity`' "A site authority answers an unroutable request by
    what failed to match": the methods served at a known path, or the body member left out."""
    answer = await send_signed(
        service.app, method=method, path=path, operation=operation, resource=None,
        signer=STOREFRONT_SIGNER, role="seller", body=b"{}" if method == "POST" else b"", rejected=(status, code),
    )

    assert answer.signed
    if status == 400:
        assert stated in answer.response.json()["detail"]
    else:
        assert answer.response.headers.get("Allow") == stated


async def test_a_value_of_another_type_and_a_path_of_another_form_are_refused(service: Service) -> None:
    """Rejection path: the generated client sends neither. A number written as text is not
    converted, by the service's own operations or the site's, and a path with a slash
    more is no operation's. The same requests with numbers are answered."""
    await seed_quota(service.app)
    seller, gated = seller_client(service.app), gated_client(service.app)
    issued = await seller.submit_credit_issuance(credit_request("neg-typed", 5))
    consumption = {"amount": 1, "idempotency_key": "typed"}
    probe = {"claim": CLAIM, "lease_duration_seconds": 60}

    as_text = await send_signed(
        service.app, method="POST", path=f"/api/v1/keys/{issued.key_id}/consume", operation="credits_key_consume",
        resource=issued.key_id, signer=GATED_SIGNER, role="service",
        body=canonical_json({**consumption, "amount": "1"}), rejected=(422, None),
    )
    probe_as_text = await send_signed(
        service.app, method="POST", path="/api/v1/capacity/probe", operation="capacity_probe", resource=None,
        signer=STOREFRONT_SIGNER, role="seller",
        body=canonical_json({**probe, "lease_duration_seconds": "60"}), rejected=(422, None),
    )
    slash = await send_signed(
        service.app, method="GET", path="/api/v1/keys/", operation="credits_keys_list", resource=None,
        signer=STOREFRONT_SIGNER, role="seller", rejected=(404, "operation_not_served"),
    )

    assert as_text.signed and probe_as_text.signed and slash.signed
    assert (await gated.consume(issued.key_id, consumption)).consumed == 1
    assert (await seller.probe(probe)).match is not None
