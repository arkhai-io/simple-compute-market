"""Buyer surrender recovery preserves the seller's selected end and exact receipt."""

import asyncio
import base64
import json
import sqlite3

from market_deal_lifecycle.adapters import (
    DisputeAdapterTable, DisputeBinding, InterfaceRequest, PaymentAdapterTable, PaymentBinding, PaymentSelector,
)
from market_deal_lifecycle.terms import DisputeAuthority
from market_deal_lifecycle_contracts.models import (
    Accepted, EndDeliveryAcknowledgement, LifecycleCommand, PaymentEvent, Pending, SignedEndDeliveryReceipt,
    SubmitResponse, Unknown,
)
import pytest
from market_identity import (
    Ed25519Signer, MarketRequest, TrustedIdentitySet, canonical_json, sign_market_request, sign_market_response,
)
from market_identity.fixtures.messages import build_v2_request, build_v2_response
from market_deal_lifecycle_buyer import BuyerDeal, BuyerLifecycle, FileEvidenceStore


# Public deterministic development seeds; never use on a public network.
BUYER, SELLER = Ed25519Signer(bytes([1]) * 32), Ed25519Signer(bytes([2]) * 32)
AUTHORITY = DisputeAuthority(interface="fixture.dispute.v1", origin="https://dispute.example",
                             account="authority", record_key="fixture", params={})


class Dispute:
    supported_commands = frozenset({"dispute"})
    supported_intents = frozenset({"delivery_end"})

    def __init__(self, outcomes=()):
        self.commands = []
        self.outcomes = list(outcomes)

    def sign_delivery_end(self, intent, signer):
        return {"claim": intent.model_dump(mode="json")}

    def verify_delivery_end(self, signed, intent):
        return signed == self.sign_delivery_end(intent, SELLER)

    def concurrent_request(self, intent, signed):
        return InterfaceRequest(interface=AUTHORITY.interface, payload={
            "request": intent.model_dump(mode="json"), "concurrence": signed,
        })

    def build_request(self, intent):
        return self.concurrent_request(intent, None)

    def validate_request(self, request):
        return None

    async def submit(self, command, request, keys):
        self.commands.append(command)
        return self.outcomes.pop(0) if self.outcomes else Accepted()


class Peer:
    """The seller's lifecycle peer; ``version`` is the profile its receipts are
    signed under, 2 for a receipt kept before version 3."""

    def __init__(self, *, lose_first=False, earlier_failure=False, version=3, delivered=True):
        self.lose_first = lose_first
        self.earlier_failure = earlier_failure
        self.version = version
        self.delivered = delivered
        self.keys = []
        self.receipt = None

    async def hint(self, message):
        return SubmitResponse(outcome=Accepted())

    async def end_delivery(self, negotiation_id, *, operation_key):
        self.keys.append(operation_key)
        request_body = {"kind": "end_delivery", "negotiation_id": negotiation_id, "operation_key": operation_key}
        end = {"ended_at": 101 if self.earlier_failure else 102,
               "actor": SELLER.identity.model_dump(mode="json") if self.earlier_failure else BUYER.identity.model_dump(mode="json"),
               "cause": "operator_end" if self.earlier_failure else "buyer_surrender", "source": "end_delivery"}
        claim = None if self.earlier_failure else {"claim": {
            "kind": "delivery_end", "ended_at": 102, "delivered": self.delivered, "cause": "payer",
        }}
        ack = EndDeliveryAcknowledgement(negotiation_id=negotiation_id, operation_key=operation_key,
                                        receipt_at=102, selected_end=end,
                                        delivery={"recorded_end": end, "progress": "end_recorded"},
                                        signed_delivery_end_claim=claim)
        request_bytes, response_bytes = canonical_json(request_body), canonical_json(ack)
        if self.version == 2:
            request = build_v2_request(
                signer=BUYER, body=request_body, role="buyer", method="POST", operation="lifecycle_peer",
                resource=negotiation_id, request_id="request", timestamp=102)
            response = build_v2_response(
                signer=SELLER, body=ack, role="seller", method="POST", operation="lifecycle_peer",
                resource=negotiation_id, request_id="request", timestamp=102)
        else:
            sent = MarketRequest(method="POST", role="buyer", operation="lifecycle_peer", resource=negotiation_id,
                                 request_id="request", origin=102)
            request = sign_market_request(signer=BUYER, request=sent, body=request_bytes, created=102,
                                          audience=TrustedIdentitySet(identities=(SELLER.identity,))).record
            response = sign_market_response(signer=SELLER, status=200, body=response_bytes,
                                            request=sent.binding, created=102).record
        self.receipt = SignedEndDeliveryReceipt(request=request, response=response,
                                               request_body=base64.b64encode(request_bytes),
                                               response_body=base64.b64encode(response_bytes))
        if self.lose_first:
            self.lose_first = False
            raise OSError("response lost after durable receipt")
        return ack

    def end_receipt(self, *args):
        return self.receipt


