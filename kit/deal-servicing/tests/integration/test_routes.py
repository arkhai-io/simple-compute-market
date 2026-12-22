"""The lifecycle routes under a storefront's admission core.

Library integration: the router mounted on FastAPI, wrapped by a real admission
core over the servicing database's replay table, driven through the typed
clients -- the buyer's ``LifecycleClient`` and the administrator's
``SellerLifecycleClient`` over the storefront client. Raw requests are signed
only for rejection paths the typed clients deliberately cannot encode, and assert
the status and the storefront's signature, never a body field.
"""

import asyncio
import json
import uuid

import httpx
import injected_time
import pytest
from market_deal_lifecycle.acknowledgements import verify_end_acknowledgement
from market_deal_lifecycle.delivery import DeliveryPhase
from market_deal_lifecycle_client import LifecycleClient, LifecycleClientError
from market_deal_lifecycle_contracts.models import (
    Accepted, CommitMessage, EvidenceItem, HintMessage, ListDealsRequest, SubmitResponse,
)
from market_identity import (
    MarketRequest, RequestRecord, ResponseRecord, TrustedIdentitySet, VerificationCode, canonical_json,
    sign_market_request, verify_request_evidence, verify_response_evidence,
)

from lifecycle_app import administrator_client, lifecycle_app, verified_by
from market_deal_servicing import (
    Classification, DeliveryIngress, DeliveryRecord, EndSession, EvidenceSession, LifecycleRouteBinding,
    LifecycleRouteServices, PaidTerm, PhysicalResult, VerifiedSiteEnd,
)
from market_deal_servicing.evidence import transaction

# A fixed public instant every party here reads: the signing clients, the core and
# the servicing clock all take the installed source.
_NOW = 1_795_000_000


@pytest.fixture(autouse=True)
def injected_clock():
    previous = injected_time.installed()
    injected_time.install(injected_time.InjectedTime(_NOW))
    yield
    injected_time.install(previous)


@pytest.fixture
def routes(rig):
    now = injected_time.now()
    rig["clock"][0] = now
    with transaction(rig["path"]) as conn:
        conn.execute("UPDATE servicing_seller_deals SET deal=? WHERE negotiation_id='deal'",
                     (rig["deal"].model_copy(update={"dispute": None}).model_dump_json(),))
    api = rig["service"]()
    peers = []

    async def peer(message):
        peers.append(message.kind)
        return SubmitResponse(outcome=Accepted())

    physical = rig["physical"]
    physical.apply_end.return_value = PhysicalResult(done=True, progress="tearing_down")
    ingress = DeliveryIngress(
        rig["path"], clock=lambda: rig["clock"][0],
        verify_site=lambda nid, body, headers: VerifiedSiteEnd(
            event_id="report", capacity_reservation_id="reservation", ended_at=now,
            actor=rig["authority_signer"].identity, cause="site_failure",
        ),
        classify_site=lambda event, _: Classification(
            kind="provisioning_failure", evidence_refs=["site-event:" + event.event_id],
        ),
    )

    def binding(nid):
        if nid not in {"deal", "introduction"}:
            raise KeyError(nid)
        return LifecycleRouteBinding(agreement_digest="agreement-digest", buyer=rig["buyer"].identity, seller=rig["seller"].identity,
                                     settlement=nid != "introduction")

    services = LifecycleRouteServices(seller=api, binding=binding, peer=peer, ingress=ingress, end=rig["end"])
    administrators = TrustedIdentitySet(identities=(rig["authority_signer"].identity,))
    app, core = lifecycle_app(rig["path"], lambda: services, seller=rig["seller"], administrators=administrators)
    transport = httpx.ASGITransport(app=app)
    trust = TrustedIdentitySet(identities=(rig["seller"].identity,))

    async def raw(body, *, nid="deal", signer=rig["buyer"], role="buyer", operation="lifecycle_peer",
                  method="POST", url=None, request_id=None, query="", sent_query=None, resource="deal"):
        # Raw requests only exercise inputs the typed client deliberately cannot encode.
        request_id = request_id or uuid.uuid4().hex
        content = b"" if body is None else canonical_json(body)
        signed = sign_market_request(
            signer=signer, request=MarketRequest(
                method=method, role=role, operation=operation, resource=resource,
                request_id=request_id, origin=now,
            ), body=content, created=now, query=query, audience=trust,
        )
        if url is None:
            url = f"/api/v1/negotiations/{nid}/lifecycle" if role == "buyer" else f"/api/v1/admin/lifecycle/{nid}"
        target = url + (query if sent_query is None else sent_query)
        async with httpx.AsyncClient(transport=transport, base_url="http://fixture") as http:
            response = await http.request(method, target, content=content or None, headers=signed.headers)
        return response, request_id

    def signed(response, request_id, *, operation="lifecycle_peer", resource="deal", method="POST"):
        return verified_by(response, publishers=trust, method=method, operation=operation, resource=resource,
                           request_id=request_id, now=injected_time.now())

    def items():
        with transaction(rig["path"]) as conn:
            return list(EvidenceSession(conn).read("deal").items)

    return locals()


