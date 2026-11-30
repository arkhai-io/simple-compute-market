"""Authenticated version 3 contracts for both site-capacity clients.

Every signer seed here (a repeated byte) is a deterministic development key that
must never be used on a public network.
"""

from __future__ import annotations

from collections.abc import Iterator

import httpx
import injected_time
import pytest
from injected_time import InjectedTime
from market_identity import (
    Ed25519Signer,
    Eip191Signer,
    Signer,
    TrustedIdentitySet,
    VerificationCode,
)

from fake_site import FakeSite
from market_site_client import (
    SiteCapacityAdminClient,
    SiteCapacityAdminClientError,
    SiteCapacityAuthenticationError,
    SiteCapacityClient,
    SiteCapacityClientError,
    SiteCapacityUnauthenticatedResponseError,
)
from market_site_client.client import resolve_capacity_route


@pytest.fixture
def source() -> Iterator[InjectedTime]:
    """The process time source the client signs by and the fake site judges
    freshness and signs its answers by."""
    before = injected_time.installed()
    installed = InjectedTime()
    injected_time.install(installed)
    yield installed
    injected_time.install(before)


@pytest.fixture(params=("ed25519", "eip191"))
def signer_pair(request: pytest.FixtureRequest) -> tuple[Signer, Signer]:
    if request.param == "ed25519":
        return Ed25519Signer(b"\x11" * 32), Ed25519Signer(b"\x22" * 32)
    return Eip191Signer(b"\x11" * 32), Eip191Signer(b"\x22" * 32)


@pytest.fixture
def site(signer_pair: tuple[Signer, Signer]) -> FakeSite:
    caller, authority = signer_pair
    fake = FakeSite(
        caller=caller,
        authority=authority,
        deliverable_modes={"vm"},
    )
    fake.add_resource(
        "compute-kvm1-001",
        8,
        attributes={"host_id": "kvm1", "gpu_model": "H200"},
    )
    return fake


@pytest.fixture
def capacity_client(
    site: FakeSite, signer_pair: tuple[Signer, Signer]
) -> SiteCapacityClient:
    caller, authority = signer_pair
    return SiteCapacityClient(
        "http://site-authority:8081",
        caller,
        TrustedIdentitySet(identities=(authority.identity,)),
        transport=site.transport(),
    )


@pytest.fixture
def admin_client(
    site: FakeSite, signer_pair: tuple[Signer, Signer]
) -> SiteCapacityAdminClient:
    caller, authority = signer_pair
    return SiteCapacityAdminClient(
        "http://site-authority:8081",
        caller,
        TrustedIdentitySet(identities=(authority.identity,)),
        transport=site.transport(),
    )


