"""`market-storefront deals preempt` gives the seller's notice through the typed client and
displays what the authority answered."""

from __future__ import annotations

import contextlib
import json

import pytest
from vm_storefront_client import RefusalError
from vm_storefront_client.generated import LifecycleOutcome

from market_storefront.groups import deals as group

PENDING = {"status": "pending", "reason": "the notice is recorded and takes effect at its time"}
UNKNOWN = {"status": "unknown", "reason": "the payments service did not answer"}
ACCEPTED = {
    "status": "accepted",
    "records": [
        {
            "negotiation_id": "neg-1",
            "commitment_ref": "transaction-1",
            "part": "rate",
            "kind": "stop",
            "actor": "payee",
            "at": 1_800_000_120,
            "cause": "payee",
            "sequence": 3,
            "authority_record_ref": "event-3",
        }
    ],
}


class _Client:
    """The seller's client, answering each notice with ``outcome`` or failing with it."""

    def __init__(self, outcome: dict | Exception) -> None:
        self.outcome = outcome
        self.notices: list[tuple[str, str, int | None]] = []

    def lifecycle_notice_sync(self, negotiation_id, *, operation_key, at=None):
        self.notices.append((negotiation_id, operation_key, at))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return LifecycleOutcome.from_dict({"outcome": self.outcome})


@pytest.fixture
def answering(monkeypatch):
    def install(outcome: dict | Exception) -> _Client:
        client = _Client(outcome)
        monkeypatch.setattr(group, "lifecycle_client", lambda _url: contextlib.nullcontext(client))
        return client

    return install


@pytest.mark.parametrize("outcome", (PENDING, UNKNOWN, ACCEPTED), ids=lambda outcome: outcome["status"])
def test_a_notice_displays_the_authoritys_status(runner, app, answering, outcome):
    client = answering(outcome)

    result = runner.invoke(
        app, ["deals", "preempt", "neg-1", "--operation-key", "stop-1", "--at", "1800000000"]
    )

    assert result.exit_code == 0, result.output
    assert client.notices == [("neg-1", "stop-1", 1_800_000_000)]
    shown = json.loads(result.stdout)["outcome"]
    assert (shown["status"], shown.get("reason")) == (outcome["status"], outcome.get("reason"))
    # The time a stop takes effect is the authority's, not the one asked for.
    effective = [record["at"] for record in shown.get("records", [])]
    assert effective == [record["at"] for record in outcome.get("records", [])]


def test_a_notice_naming_no_time_leaves_it_to_the_authority(runner, app, answering):
    client = answering(PENDING)

    result = runner.invoke(app, ["deals", "preempt", "neg-1", "--operation-key", "stop-1"])

    assert result.exit_code == 0, result.output
    assert client.notices == [("neg-1", "stop-1", None)]


def test_a_rejected_notice_is_displayed_and_fails(runner, app, answering):
    rejected = {"status": "rejected", "reason": "the option grants the payee no early stop"}
    answering(rejected)

    result = runner.invoke(app, ["deals", "preempt", "neg-1", "--operation-key", "stop-1"])

    assert result.exit_code == 1
    assert json.loads(result.stdout)["outcome"]["reason"] == rejected["reason"]


def test_a_refused_notice_displays_the_storefronts_reason(runner, app, answering):
    refusal = RefusalError(
        "refused", operation_id="lifecycle_submit", status=409, body={"detail": "the key is another command's"}
    )
    answering(refusal)

    result = runner.invoke(app, ["deals", "preempt", "neg-1", "--operation-key", "stop-1"])

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "the key is another command's" in result.stderr
