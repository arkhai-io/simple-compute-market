"""A seller whose clock runs ahead of the dispute authority's files its operator
end under one key until the authority's clock reaches the claimed end."""

import asyncio
import json

import httpx

from market_arkhai_mediation.adapter import MediationAdapter
from market_arkhai_mediation.client import MediationClient, MediationCredential
from market_arkhai_mediation.fixtures.authority import MediationContractFake
from market_deal_lifecycle.adapters import DisputeAdapterTable, PaymentAdapterTable, PaymentSelector
from market_deal_lifecycle.terms import DisputeAuthority
from market_deal_servicing import (
    DealWatch, DeliveryRecord, EndSession, SellerDeal, SellerServicing, SellerSession,
    create_payment_observations, create_schema,
)
from market_deal_servicing.evidence import transaction
from pydantic import SecretStr
from test_review_fix_a import BUYER, SELLER


def test_a_repeated_operator_end_sends_its_one_filing_until_the_authority_s_clock_reaches_it(tmp_path):
    async def drive():
        path = tmp_path / "servicing.sqlite"
        peer = MediationContractFake()
        start = 1800000000
        seller_now, authority_now = [start + 602], [start + 600]
        keys = []

        def handle(request):
            if request.method == "POST" and request.url.path == "/cases":
                keys.append(request.headers["Idempotency-Key"])
                if json.loads(request.content)["request"]["ended_at"] > authority_now[0]:
                    return httpx.Response(400, json={
                        "status": "error", "code": "invalid_request", "message": "Invalid mediation request",
                    })
            return peer.handle(request)

        async def physical(_):
            return None

        authority = DisputeAuthority.model_validate(peer.authority)
        fixture = peer.data["filing"]["request"]
        async with MediationClient(
            authority, MediationCredential(authority.identity, token=SecretStr("fixture-payee")),
            transport=httpx.MockTransport(handle),
        ) as client:
            servicing = SellerServicing(
                path, payments=PaymentAdapterTable([]),
                disputes=DisputeAdapterTable([(authority.interface, lambda binding: MediationAdapter(
                    binding, fixture["agreement"], client, clock=lambda: seller_now[0],
                ))]), credential_available=lambda _: True, clock=lambda: seller_now[0],
                watch_factory=lambda deal, payment, dispute: DealWatch(
                    path, negotiation_id="deal", commitment_ref=deal.commitment_ref,
                    payment=payment, dispute=dispute, dispute_binding=deal.dispute_binding,
                    seller_account=peer.payee, actor=lambda _: SELLER.identity, clock=lambda: seller_now[0],
                ),
            )
            with transaction(path) as conn:
                # The storefront chain's migrations, which a session does not run.
                create_schema(conn)
                create_payment_observations(conn)
                EndSession(conn).register(DeliveryRecord(
                    negotiation_id="deal", seller=SELLER.identity, commitment_ref=fixture["transaction"],
                    start_at=start, term_end=start + 3600, committed_at=start, available_at=start,
                ))
                SellerSession(conn).register(SellerDeal(
                    negotiation_id="deal", commitment_ref=fixture["transaction"], domain="fixture",
                    buyer=BUYER.identity, payment=PaymentSelector("fixture.payment"), dispute=authority,
                    once_only=True,
                ))

            async def interrupt():
                return await servicing.interrupt(
                    "deal", actor=SELLER.identity, reason="host lost", physical=physical,
                    interruption_kind="failure",
                )

            early = await interrupt()
            assert early.outcome.status == "pending" and peer.cases == {}
            seller_now[0], authority_now[0] = start + 605, start + 603
            filed = await interrupt()
            assert filed.outcome.status == "accepted"
            assert len(peer.cases) == 1 and len(keys) == 2 and len(set(keys)) == 1
            # The end is the one first recorded, whenever the repeat was sent.
            assert early.delivery.recorded_end.ended_at == filed.delivery.recorded_end.ended_at == start + 602

    asyncio.run(drive())