@pytest.mark.asyncio
async def test_every_public_async_method_uses_the_exact_route_contract(
    capacity_client: SiteCapacityClient,
    admin_client: SiteCapacityAdminClient,
    site: FakeSite,
) -> None:
    registered = await admin_client.register_resource(
        "resource-new",
        total_units=4,
        pool_id="pool-a",
        request_id="resource-put",
    )
    assert registered["resource_id"] == "resource-new"
    assert {row["resource_id"] for row in await admin_client.list_resources()} == {
        "compute-kvm1-001",
        "resource-new",
    }

    assert (await capacity_client.snapshot())[0]["available_units"] == 8
    assert (await capacity_client.resource_pool_projection_version())["revision"] == 1
    assert (await capacity_client.resource_pool_projection())["resource_pools"] == []
    assert (await capacity_client.capacity_bucket_projection_version())["revision"] == 1
    assert (await capacity_client.capacity_bucket_projection())["capacity_buckets"] == []
    assert await capacity_client.probe(
        claim={"offering_mode": "vm", "gpu_model": "A100"}
    ) is None
    assert (
        await capacity_client.probe(
            claim={"offering_mode": "vm", "gpu_model": "H200"}
        )
    )["host_id"] == "kvm1"

    reserved = await capacity_client.reserve(
        placement_key="neg-esc:settlement",
        claim={"offering_mode": "vm", "gpu_count": 3},
        deal_ref={"escrow_uid": "0xesc"},
        request_id="reserve",
    )
    assert reserved is not None
    reservation_id = reserved["capacity_reservation_id"]
    assert "resource_id" not in reserved
    committed = await capacity_client.commit(
        capacity_reservation_id=reservation_id,
        lease_end_utc="2026-07-01 00:00",
        idempotency_ref="0xesc",
        request_id="commit",
    )
    # The commit answers with the reservation as the site recorded it.
    assert committed["capacity_reservation_id"] == reservation_id
    assert committed["state"] == "leased"
    assert (await capacity_client.get_reservation(reservation_id))["state"] == "leased"
    assert [
        row["capacity_reservation_id"]
        for row in await capacity_client.list_reservations(escrow_uid="0xesc")
    ] == [reservation_id]
    truncated = await capacity_client.truncate_lease(
        capacity_reservation_id=reservation_id,
        lease_end_utc="2026-06-01 00:00",
        request_id="truncate",
    )
    assert truncated is not None
    assert truncated["lease_end_utc"] == "2026-06-01 00:00"
    activated = await capacity_client.activate_lease(
        capacity_reservation_id=reservation_id, request_id="activate"
    )
    assert activated["capacity_reservation_id"] == reservation_id
    assert activated["activated_at_utc"] is not None
    released = await capacity_client.release(
        capacity_reservation_id=reservation_id,
        failure_reason="provisioning_failed",
        request_id="release",
    )
    assert released is not None
    assert released["state"] == "released"
    events, latest = await capacity_client.events_after(0, request_id="events")
    assert latest == events[-1]["version"]

    assert [seen["operation"] for seen in site.seen_requests] == [
        "capacity_resource_put",
        "capacity_resources_list",
        "capacity_snapshot",
        "capacity_resource_pools_version",
        "capacity_resource_pools_get",
        "capacity_buckets_version",
        "capacity_buckets_get",
        "capacity_probe",
        "capacity_probe",
        "capacity_reserve",
        "capacity_commit",
        "capacity_reservation_get",
        "capacity_reservations_list",
        "capacity_truncate_lease",
        "capacity_activate_lease",
        "capacity_release",
        "capacity_events",
    ]
    assert all(
        seen["verification"] == VerificationCode.VERIFIED
        for seen in site.seen_requests
    )
    assert next(
        seen for seen in site.seen_requests if seen["operation"] == "capacity_commit"
    )["body"] == {"lease_end_utc": "2026-07-01 00:00", "idempotency_ref": "0xesc"}
    assert next(
        seen for seen in site.seen_requests if seen["operation"] == "capacity_reserve"
    )["body"] == {
        "placement_key": "neg-esc:settlement",
        "claim": {"offering_mode": "vm", "gpu_count": 3},
        "deal_ref": {"escrow_uid": "0xesc"},
    }
    assert next(
        seen for seen in site.seen_requests if seen["operation"] == "capacity_release"
    )["body"] == {
        "capacity_reservation_id": reservation_id,
        "failure_reason": "provisioning_failed",
    }
    activation = next(
        seen
        for seen in site.seen_requests
        if seen["operation"] == "capacity_activate_lease"
    )
    assert activation["path"] == (
        f"/api/v1/capacity/reservations/{reservation_id}/activate-lease"
    )
    assert activation["resource"] == reservation_id
    assert activation["content"] == b""
    assert next(
        seen
        for seen in site.seen_requests
        if seen["operation"] == "capacity_reservations_list"
    )["query"] == "?escrow_uid=0xesc"
    assert site.seen_requests[-1]["query"] == "?after=0&limit=500"


@pytest.mark.asyncio
async def test_resource_registration_body_uses_json_defaults_and_omits_none(
    admin_client: SiteCapacityAdminClient, site: FakeSite
) -> None:
    await admin_client.register_resource(
        "r1", total_units=1, request_id="registration-defaults",
        pool_id="default",
    )
    assert site.seen_requests[-1]["resource"] == "r1"
    assert site.seen_requests[-1]["body"] == {
        "total_units": 1,
        "pool_id": "default",
        "resource_type": "compute.gpu",
        "attributes": {},
        "enabled": True,
    }