async def test_typed_peer_read_authentication_and_signature_binding(routes, rig):
    env = routes
    async with LifecycleClient("http://fixture", rig["buyer"], env["trust"], transport=env["transport"]) as client:
        assert (await client.commit(CommitMessage(
            negotiation_id="deal", operation_key="commit", commitment_ref="commitment",
        ))).outcome.status == "accepted"
        assert (await client.hint(HintMessage(negotiation_id="deal", operation_key="hint"))).outcome.status == "accepted"
        assert (await client.read("deal")).commitment_ref == "commitment"
        receipt = await client.end_delivery("deal", operation_key="end")
        verified = verify_end_acknowledgement(
            client.end_receipt("deal", "end"), negotiation_id="deal",
            buyer=rig["buyer"].identity, seller=rig["seller"].identity,
        )
        assert verified.receipt_at == receipt.receipt_at
    assert env["peers"] == ["commit", "hint"]
    # A principal other than the Agreement's buyer is admitted by the core's
    # buyer trust and refused by the route, answered signed.
    async with LifecycleClient("http://fixture", rig["authority_signer"], env["trust"], transport=env["transport"]) as wrong:
        with pytest.raises(LifecycleClientError, match="403"):
            await wrong.read("deal")
        with pytest.raises(LifecycleClientError, match="403"):
            await wrong.hint(HintMessage(negotiation_id="deal", operation_key="forged-hint"))
    async with LifecycleClient(
        "http://fixture", rig["buyer"], TrustedIdentitySet(identities=(rig["buyer"].identity,)),
        transport=env["transport"],
    ) as distrust:
        with pytest.raises(LifecycleClientError, match="authentication"):
            await distrust.read("deal")
    assert env["peers"] == ["commit", "hint"]


async def test_a_buyer_read_by_another_principal_is_a_signed_403_and_keeps_nothing(routes, rig):
    """Rejection path: the stranger's request is otherwise well formed."""
    before = routes["items"]()
    response, request_id = await routes["raw"](
        None, signer=rig["authority_signer"], operation="lifecycle_buyer_read", method="GET",
    )
    assert response.status_code == 403
    assert routes["signed"](response, request_id, operation="lifecycle_buyer_read", method="GET")
    assert routes["items"]() == before


async def test_refuses_relay_backdating_future_and_introduction_before_any_effect(routes, rig):
    raw, now = routes["raw"], routes["now"]
    request = {"kind": "end_delivery", "negotiation_id": "deal", "operation_key": "end"}
    for at in (now - 3600, now + 3600):
        response, request_id = await raw({**request, "at": at})
        assert response.status_code == 422 and routes["signed"](response, request_id)
    response, _ = await raw({"kind": "stop", "negotiation_id": "deal", "operation_key": "relay"})
    assert response.status_code == 422
    response, _ = await raw({**request, "negotiation_id": "introduction"}, nid="introduction", resource="introduction")
    assert response.status_code == 409
    # The buyer's key is no administrator: the core's trust refuses it.
    response, request_id = await raw({
        "kind": "delivery_end", "negotiation_id": "deal", "operation_key": "admin",
    }, role="admin", operation="lifecycle_submit")
    assert response.status_code == 403
    assert routes["signed"](response, request_id, operation="lifecycle_submit")
    rig["physical"].apply_end.assert_not_called()
    rig["payment"].submit.assert_not_called()
    rig["payment"].read.assert_not_called()


