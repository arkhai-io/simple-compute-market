"""The family client signs every request and verifies every response.

Every signer seed here (a repeated byte) is a deterministic development key that
must never be used on a public network.
"""

import hashlib
import json

import httpx
import pytest
from doubled_authority import START, Admission, DoubledAuthority, signed_json
from market_identity import (
    EMPTY_BODY,
    Ed25519Signer,
    Eip191Signer,
    RequestBinding,
    RotationIntent,
    TrustedIdentitySet,
    sign_rotation,
)
from compute_provisioning_client import (
    ComputeProvisioningClient,
    ComputeProvisioningAuthenticationError,
    ComputeProvisioningError,
    ComputeProvisioningUnauthenticatedResponseError,
    SyncComputeProvisioningClient,
)
from compute_provisioning_contracts import (
    PROVISIONING_ROUTE_TABLE,
    ConvergenceCycleResponse,
    HostDefinitionsImportResponse,
    HostUpdate,
    LeaseCheckResponse,
    PrincipalRotationResponse,
    TimeSettingResponse,
    assemble_provisioning_route_table,
)


_ROUTES = (
    ("GET", "/api/v1/contract/leases/reservation-1", EMPTY_BODY),
    ("POST", "/api/v1/contract/leases/reservation-1/terminate", {}),
    ("POST", "/api/v1/fulfillment/schedule", {"capacity_reservation_id": "reservation-1"}),
    ("POST", "/api/v1/fulfillment/begin", {"capacity_reservation_id": "reservation-1"}),
    ("POST", "/api/v1/fulfillment/fulfillment-1/begin-teardown", {}),
    ("GET", "/api/v1/fulfillment/fulfillment-1/status", EMPTY_BODY),
    ("GET", "/api/v1/fulfillment/fulfillment-1/result", EMPTY_BODY),
)


# Routes only the administrator may call: the lease list and the operator's
# release controls.
_ADMIN_ROUTES = (
    ("GET", "/api/v1/contract/leases", EMPTY_BODY),
    ("POST", "/api/v1/contract/leases/reservation-1/release-oversight", {}),
    ("POST", "/api/v1/contract/leases/reservation-1/retry-release", {}),
    ("POST", "/api/v1/contract/leases/reservation-1/force-release", {}),
)


def _trusting(*signers):
    return TrustedIdentitySet(identities=tuple(signer.identity for signer in signers))


@pytest.mark.parametrize(
    ("caller", "authority"),
    (
        (Ed25519Signer(b"\x11" * 32), Ed25519Signer(b"\x12" * 32)),
        (Eip191Signer(b"\x21" * 32), Eip191Signer(b"\x22" * 32)),
    ),
)
@pytest.mark.parametrize(
    ("role", "method", "path", "body"),
    [("seller", *route) for route in _ROUTES]
    + [("admin", *route) for route in _ROUTES + _ADMIN_ROUTES],
)
@pytest.mark.asyncio
async def test_client_signs_every_route_and_pins_signed_responses(
    caller,
    authority,
    role,
    method,
    path,
    body,
):
    service = DoubledAuthority(authority, caller)
    async with ComputeProvisioningClient(
        "http://provisioner",
        signer=caller,
        caller_role=role,
        expected_authorities=_trusting(authority),
        transport=service.transport,
    ) as client:
        assert await client.authenticated_request(
            method,
            path,
            body,
            request_id="request-1",
        ) == {"ok": True}

    [admitted] = service.admitted
    contract, resource = PROVISIONING_ROUTE_TABLE.resolve(
        method, path, None if body is EMPTY_BODY else body
    )
    verified = admitted.verified
    assert (verified.role, verified.request_id) == (role, "request-1")
    assert (verified.operation, verified.resource) == (contract.operation, resource)
    assert ("Market-Resource" in admitted.request.headers) is contract.has_target
    assert verified.audience == (authority.identity,)
    assert verified.body_digest == hashlib.sha256(admitted.request.content).hexdigest()


def _answering_for_another_principal(binding, admission):
    return signed_json(Ed25519Signer(b"\x31" * 32), 200, {"ok": True}, binding)


def _answering_another_request(binding, admission):
    another = binding.model_copy(update={"request_id": "another-request"})
    return signed_json(Ed25519Signer(b"\x12" * 32), 200, {"ok": True}, another)