@pytest.mark.asyncio
async def test_an_exact_retry_repeats_its_origin_under_a_fresh_signature(
    capacity_client: SiteCapacityClient,
    site: FakeSite,
    source: InjectedTime,
) -> None:
    """The reserve is re-run on its exact retry, and the site recognises its
    placement key, answering the reservation it already holds."""
    first = await capacity_client.reserve(
        placement_key="neg-exact:hold",
        claim={"offering_mode": "vm", "gpu_count": 1},
        deal_ref={"escrow_uid": "exact"},
        request_id="stable-request",
    )
    source.set(source.now() + 10)
    second = await capacity_client.reserve(
        placement_key="neg-exact:hold",
        claim={"offering_mode": "vm", "gpu_count": 1},
        deal_ref={"escrow_uid": "exact"},
        request_id="stable-request",
    )

    original, retry = site.seen_requests[-2:]
    assert second["capacity_reservation_id"] == first["capacity_reservation_id"]
    assert len(site.reservations) == 1
    assert retry["verification"] == VerificationCode.EXACT_RETRY
    assert retry["origin"] == original["origin"] == original["created"]
    assert retry["created"] == original["created"] + 10
    assert retry["signature"] != original["signature"]


@pytest.mark.asyncio
async def test_changed_local_request_id_reuse_fails_before_transport(
    capacity_client: SiteCapacityClient, site: FakeSite
) -> None:
    await capacity_client.probe(
        claim={"offering_mode": "vm", "gpu_count": 1},
        request_id="fixed",
    )
    sent = len(site.seen_requests)

    with pytest.raises(ValueError, match="changed request content"):
        await capacity_client.probe(
            claim={"offering_mode": "vm", "gpu_count": 2},
            request_id="fixed",
        )

    assert len(site.seen_requests) == sent


@pytest.mark.asyncio
async def test_changed_reuse_from_an_independent_client_gets_verified_conflict(
    site: FakeSite, signer_pair: tuple[Signer, Signer]
) -> None:
    caller, authority = signer_pair
    first = SiteCapacityClient(
        "http://site-authority:8081",
        caller,
        TrustedIdentitySet(identities=(authority.identity,)),
        transport=site.transport(),
    )
    second = SiteCapacityClient(
        "http://site-authority:8081",
        caller,
        TrustedIdentitySet(identities=(authority.identity,)),
        transport=site.transport(),
    )
    await first.probe(
        claim={"offering_mode": "vm", "gpu_count": 1},
        request_id="shared",
    )

    with pytest.raises(SiteCapacityClientError) as excinfo:
        await second.probe(
            claim={"offering_mode": "vm", "gpu_count": 2},
            request_id="shared",
        )

    assert excinfo.value.status_code == 409
    assert site.seen_requests[-1]["verification"] == VerificationCode.CHANGED_REUSE


@pytest.mark.asyncio
async def test_request_body_mutation_is_rejected_but_signed_error_is_accepted(
    capacity_client: SiteCapacityClient, site: FakeSite
) -> None:
    site.mutate_next_request_body = True
    with pytest.raises(SiteCapacityClientError) as excinfo:
        await capacity_client.reserve(
            placement_key="neg-mutated:hold",
            claim={"offering_mode": "vm", "gpu_count": 1},
            request_id="mutated-request",
        )

    assert excinfo.value.status_code == 401
    assert "body_hash_mismatch" in str(excinfo.value)
    assert site.seen_requests[-1]["verification"] == VerificationCode.BODY_HASH_MISMATCH
    assert site.dispatch_count == 0


@pytest.mark.asyncio
async def test_a_query_changed_after_signing_fails_verification_at_the_site(
    capacity_client: SiteCapacityClient, site: FakeSite
) -> None:
    """An intermediary rewriting a read's query cannot redirect it: the
    signature covers the exact query sent, so the site refuses the read."""
    site.rewrite_next_query = "escrow_uid=0xother"
    with pytest.raises(SiteCapacityClientError) as excinfo:
        await capacity_client.list_reservations(
            escrow_uid="0xesc", request_id="rewritten-query"
        )

    assert excinfo.value.status_code == 401
    assert site.seen_requests[-1]["query"] == "?escrow_uid=0xother"
    assert site.seen_requests[-1]["verification"] != VerificationCode.VERIFIED
    assert site.dispatch_count == 0


