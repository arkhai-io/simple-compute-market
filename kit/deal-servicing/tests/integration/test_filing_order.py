"""A deal's journaled filings are sent in the order they were journaled, a later
one only once every earlier one is answered, so an authority reads a deal's
claims in that order.

The mediation adapter relies on this for an original whose writer reservation
marketplace 0.4.0's adapter recorded, which names no claim: once the other
party's case is on the record, the adapter alone cannot hold a changed claim
behind that original."""

import asyncio
import hashlib

import httpx
from market_arkhai_mediation.adapter import MediationAdapter
from market_arkhai_mediation.client import MediationClient, MediationCredential
from market_arkhai_mediation.contract import wire
from market_arkhai_mediation.fixtures.authority import MediationContractFake
from market_arkhai_mediation.models import Filing
from market_deal_lifecycle.adapters import (
    DeliveryEndIntent, DisputeAdapterTable, DisputeBinding, PaymentAdapterTable, PaymentSelector, submit_dispute,
)
from market_deal_lifecycle.terms import DisputeAuthority
from market_deal_lifecycle_contracts.models import Accepted, LifecycleCommand, Unknown
from market_deal_servicing import (
    DealWatch, DeliveryRecord, EndSession, SellerDeal, SellerServicing, SellerSession, SQLiteOperationStore,
    create_payment_observations, create_schema,
)
from market_deal_servicing.evidence import transaction
from market_deal_servicing.journal import Classification, FinalRequest, stable_ref
from market_identity import canonical_json
from pydantic import SecretStr
from test_review_fix_a import BUYER, SELLER, Dispute, failure, service


class Unanswered(Dispute):
    """Loses every answer to the first filing's key until ``answer`` is set."""

    def __init__(self):
        super().__init__()
        self.first = None
        self.answer = False

    async def submit(self, command, request, keys):
        self.calls.append(command.operation_key)
        self.first = self.first or command.operation_key
        if command.operation_key == self.first and not self.answer:
            return Unknown(reason="answer lost")
        return Accepted()


def test_a_later_filing_waits_until_every_earlier_one_is_answered(tmp_path):
    async def drive():
        path = tmp_path / "servicing.sqlite"
        dispute = Unanswered()
        api = service(path, dispute)
        with transaction(path) as conn:
            failure(EndSession(conn), "failure:original")
            failure(EndSession(conn), "failure:revised", observed=110)
        # Journaled first, though the later claim's end sorts before it.
        original = stable_ref("deal", "filing", "failure:original")
        revised = stable_ref("deal", "filing", "failure:revised")
        for _ in range(2):
            held = await api.dispatch_filings("deal")
            assert [item.outcome.status for item in held] == ["unknown", "pending"]
            assert "earlier delivery-end filing" in held[1].outcome.reason
        assert dispute.calls == [original, original]
        dispute.answer = True
        sent = await api.dispatch_filings("deal")
        assert [item.outcome.status for item in sent] == ["accepted", "accepted"]
        assert dispute.calls == [original, original, original, revised]
        # Answered filings are not sent again.
        assert await api.dispatch_filings("deal") == sent
        assert len(dispute.calls) == 4
    asyncio.run(drive())


