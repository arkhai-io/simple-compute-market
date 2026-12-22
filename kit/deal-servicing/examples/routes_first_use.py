"""Drive the mounted lifecycle router with the shipped signed client.

The router is mounted as a storefront mounts it, under an admission core over the
storefront's database, which verifies every request, reserves it and signs every
answer.
"""

import asyncio
import sqlite3
import time
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from fastapi import FastAPI
from market_authenticated_requests import (
    SQLITE_REPLAY_TABLE_MIGRATION, AdmissionCore, Unauthenticated, install, sqlite_replay_store,
)
from market_deal_lifecycle.adapters import DisputeAdapterTable, PaymentAdapterTable, PaymentSelector
from market_deal_lifecycle_client import LifecycleClient, LifecycleClientError
from market_deal_lifecycle_contracts.models import Accepted, CommitMessage, HintMessage, SubmitResponse
from market_identity import Ed25519Signer, MarketRequest, TrustedIdentitySet, canonical_json, sign_market_request

from market_deal_servicing import (
    DealWatch, DeliveryIngress, DeliveryRecord, EndService, EndSession, PhysicalResult, VerifiedSiteEnd, LifecycleRouteBinding, LifecycleRouteServices,
    SellerDeal, SellerServicing, SellerSession, create_lifecycle_router, create_payment_observations,
    create_schema, lifecycle_outcome_capture,
)
from market_deal_servicing.evidence import transaction


