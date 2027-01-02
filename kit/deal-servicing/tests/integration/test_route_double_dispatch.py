"""Each re-run lifecycle mutation's exact retry changes nothing a later write did.

The lifecycle routes re-run every exact retry (``LIFECYCLE_ROUTES``): a submit and
a peer message are recognised by their ``operation_key``. Each case is the
request, a later write to the same deal, then the request's exact retry -- the
party's own call under the same request ID, which repeats its origin and is
signed again -- which must leave the servicing database as the later write left it
and answer what the route answers now: the same call under a new request ID. The
submit gains the variant whose retry follows the precondition its domain answers
a recorded submit before: the Agreement authority's credential removed. A
completeness test fails on any re-run mutation no case proves.

Library integration: the handlers under a real admission core over the servicing
database. The snapshot excludes the replay table, whose rows a retry
legitimately touches, and the evidence items, since every signed request and
answer the storefront receives or sends is kept as its own record; the cases
check separately that a retry adds nothing else there.
"""

from __future__ import annotations

import sqlite3
import uuid
from unittest.mock import MagicMock

import injected_time
import pytest
from market_authenticated_requests import REPLAY_TABLE
from market_deal_lifecycle_contracts.models import (
    Accepted, CommitMessage, EndDeliveryAcknowledgement, EndDeliveryMessage, HintMessage, SubmitResponse,
)
from market_deal_lifecycle_contracts.routes import LIFECYCLE_ROUTES
from market_identity import ExactRetry, TrustedIdentitySet
from request_replay.harness import DoubleDispatchCase, assert_complete, run_double_dispatch, sqlite_snapshot

from lifecycle_app import LifecycleParty, lifecycle_app
from market_deal_servicing import (
    DeliveryIngress, EvidenceSession, LifecycleRouteBinding, LifecycleRouteServices, PhysicalResult,
)
from market_deal_servicing.evidence import transaction

RERUN_MUTATIONS = {
    route["operation"] for route in LIFECYCLE_ROUTES
    if route["method"] == "POST" and route["exact_retry"] is ExactRetry.RERUN
}

# A fixed public instant every party here reads: the signing clients, the core and
# the servicing clock all take the installed source.
_NOW = 1_795_000_000


@pytest.fixture(autouse=True)
def injected_clock():
    previous = injected_time.installed()
    injected_time.install(injected_time.InjectedTime(_NOW))
    yield
    injected_time.install(previous)


@pytest.fixture
def world(rig):
    rig["clock"][0] = injected_time.now()
    rig["payment"].supported_commands = frozenset({"stop"})
    rig["payment"].validate = MagicMock(return_value=None)
    rig["payment"].submit.return_value = Accepted()
    rig["dispute"].supported_commands = frozenset({"append"})
    rig["dispute"].submit.return_value = Accepted()
    rig["physical"].apply_end.return_value = PhysicalResult(done=True, progress="tearing_down")

    async def peer(message):
        return SubmitResponse(outcome=Accepted())

    services = LifecycleRouteServices(
        seller=rig["service"](),
        binding=lambda nid: LifecycleRouteBinding(agreement_digest="agreement-digest", 
            buyer=rig["buyer"].identity, seller=rig["seller"].identity, settlement=True,
        ),
        peer=peer,
        ingress=DeliveryIngress(rig["path"], clock=lambda: rig["clock"][0], verify_site=lambda *_: None),
        end=rig["end"],
    )
    administrators = TrustedIdentitySet(identities=(rig["authority_signer"].identity,))
    app = lifecycle_app(rig["path"], lambda: services, seller=rig["seller"], administrators=administrators)
    publishers = TrustedIdentitySet(identities=(rig["seller"].identity,))

    def snapshot():
        with sqlite3.connect(rig["path"]) as conn:
            return sqlite_snapshot(conn, exclude={REPLAY_TABLE, "servicing_evidence_items"})

    def evidence_kinds():
        with transaction(rig["path"]) as conn:
            return sorted(item.evidence_id.split(":")[0] for item in EvidenceSession(conn).read("deal").items)

    return locals()


def submit_case(world, command, *, later_write, operation="lifecycle_submit"):
    administrator = LifecycleParty(
        world["app"], world["rig"]["authority_signer"], "admin", trusted=world["publishers"],
    )
    request_id = uuid.uuid4().hex

    async def send(body, request_id):
        answer = await administrator.lifecycle_submit("deal", body, request_id=request_id)
        return SubmitResponse.model_validate_json(answer).outcome.model_dump(mode="json")

    return administrator, DoubleDispatchCase(
        operation=operation,
        request=lambda: send(command, request_id),
        later_write=later_write(send),
        exact_retry=lambda: send(command, request_id),
        current_answer=lambda: send(command, uuid.uuid4().hex),
    )


