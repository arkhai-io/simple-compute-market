"""The buyer's lifecycle peer over a storefront client's calls, stood in for by calls that
capture as a client does."""

from __future__ import annotations

import base64
import inspect

import pytest
from market_deal_lifecycle.acknowledgements import verify_end_acknowledgement
from market_deal_lifecycle_contracts.models import CommitMessage, HintMessage
from market_identity import (
    CapturedEnvelope, Ed25519Signer, MarketRequest, TrustedIdentitySet, canonical_json, sign_market_request,
    sign_market_response,
)

from market_deal_lifecycle_buyer import (
    BuyerPeer, LifecycleCallError, LifecycleCalls, SignedExchanges, StorefrontPeer,
)

# Public deterministic development seeds; never use on a public network.
BUYER, SELLER = Ed25519Signer(bytes([1]) * 32), Ed25519Signer(bytes([2]) * 32)
NOW = 102


def acknowledgement(**changes):
    end = changes.pop("end", {"ended_at": NOW, "actor": BUYER.identity.model_dump(mode="json"),
                              "cause": "buyer_surrender", "source": "end_delivery"})
    return {"negotiation_id": "deal", "operation_key": "end", "receipt_at": NOW, "selected_end": end,
            "delivery": {"recorded_end": end, "progress": "end_recorded"},
            "signed_delivery_end_claim": {"claim": "payer"}, **changes}


class Storefront:
    """The storefront's side of :class:`LifecycleCalls`: answers each message with the next of
    ``answers``, captured with its request."""

    def __init__(self, capture, *answers):
        self.capture = capture
        self.answers = list(answers)
        self.sent = []

    async def lifecycle_peer(self, negotiation_id, message, *, request_id):
        self.sent.append((negotiation_id, message, request_id))
        body, answer = canonical_json(message), canonical_json(self.answers.pop(0))
        request = MarketRequest(method="POST", role="buyer", operation="lifecycle_peer", resource=negotiation_id,
                                request_id=request_id, origin=NOW)
        buyer, seller = (TrustedIdentitySet(identities=(signer.identity,)) for signer in (BUYER, SELLER))
        signed = sign_market_request(signer=BUYER, request=request, body=body, created=NOW, audience=seller)
        response = sign_market_response(signer=SELLER, status=200, body=answer, request=request.binding, created=NOW)
        self.capture(CapturedEnvelope(response.record, answer, NOW, seller))
        self.capture(CapturedEnvelope(signed.record, body, NOW, buyer))
        return answer

    async def lifecycle_read(self, negotiation_id):
        return canonical_json(self.answers.pop(0))

    async def lifecycle_delivery_read(self, negotiation_id):
        return canonical_json(self.answers.pop(0))


def peered(*answers):
    kept = []
    exchanges = SignedExchanges(kept.append)
    storefront = Storefront(exchanges, *answers)
    return StorefrontPeer(storefront, exchanges), storefront, kept


@pytest.mark.parametrize("protocol, implementation", [(BuyerPeer, StorefrontPeer), (LifecycleCalls, Storefront)])
def test_each_side_has_every_call_its_protocol_states(protocol, implementation):
    for name in (name for name in vars(protocol) if not name.startswith("_")):
        stated, given = (inspect.signature(getattr(owner, name)) for owner in (protocol, implementation))
        assert [(p.name, p.kind) for p in given.parameters.values()] == [
            (p.name, p.kind) for p in stated.parameters.values()
        ]


@pytest.mark.asyncio
async def test_a_commit_and_a_hint_are_sent_whole_and_answered_with_the_seller_s_outcome():
    peer, storefront, kept = peered({"outcome": {"status": "pending", "reason": "no payment seen"}},
                                    {"outcome": {"status": "accepted"}})
    commit = CommitMessage(negotiation_id="deal", operation_key="commit:tx", commitment_ref="tx")
    hint = HintMessage(negotiation_id="deal", operation_key="hint", payload={"kind": "stop"})

    assert (await peer.commit(commit)).outcome.reason == "no payment seen"
    assert (await peer.hint(hint)).outcome.status == "accepted"

    assert [(ref, message) for ref, message, _ in storefront.sent] == [
        ("deal", commit.model_dump(mode="json")), ("deal", hint.model_dump(mode="json")),
    ]
    assert storefront.sent[0][2] != storefront.sent[1][2]
    assert len(kept) == 4


