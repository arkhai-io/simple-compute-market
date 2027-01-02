"""A splitter-backed interruption's exact retry, through the administrator's typed
client and the storefront's admission core.

The interruption is recognised by its operation key, as a hosted one is: retried
after a later write to its escrow, it is answered from its record and truncates
nothing again. The site is doubled where the storefront's capacity runtime wraps
it: a site client listing the escrow's live reservation, and a runtime recording
each lease truncation, the storefront's container holding it as composition
does. The listing's capacity binding is read from the deal's database.
"""

from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import patch

import injected_time
import pytest
import pytest_asyncio
from core_storefront.aggregation import AggregateCapacityClient
from market_authenticated_requests import REPLAY_TABLE
from market_identity import Ed25519Signer, TrustedIdentitySet
from request_replay.harness import DoubleDispatchCase, run_double_dispatch, sqlite_snapshot
from vm_storefront_client import VmStorefrontClient, request_identity
from vm_storefront_client.generated import DealInterrupted

import market_storefront.admission as admission
import market_storefront.container as _container
import market_storefront.server  # noqa: F401 - controller composition order
from tests.admission import application, client_of
from tests.fulfillment_fixtures import BUYER_PRINCIPAL, make_vm_lifecycle_fixture

STOREFRONT = Ed25519Signer(b"\x62" * 32)
ADMIN = Ed25519Signer(b"\x63" * 32)
RESERVATION = {
    "capacity_reservation_id": "alloc-1",
    "state": "leased",
    "resource_id": "machine-1",
    "site": "site-1",
}


class _Site:
    """A site listing the escrow's one live reservation."""

    async def list_reservations(self, *, escrow_uid: str | None = None, **_: Any) -> list[dict[str, Any]]:
        return [RESERVATION] if escrow_uid == "escrow-1" else []


class _Runtime:
    """The capacity runtime, its aggregate over the doubled site, recording
    every lease truncation."""

    def __init__(self) -> None:
        self.truncations: list[tuple[Any, str]] = []
        self._client = AggregateCapacityClient({"site-1": _Site()})  # type: ignore[dict-item]

    def client(self) -> AggregateCapacityClient:
        return self._client

    async def truncate_lease(self, binding, *, capacity_reservation_id: str, lease_end_utc: str) -> dict[str, Any]:
        self.truncations.append((binding, lease_end_utc))
        return {**RESERVATION, "lease_end_utc": lease_end_utc}


@pytest_asyncio.fixture
async def world(tmp_path) -> AsyncIterator[tuple[VmStorefrontClient, Any, _Runtime]]:
    lifecycle = await make_vm_lifecycle_fixture(tmp_path / "interrupt.db", status="ready")
    await lifecycle.db.commit_settlement_plan(
        negotiation_id="neg-1",
        settlement_plan={
            "obligations": [],
            "buyer_principal": BUYER_PRINCIPAL.model_dump(mode="json"),
            "seller_principal": STOREFRONT.identity.model_dump(mode="json"),
            "service_terms": {
                "interruptible": {"schema": "vms.interruptible.v1", "refund_authority": "seller_declared"}
            },
        },
        buyer_principal=BUYER_PRINCIPAL,
        seller_principal=STOREFRONT.identity,
    )
    runtime = _Runtime()
    saved = {
        name: getattr(_container, name)
        for name in ("resolved_sqlite_client", "resolved_marketplace_signer", "resolved_capacity_runtime")
    }
    _container.resolved_sqlite_client = lifecycle.db
    _container.resolved_marketplace_signer = STOREFRONT
    _container.resolved_capacity_runtime = runtime

    with patch.object(
        admission,
        "administrator_configs",
        lambda: {"operator": TrustedIdentitySet(identities=(ADMIN.identity,))},
    ):
        admission.initialize_administrator_identities(lifecycle.db.db_path)
        async with client_of(application(), ADMIN, "admin", publisher=STOREFRONT.identity) as client:
            yield client, lifecycle, runtime
    for name, value in saved.items():
        setattr(_container, name, value)


@pytest.mark.asyncio
async def test_an_interrupt_retried_after_a_later_write_truncates_nothing_again(world):
    """The interrupt's double-dispatch case: its exact retry, after a later write
    to its escrow, is answered from its record, as the route answers that
    operation key now, and truncates the lease no second time."""
    client, lifecycle, runtime = world

    once = request_identity(request_id="interrupt-once", origin=injected_time.now())

    async def interrupt(headers: dict[str, str] | None = None) -> DealInterrupted:
        return await client.interrupt_deal(
            "escrow-1",
            {
                "reason": "spot_preemption",
                "operation_key": "spot-1",
                "interrupted_at_utc": "2026-06-24T10:11:12Z",
            },
            _headers=headers,
        )

    def snapshot() -> dict:
        with sqlite3.connect(lifecycle.db.db_path) as conn:
            return sqlite_snapshot(conn, exclude={REPLAY_TABLE, "stage_events"})

    await run_double_dispatch(
        DoubleDispatchCase(
            operation="admin_interrupt_deal",
            request=lambda: interrupt(once),
            later_write=lambda: lifecycle.db.update_escrow(escrow_uid="escrow-1", reason="operator_followup"),
            exact_retry=lambda: interrupt(once),
            current_answer=interrupt,
        ),
        snapshot=snapshot,
    )

    assert runtime.truncations == [(lifecycle.capacity_binding, "2026-06-24 10:11:12")]
    escrow = await lifecycle.db.load_escrow(escrow_uid="escrow-1")
    assert escrow is not None and escrow["reason"] == "operator_followup"


@pytest.mark.asyncio
async def test_an_interruption_reads_each_member_left_out_as_its_default(world):
    """Nothing stated interrupts now, giving no reason and no payout amounts, and is no
    dry run: the lease is truncated, and an interruption stating nothing again is the one
    recorded."""
    client, _lifecycle, runtime = world

    first = await client.interrupt_deal("escrow-1", {})
    again = await client.interrupt_deal("escrow-1", {})

    assert (first.status, first.lease_truncated) == ("interrupted", True)
    assert (first.seller_amount, first.refund_amount) == (None, None)
    assert again == first
    assert len(runtime.truncations) == 1
