"""Try authenticated surrender and site evidence through an injected domain verifier."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from market_deal_lifecycle.adapters import PaymentSelector
from market_identity import (
    Ed25519Signer, MarketRequest, RequestRecord, TrustedIdentitySet, VerificationCode, canonical_json,
    sign_market_request, verify_request_evidence,
)

from market_deal_servicing import (
    Classification, DeliveryIngress, DeliveryRecord, EndService, EndSession, PhysicalResult,
    SellerDeal, SellerSession, VerifiedSiteEnd, create_payment_observations, create_schema,
)
from market_deal_servicing.evidence import transaction


class DemoDelivery:
    def __init__(self):
        self.effects = set()

    async def apply_end(self, negotiation_id, *, terminate, at, operation_key):
        self.effects.add(operation_key)
        return PhysicalResult(progress="tearing_down", done=True)


async def main():
    # Public deterministic development identities; never use on a public network.
    buyer, seller, site = (Ed25519Signer(bytes([n]) * 32) for n in (1, 2, 3))
    now = [150]
    physical = DemoDelivery()
    with TemporaryDirectory(prefix="seller-ingress-") as root:
        path = Path(root) / "storefront.sqlite"
        end = EndService(path, physical, clock=lambda: now[0])
        with transaction(path) as conn:
            # The storefront chain's migrations, which no session runs.
            create_schema(conn)
            create_payment_observations(conn)
            for negotiation in ("surrender", "site"):
                EndSession(conn).register(DeliveryRecord(
                    negotiation_id=negotiation, commitment_ref="fixture-commitment", seller=seller.identity,
                    start_at=200, term_end=1000, committed_at=100,
                ))
                SellerSession(conn).register(SellerDeal(
                    negotiation_id=negotiation, commitment_ref="fixture-commitment", domain="fixture",
                    buyer=buyer.identity, payment=PaymentSelector("fixture-no-payment-adapter"), once_only=True,
                ))

        # A domain verifies its own report codec and reservation/site bindings. This
        # demo carries a market request record; production compute uses its signed
        # report codec.
        def verify_site(negotiation, body, headers):
            value = json.loads(body)
            result = verify_request_evidence(
                RequestRecord.model_validate_json(headers["demo-record"]), body=body,
                trusted=TrustedIdentitySet(identities=(site.identity,)), expected_role="service",
                expected_operation="lease_ended", expected_resource="fixture-reservation",
            )
            verified = result.code == VerificationCode.VERIFIED
            if not verified or negotiation != "site" or value["reservation"] != "fixture-reservation":
                raise ValueError("site signature or reservation binding failed")
            return VerifiedSiteEnd(
                event_id=value["event_id"], capacity_reservation_id=value["reservation"],
                ended_at=value["at"], actor=site.identity, cause=value["cause"],
            )

        def record(signer, role, operation, resource, request_id, content):
            return sign_market_request(
                signer=signer, request=MarketRequest(
                    method="POST", role=role, operation=operation, resource=resource,
                    request_id=request_id, origin=now[0],
                ), body=content, created=now[0], audience=TrustedIdentitySet(identities=(seller.identity,)),
            ).record

        def ingress():
            return DeliveryIngress(
                path, clock=lambda: now[0], verify_site=verify_site,
                classify_site=lambda report, _: Classification(
                    kind="provisioning_failure", evidence_refs=["site-event:" + report.event_id],
                ),
            )

        request = {"kind": "end_delivery", "negotiation_id": "surrender", "operation_key": "end-now"}
        body = canonical_json(request)
        # The record of the buyer's request, as the storefront's admission core
        # hands it to the route that admitted it.
        surrender = record(buyer, "buyer", "lifecycle_peer", "surrender", "surrender-1", body)
        first = ingress().end_delivery(surrender, body=body)
        await end.drive_physical("surrender")
        now[0] = 160
        replay = ingress().end_delivery(surrender, body=body)
        await end.drive_physical("surrender")

        site_body = canonical_json({
            "event_id": "failure", "reservation": "fixture-reservation", "at": 140, "cause": "start_failed",
        })
        site_record = record(site, "service", "lease_ended", "fixture-reservation", "site-failure", site_body)
        headers = {"demo-record": site_record.model_dump_json()}
        ingress().site_report("site", body=site_body, headers=headers)
        await end.drive_physical("site")
        now[0] = 170
        ingress().site_report("site", body=site_body, headers=headers)
        await end.drive_physical("site")
        with transaction(path) as conn:
            session = EndSession(conn)
            filing = next(intent for intent in session.intents("site") if intent.kind == "filing")
            assert first.receipt_at == replay.receipt_at == 150
            assert not any(intent.kind == "filing" for intent in session.intents("surrender"))
            assert len(session.requests("site")) == 1
            assert session.view("site").site_reports[0].body == site_body
            assert filing.payload["payload"]["ended_at"] == filing.not_before == 200
            assert len(physical.effects) == 2
            print(json.dumps({
                "receipt_preserved": first.receipt_at == replay.receipt_at == 150,
                "surrender_progress": replay.delivery.progress,
                "surrender_has_no_filing": not any(intent.kind == "filing" for intent in session.intents("surrender")),
                "site_source_count": len(session.requests("site")),
                "kept_exact_site_body": session.view("site").site_reports[0].body == site_body,
                "deferred_claim_at": filing.payload["payload"]["ended_at"],
                "not_before": filing.not_before,
                "one_effect_per_deal": len(physical.effects),
            }))


if __name__ == "__main__":
    asyncio.run(main())