def _answering_another_body(binding, admission):
    signed = signed_json(Ed25519Signer(b"\x12" * 32), 200, {"ok": True}, binding)
    return httpx.Response(200, content=b'{"ok":false}', headers=signed.headers)


def _answering_unsigned(binding, admission):
    return httpx.Response(200, json={"ok": True})


@pytest.mark.parametrize(
    ("respond", "code"),
    (
        (_answering_for_another_principal, "wrong_principal"),
        (_answering_another_request, "invalid_proof"),
        (_answering_another_body, "body_hash_mismatch"),
        (_answering_unsigned, None),
    ),
    ids=("another-principal", "another-request", "another-body", "unsigned"),
)
@pytest.mark.asyncio
async def test_client_rejects_wrong_authority_binding_body_and_unsigned_response(respond, code):
    caller = Ed25519Signer(b"\x11" * 32)
    authority = Ed25519Signer(b"\x12" * 32)
    service = DoubledAuthority(authority, caller, respond=respond)
    async with ComputeProvisioningClient(
        "http://provisioner",
        signer=caller,
        caller_role="seller",
        expected_authorities=_trusting(authority),
        transport=service.transport,
    ) as client:
        with pytest.raises(ComputeProvisioningAuthenticationError) as refused:
            await client.authenticated_request(
                "POST",
                "/api/v1/fulfillment/begin",
                {"capacity_reservation_id": "reservation-1"},
                request_id="request-1",
            )
    # Only the answer with no proof at all is reported as unauthenticated; one
    # from another principal, bound to another request, or over another body
    # keeps its verification result.
    assert isinstance(
        refused.value, ComputeProvisioningUnauthenticatedResponseError
    ) is (code is None)
    if code is not None:
        assert code in str(refused.value)


@pytest.mark.parametrize(
    ("caller", "authority"),
    [
        (Ed25519Signer(b"\x11" * 32), Ed25519Signer(b"\x12" * 32)),
        (Eip191Signer(b"\x21" * 32), Eip191Signer(b"\x22" * 32)),
    ],
)
@pytest.mark.asyncio
async def test_client_exact_retry_fresh_signs_and_changed_reuse_fails_closed(
    clock,
    caller,
    authority,
):
    service = DoubledAuthority(authority, caller)
    body = {"capacity_reservation_id": "reservation-1"}
    async with ComputeProvisioningClient(
        "http://provisioner",
        signer=caller,
        caller_role="seller",
        expected_authorities=_trusting(authority),
        transport=service.transport,
    ) as client:
        await client.authenticated_request(
            "POST", "/api/v1/fulfillment/begin", body, request_id="durable-request"
        )
        clock.set(START + 1)
        await client.authenticated_request(
            "POST", "/api/v1/fulfillment/begin", body, request_id="durable-request"
        )
        with pytest.raises(ValueError, match="changed request content"):
            await client.authenticated_request(
                "POST",
                "/api/v1/fulfillment/begin",
                {"capacity_reservation_id": "reservation-2"},
                request_id="durable-request",
            )

    first, retry = (admission.verified for admission in service.admitted)
    assert (first.created, retry.created) == (START, START + 1)
    assert first.proof != retry.proof
    first_headers, retry_headers = (admission.request.headers for admission in service.admitted)
    assert first_headers["Signature-Input"] != retry_headers["Signature-Input"]
    assert first_headers["Signature"] != retry_headers["Signature"]


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.asyncio
async def test_an_exact_retry_under_the_same_request_id_repeats_its_origin(clock, variant):
    """A retry is signed afresh, at a later instant, under the origin of the
    request it repeats; a new request ID takes a new origin."""
    caller = Ed25519Signer(b"\x11" * 32)
    authority = Ed25519Signer(b"\x12" * 32)
    service = DoubledAuthority(authority, caller)
    client = _client(
        variant, caller=caller, expected_authorities=_trusting(authority), transport=service.transport
    )
    try:
        await _call(client, "durable-read")
        clock.set(START + 40)
        await _call(client, "durable-read")
        await _call(client, "another-read")
    finally:
        await _close(client)

    origins = [admission.request.headers["Market-Request-Origin"] for admission in service.admitted]
    assert origins == [str(START), str(START), str(START + 40)]
    assert [admission.verified.created for admission in service.admitted] == [START, START + 40, START + 40]


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.asyncio
async def test_a_request_whose_operation_has_no_target_states_no_resource(variant):
    """The lease list acts on no one lease: its request carries no
    ``Market-Resource``, and its answer verifies against a binding with none."""
    admin = Ed25519Signer(b"\x13" * 32)
    authority = Ed25519Signer(b"\x12" * 32)
    service = DoubledAuthority(authority, admin)
    client_type = ComputeProvisioningClient if variant == "async" else SyncComputeProvisioningClient
    client = client_type(
        "http://provisioner",
        signer=admin,
        caller_role="admin",
        expected_authorities=_trusting(authority),
        transport=service.transport,
    )
    try:
        result = client.authenticated_request("GET", "/api/v1/contract/leases")
        if variant == "async":
            result = await result
    finally:
        await _close(client)

    assert result == {"ok": True}
    [admitted] = service.admitted
    assert "Market-Resource" not in admitted.request.headers
    assert (admitted.verified.operation, admitted.verified.resource) == ("provisioning_lease_list", None)


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.asyncio
async def test_the_query_is_sent_as_it_was_signed_and_covered(variant):
    """Values travel as the strings signed: a boolean as ``true``, a space as
    ``%20``, an omitted value not at all; the authority verifies the raw query
    it received."""
    admin = Ed25519Signer(b"\x13" * 32)
    authority = Ed25519Signer(b"\x12" * 32)
    service = DoubledAuthority(authority, admin)
    client_type = ComputeProvisioningClient if variant == "async" else SyncComputeProvisioningClient
    client = client_type(
        "http://provisioner",
        signer=admin,
        caller_role="admin",
        expected_authorities=_trusting(authority),
        transport=service.transport,
    )
    try:
        result = client.authenticated_request(
            "GET",
            "/api/v1/contract/leases",
            query={"status": "active", "offering_mode": "spot market", "drained": True, "offset": None},
        )
        if variant == "async":
            result = await result
    finally:
        await _close(client)

    assert result == {"ok": True}
    [admitted] = service.admitted
    sent = "status=active&offering_mode=spot%20market&drained=true"
    assert admitted.request.url.query == sent.encode("ascii")
    assert admitted.verified.query == "?" + sent


