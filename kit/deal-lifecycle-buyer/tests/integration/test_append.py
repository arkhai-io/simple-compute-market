"""The buyer's append states whose evidence it carries, or is refused before anything is sent."""

import asyncio
import base64

from market_deal_lifecycle.adapters import (
    DisputeAdapterTable, DisputeBinding, PaymentAdapterTable, PaymentBinding, PaymentSelector,
)
from market_deal_lifecycle.terms import DisputeAuthority
from market_deal_lifecycle_contracts.models import Accepted, EvidenceItem, Rejected
from market_identity import Ed25519Signer

from market_deal_lifecycle_buyer import BuyerDeal, BuyerLifecycle, FileEvidenceStore

# Public deterministic development seeds; never use on a public network.
BUYER, SELLER = (Ed25519Signer(bytes([seed]) * 32).identity for seed in (1, 2))
AUTHORITY = DisputeAuthority(interface="fixture.dispute.v1", origin="https://dispute.example",
                             account="authority", record_key="fixture", params={})
ITEM = EvidenceItem(evidence_id="outage", kind="probe", classification="buyer_observation",
                    recorded_at=100, body=base64.b64encode(b"probe log"))


class Dispute:
    """Packages each item with the producer it was given, naming none where none was."""

    supported_commands = frozenset({"append"})
    supported_intents = frozenset()

    def __init__(self):
        self.commands = []

    def build_append(self, case_ref, items, *, producer=None):
        return {"case_ref": case_ref, "items": [
            {"evidence": item.evidence_id, "producer": producer and producer.identifier} for item in items
        ]}

    async def submit(self, command, request, keys):
        self.commands.append(command)
        return Accepted()


def lifecycle(root, dispute, *, buyer):
    deal = BuyerDeal("deal", "commitment", PaymentBinding("deal", PaymentSelector("fixture.payment")),
                     DisputeBinding("deal", "commitment", AUTHORITY), buyer, SELLER)
    store = FileEvidenceStore(root)
    # No peer: an append reaches the dispute authority alone.
    return BuyerLifecycle(deal=lambda _: deal, payments=PaymentAdapterTable([]),
                          disputes=DisputeAdapterTable([(AUTHORITY.interface, lambda _: dispute)]),
                          operations=store, peer=None)


def append(root, dispute, *, buyer):
    return asyncio.run(lifecycle(root, dispute, buyer=buyer).append(
        "deal", operation_key="append", case_ref="case", items=[ITEM],
    ))


def test_a_buyer_s_append_names_the_buyer(tmp_path):
    dispute = Dispute()
    outcome = append(tmp_path, dispute, buyer=BUYER)
    assert outcome == Accepted()
    assert [command.payload for command in dispute.commands] == [
        {"case_ref": "case", "items": [{"evidence": "outage", "producer": BUYER.identifier}]},
    ]


def test_an_append_for_a_deal_naming_no_buyer_is_refused_before_anything_is_sent(tmp_path):
    dispute = Dispute()
    outcome = append(tmp_path, dispute, buyer=None)
    assert isinstance(outcome, Rejected) and "names no buyer" in outcome.reason
    assert dispute.commands == []