@pytest.mark.asyncio
async def test_an_end_s_receipt_is_what_was_signed_and_verifies_offline():
    peer, storefront, kept = peered(acknowledgement())

    answered = await peer.end_delivery("deal", operation_key="end")
    receipt = peer.end_receipt("deal", "end")

    assert storefront.sent[0][1] == {"kind": "end_delivery", "negotiation_id": "deal", "operation_key": "end"}
    response, request = kept
    assert (receipt.request, receipt.response) == (request.envelope, response.envelope)
    assert (receipt.request_body, receipt.response_body) == (request.body, response.body)
    assert verify_end_acknowledgement(
        receipt, negotiation_id="deal", buyer=BUYER.identity, seller=SELLER.identity
    ) == answered


@pytest.mark.asyncio
async def test_an_end_whose_exchange_could_not_be_kept_is_not_acknowledged():
    def full(_captured):
        raise OSError("no space left on device")

    exchanges = SignedExchanges(full)
    peer = StorefrontPeer(Storefront(exchanges, acknowledgement()), exchanges)

    with pytest.raises(OSError, match="no space"):
        await peer.end_delivery("deal", operation_key="end")
    with pytest.raises(KeyError):
        peer.end_receipt("deal", "end")


@pytest.mark.parametrize("change", [{"negotiation_id": "another"}, {"operation_key": "another"}])
@pytest.mark.asyncio
async def test_an_acknowledgement_of_another_end_is_refused(change):
    peer, _, _ = peered(acknowledgement(**change))
    with pytest.raises(LifecycleCallError, match="names another request"):
        await peer.end_delivery("deal", operation_key="end")


EARLIER_END = {"ended_at": NOW - 1, "actor": SELLER.identity.model_dump(mode="json"),
               "cause": "operator_end", "source": "end_delivery"}


@pytest.mark.parametrize("repeat", [
    acknowledgement(), acknowledgement(end=EARLIER_END, signed_delivery_end_claim=None),
], ids=["same", "earlier-end-selected"])
@pytest.mark.asyncio
async def test_a_repeated_end_keeps_its_receipt_time(repeat):
    peer, _, _ = peered(acknowledgement(), repeat)
    first = await peer.end_delivery("deal", operation_key="end")

    second = await peer.end_delivery("deal", operation_key="end")

    assert second.receipt_at == first.receipt_at
    assert peer.end_receipt("deal", "end").response_body == canonical_json(repeat)


@pytest.mark.parametrize("repeat", [
    acknowledgement(receipt_at=NOW + 1),
    acknowledgement(signed_delivery_end_claim={"claim": "another"}),
    acknowledgement(signed_delivery_end_claim=None),
], ids=["later-receipt", "another-claim", "claim-dropped"])
@pytest.mark.asyncio
async def test_a_repeated_end_answered_otherwise_is_refused_and_the_first_receipt_kept(repeat):
    peer, _, _ = peered(acknowledgement(), repeat)
    await peer.end_delivery("deal", operation_key="end")

    with pytest.raises(LifecycleCallError, match="changes the durable receipt or claim"):
        await peer.end_delivery("deal", operation_key="end")

    assert base64.b64decode(peer.end_receipt("deal", "end").model_dump(mode="json")["response_body"]) == (
        canonical_json(acknowledgement())
    )


@pytest.mark.asyncio
async def test_a_read_of_another_deal_is_refused():
    delivery = {"authority": {"outcome": {"status": "accepted"}}, "delivery": {"progress": "active"}}
    peer, _, _ = peered({"negotiation_id": "deal", **delivery}, {"negotiation_id": "another", **delivery})

    assert (await peer.read("deal")).delivery.progress == "active"
    with pytest.raises(LifecycleCallError, match="names another negotiation"):
        await peer.read("deal")