@pytest.mark.asyncio
async def test_a_no_target_operation_states_no_resource(
    capacity_client: SiteCapacityClient, site: FakeSite
) -> None:
    """A request to an operation with no target carries no ``Market-Resource``;
    one acting on an object states it."""
    await capacity_client.snapshot(request_id="no-target")
    await capacity_client.probe(
        claim={"offering_mode": "vm", "gpu_count": 1}, request_id="no-target-post"
    )
    with pytest.raises(SiteCapacityClientError):
        await capacity_client.get_reservation("alloc-missing", request_id="targeted")

    snapshot, probe, targeted = site.seen_requests
    for untargeted in (snapshot, probe):
        assert "market-resource" not in untargeted["headers"]
        assert untargeted["resource"] is None
        assert untargeted["verification"] == VerificationCode.VERIFIED
    assert targeted["headers"]["market-resource"] == "alloc-missing"


def test_a_no_target_route_resolves_to_no_resource() -> None:
    assert resolve_capacity_route("GET", "/api/v1/capacity/snapshot") == (
        "capacity_snapshot",
        None,
    )
    assert resolve_capacity_route(
        "POST", "/api/v1/capacity/releases", {"capacity_reservation_id": "alloc-1"}
    ) == ("capacity_release", "alloc-1")
    with pytest.raises(ValueError, match="capacity_reservation_id"):
        resolve_capacity_route("POST", "/api/v1/capacity/releases", {})

@pytest.mark.asyncio
async def test_response_body_mutation_is_rejected(
    capacity_client: SiteCapacityClient, site: FakeSite
) -> None:
    site.mutate_next_response_body = True
    with pytest.raises(SiteCapacityAuthenticationError, match="body_hash_mismatch"):
        await capacity_client.snapshot(request_id="mutated-response")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure", "expected"),
    (
        ("wrong_request_id", "invalid_proof"),
        ("wrong_operation", "invalid_proof"),
        ("wrong_resource", "malformed_envelope"),
    ),
)
async def test_mismatched_response_acknowledgements_are_rejected(
    capacity_client: SiteCapacityClient,
    site: FakeSite,
    failure: str,
    expected: str,
) -> None:
    """An answer bound to another request than the one sent does not verify; one
    stating a resource the no-target request never stated covers components the
    request's answer does not."""
    if failure == "wrong_request_id":
        site.response_request_id = "different"
    elif failure == "wrong_operation":
        site.response_operation = "capacity_probe"
    else:
        site.response_resource = "different"

    with pytest.raises(SiteCapacityAuthenticationError, match=expected):
        await capacity_client.snapshot(request_id=f"ack-{failure}")


@pytest.mark.asyncio
async def test_wrong_authority_principal_is_rejected(
    site: FakeSite, signer_pair: tuple[Signer, Signer]
) -> None:
    caller, _ = signer_pair
    unexpected = Ed25519Signer(b"\x33" * 32)
    client = SiteCapacityClient(
        "http://site-authority:8081",
        caller,
        TrustedIdentitySet(identities=(unexpected.identity,)),
        transport=site.transport(),
    )
    with pytest.raises(SiteCapacityAuthenticationError, match="wrong_principal"):
        await client.snapshot(request_id="wrong-authority")


@pytest.mark.asyncio
async def test_authority_rotation_overlap_then_retired_identity_removal(
    site: FakeSite, signer_pair: tuple[Signer, Signer]
) -> None:
    caller, old_authority = signer_pair
    new_authority: Signer
    if old_authority.identity.scheme.value == "ed25519":
        new_authority = Eip191Signer(b"\x33" * 32)
    else:
        new_authority = Ed25519Signer(b"\x33" * 32)

    overlap = SiteCapacityClient(
        "http://site-authority:8081",
        caller,
        TrustedIdentitySet(
            identities=(old_authority.identity, new_authority.identity)
        ),
        transport=site.transport(),
    )
    await overlap.snapshot(request_id="rotation-old")
    site.authority = new_authority
    await overlap.snapshot(request_id="rotation-new")

    retired = SiteCapacityClient(
        "http://site-authority:8081",
        caller,
        TrustedIdentitySet(identities=(new_authority.identity,)),
        transport=site.transport(),
    )
    site.authority = old_authority
    with pytest.raises(SiteCapacityAuthenticationError, match="wrong_principal"):
        await retired.snapshot(request_id="retired-old")
    site.authority = new_authority
    await retired.snapshot(request_id="retired-new")


