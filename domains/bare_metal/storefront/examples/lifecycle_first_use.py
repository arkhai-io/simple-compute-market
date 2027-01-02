"""Drive the mounted bare-metal lifecycle using the existing regression setup.

Run after make reinit, from the storefront directory:
PYTHONPATH=tests uv run --find-links ../../../.dist python examples/lifecycle_first_use.py
The setup is checkout-owned, uses public deterministic fixture identities, and
must never be deployed on a public network.
"""

import asyncio
import base64
import hashlib
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from compute_provisioning_contracts.lease_ends import LeaseEndedEvent, sign_lease_end
from site_trust import seeded_sites

from bare_metal_storefront_client import RefusalError, signed_client
from integration.test_payment_settlement_client import ADMIN, BUYER, SELLER, harness
from market_arkhai_mediation.claims import verify_claim
from market_arkhai_mediation.models import DeliveryEndClaim, SignedDeliveryEndClaim
from market_deal_lifecycle_contracts.models import ListDealsRequest
from market_deal_servicing import EndSession
from market_deal_servicing.evidence import transaction
from market_identity import Ed25519Signer, TrustedIdentitySet, canonical_json
from served_storefront import buyer_read, served


async def main():
    with TemporaryDirectory(prefix="bare-metal-lifecycle-") as root:
        setup = harness.__wrapped__(Path(root), True)
        state = await anext(setup)
        try:
            trust = TrustedIdentitySet(identities=(SELLER.identity,))

            def client_of(signer, role):
                return signed_client("http://test", signer=signer, role=role, trusted=trust,
                                     transport=served(state.app, base_url="http://test"))

            async with client_of(BUYER, "buyer") as client:
                state.serve()

                def commit():
                    return client.lifecycle_commit(
                        state.negotiation_id, commitment_ref=state.data.transaction_id, operation_key="first-use-commit",
                    )

                if len(sys.argv) > 1:
                    mode = sys.argv[1]
                    if mode not in {"before-dispatch", "create-in-flight"}:
                        raise ValueError("expected before-dispatch or create-in-flight")
                    started, release = asyncio.Event(), asyncio.Event()
                    releases = []
                    if mode == "create-in-flight":
                        state.provisioning.started, state.provisioning.release = started, release
                    else:
                        schedule = state.provisioning.schedule_resource

                        async def paused_schedule(request):
                            started.set()
                            await release.wait()
                            return await schedule(request)

                        async def release_reservation(**request):
                            releases.append(request)
                            return {"capacity_reservation_id": request["capacity_reservation_id"], "site": request["site_id"]}

                        state.provisioning.schedule_resource = paused_schedule
                        state.runtime.capacity_client.release = release_reservation
                    pending = asyncio.create_task(commit())
                    await asyncio.wait_for(started.wait(), timeout=5)
                    ack = await client.lifecycle_end_delivery(state.negotiation_id, operation_key="racing-end")
                    assert ack.delivery.progress == "end_recorded"
                    assert state.provisioning.terminated == []
                    release.set()
                    result = await asyncio.wait_for(pending, timeout=5)
                    assert result.outcome.status == ("rejected" if mode == "before-dispatch" else "accepted")
                    assert len(state.provisioning.begin_calls) == (0 if releases else 1)
                    assert len(state.provisioning.terminated) == (0 if releases else 1)
                    assert len(releases) == (1 if mode == "before-dispatch" else 0)
                    with transaction(state.runtime.db.db_path) as conn:
                        record = EndSession(conn).read(state.negotiation_id)
                    assert record.committed_at == 1_800_000_000
                    print(mode + ": durable surrender returns without waiting for create; adopted work ends once; no credential disclosure")
                    return
                assert (await commit()).outcome.status == "accepted"
                assert (await commit()).outcome.status == "accepted"
                assert len(state.provisioning.begin_calls) == 1
                kept = await state.runtime.lifecycle.evidence.read(state.negotiation_id)
                assert any(item.kind == "verified_market_envelope" for item in kept.items)
                deals = await state.runtime.lifecycle.seller.list(ListDealsRequest())
                assert state.negotiation_id in {deal.negotiation_id for deal in deals.deals}
                ack = await client.lifecycle_end_delivery(state.negotiation_id, operation_key="first-use-end")
                again = await client.lifecycle_end_delivery(state.negotiation_id, operation_key="first-use-end")
                assert ack.receipt_at == again.receipt_at
                assert again.delivery.progress == "tearing_down"
                assert len(state.provisioning.terminated) == 1
                assert ack.signed_delivery_end_claim is not None
                assert verify_claim(
                    SignedDeliveryEndClaim.model_validate(ack.signed_delivery_end_claim),
                    agreement=hashlib.sha256(canonical_json(json.loads(base64.b64decode(state.opened["agreement_bytes"])))).hexdigest(),
                    seller=SELLER.identity,
                    claim=DeliveryEndClaim(kind="delivery_end", ended_at=ack.receipt_at, delivered=True, cause="payer"),
                )
                read = await buyer_read(client, state.negotiation_id)
                assert read.delivery.recorded_end.cause == "buyer_surrender"
                # Deterministic public development site identity, never for a
                # public network. Its stored event does not prove access revoked.
                site = Ed25519Signer(bytes.fromhex("44" * 32))
                bindings, site_trust = seeded_sites(state.runtime.db.db_path, {"site-a": site.identity})
                object.__setattr__(state.runtime, "site_bindings", bindings)
                object.__setattr__(state.runtime, "service_peer_trust", site_trust)
                report = sign_lease_end(LeaseEndedEvent(
                    event_id="first-use-site-end", capacity_reservation_id="reservation-pay",
                    site_id="site-a", effective_at=ack.receipt_at, cause="termination",
                    source_state="active", reason="buyer-surrender:" + ack.operation_key,
                    caller=SELLER.identity,
                ), site)
                async with client_of(site, "service") as sender:
                    for _ in range(2):
                        taken = await sender.report_lease_ended("reservation-pay", report.model_dump(mode="json"))
                        assert taken.status == "recorded"
                before = await buyer_read(client, state.negotiation_id)
                assert before.delivery.progress == "tearing_down"
                assert len(before.delivery.site_reports) == 1
                assert json.loads(before.delivery.site_reports[0].body) == report.model_dump(mode="json")

                async def lease(_):
                    return SimpleNamespace(end_reports=[report], status="releasing")

                state.provisioning.get_lease = lease
                await state.runtime.lifecycle.recover_site(state.negotiation_id)
                assert (await buyer_read(client, state.negotiation_id)).delivery.site_reports == before.delivery.site_reports
                async with client_of(ADMIN, "service") as wrong_site:
                    try:
                        await wrong_site.report_lease_ended("reservation-pay", report.model_dump(mode="json"))
                    except RefusalError as exc:
                        assert exc.status == 403
                    else:
                        raise AssertionError("wrong site was admitted")
                async with client_of(site, "service") as sender:
                    await sender.report_capacity_released({"capacity_reservation_id": "reservation-pay", "site_id": "site-a"})
                after = await buyer_read(client, state.negotiation_id)
                assert after.delivery.progress == "released"
                assert after.delivery.site_reports == before.delivery.site_reports
            async with client_of(ADMIN, "buyer") as client:
                try:
                    await client.lifecycle_end_delivery(state.negotiation_id, operation_key="wrong-buyer")
                except RefusalError as exc:
                    assert exc.status == 403
                else:
                    raise AssertionError("wrong buyer was admitted")
            print("hosted commit and surrender replay once; wrong buyer/site refuse; exact site report survives push retry/pull; only proven release advances capacity")
        finally:
            await setup.aclose()


if __name__ == "__main__":
    asyncio.run(main())