def _altering_the_query(request: httpx.Request) -> httpx.Request:
    altered = request.url.copy_with(query=request.url.query.replace(b"active", b"retired"))
    return httpx.Request(request.method, altered, headers=request.headers, content=request.content)


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.asyncio
async def test_a_query_altered_after_signing_fails_verification_at_the_authority(variant):
    admin = Ed25519Signer(b"\x13" * 32)
    authority = Ed25519Signer(b"\x12" * 32)
    service = DoubledAuthority(authority, admin, tamper=_altering_the_query)
    client_type = ComputeProvisioningClient if variant == "async" else SyncComputeProvisioningClient
    client = client_type(
        "http://provisioner",
        signer=admin,
        caller_role="admin",
        expected_authorities=_trusting(authority),
        transport=service.transport,
    )
    try:
        with pytest.raises(ComputeProvisioningError) as refused:
            result = client.authenticated_request(
                "GET", "/api/v1/contract/leases", query={"status": "active"}
            )
            if variant == "async":
                await result
    finally:
        await _close(client)

    assert refused.value.status_code == 401
    assert service.refused == ["invalid_proof"]
    assert service.admitted == []


_UPLOAD = {
    "method": "POST",
    "path": r"/api/v1/example/uploads/(?P<upload_id>[^/]+)",
    "operation": "provisioning_example_upload",
    "roles": ("admin",),
    "path_resource": "upload_id",
    "exact_retry": "recorded",
}