async def test_the_buyers_routes_refuse_the_administrator_under_its_own_role(routes, rig):
    """The storefronts mount these routes; a request signed under `admin` by
    an active administrator, over the buyer's own operation and resource, is
    refused on each, and nothing reaches the deal."""
    raw = routes["raw"]
    administrator = rig["authority_signer"]
    url = "/api/v1/negotiations/deal/lifecycle"
    submitted, _ = await raw(
        {"kind": "hint", "negotiation_id": "deal", "operation_key": "administrator-hint"},
        signer=administrator, role="admin", operation="lifecycle_peer", url=url,
    )
    read, _ = await raw(
        None, signer=administrator, role="admin", operation="lifecycle_buyer_read", method="GET", url=url,
    )
    assert (submitted.status_code, read.status_code) == (403, 403)
    assert routes["peers"] == []


async def test_outage_receipt_before_fulfillment_retry_and_owner_only_exact_reports(routes, rig):
    env = routes
    rig["payment"].read.side_effect = AssertionError("surrender must not read payments")
    async with LifecycleClient("http://fixture", rig["buyer"], env["trust"], transport=env["transport"]) as client:
        first = await client.end_delivery("deal", operation_key="end")
        rig["clock"][0] += 1
        second = await client.end_delivery("deal", operation_key="end")
        assert first.receipt_at == second.receipt_at == env["now"]
        assert second.delivery.progress == "tearing_down"
        assert rig["physical"].apply_end.await_count == 1
        report = b'{"site": "exact opaque bytes", "proof": "fixture proof"}'
        await asyncio.to_thread(env["ingress"].site_report, "deal", body=report, headers={"proof": "exact"})
        read = await client.read("deal")
        assert read.delivery.site_reports[0].body == report
        assert read.delivery.site_reports[0].headers == {"proof": "exact"}
    async with LifecycleClient("http://fixture", rig["authority_signer"], env["trust"], transport=env["transport"]) as wrong:
        with pytest.raises(LifecycleClientError, match="403"):
            await wrong.read("deal")


async def test_a_reused_request_id_is_refused_by_its_reservation_and_a_replay_re_runs(routes, rig):
    raw = routes["raw"]
    hint = {"kind": "hint", "negotiation_id": "deal", "operation_key": "hint"}
    first, request_id = await raw(hint)
    assert first.status_code == 200
    # The same request ID asking anything else, inside the skew, is changed reuse.
    changed, _ = await raw({**hint, "operation_key": "other"}, request_id=request_id)
    assert changed.status_code == 409 and routes["signed"](changed, request_id)
    # A copy of the request itself is its exact retry, which a re-run route
    # dispatches again: its domain recognises the hint's operation key.
    replay, _ = await raw(hint, request_id=request_id)
    assert replay.status_code == 200 and replay.content == first.content
    assert routes["peers"] == ["hint", "hint"]


async def test_the_administrators_list_states_no_resource_and_its_query_is_signed(routes, rig):
    env = routes
    storefront, seller = administrator_client(env["transport"], rig["authority_signer"], env["trust"])
    async with storefront:
        page = await seller.list(ListDealsRequest(limit=5))
        assert [deal.negotiation_id for deal in page.deals] == ["deal"]
        read = await seller.read("deal")
        assert read.negotiation_id == "deal"
    # Rejection path: an intermediary changed the signed page selector.
    altered, request_id = await env["raw"](
        None, signer=rig["authority_signer"], role="admin", operation="lifecycle_list", method="GET",
        url="/api/v1/admin/lifecycle", resource=None, query="?limit=5", sent_query="?limit=50",
    )
    assert altered.status_code == 401
    assert env["signed"](altered, request_id, operation="lifecycle_list", resource=None, method="GET")
    # A list stating a resource is not the list the route binds.
    stated, request_id = await env["raw"](
        None, signer=rig["authority_signer"], role="admin", operation="lifecycle_list", method="GET",
        url="/api/v1/admin/lifecycle", resource="deal",
    )
    assert stated.status_code == 400
    duplicate, _ = await env["raw"](
        None, signer=rig["authority_signer"], role="admin", operation="lifecycle_list", method="GET",
        url="/api/v1/admin/lifecycle", resource=None, query="?limit=5&limit=6",
    )
    assert duplicate.status_code == 422


