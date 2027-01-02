"""`market service` heartbeat emission: signature format + loop behavior."""

from __future__ import annotations

import json

from arkhai_vms_buyer import service_cli
from identity_helpers import BUYER_SIGNER, SELLER_SIGNER, reaching, seller_principals

DEAL_REF = "deal-123"


def test_a_heartbeat_names_both_parties_and_trusts_the_seller_s_current_principals():
    refreshes = 0

    def resolve_seller_principals():
        nonlocal refreshes
        refreshes += 1
        return seller_principals()

    def answer(request):
        return {**json.loads(request.content), "deal_ref": DEAL_REF, "sent_at_unix": 1, "heartbeat_count": 1,
                "next_expected_by_unix": 60}

    with reaching(answer) as seller:
        ack = service_cli.send_heartbeat(
            seller_url="http://seller:8001/",
            deal_ref=DEAL_REF,
            principal=BUYER_SIGNER.identity,
            signer=BUYER_SIGNER,
            seller_principal=SELLER_SIGNER.identity,
            resolve_seller_principals=resolve_seller_principals,
        )

    assert (ack.heartbeat_count, ack.next_expected_by_unix) == (1, 60)
    [request] = seller.received
    assert request.url == f"http://seller:8001/api/v1/deals/{DEAL_REF}/heartbeat"
    assert seller.bodies() == [{
        "buyer_principal": BUYER_SIGNER.identity.model_dump(mode="json"),
        "seller_principal": SELLER_SIGNER.identity.model_dump(mode="json"),
        "payload": {"schema": "vms.heartbeat.v1", "status": "healthy"},
    }]
    assert request.headers["market-operation"] == "deal_heartbeat"
    assert request.headers["market-resource"] == DEAL_REF
    assert refreshes == 1


def test_expiration_extraction_prefers_settlement_plan():
    class Deal:
        settlement_plan = {
            "obligations": [
                {"mechanism": "alkahest.v1", "expiration_unix": 1_900_000_000},
            ],
        }

    assert service_cli._deal_expiration_unix(Deal()) == 1_900_000_000.0

    class NoPlan:
        settlement_plan = None

    assert service_cli._deal_expiration_unix(NoPlan()) is None


def test_cadence_prefers_plan_service_terms():
    class Deal:
        settlement_plan = {
            "obligations": [],
            "service_terms": {"heartbeat": {"interval_seconds": 45}},
        }

    assert service_cli._plan_heartbeat_interval(Deal()) == 45.0

    class Bare:
        settlement_plan = {"obligations": []}

    assert service_cli._plan_heartbeat_interval(Bare()) is None