async def main():
    # Public deterministic development identities; never use on a public network.
    buyer, seller, admin, stranger = (Ed25519Signer(bytes([n]) * 32) for n in (1, 2, 3, 4))
    calls = []
    with TemporaryDirectory(prefix="lifecycle-routes-") as root:
        path = Path(root) / "storefront.sqlite"
        servicing = SellerServicing(
            path, payments=PaymentAdapterTable([]), disputes=DisputeAdapterTable([]),
            credential_available=lambda _: False, clock=lambda: int(time.time()),
            watch_factory=lambda deal, payment, dispute: DealWatch(
                path, negotiation_id=deal.negotiation_id, commitment_ref=deal.commitment_ref,
                payment=payment, dispute=dispute, dispute_binding=deal.dispute_binding,
                seller_account="fixture", actor=lambda _: seller.identity, clock=lambda: int(time.time()),
            ),
        )
        now = int(time.time())
        with transaction(path) as conn:
            # The storefront chain's migrations, which no session runs.
            create_schema(conn)
            create_payment_observations(conn)
            SQLITE_REPLAY_TABLE_MIGRATION.apply(conn)
            EndSession(conn).register(DeliveryRecord(
                negotiation_id="example", seller=seller.identity, commitment_ref="fixture-commitment",
                start_at=now, committed_at=now, term_end=now + 1000, progress="active",
            ))
            SellerSession(conn).register(SellerDeal(
                negotiation_id="example", buyer=buyer.identity, commitment_ref="fixture-commitment",
                domain="fixture", payment=PaymentSelector("fixture-no-adapter"), once_only=True,
            ))

        def binding(negotiation):
            if negotiation not in {"example", "introduction"}:
                raise KeyError(negotiation)
            return LifecycleRouteBinding(agreement_digest="agreement-digest", buyer=buyer.identity, seller=seller.identity, settlement=negotiation != "introduction")

        async def peer(message):
            calls.append(message.kind)
            return SubmitResponse(outcome=Accepted())

        physical_calls = []

        class Physical:
            async def apply_end(self, negotiation_id, **kwargs):
                physical_calls.append(kwargs["operation_key"])
                return PhysicalResult(progress="tearing_down", done=True)

        ingress = DeliveryIngress(
            path, clock=lambda: int(time.time()), verify_site=lambda negotiation, body, headers: VerifiedSiteEnd(
                event_id="site-report", capacity_reservation_id="fixture-reservation",
                ended_at=now, actor=seller.identity, cause="site_failure",
            ),
        )
        end = EndService(path, Physical(), clock=lambda: int(time.time()))
        services = LifecycleRouteServices(
            seller=servicing, binding=binding, peer=peer, ingress=ingress, end=end,
        )
        administrators = TrustedIdentitySet(identities=(admin.identity,))

        class AnyVerifiedPrincipal:
            # The buyer role admits any verified principal; each buyer route
            # admits only its Agreement's buyer.
            def allows(self, identity):
                return True

        core = AdmissionCore(
            signer=lambda: seller,
            trust=lambda role: administrators if role == "admin" else AnyVerifiedPrincipal(),
            store=sqlite_replay_store(lambda: sqlite3.connect(path)),
            on_signed_outcome=lifecycle_outcome_capture(lambda: services),
        )
        router_app = FastAPI()
        router_app.include_router(create_lifecycle_router(lambda: services, core=core))
        transport = httpx.ASGITransport(app=install(router_app, core, unauthenticated=Unauthenticated.of()))
        trust = TrustedIdentitySet(identities=(seller.identity,))
        captures = []
        async with LifecycleClient("http://fixture", buyer, trust, transport=transport,
                                   capture=captures.append) as client:
            assert (await client.commit(CommitMessage(
                negotiation_id="example", commitment_ref="fixture-commitment", operation_key="commit",
            ))).outcome.status == "accepted"
            assert (await client.hint(HintMessage(
                negotiation_id="example", operation_key="hint",
            ))).outcome.status == "accepted"
            assert (await client.read("example")).authority.outcome.status == "rejected"
        async with LifecycleClient("http://fixture", stranger, trust, transport=transport) as client:
            try:
                await client.hint(HintMessage(negotiation_id="example", operation_key="wrong-owner"))
            except LifecycleClientError as exc:
                assert exc.status_code == 403
            else:
                raise AssertionError("wrong buyer was admitted")

        async def raw(signer, role, operation, resource, body, method, url, query=""):
            content = b"" if body is None else canonical_json(body)
            signed = sign_market_request(
                signer=signer, request=MarketRequest(
                    method=method, role=role, operation=operation, resource=resource,
                    request_id=uuid.uuid4().hex, origin=now,
                ), body=content, created=now, query=query, audience=trust,
            )
            async with httpx.AsyncClient(transport=transport, base_url="http://fixture") as http:
                return await http.request(method, url + query, headers=signed.headers, content=content or None)

        admin_url = "/api/v1/admin/lifecycle"
        assert (await raw(admin, "admin", "lifecycle_list", None, None, "GET", admin_url)).status_code == 200
        assert (await raw(buyer, "admin", "lifecycle_list", None, None, "GET", admin_url)).status_code == 403
        relay = await raw(buyer, "buyer", "lifecycle_peer", "example", {
            "kind": "stop", "negotiation_id": "example", "operation_key": "relay",
        }, "POST", "/api/v1/negotiations/example/lifecycle")
        assert relay.status_code == 422 and calls == ["commit", "hint"]
        url = "/api/v1/negotiations/example/lifecycle"
        message = {"kind": "end_delivery", "negotiation_id": "example", "operation_key": "end-now"}
        for supplied in (now - 3600, now + 3600):
            assert (await raw(buyer, "buyer", "lifecycle_peer", "example",
                              {**message, "at": supplied}, "POST", url)).status_code == 422
        assert (await raw(stranger, "buyer", "lifecycle_peer", "example", message, "POST", url)).status_code == 403
        intro = await raw(buyer, "buyer", "lifecycle_peer", "introduction", {
            **message, "negotiation_id": "introduction",
        }, "POST", "/api/v1/negotiations/introduction/lifecycle")
        assert intro.status_code == 409
        first = await raw(buyer, "buyer", "lifecycle_peer", "example", message, "POST", url)
        retry = await raw(buyer, "buyer", "lifecycle_peer", "example", message, "POST", url)
        assert first.status_code == retry.status_code == 200
        assert first.json()["receipt_at"] == retry.json()["receipt_at"]
        assert retry.json()["delivery"]["progress"] == "tearing_down" and len(physical_calls) == 1
        # The report verifier is injected above; the route must not reconstruct
        # its opaque payload or proof. Production supplies the site wire verifier.
        report = b'{"payload": "fixture-original-bytes", "proof": "fixture-only"}'
        ingress.site_report("example", body=report, headers={"fixture-site-proof": "unchanged"})
        async with LifecycleClient("http://fixture", buyer, trust, transport=transport) as client:
            kept = await client.read("example")
            assert kept.delivery.site_reports[0].body == report
        assert (await raw(stranger, "buyer", "lifecycle_buyer_read", "example", None, "GET", url)).status_code == 403
        assert len(captures) == 6
        print("receipt-time surrender and retry keep one physical intent; supplied times and introduction refuse; exact site bytes are owner-only")
        print("mounted typed-client commit/hint/read; wrong buyer/admin and authority relay refused; six exact signed records")


if __name__ == "__main__":
    asyncio.run(main())