async def test_each_evidence_item_verifies_through_the_evidence_verifiers_with_the_agreements_parties(routes, rig):
    env = routes
    async with LifecycleClient("http://fixture", rig["buyer"], env["trust"], transport=env["transport"]) as client:
        await client.hint(HintMessage(negotiation_id="deal", operation_key="hint"))
        await client.end_delivery("deal", operation_key="end")
    buyer = TrustedIdentitySet(identities=(rig["buyer"].identity,))
    seller = TrustedIdentitySet(identities=(rig["seller"].identity,))
    kept: dict[str, list[EvidenceItem]] = {}
    for item in env["items"]():
        kept.setdefault(item.evidence_id.split(":")[0], []).append(item)
        assert item.headers == {}
    assert sorted(kept) == ["buyer-end-envelope", "lifecycle-request", "lifecycle-response"]
    for item in kept["lifecycle-request"] + kept["buyer-end-envelope"]:
        record = RequestRecord.model_validate(item.context["request"])
        assert verify_request_evidence(
            record, body=item.body, trusted=buyer, expected_role="buyer",
            expected_operation="lifecycle_peer", expected_resource="deal",
        ).code == VerificationCode.VERIFIED
    assert len(kept["lifecycle-response"]) == 2  # the hint and the end
    for item in kept["lifecycle-response"]:
        record = ResponseRecord.model_validate(item.context["response"])
        assert verify_response_evidence(
            record, body=item.body, trusted=seller, expected_operation=record.operation,
            expected_resource="deal",
        ).code == VerificationCode.VERIFIED


async def test_a_dispute_submit_retried_after_its_credential_was_removed_is_answered_as_recorded(rig):
    """deal-lifecycle "A dispute submit is retried after its credential was removed"."""
    rig["clock"][0] = injected_time.now()
    rig["dispute"].submit.return_value = Accepted()
    rig["dispute"].supported_commands = frozenset({"dispute", "append"})
    rig["dispute"].validate_request.return_value = None
    services = LifecycleRouteServices(
        seller=rig["service"](), binding=lambda nid: LifecycleRouteBinding(agreement_digest="agreement-digest", 
            buyer=rig["buyer"].identity, seller=rig["seller"].identity, settlement=True,
        ), peer=None,  # type: ignore[arg-type]
    )
    administrators = TrustedIdentitySet(identities=(rig["authority_signer"].identity,))
    app, _ = lifecycle_app(rig["path"], lambda: services, seller=rig["seller"], administrators=administrators)
    trust = TrustedIdentitySet(identities=(rig["seller"].identity,))
    storefront, _ = administrator_client(httpx.ASGITransport(app=app), rig["authority_signer"], trust)
    command = {
        "negotiation_id": "deal", "kind": "append", "operation_key": "append-1",
        "payload": {"case_ref": "case-1", "items": []},
    }
    async with storefront:
        first = await storefront.authenticated_request(
            "POST", "/api/v1/admin/lifecycle/deal", role="admin", operation="lifecycle_submit",
            resource="deal", body=command, request_id="submit-1",
        )
        assert first["outcome"]["status"] == "accepted"
        rig["credentials"][0] = False
        retried = await storefront.authenticated_request(
            "POST", "/api/v1/admin/lifecycle/deal", role="admin", operation="lifecycle_submit",
            resource="deal", body=command, request_id="submit-1",
        )
        assert retried["outcome"]["status"] == "pending"
        assert "recorded" in retried["outcome"]["reason"]
        # A new submission is still governed by the credential.
        fresh = await storefront.authenticated_request(
            "POST", "/api/v1/admin/lifecycle/deal", role="admin", operation="lifecycle_submit",
            resource="deal", body={**command, "operation_key": "append-2"},
        )
        assert "credential is missing" in fresh["outcome"]["reason"]
    assert rig["dispute"].submit.await_count == 1


async def test_an_unknown_negotiation_is_a_signed_404(routes, rig):
    async with LifecycleClient("http://fixture", rig["buyer"], routes["trust"], transport=routes["transport"]) as client:
        with pytest.raises(LifecycleClientError, match="404"):
            await client.read("nowhere")


def test_a_request_without_request_identity_is_answered_unsigned(routes):
    async def send():
        async with httpx.AsyncClient(transport=routes["transport"], base_url="http://fixture") as http:
            return await http.get("/api/v1/negotiations/deal/lifecycle")

    response = asyncio.run(send())
    assert response.status_code in {400, 401}
    assert "signature" not in {name.lower() for name in response.headers}