def half(root, peer, dispute, *, rate=False, payment=None):
    evidence = FileEvidenceStore(root)
    deal = BuyerDeal("deal", "commitment", PaymentBinding("deal", PaymentSelector("fixture.payment")),
                     DisputeBinding("deal", "commitment", AUTHORITY), BUYER.identity, SELLER.identity, rate=rate)
    return BuyerLifecycle(deal=lambda _: deal, payments=PaymentAdapterTable(
                              [(deal.payment.selector, lambda _: payment)] if payment else []),
                          disputes=DisputeAdapterTable([(AUTHORITY.interface, lambda _: dispute)]),
                          operations=evidence, peer=peer, evidence=evidence,
                          end_journal=evidence.end_journal, clock=lambda: 100)


@pytest.mark.parametrize("version", [3, 2])
def test_lost_surrender_response_restarts_before_fixing_a_contested_claim(tmp_path, version):
    async def drive():
        peer, dispute = Peer(lose_first=True, version=version), Dispute()
        first = await half(tmp_path, peer, dispute).end_delivery("deal")
        assert first.delivery.status == "unknown"
        assert first.case.status == "pending" and dispute.commands == []
        recovered = await half(tmp_path, peer, dispute).end_delivery("deal")
        assert recovered.delivery.status == recovered.case.status == "accepted"
        assert "contested" not in recovered.model_dump()
        assert peer.keys[0] == peer.keys[1]
        command = dispute.commands[0]
        assert command.payload["payload"]["request"]["ended_at"] == 102
        assert command.payload["payload"]["concurrence"] is not None
        # Kept progress may contain the redundant flag; replay derives evidence
        # from the acknowledgement and immutable command instead.
        with sqlite3.connect(tmp_path / "evidence.sqlite3") as db:
            plan = json.loads(db.execute("SELECT plan FROM buyer_delivery_ends").fetchone()[0])
            plan["progress"]["contested"] = False
            db.execute("UPDATE buyer_delivery_ends SET plan=?", (json.dumps(plan),))
        replayed = await half(tmp_path, peer, dispute).end_delivery("deal")
        assert replayed == recovered
    asyncio.run(drive())


def test_a_repeated_surrender_sends_its_one_pending_filing_until_the_authority_accepts_it(tmp_path):
    async def drive():
        peer, dispute = Peer(), Dispute([Pending(reason="the claimed end may not have come")])
        first = await half(tmp_path, peer, dispute).end("deal")
        assert (first.delivery.status, first.case.status) == ("accepted", "pending")
        second = await half(tmp_path, peer, dispute).end("deal")
        assert second.case.status == "accepted"
        await half(tmp_path, peer, dispute).end("deal")
        sent, resent = dispute.commands
        assert sent == resent and len(peer.keys) == 1
    asyncio.run(drive())


def test_an_earlier_seller_end_never_automatically_files_a_payer_claim(tmp_path):
    async def drive():
        peer, dispute = Peer(earlier_failure=True), Dispute()
        result = await half(tmp_path, peer, dispute).end_delivery("deal")
        assert result.delivery.status == "accepted"
        assert result.acknowledgement.selected_end.cause == "operator_end"
        assert result.case.status == "rejected" and dispute.commands == []
    asyncio.run(drive())