async def run_case(world, case):
    before = world["evidence_kinds"]()
    await run_double_dispatch(case, snapshot=world["snapshot"])
    added = world["evidence_kinds"]()
    for kind in before:
        added.remove(kind)
    assert set(added) <= {"lifecycle-request", "lifecycle-response", "buyer-end-envelope"}


def submit_stop(world):
    stop = {"negotiation_id": "deal", "kind": "stop", "operation_key": "stop-1", "payload": {"part": "0"}}

    def later_write(send):
        return lambda: send({**stop, "operation_key": "stop-2"}, uuid.uuid4().hex)

    return submit_case(world, stop, later_write=later_write)


def submit_after_credential_removed(world):
    append = {
        "negotiation_id": "deal", "kind": "append", "operation_key": "append-1",
        "payload": {"case_ref": "case-1", "items": []},
    }

    def later_write(send):
        async def write():
            await send({**append, "operation_key": "append-2"}, uuid.uuid4().hex)
            world["rig"]["credentials"][0] = False
        return write

    return submit_case(world, append, later_write=later_write)


def peer_case(world, message, later_message, *, answered=SubmitResponse):
    buyer = LifecycleParty(world["app"], world["rig"]["buyer"], "buyer", trusted=world["publishers"])
    request_id = uuid.uuid4().hex

    async def answer(request_id):
        body = await buyer.lifecycle_peer("deal", message.model_dump(mode="json"), request_id=request_id)
        return answered.model_validate_json(body).model_dump(mode="json")

    async def later_write():
        await buyer.lifecycle_peer("deal", later_message.model_dump(mode="json"), request_id=uuid.uuid4().hex)

    return buyer, DoubleDispatchCase(
        operation="lifecycle_peer",
        request=lambda: answer(request_id),
        later_write=later_write,
        exact_retry=lambda: answer(request_id),
        current_answer=lambda: answer(uuid.uuid4().hex),
    )


def end_delivery_case(world):
    return peer_case(
        world,
        EndDeliveryMessage(negotiation_id="deal", operation_key="end-1"),
        HintMessage(negotiation_id="deal", operation_key="after-end"),
        answered=EndDeliveryAcknowledgement,
    )


async def test_a_submits_exact_retry_after_a_later_submit_changes_nothing(world):
    client, case = submit_stop(world)
    async with client:
        await run_case(world, case)
    assert world["rig"]["payment"].submit.await_count == 4


async def test_a_submits_exact_retry_after_its_credential_was_removed_is_answered_as_recorded(world):
    client, case = submit_after_credential_removed(world)
    async with client:
        await run_case(world, case)
    # Only the two first submissions reached the authority's adapter.
    assert world["rig"]["dispute"].submit.await_count == 2


async def test_a_commits_exact_retry_after_a_later_hint_changes_nothing(world):
    client, case = peer_case(
        world,
        CommitMessage(negotiation_id="deal", operation_key="commit-1", commitment_ref="commitment"),
        HintMessage(negotiation_id="deal", operation_key="hint-1"),
    )
    async with client:
        await run_case(world, case)


async def test_a_hints_exact_retry_after_a_later_commit_changes_nothing(world):
    client, case = peer_case(
        world,
        HintMessage(negotiation_id="deal", operation_key="hint-1"),
        CommitMessage(negotiation_id="deal", operation_key="commit-1", commitment_ref="commitment"),
    )
    async with client:
        await run_case(world, case)


async def test_an_end_deliverys_exact_retry_after_a_later_hint_changes_nothing(world):
    client, case = end_delivery_case(world)
    async with client:
        await run_case(world, case)
    assert world["rig"]["physical"].apply_end.await_count == 1


async def test_every_re_run_lifecycle_mutation_has_a_case(world):
    built = [
        submit_stop(world), submit_after_credential_removed(world),
        peer_case(world, CommitMessage(negotiation_id="deal", operation_key="c", commitment_ref="x"),
                  HintMessage(negotiation_id="deal", operation_key="h")),
        end_delivery_case(world),
    ]
    for client, _ in built:
        await client.__aexit__(None, None, None)
    assert RERUN_MUTATIONS == {"lifecycle_submit", "lifecycle_peer"}
    assert_complete(RERUN_MUTATIONS, [case for _, case in built])