def _client(env, signer):
    return LifecycleClient("http://fixture", signer, env["trust"], transport=env["transport"])


async def test_the_delivery_read_of_a_deal_ended_with_nothing_available_states_none_recorded(routes, rig):
    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        # The delivery deadline is 600: committed at 100 with 500 seconds allowed.
        ended = end.admit("deal", DeliveryPhase.RESERVE, end.read("deal").revision, now=700)
    assert ended.status == "ended"

    async with _client(routes, rig["buyer"]) as client:
        read = await client.delivery_record("deal")

    assert read.availability.state == "none_recorded" and read.availability.available_at is None
    assert (read.rule, read.paid_term_start, read.paid_term) == ("existing", None, None)
    assert read.recorded_end is not None and read.recorded_end.ended_at == 600
    assert (read.agreement_digest, read.commitment_ref) == ("agreement-digest", "commitment")
    assert (read.arming, read.verification) == (None, None)
    rig["payment"].read.assert_not_called()


async def test_the_delivery_read_carries_a_journaled_pass_and_first_availability(routes, rig):
    record = {
        "endpoint_sha256": "a" * 64, "tenant_user_sha256": "b" * 64, "buyer_key_sha256": "c" * 64,
        "observed_at": 200,
    }
    with transaction(rig["path"]) as conn:
        EvidenceSession(conn).put_assertion(
            "deal", evidence_id="delivery_verification:f1", kind="delivery_verification",
            record=record, recorded_at=200, instant="observed_at",
        )
    async with _client(routes, rig["buyer"]) as client:
        before = await client.delivery_record("deal")
        with transaction(rig["path"]) as conn:
            end = EndSession(conn)
            end.available("deal", at=220, expected_revision=end.read("deal").revision, now=220)
        after = await client.delivery_record("deal")

    assert before.availability.state == "none_recorded"
    assert json.loads(before.verification.body) == record
    assert (before.verification.headers, before.verification.context) == ({}, {})
    assert (after.availability.state, after.availability.available_at) == ("recorded", 220)


async def test_the_delivery_read_states_a_paid_term_from_availability(routes, rig):
    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        conn.execute("DELETE FROM servicing_delivery WHERE negotiation_id='deal'")
        end.register(DeliveryRecord(
            negotiation_id="deal", commitment_ref="commitment", seller=rig["seller"].identity,
            start_at=100, term_end=1000, committed_at=100,
            paid_term=PaidTerm(mode="verified_delivery", readiness_seconds=300, duration_seconds=500),
        ))
        end.available("deal", at=220, expected_revision=end.read("deal").revision, now=220)

    async with _client(routes, rig["buyer"]) as client:
        read = await client.delivery_record("deal")

    assert (read.rule, read.paid_term_start) == ("paid_term.v1", "verified_delivery")
    assert (read.paid_term.start, read.paid_term.end) == (220, 720)


async def test_the_delivery_read_is_refused_to_any_principal_but_the_agreements_buyer(routes, rig):
    """Rejection path for the raw request: a stranger's and an administrator's."""
    async with _client(routes, rig["authority_signer"]) as wrong:
        with pytest.raises(LifecycleClientError, match="403"):
            await wrong.delivery_record("deal")
    url = "/api/v1/negotiations/deal/lifecycle/delivery"
    response, request_id = await routes["raw"](
        None, signer=rig["authority_signer"], role="admin", operation="lifecycle_buyer_delivery_read",
        method="GET", url=url,
    )
    assert response.status_code == 403


async def test_reading_the_delivery_record_changes_nothing_the_buyer_read_answers(routes, rig):
    """A deal with recorded availability and end; the buyer read's strict model
    admits no field the delivery read carries."""
    with transaction(rig["path"]) as conn:
        end = EndSession(conn)
        end.available("deal", at=220, expected_revision=end.read("deal").revision, now=220)
    async with _client(routes, rig["buyer"]) as client:
        await client.end_delivery("deal", operation_key="end")
        before = await client.read("deal")
        await client.delivery_record("deal")
        after = await client.read("deal")

    assert before.delivery.recorded_end is not None
    assert after == before