class RateStop:
    supported_commands = frozenset({"stop"})

    def __init__(self, root, outcomes):
        self.root, self.outcomes, self.commands = root, list(outcomes), []

    def validate(self, command):
        return None

    async def submit(self, command, keys):
        with sqlite3.connect(self.root / "evidence.sqlite3") as db:
            plan = json.loads(db.execute("SELECT plan FROM buyer_delivery_ends").fetchone()[0])
        assert plan["stop"] == command.model_dump(mode="json")
        self.commands.append(command)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_normal_rate_end_restarts_stop_then_hint_without_surrender_or_case(tmp_path):
    async def drive():
        peer, dispute = Peer(), Dispute()
        hints = []

        async def unavailable_hint(message):
            hints.append(message)
            raise OSError("storefront down")

        peer.hint = unavailable_hint
        accepted = Accepted(records=[PaymentEvent(
            negotiation_id="deal", commitment_ref="commitment", part="0", kind="stop_request",
            actor="payer", cause="payer", at=400, sequence=1, authority_record_ref="stop-record",
        )])
        payment = RateStop(tmp_path, [Unknown(reason="payment authority down"), accepted])
        first = await half(tmp_path, peer, dispute, rate=True, payment=payment).end("deal")
        assert first.mode == "normal_stop" and first.payment.status == "unknown"
        assert first.hint.status == "unknown" and peer.keys == [] and dispute.commands == []
        second = await half(tmp_path, peer, dispute, rate=True, payment=payment).end("deal")
        assert second.payment == accepted and second.hint.status == "unknown"
        replay = await half(tmp_path, peer, dispute, rate=True, payment=payment).end("deal")
        assert replay.payment == accepted and len(payment.commands) == 2
        assert payment.commands[0] == payment.commands[1]
        assert all(message == hints[0] for message in hints)
        assert replay.delivery.status == "pending" and replay.acknowledgement is None
        assert peer.keys == [] and dispute.commands == []
    asyncio.run(drive())


def test_explicit_rate_surrender_reuses_the_stop_and_keeps_foundation_receipt_filing(tmp_path):
    async def drive():
        peer, dispute = Peer(), Dispute()
        payment = RateStop(tmp_path, [Accepted()])
        normal = await half(tmp_path, peer, dispute, rate=True, payment=payment).end("deal")
        assert normal.mode == "normal_stop" and peer.keys == []
        surrendered = await half(tmp_path, peer, dispute, rate=True, payment=payment).end("deal", surrender=True)
        assert surrendered.mode == "immediate_surrender"
        assert surrendered.delivery.status == surrendered.case.status == "accepted"
        assert len(payment.commands) == len(peer.keys) == len(dispute.commands) == 1
        assert surrendered.acknowledgement.receipt_at == 102
        await half(tmp_path, peer, dispute, rate=True, payment=payment).end("deal")
        assert len(payment.commands) == len(peer.keys) == len(dispute.commands) == 1
    asyncio.run(drive())


def test_rate_surrender_resends_its_one_journaled_stop_until_payments_answers(tmp_path):
    """The immediate surrender with the payment authority unreachable, then its
    answer lost, keeps the seller's receipt and files the case at once, and
    every run resends the same journaled stop until payments accepts it."""
    async def drive():
        peer, dispute = Peer(), Dispute()
        payment = RateStop(tmp_path, [OSError("payment authority unreachable"),
                                      Unknown(reason="answer lost after the stop committed"), Accepted()])
        first = await half(tmp_path, peer, dispute, rate=True, payment=payment).end("deal", surrender=True)
        assert first.mode == "immediate_surrender" and first.payment.status == "unknown"
        assert first.delivery.status == first.case.status == "accepted"
        second = await half(tmp_path, peer, dispute, rate=True, payment=payment).end("deal", surrender=True)
        assert second.payment.status == "unknown"
        third = await half(tmp_path, peer, dispute, rate=True, payment=payment).end("deal", surrender=True)
        assert third.payment.status == "accepted"
        assert len(payment.commands) == 3 and payment.commands[0] == payment.commands[1] == payment.commands[2]
        assert payment.commands[0].kind == "stop"
        # The receipt and the case were kept from the first run: neither is resent.
        assert len(peer.keys) == len(dispute.commands) == 1
        assert third.acknowledgement.receipt_at == 102
        await half(tmp_path, peer, dispute, rate=True, payment=payment).end("deal", surrender=True)
        assert len(payment.commands) == 3
    asyncio.run(drive())


@pytest.mark.parametrize("lose_first", [False, True])
def test_a_surrender_before_delivery_files_the_sellers_undelivered_claim(tmp_path, lose_first):
    """The seller signs ``delivered: false`` where it recorded no availability;
    the buyer verifies that claim and files it with its concurrence."""
    async def drive():
        peer, dispute = Peer(delivered=False, lose_first=lose_first), Dispute()
        progress = await half(tmp_path, peer, dispute).end_delivery("deal")
        if lose_first:
            progress = await half(tmp_path, peer, dispute).end_delivery("deal")
        assert progress.delivery.status == progress.case.status == "accepted"
        [command] = dispute.commands
        assert command.payload["payload"]["request"]["delivered"] is False
        assert command.payload["payload"]["concurrence"]["claim"]["delivered"] is False

    asyncio.run(drive())