@pytest.mark.parametrize("client_type", (SiteCapacityClient, SiteCapacityAdminClient))
@pytest.mark.asyncio
async def test_a_trust_provider_is_read_per_request_so_a_rotation_reaches_a_live_client(
    site: FakeSite,
    signer_pair: tuple[Signer, Signer],
    client_type: type[SiteCapacityClient] | type[SiteCapacityAdminClient],
) -> None:
    """One client follows a rotation from overlap to retirement, never rebuilt."""
    caller, old_authority = signer_pair
    new_authority = Ed25519Signer(b"\x33" * 32)
    trusted = [TrustedIdentitySet(identities=(old_authority.identity,))]
    reads: list[TrustedIdentitySet] = []

    def provider() -> TrustedIdentitySet:
        reads.append(trusted[0])
        return trusted[0]

    client = client_type(
        "http://site-authority:8081",
        caller,
        provider,
        transport=site.transport(),
    )

    async def read(request_id: str) -> None:
        if isinstance(client, SiteCapacityAdminClient):
            await client.list_resources(request_id=request_id)
        else:
            await client.snapshot(request_id=request_id)

    await read("before-rotation")
    trusted[0] = TrustedIdentitySet(
        identities=(new_authority.identity, old_authority.identity)
    )
    await read("overlap-old")
    site.authority = new_authority
    await read("overlap-new")

    trusted[0] = TrustedIdentitySet(identities=(new_authority.identity,))
    await read("retired-new")
    site.authority = old_authority
    with pytest.raises(SiteCapacityAuthenticationError, match="wrong_principal"):
        await read("retired-old")

    assert len(reads) == 5


@pytest.mark.asyncio
async def test_a_failing_trust_provider_fails_the_request_closed_before_it_is_sent(
    site: FakeSite, signer_pair: tuple[Signer, Signer]
) -> None:
    caller, _ = signer_pair

    def unavailable() -> TrustedIdentitySet:
        raise RuntimeError("durable identity state is unavailable")

    def not_a_set() -> TrustedIdentitySet:
        return None  # type: ignore[return-value]

    for name, provider, expected in (
        ("unavailable", unavailable, "could not be resolved"),
        ("not-a-set", not_a_set, "no trusted identity set"),
    ):
        client = SiteCapacityClient(
            "http://site-authority:8081",
            caller,
            provider,
            transport=site.transport(),
        )
        with pytest.raises(SiteCapacityAuthenticationError, match=expected) as excinfo:
            await client.snapshot(request_id=f"provider-{name}")
        assert excinfo.value.status_code is None
    assert site.seen_requests == []


def test_expected_authorities_must_be_a_trusted_set_or_a_provider(
    signer_pair: tuple[Signer, Signer],
) -> None:
    caller, authority = signer_pair
    with pytest.raises(TypeError, match="callable returning one"):
        SiteCapacityClient(
            "http://site-authority:8081",
            caller,
            (authority.identity,),  # type: ignore[arg-type]
        )


