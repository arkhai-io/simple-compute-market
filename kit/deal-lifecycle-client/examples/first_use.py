"""Run the signed lifecycle client against a local, in-process storefront seam."""

import asyncio
import json

import httpx
import injected_time
from market_deal_lifecycle_client import LifecycleClient, LifecycleClientError
from market_deal_lifecycle_contracts.models import CommitMessage, HintMessage
from market_identity import (
    Ed25519Signer, TrustedIdentitySet, canonical_json, sign_market_response, verify_market_request,
)


async def main():
    # Public deterministic development seeds; never use them on a public network.
    buyer = Ed25519Signer(bytes([1]) * 32)
    seller = Ed25519Signer(bytes([2]) * 32)
    trust = TrustedIdentitySet(identities=(seller.identity,))
    captures = []
    mode = "valid"
    calls = []

    def respond(request):
        calls.append(request)
        operation = "lifecycle_buyer_read" if request.method == "GET" else "lifecycle_peer"
        payload = {"outcome": {"status": "accepted"}}
        if request.method == "GET":
            payload = {"negotiation_id": "example", "commitment_ref": "example-commitment",
                       "authority": {"outcome": {"status": "rejected", "reason": "no adapter"}},
                       "delivery": {"progress": "active"}}
        verified = verify_market_request(method=request.method, headers=request.headers, body=request.content)
        assert verified.verified and verified.request.operation == operation
        assert verified.request.principal == buyer.identity
        content = canonical_json(payload)
        headers = sign_market_response(
            signer=seller, status=200, body=content, request=verified.request.binding,
            created=injected_time.now(),
        ).headers
        if mode == "tampered":
            payload = {"outcome": {"status": "rejected", "reason": "tampered"}}
        if mode == "unsigned":
            headers = {}
        return httpx.Response(200, content=canonical_json(payload), headers=headers)

    async with LifecycleClient("http://storefront.example", buyer, trust,
                               transport=httpx.MockTransport(respond), capture=captures.append) as client:
        message = CommitMessage(negotiation_id="example", operation_key="commit-example", commitment_ref="example-commitment")
        assert (await client.commit(message, request_id="commit-request")).outcome.status == "accepted"
        assert json.loads(calls[-1].content) == message.model_dump(mode="json")
        assert (await client.hint(HintMessage(negotiation_id="example", operation_key="hint-example"))).outcome.status == "accepted"
        assert (await client.read("example")).delivery.progress == "active"
        assert len(captures) == 6
        for mode in ("tampered", "unsigned"):
            try:
                await client.commit(message)
            except LifecycleClientError:
                pass
            else:
                raise AssertionError("unverified response was accepted")
        assert len(captures) == 6
        try:
            await client.commit(message.model_copy(update={"commitment_ref": "different"}), request_id="commit-request")
        except ValueError:
            pass
        else:
            raise AssertionError("changed retry reached transport")
        assert len(calls) == 5
    print("commit, hint and delivery read verified; tampering, unsigned answers and changed retries refused; exact records captured")


asyncio.run(main())
