"""What the credits service holds across a restart, what it answers before any
credential is presented, and what it refuses to start on.

Application integration: the service composed under injected time and composed
again over the same database as after a restart, driven through the canonical
clients, whose call under a request ID they already signed is the exact retry. A
changed reuse of a request ID is a request no typed client sends, so it is raw,
asserting its status and signature. The probes are read by a caller holding no
credential at all.
"""

from __future__ import annotations

import os
import subprocess
import sys

import httpx
import pytest
from market_identity import canonical_json

from .composition import (
    BASE_URL,
    GATED_SIGNER,
    START,
    STOREFRONT_SIGNER,
    Service,
    ServiceTransport,
    credit_request,
    gated_client,
    seed_quota,
    send_signed,
    seller_client,
)


async def test_an_exact_adjust_retry_across_a_restart_is_answered_with_its_recorded_outcome(
    service: Service,
) -> None:
    """marketplace-identity "An authority restarts": the reservation is durable,
    so the retry inside the retention is answered with the recorded outcome and
    no second adjustment applies, and a changed reuse of the request ID is
    refused as a replay conflict."""
    await seed_quota(service.app)
    seller = seller_client(service.app, transport=ServiceTransport(service))
    issued = await seller.submit_credit_issuance(credit_request("neg-restart", 5))
    adjusted = await seller.adjust_key_balance(issued.key_id, delta=10, reason="goodwill", request_id="adjust-1")

    service.start()
    service.advance(60)
    retried = await seller.adjust_key_balance(issued.key_id, delta=10, reason="goodwill", request_id="adjust-1")
    changed = await send_signed(
        service.app, method="POST", path=f"/api/v1/keys/{issued.key_id}/adjust", operation="credits_key_adjust",
        resource=issued.key_id, signer=STOREFRONT_SIGNER, role="seller",
        body=canonical_json({"delta": 20, "reason": "goodwill"}), request_id="adjust-1", origin=START,
    )

    assert retried == adjusted
    assert changed.status == 409 and changed.signed
    assert service.rows("SELECT balance FROM api_keys WHERE key_id = ?", issued.key_id) == [(15,)]
    assert service.rows("SELECT quantity FROM credit_grants WHERE key_id = ? ORDER BY id", issued.key_id) == [
        (5,),
        (10,),
    ]


async def test_a_consume_replayed_with_changed_content_after_a_restart_is_refused(service: Service) -> None:
    """A re-run route's reservation is durable too: after the restart, the
    request ID the first composition admitted is refused with other content,
    and nothing is charged."""
    await seed_quota(service.app)
    issued = await seller_client(service.app).submit_credit_issuance(credit_request("neg-restart-consume", 5))
    await gated_client(service.app).consume(
        key_id=issued.key_id, amount=1, idempotency_key="c-1", request_id="consume-1"
    )

    service.start()
    replayed = await send_signed(
        service.app, method="POST", path=f"/api/v1/keys/{issued.key_id}/consume", operation="credits_key_consume",
        resource=issued.key_id, signer=GATED_SIGNER, role="service",
        body=canonical_json({"amount": 1, "idempotency_key": "c-2"}), request_id="consume-1", origin=START,
    )

    assert replayed.status == 409 and replayed.signed
    assert service.rows("SELECT balance FROM api_keys WHERE key_id = ?", issued.key_id) == [(4,)]


@pytest.mark.parametrize("path", ["/health", "/api/v1/system/health", "/api/v1/system/version"])
async def test_the_probes_answer_unsigned_to_a_caller_holding_no_credential(service: Service, path: str) -> None:
    """The service starts with its version probe marked, and an orchestrator
    holding no marketplace credential reads liveness and the running version.
    Raw, reading the unsigned probe: no typed client reads it."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=service.app), base_url=BASE_URL) as anonymous:
        response = await anonymous.get(path)

    assert response.status_code == 200
    assert "Signature" not in response.headers and "Signature-Input" not in response.headers
    if path.endswith("/version"):
        assert response.json()["service"] == "arkhai-apicredits-service"
        assert response.json()["version"]
    else:
        assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(
    "variable",
    [
        "APICREDITS_AUTHENTICATED_REQUESTS__RECORDED_OUTCOME_RETENTION_SECONDS",
        "APICREDITS_AUTHENTICATED_REQUESTS__REPLAY_PRUNE_INTERVAL_SECONDS",
    ],
)
def test_the_service_refuses_to_start_on_a_setting_that_is_not_a_positive_integer(variable: str) -> None:
    """The composition root itself, started in a process of its own with the
    setting stated through the loader's override layer."""
    started = subprocess.run(
        [sys.executable, "-c", "import apicredits_service.main"],
        env={**os.environ, variable: "0"},
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert started.returncode != 0
    assert variable.split("__")[-1].lower() in started.stderr