@pytest.mark.asyncio
async def test_an_answer_signed_under_another_profile_is_rejected(
    capacity_client: SiteCapacityClient, site: FakeSite
) -> None:
    site.response_tag = "arkhai.market-response-signature.v1"

    with pytest.raises(SiteCapacityAuthenticationError, match="unsupported_version") as excinfo:
        await capacity_client.snapshot(request_id="protocol-unknown")
    assert not isinstance(excinfo.value, SiteCapacityUnauthenticatedResponseError)


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", (200, 405))
async def test_an_answer_with_no_response_authentication_is_reported_unauthenticated(
    signer_pair: tuple[Signer, Signer], status_code: int
) -> None:
    """Refused, and reported by status alone.

    The unsigned answer's body and headers carry text that must not reach the
    report: whatever sent it, the client cannot tell what it says is true.
    """
    caller, authority = signer_pair
    sent: list[httpx.Request] = []

    def unsigned(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(
            status_code,
            json={"detail": "body-canary"},
            headers={"Allow": "header-canary"},
        )

    client = SiteCapacityClient(
        "http://site-authority:8081",
        caller,
        TrustedIdentitySet(identities=(authority.identity,)),
        transport=httpx.MockTransport(unsigned),
    )
    with pytest.raises(SiteCapacityUnauthenticatedResponseError) as excinfo:
        await client.snapshot(request_id=f"unsigned-{status_code}")

    report = str(excinfo.value)
    assert excinfo.value.status_code == status_code
    assert f"HTTP {status_code}" in report
    assert "without response authentication" in report
    request_signature = sent[0].headers["Signature"]
    for leaked in ("body-canary", "header-canary", request_signature):
        assert leaked not in report


@pytest.mark.asyncio
async def test_ed25519_client_construction_needs_no_wallet_or_chain_configuration() -> None:
    caller = Ed25519Signer(b"\x44" * 32)
    authority = Ed25519Signer(b"\x55" * 32)
    site = FakeSite(
        caller=caller,
        authority=authority,
        deliverable_modes={"vm"},
    )
    site.add_resource("ed-resource", 1)
    client = SiteCapacityClient(
        "http://site-authority:8081",
        caller,
        TrustedIdentitySet(identities=(authority.identity,)),
        transport=site.transport(),
    )

    assert (await client.snapshot(request_id="ed25519-no-wallet"))[0][
        "resource_id"
    ] == "ed-resource"


@pytest.mark.asyncio
async def test_admin_transport_failure_keeps_the_typed_error_contract(
    signer_pair: tuple[Signer, Signer]
) -> None:
    caller, authority = signer_pair

    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client = SiteCapacityAdminClient(
        "http://site-authority:8081",
        caller,
        TrustedIdentitySet(identities=(authority.identity,)),
        transport=httpx.MockTransport(fail),
    )
    with pytest.raises(SiteCapacityAdminClientError) as excinfo:
        await client.register_resource(
            "r1", total_units=1, request_id="transport-failure",
            pool_id="default",
        )

    assert excinfo.value.status_code is None
    assert "r1" in str(excinfo.value)


@pytest.mark.asyncio
async def test_an_unknown_or_refused_activation_surfaces_its_status(
    capacity_client: SiteCapacityClient,
) -> None:
    with pytest.raises(SiteCapacityClientError) as unknown:
        await capacity_client.activate_lease(capacity_reservation_id="missing")
    assert unknown.value.status_code == 404

    held = (await capacity_client.reserve(
        placement_key="neg-held:hold",
        claim={"offering_mode": "vm", "gpu_count": 1}, deal_ref={},
    ))["capacity_reservation_id"]
    with pytest.raises(SiteCapacityClientError) as refused:
        await capacity_client.activate_lease(capacity_reservation_id=held)
    assert refused.value.status_code == 409


@pytest.mark.asyncio
async def test_commit_requires_a_reservation_id(
    capacity_client: SiteCapacityClient,
) -> None:
    with pytest.raises(ValueError, match="capacity_reservation_id"):
        await capacity_client.commit(capacity_reservation_id=None)


@pytest.mark.asyncio
async def test_caller_role_is_signed_and_only_seller_or_admin_is_accepted(
    signer_pair: tuple[Signer, Signer],
) -> None:
    """An operator signs as ``admin``; the default stays the seller's role."""
    caller, authority = signer_pair
    seen: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["Market-Role"])
        return httpx.Response(503)

    for role in ("seller", "admin"):
        client = SiteCapacityAdminClient(
            "http://site-authority:8081",
            caller,
            TrustedIdentitySet(identities=(authority.identity,)),
            transport=httpx.MockTransport(handler),
            caller_role=role,
        )
        with pytest.raises(SiteCapacityAdminClientError):
            await client.list_resources()
    assert seen == ["seller", "admin"]
    with pytest.raises(ValueError, match="caller_role"):
        SiteCapacityClient(
            "http://site-authority:8081",
            caller,
            TrustedIdentitySet(identities=(authority.identity,)),
            caller_role="service",
        )