def test_an_original_from_the_released_adapter_is_filed_before_a_changed_claim(tmp_path):
    """The seller's original holds a writer reservation marketplace 0.4.0's
    adapter recorded, and the buyer's case is on the record. The original's
    first attempt fails at its read of the authority, before it takes an order
    slot; the changed claim is not sent until the original is answered, and
    the authority files buyer, original, changed claim in that order."""
    async def drive():
        path = tmp_path / "servicing.sqlite"
        peer = MediationContractFake()
        fail_reads = [0]

        def handle(request):
            if request.method == "GET" and fail_reads[0]:
                fail_reads[0] -= 1
                raise httpx.ConnectError("authority unreachable", request=request)
            return peer.handle(request)

        authority = DisputeAuthority.model_validate(peer.authority)
        fixture = peer.data["filing"]["request"]
        binding = DisputeBinding("deal", fixture["transaction"], authority)
        start = 1800000000
        now = start + 1800
        # Public deterministic contract-fake credentials; never use on a public network.
        async with MediationClient(
            authority, MediationCredential(authority.identity, token=SecretStr("fixture-payee")),
            transport=httpx.MockTransport(handle),
        ) as client, MediationClient(
            authority, MediationCredential(authority.identity, token=SecretStr("fixture-payer")),
            transport=peer.transport(),
        ) as buyer_client:
            def adapter(_binding=binding, mediation=client):
                return MediationAdapter(_binding, fixture["agreement"], mediation, clock=lambda: now)

            api = SellerServicing(
                path, payments=PaymentAdapterTable([]),
                disputes=DisputeAdapterTable([(authority.interface, adapter)]),
                credential_available=lambda _: True, clock=lambda: now,
                watch_factory=lambda deal, payment, dispute: DealWatch(
                    path, negotiation_id="deal", commitment_ref=deal.commitment_ref,
                    payment=payment, dispute=dispute, dispute_binding=deal.dispute_binding,
                    seller_account=peer.payee, actor=lambda _: SELLER.identity, clock=lambda: now,
                ),
            )
            with transaction(path) as conn:
                # The storefront chain's migrations, which a session does not run.
                create_schema(conn)
                create_payment_observations(conn)
                end = EndSession(conn)
                end.register(DeliveryRecord(
                    negotiation_id="deal", seller=SELLER.identity, commitment_ref=fixture["transaction"],
                    start_at=start, term_end=start + 3600, committed_at=start, available_at=start + 1,
                ))
                SellerSession(conn).register(SellerDeal(
                    negotiation_id="deal", commitment_ref=fixture["transaction"], domain="fixture",
                    buyer=BUYER.identity, payment=PaymentSelector("fixture.payment"), dispute=authority,
                    once_only=True,
                ))
                intents = {}
                for source, at in (("original", start + 600), ("revised", start + 500)):
                    request = FinalRequest(
                        negotiation_id="deal", source_ref=source, observed_at=now, ended_at=at,
                        actor=SELLER.identity, cause="operator_end", source="administrator", evidence_refs=[source],
                    )
                    intents[source] = end.failure_filing(request, now=now, delivered=True)
                    end.record_end(
                        request, now=now,
                        classification=Classification(kind="unentitled_withdrawal", evidence_refs=[source]),
                        filing_intent=intents[source],
                    )

            # The reservation marketplace 0.4.0's adapter wrote for the original:
            # one writer per Agreement, an operation's owner digest, no claim.
            original = intents["original"].command
            seller = adapter()
            identity = hashlib.sha256(canonical_json({
                "commitment": binding.commitment_ref, "agreement": seller.agreement_digest,
                "authority": authority.model_dump(mode="json"),
            })).hexdigest()
            filing = Filing.model_validate({
                **seller.build_request(DeliveryEndIntent.model_validate(original.payload)).payload,
                "transaction": binding.commitment_ref, "agreement": fixture["agreement"],
            })
            await SQLiteOperationStore(path).check_and_record(
                "deal", "mediation-delivery-end:" + identity,
                hashlib.sha256(canonical_json({
                    "operation_key": original.operation_key, "filing": wire(filing),
                })).hexdigest(),
            )

            # The buyer's own case lands first, from its own operation store.
            with transaction(tmp_path / "buyer.sqlite") as conn:
                create_schema(conn)
            buyer = MediationAdapter(binding, fixture["agreement"], buyer_client, clock=lambda: now)
            surrender = await submit_dispute(LifecycleCommand(
                negotiation_id="deal", kind="delivery_end", operation_key="surrender",
                payload=DeliveryEndIntent(ended_at=start + 700, delivered=True, cause="payer").model_dump(mode="json"),
            ), binding, DisputeAdapterTable([(authority.interface, lambda _: buyer)]),
                SQLiteOperationStore(tmp_path / "buyer.sqlite"))
            assert surrender.status == "accepted"

            fail_reads[0] = 1
            held = await api.dispatch_filings("deal")
            assert [item.outcome.status for item in held] == ["unknown", "pending"]
            sent = await api.dispatch_filings("deal")
            assert [item.outcome.status for item in sent] == ["accepted", "accepted"]
            filed = [(record["entry"]["actor"], record["entry"]["filing"]["request"]["ended_at"])
                     for record in peer.entries if record["entry"]["kind"] == "filed"]
            assert filed == [(peer.payer, start + 700), (peer.payee, start + 600), (peer.payee, start + 500)]

    asyncio.run(drive())
