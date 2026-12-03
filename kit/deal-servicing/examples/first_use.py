"""Explore seller evidence with public development identities and an isolated database."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from market_arkhai_mediation.fixtures.authority import MediationContractFake
from market_deal_lifecycle.evidence import CommitmentAttempt
from market_deal_lifecycle.terms import LifecycleTerms
from market_identity import (
    Ed25519Signer, MarketRequest, TrustedIdentitySet, sign_market_request, verify_market_request,
)

from market_deal_servicing import create_payment_observations, create_schema
from market_deal_servicing.evidence import (
    EvidenceSession, RetentionObservation, SQLiteEvidenceStore, transaction,
)


async def main():
    # Public deterministic development identities; never use on a public network.
    buyer = Ed25519Signer(bytes([1]) * 32)
    seller = Ed25519Signer(bytes([2]) * 32)
    admin = Ed25519Signer(bytes([3]) * 32)
    peer = MediationContractFake()
    terms = LifecycleTerms.model_validate({
        "adjudication": {
            "version": 1, "dispute": peer.authority,
            "dispute_window_seconds": 60, "case_hold_max_seconds": None,
        },
    })
    with TemporaryDirectory(prefix="seller-evidence-") as root:
        path = Path(root) / "storefront.sqlite"
        with transaction(path) as conn:
            # The storefront chain's migrations, which no session runs.
            create_schema(conn)
            create_payment_observations(conn)
        store = SQLiteEvidenceStore(path)
        for route in ("opening", "counteroffer", "administrative"):
            body = b'{"offer": "exact bytes, including whitespace"}'
            signed = sign_market_request(
                signer=buyer,
                request=MarketRequest(
                    method="POST", role="buyer", operation="negotiate", resource=route,
                    request_id=route, origin=100,
                ),
                body=body, created=100, audience=TrustedIdentitySet(identities=(seller.identity,)),
            )
            result = verify_market_request(method="POST", headers=signed.headers, body=body)
            if not result.verified or result.request is None or result.request.principal != buyer.identity:
                raise RuntimeError("development request did not verify")
            assert signed.record is not None
            with transaction(path) as conn:
                session = EvidenceSession(conn)
                # The storefront keeps the request's record beside its exact
                # body, and no headers: the record is everything it verifies by.
                session.capture(
                    route, evidence_id=route, body=body, headers={},
                    context={"request": signed.record.model_dump(mode="json")}, recorded_at=100,
                )
                session.accept(
                    route, message_id=route, expires_at=120,
                    accepted_by=admin.identity if route == "administrative" else seller.identity,
                    terms=None if route == "counteroffer" else terms,
                )
            kept = await store.read(route)
            assert kept.items[0].body == body
            print(json.dumps({
                "acceptance": route, "kept_exact_body": kept.items[0].body == body,
                "author": "administrator" if route == "administrative" else "seller",
            }))
        await store.record_commitment("opening", CommitmentAttempt(commitment_ref="transaction-fixture"))
        with transaction(path) as conn:
            session = EvidenceSession(conn)
            session.observe("opening", RetentionObservation(
                observed_at=200, delivery_ended_at=140, recovered_at=150,
                payouts={"once": None}, cases={}, open_extensions=[], complete=True,
            ))
            kept = not session.prune("opening", now=300, has_adapter=True)
            assert kept
            print(json.dumps({"held_funds_kept": kept}))
            session.observe("opening", RetentionObservation(
                observed_at=300, delivery_ended_at=140, recovered_at=150,
                payouts={"once": 250}, cases={"case": 260}, open_extensions=[], complete=True,
            ))
            pruned = session.prune("opening", now=320, has_adapter=True)
            assert pruned
            print(json.dumps({"closed_and_paid_pruned": pruned}))
            kept = not session.prune("counteroffer", now=9999, has_adapter=False)
            assert kept
            print(json.dumps({"no_lifecycle_kept": kept}))
        # A fresh object reads the same persisted envelopes after restart.
        remaining = await SQLiteEvidenceStore(path).negotiations()
        assert remaining == ("administrative", "counteroffer")
        print(json.dumps({"after_restart": remaining}))


if __name__ == "__main__":
    asyncio.run(main())