def _flipping_a_body_byte(request: httpx.Request) -> httpx.Request:
    content = request.content.replace(b"inventory", b"Inventory")
    return httpx.Request(request.method, request.url, headers=request.headers, content=content)


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.parametrize(
    ("tamper", "refused"),
    ((None, []), (_flipping_a_body_byte, ["body_hash_mismatch"])),
    ids=("as-sent", "altered"),
)
@pytest.mark.asyncio
async def test_a_multipart_request_is_signed_over_the_exact_bytes_sent(variant, tamper, refused):
    admin = Ed25519Signer(b"\x13" * 32)
    authority = Ed25519Signer(b"\x12" * 32)
    service = DoubledAuthority(
        authority,
        admin,
        table=assemble_provisioning_route_table((_UPLOAD,)),
        tamper=tamper,
    )
    client_type = ComputeProvisioningClient if variant == "async" else SyncComputeProvisioningClient
    client = client_type(
        "http://provisioner",
        signer=admin,
        caller_role="admin",
        expected_authorities=_trusting(authority),
        transport=service.transport,
    )
    try:
        result = client.authenticated_request(
            "POST",
            "/api/v1/example/uploads/upload-1",
            files={"document": ("hosts.yaml", b"hosts: [inventory]\n", "application/yaml")},
            data={"validate_only": "true"},
            route=_UPLOAD,
        )
        if variant == "async":
            result = await result
        outcome = result
    except ComputeProvisioningError as error:
        outcome = error
    finally:
        await _close(client)

    assert service.refused == refused
    if not refused:
        assert outcome == {"ok": True}
        [admitted] = service.admitted
        assert admitted.request.headers["content-type"].startswith("multipart/form-data; boundary=")
        assert b"hosts: [inventory]" in admitted.request.content
        assert admitted.verified.body_digest == hashlib.sha256(admitted.request.content).hexdigest()
        assert admitted.verified.resource == "upload-1"
    else:
        assert isinstance(outcome, ComputeProvisioningError) and outcome.status_code == 401


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.asyncio
async def test_an_unsigned_405_is_refused_and_reported_as_unauthenticated(variant):
    """The client and service route tables differ: the service answers an
    unsigned 405, and the report names its status and nothing it said."""
    caller = Ed25519Signer(b"\x11" * 32)
    authority = Ed25519Signer(b"\x12" * 32)
    sent: list[httpx.Request] = []

    def unsigned(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(
            405, json={"detail": "body-canary"}, headers={"Allow": "header-canary"}
        )

    client = _client(
        variant,
        caller=caller,
        expected_authorities=_trusting(authority),
        transport=httpx.MockTransport(unsigned),
    )
    try:
        with pytest.raises(ComputeProvisioningUnauthenticatedResponseError) as refused:
            await _call(client, "table-drift")
    finally:
        await _close(client)

    report = str(refused.value)
    assert refused.value.status_code == 405
    assert "HTTP 405" in report and "without response authentication" in report
    for leaked in ("body-canary", "header-canary", sent[0].headers["Signature"]):
        assert leaked not in report


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.asyncio
async def test_a_bad_response_proof_is_not_reported_as_unauthenticated(variant):
    """Every authentication header present, its proof one the authority made
    for another lease: refused for the proof, not as an unauthenticated answer."""
    caller = Ed25519Signer(b"\x11" * 32)
    authority = Ed25519Signer(b"\x12" * 32)

    def forged(request: httpx.Request) -> httpx.Response:
        binding = RequestBinding(
            method=request.method,
            operation=request.headers["Market-Operation"],
            resource="another-reservation",
            request_id=request.headers["Market-Request-ID"],
        )
        return signed_json(authority, 200, {}, binding)

    client = _client(
        variant,
        caller=caller,
        expected_authorities=_trusting(authority),
        transport=httpx.MockTransport(forged),
    )
    try:
        with pytest.raises(ComputeProvisioningAuthenticationError) as refused:
            await _call(client, "forged")
    finally:
        await _close(client)

    assert not isinstance(refused.value, ComputeProvisioningUnauthenticatedResponseError)
    assert "authentication failed" in str(refused.value)


async def _call(client, request_id):
    """One signed lease read, through either client variant."""

    response = client.authenticated_request(
        "GET", "/api/v1/contract/leases/reservation-1", request_id=request_id
    )
    if isinstance(client, ComputeProvisioningClient):
        return await response
    return response


async def _close(client):
    closed = client.close()
    if isinstance(client, ComputeProvisioningClient):
        await closed


def _client(variant, *, caller, expected_authorities, transport):
    client_type = (
        ComputeProvisioningClient if variant == "async" else SyncComputeProvisioningClient
    )
    return client_type(
        "http://provisioner",
        signer=caller,
        caller_role="seller",
        expected_authorities=expected_authorities,
        transport=transport,
    )


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.asyncio
async def test_a_trust_provider_is_read_per_request_so_a_rotation_reaches_a_live_client(
    variant,
):
    """One client follows a rotation from overlap to retirement, never rebuilt:
    each request names the trust read for it as its audience, and its answer is
    held to that trust."""
    caller = Ed25519Signer(b"\x11" * 32)
    old_authority = Ed25519Signer(b"\x12" * 32)
    new_authority = Eip191Signer(b"\x22" * 32)
    services = {
        "old": DoubledAuthority(old_authority, caller),
        "new": DoubledAuthority(new_authority, caller),
    }
    serving = ["old"]
    trusted = [_trusting(old_authority)]
    reads = []

    def provider():
        reads.append(trusted[0])
        return trusted[0]

    def handler(request):
        return services[serving[0]].handle(request)

    client = _client(
        variant,
        caller=caller,
        expected_authorities=provider,
        transport=httpx.MockTransport(handler),
    )
    assert await _call(client, "before-rotation") == {"ok": True}
    trusted[0] = _trusting(new_authority, old_authority)
    assert await _call(client, "overlap-old") == {"ok": True}
    serving[0] = "new"
    assert await _call(client, "overlap-new") == {"ok": True}

    trusted[0] = _trusting(new_authority)
    assert await _call(client, "retired-new") == {"ok": True}
    serving[0] = "old"
    # The retired authority refuses a request whose audience omits it, and
    # its signed refusal is not one the client trusts.
    with pytest.raises(ComputeProvisioningAuthenticationError, match="wrong_principal"):
        await _call(client, "retired-old")
    await _close(client)

    assert len(reads) == 5
    audiences = [
        admission.verified.audience
        for name in ("old", "new")
        for admission in services[name].admitted
    ]
    assert audiences == [
        (old_authority.identity,),
        (new_authority.identity, old_authority.identity),
        (new_authority.identity, old_authority.identity),
        (new_authority.identity,),
    ]
    assert services["old"].refused == ["audience_mismatch"]


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.asyncio
async def test_a_failing_trust_provider_fails_the_request_closed_before_it_is_sent(variant):
    caller = Ed25519Signer(b"\x11" * 32)
    authority = Ed25519Signer(b"\x12" * 32)

    def unavailable():
        raise RuntimeError("durable identity state is unavailable")

    def not_a_set():
        return None

    for name, provider, expected in (
        ("unavailable", unavailable, "could not be resolved"),
        ("not-a-set", not_a_set, "no trusted identity set"),
    ):
        service = DoubledAuthority(authority, caller)
        client = _client(
            variant,
            caller=caller,
            expected_authorities=provider,
            transport=service.transport,
        )
        with pytest.raises(ComputeProvisioningAuthenticationError, match=expected) as excinfo:
            await _call(client, f"provider-{name}")
        await _close(client)
        assert excinfo.value.status_code is None
        assert service.admitted == [] and service.refused == []


def test_expected_authorities_must_be_a_trusted_set_or_a_provider():
    caller = Ed25519Signer(b"\x11" * 32)
    with pytest.raises(TypeError, match="callable returning one"):
        SyncComputeProvisioningClient(
            "http://provisioner",
            signer=caller,
            caller_role="seller",
            expected_authorities=(caller.identity,),
        )


@pytest.mark.asyncio
async def test_rotation_is_the_administrator_s_and_a_seller_cannot_sign_it():
    admin = Ed25519Signer(b"\x13" * 32)
    authority = Ed25519Signer(b"\x11" * 32)
    replacement = Eip191Signer(b"\x23" * 32)
    rotation = sign_rotation(
        current_signer=admin,
        replacement_signer=replacement,
        intent=RotationIntent(
            current=admin.identity,
            replacement=replacement.identity,
            subject="provisioning:admin",
            authority="provisioning",
            nonce="rotate-admin-1",
            overlap_seconds=60,
            expires_at=2_000_000_000,
        ),
    )
    answer = {
        "role": "admin",
        "generation": 2,
        "current_valid_until": "2026-01-01T00:01:00+00:00",
        "replacement": replacement.identity.model_dump(mode="json"),
    }
    async with ComputeProvisioningClient(
        "http://provisioner",
        signer=admin,
        caller_role="admin",
        expected_authorities=_trusting(authority),
        transport=DoubledAuthority(authority, admin, answer=answer).transport,
    ) as client:
        rotated = await client.rotate_trusted_principal(
            "admin",
            rotation,
            request_id="rotate-1",
        )
        assert rotated == PrincipalRotationResponse.model_validate(answer)
        assert rotated.replacement == replacement.identity
    seller_service = DoubledAuthority(authority, admin)
    async with ComputeProvisioningClient(
        "http://provisioner",
        signer=admin,
        caller_role="seller",
        expected_authorities=_trusting(authority),
        transport=seller_service.transport,
    ) as seller:
        with pytest.raises(ComputeProvisioningAuthenticationError):
            await seller.rotate_trusted_principal(
                "admin",
                rotation,
                request_id="wrong-role",
            )
    assert seller_service.admitted == [] and seller_service.refused == []


_DIAGNOSTICS = {
    "per_state": {
        "dispatch_pending": {
            "total": 1,
            "actively_claimed": 0,
            "expired_claims": 0,
            "oldest_row_age_seconds": 2.5,
            "max_attempt_count": 1,
        }
    },
    "failed_count": 0,
    "teardown_failed_count": 0,
}


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.parametrize(
    ("call", "answer", "model"),
    [
        (
            "check_leases",
            {"checked": 1, "released": 0, "release_failed": 0, "skipped": 2},
            LeaseCheckResponse,
        ),
        (
            "run_fulfillment_convergence_cycle",
            {"before": _DIAGNOSTICS, "after": _DIAGNOSTICS},
            ConvergenceCycleResponse,
        ),
        (
            "advance_fulfillment_convergence_cycle",
            {"before": _DIAGNOSTICS, "after": _DIAGNOSTICS},
            ConvergenceCycleResponse,
        ),
    ],
)
@pytest.mark.asyncio
async def test_each_worker_control_answers_its_model(variant, call, answer, model):
    admin = Ed25519Signer(b"\x11" * 32)
    authority = Ed25519Signer(b"\x12" * 32)
    client_type = (
        ComputeProvisioningClient if variant == "async" else SyncComputeProvisioningClient
    )
    client = client_type(
        "http://provisioner",
        signer=admin,
        caller_role="admin",
        expected_authorities=_trusting(authority),
        transport=DoubledAuthority(authority, admin, answer=answer).transport,
    )
    try:
        result = getattr(client, call)()
        if variant == "async":
            result = await result
    finally:
        await _close(client)

    assert result == model.model_validate(answer)


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.asyncio
async def test_the_time_setting_answers_its_model(variant):
    admin = Ed25519Signer(b"\x11" * 32)
    authority = Ed25519Signer(b"\x12" * 32)
    answer = {"source": "injected", "now": 1794822300}
    client_type = (
        ComputeProvisioningClient if variant == "async" else SyncComputeProvisioningClient
    )
    client = client_type(
        "http://provisioner",
        signer=admin,
        caller_role="admin",
        expected_authorities=_trusting(authority),
        transport=DoubledAuthority(authority, admin, answer=answer).transport,
    )
    try:
        result = client.set_time(1794822300)
        if variant == "async":
            result = await result
    finally:
        await _close(client)

    assert result == TimeSettingResponse.model_validate(answer)


_LEASE_GET = {
    "method": "GET",
    "path": r"/api/v1/example/leases/(?P<lease_id>[^/]+)",
    "operation": "provisioning_example_lease_get",
    "roles": ("admin",),
    "path_resource": "lease_id",
    "exact_retry": "rerun",
}


@pytest.mark.asyncio
async def test_the_client_signs_a_route_its_caller_names() -> None:
    caller = Ed25519Signer(b"\x51" * 32)
    authority = Ed25519Signer(b"\x52" * 32)
    service = DoubledAuthority(
        authority, caller, table=assemble_provisioning_route_table((_LEASE_GET,))
    )
    async with ComputeProvisioningClient(
        "http://provisioner",
        signer=caller,
        caller_role="admin",
        expected_authorities=_trusting(authority),
        transport=service.transport,
    ) as client:
        assert await client.authenticated_request(
            "GET", "/api/v1/example/leases/lease-1", route=_LEASE_GET
        ) == {"ok": True}
        with pytest.raises(ValueError, match="does not describe"):
            await client.authenticated_request(
                "GET", "/api/v1/elsewhere/lease-1", route=_LEASE_GET
            )

    assert [
        (a.verified.role, a.request.url.path, a.verified.operation, a.verified.resource)
        for a in service.admitted
    ] == [("admin", "/api/v1/example/leases/lease-1", "provisioning_example_lease_get", "lease-1")]


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.parametrize(
    ("update", "body"),
    (
        (HostUpdate(pool_id=None), {"pool_id": None}),
        (HostUpdate(pool_id="gpu"), {"pool_id": "gpu"}),
        (HostUpdate(enabled=False), {"enabled": False}),
        (HostUpdate(), {}),
    ),
)
@pytest.mark.asyncio
async def test_a_host_update_sends_exactly_the_fields_its_caller_set(variant, update, body):
    """An explicit ``pool_id=None`` unplaces a host, so it is sent as ``null``;
    an omitted pool is not sent at all, so the host keeps its pool."""
    sent: list = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(500)

    caller = Ed25519Signer(b"\x61" * 32)
    client_type = (
        ComputeProvisioningClient if variant == "async" else SyncComputeProvisioningClient
    )
    client = client_type(
        "http://provisioner",
        signer=caller,
        caller_role="admin",
        expected_authorities=_trusting(caller),
        transport=httpx.MockTransport(handler),
    )
    # The fake authority answers unsigned, so the call fails after sending.
    with pytest.raises(ComputeProvisioningAuthenticationError):
        result = client.update_host("kvm1", update)
        if variant == "async":
            await result
    await _close(client)

    assert sent == [body]


_ADMIN = Ed25519Signer(b"\x71" * 32)
_AUTHORITY = Ed25519Signer(b"\x72" * 32)


def _answering(status, *, json_body=None, text=None):
    """An authority answering every request with ``status`` and one signed body,
    JSON or YAML text, recording each request it admits."""

    return DoubledAuthority(_AUTHORITY, _ADMIN, answer=json_body, status=status, text=text)


def _sent(service: DoubledAuthority) -> list:
    return [_request_of(admission) for admission in service.admitted]


def _request_of(admission: Admission):
    return (admission.request.method, admission.request.url.path, admission.body)


async def _as_admin(variant, service, method, *args, **kwargs):
    """``method`` called as the administrator, whose routes these are."""
    client_type = ComputeProvisioningClient if variant == "async" else SyncComputeProvisioningClient
    client = client_type(
        "http://provisioner",
        signer=_ADMIN,
        caller_role="admin",
        expected_authorities=_trusting(_AUTHORITY),
        transport=service.transport,
    )
    try:
        result = getattr(client, method)(*args, **kwargs)
        if variant == "async":
            result = await result
    finally:
        await _close(client)
    return result


_REFUSED = {
    "applied": False,
    "diff": {"created": ["kvm2"], "updated": [], "unchanged": []},
    "not_named": ["legacy"],
    "problems": [{"path": "hosts[1].pool_id", "code": "pool_change_refused", "message": "relay"}],
}


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.asyncio
async def test_the_host_export_is_the_document_s_text(variant):
    document = "hosts:\n- host_id: kvm1\n"
    service = _answering(200, text=document)

    exported = await _as_admin(variant, service, "export_hosts")

    assert exported == document
    assert _sent(service) == [("GET", "/api/v1/hosts/definitions/export", EMPTY_BODY)]


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.parametrize(
    ("status", "answer"),
    [(200, {**_REFUSED, "problems": []}), (200, _REFUSED), (422, {"detail": _REFUSED})],
    ids=["applied", "validated-with-problems", "refused"],
)
@pytest.mark.asyncio
async def test_a_host_definitions_import_answers_its_response_for_200_and_422(variant, status, answer):
    """A refused document is a response, not an error: the caller reads
    ``applied`` and ``problems`` whichever status carried them."""
    service = _answering(status, json_body=answer)

    response = await _as_admin(
        variant,
        service,
        "import_host_definitions",
        "hosts: []\n",
        validate_only=True,
    )

    assert response == HostDefinitionsImportResponse.model_validate(answer.get("detail", answer))
    assert _sent(service) == [
        ("POST", "/api/v1/hosts/definitions/import", {"yaml_text": "hosts: []\n", "validate_only": True})
    ]


@pytest.mark.parametrize("variant", ("async", "sync"))
@pytest.mark.parametrize(
    "detail", [[{"loc": ["body"], "msg": "bad"}], {"message": "refused"}], ids=["list", "mapping"]
)
@pytest.mark.asyncio
async def test_a_422_that_is_not_an_import_response_is_raised(variant, detail):
    with pytest.raises(ComputeProvisioningError) as refused:
        await _as_admin(
            variant,
            _answering(422, json_body={"detail": detail}),
            "import_host_definitions",
            "hosts: []\n",
        )

    assert refused.value.status_code == 422
