"""A recorded adjustment's crash boundary, its lease renewal, a failure after its
commit and its outcome's expiry; and a lost issuance answer, whose retry
supersedes the unused key's secret.

Application integration through the service's generated client, over the composed
service under injected time: a call given an earlier request's ID and origin is its
exact retry, and every answer it reads, a refusal's included, is verified as the
service's. A crash after the adjustment commits is a replay store whose record never
lands, so the attempt ends unrecorded when its lease does, as when the
service stops; a handler held past its lease runs under an admission core built
with a sleep the test steps, its renewal never slept.
"""

from __future__ import annotations

import asyncio
import threading
from typing import Any

import pytest
from apicredits_service_client import RefusalError
from market_authenticated_requests import (
    DEFAULT_LEASE_SECONDS,
    REPLAY_TABLE,
    ROUTE_FAILURE_DETAIL,
    AdmissionCore,
)

from .composition import (
    SKEW,
    STEP_BOUND,
    Service,
    SteppedSleep,
    credit_request,
    gated_client,
    repeating,
    seed_quota,
    seller_client,
)

LEASE = DEFAULT_LEASE_SECONDS
GOODWILL = {"delta": 10, "reason": "goodwill"}


async def _issued_key(app: Any, negotiation_id: str, quantity: int = 5) -> str:
    await seed_quota(app)
    issued = await seller_client(app).submit_credit_issuance(credit_request(negotiation_id, quantity))
    return issued.key_id


def _balance(service: Service, key_id: str) -> int:
    ((balance,),) = service.rows("SELECT balance FROM api_keys WHERE key_id = ?", key_id)
    return int(balance)


def _adjustments(service: Service, key_id: str) -> list[int]:
    return [
        int(quantity)
        for (quantity,) in service.rows(
            "SELECT quantity FROM credit_grants WHERE key_id = ? AND reason = 'goodwill' ORDER BY id", key_id
        )
    ]


class LosesItsRecord:
    """The service's replay store, whose record of an outcome never lands after
    the handler's commit, as when the service stops before recording it."""

    def __init__(self, store: Any) -> None:
        self._store = store

    def __getattr__(self, name: str) -> Any:
        return getattr(self._store, name)

    def record(self, *args: Any, **kwargs: Any) -> bool:
        raise ConnectionError("the service stopped before recording the outcome")


async def test_an_adjustment_whose_outcome_was_never_recorded_is_outcome_unknown_then_read(
    service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    """marketplace-identity "A recorded route's attempt is lost after its domain
    write" and "A caller reads state after an attempt ends unrecorded"."""
    key_id = await _issued_key(service.app, "neg-lost-record")
    store = service.container.resolved_replay_store
    monkeypatch.setattr(service.container, "resolved_replay_store", LosesItsRecord(store))
    seller = seller_client(service.app)

    answered = await seller.adjust_key_balance(key_id, GOODWILL, **repeating("adjust-1"))
    service.advance(LEASE)
    with pytest.raises(RefusalError) as unknown:
        await seller.adjust_key_balance(key_id, GOODWILL, **repeating("adjust-1"))
    read = await seller.get_key(key_id)

    assert answered.balance == 15
    assert (unknown.value.status, unknown.value.code) == (409, "exact_retry_outcome_unknown")
    assert read.balance == 15
    assert _adjustments(service, key_id) == [10]


def _held_app(service: Service, monkeypatch: pytest.MonkeyPatch, sleep: SteppedSleep) -> Any:
    """The service's application, composed again under an admission core like its own,
    over the same replay store, whose lease renewal waits on ``sleep``."""
    main = service.main
    assert main is not None
    core = AdmissionCore(
        signer=service.identity.require_signer,
        trust=service.identity.trust,
        store=service.container.resolved_replay_store,
        settings=main.credits_core.settings,
        max_skew_seconds=SKEW,
        lease_seconds=LEASE,
        time_setting_operation="credits_system_time",
        sleep=sleep,
    )
    monkeypatch.setattr(main, "credits_core", core)
    return main.create_application({"injected-time": True})


async def test_an_adjustment_held_past_its_lease_is_in_progress_then_answers_its_outcome(
    service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    """marketplace-identity "A recorded route's handler runs longer than its
    lease period": the lease was renewed, so the retry is refused as in
    progress without a second dispatch, and once the handler returns a later
    retry receives its recorded outcome."""
    key_id = await _issued_key(service.app, "neg-held")
    keys = service.container.resolved_keys_service
    adjust = keys.adjust
    started, finish = threading.Event(), threading.Event()
    dispatches: list[int] = []

    def held(**kwargs: Any) -> Any:
        dispatches.append(kwargs["delta"])
        started.set()
        assert finish.wait(STEP_BOUND)
        return adjust(**kwargs)

    monkeypatch.setattr(keys, "adjust", held)
    sleep = SteppedSleep()
    seller = seller_client(_held_app(service, monkeypatch, sleep))

    def adjusted() -> Any:
        return seller.adjust_key_balance(key_id, GOODWILL, **repeating("adjust-held"))

    first = asyncio.create_task(adjusted())
    assert await asyncio.to_thread(started.wait, STEP_BOUND)
    service.advance(LEASE // 3)
    await sleep.step()
    service.advance(LEASE - 5)
    with pytest.raises(RefusalError) as in_progress:
        await adjusted()
    finish.set()
    answered = await asyncio.wait_for(first, STEP_BOUND)
    retried = await adjusted()

    assert in_progress.value.status == 409
    assert in_progress.value.body == {
        "code": "request_in_progress",
        "detail": "The authenticated request is still in progress",
    }
    assert sleep.asked[:2] == [LEASE / 3, LEASE / 3]
    assert answered.balance == 15
    assert retried == answered
    assert dispatches == [10]
    assert _adjustments(service, key_id) == [10]


async def test_an_adjustment_raising_after_its_commit_is_a_recorded_signed_500(
    service: Service, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """marketplace-identity "A recorded route raises after its domain write
    commits": the signed 500 is the request's outcome, so its exact retry is
    answered the same and dispatches nothing."""
    key_id = await _issued_key(service.app, "neg-raised")
    keys = service.container.resolved_keys_service
    adjust = keys.adjust
    dispatches: list[int] = []

    def raising(**kwargs: Any) -> Any:
        dispatches.append(kwargs["delta"])
        adjust(**kwargs)
        raise RuntimeError("a failure after the adjustment committed")

    monkeypatch.setattr(keys, "adjust", raising)
    seller = seller_client(service.app)

    with caplog.at_level("ERROR"), pytest.raises(RefusalError) as failed:
        await seller.adjust_key_balance(key_id, GOODWILL, **repeating("adjust-raised"))
    with pytest.raises(RefusalError) as retried:
        await seller.adjust_key_balance(key_id, GOODWILL, **repeating("adjust-raised"))

    assert (failed.value.status, failed.value.body) == (500, {"detail": ROUTE_FAILURE_DETAIL})
    assert (retried.value.status, retried.value.body) == (500, failed.value.body)
    assert "a failure after the adjustment committed" in caplog.text
    assert dispatches == [10]
    assert _balance(service, key_id) == 15
    assert service.rows(
        f"SELECT resolution, outcome_status FROM {REPLAY_TABLE} WHERE request_id = ?", "adjust-raised"
    ) == [("recorded", 500)]


async def test_an_adjust_retry_older_than_the_retention_is_a_signed_410(service: Service) -> None:
    """marketplace-identity "A recorded outcome expires", under a retention the
    service's settings shorten."""
    service.monkeypatch.setenv("APICREDITS_AUTHENTICATED_REQUESTS__RECORDED_OUTCOME_RETENTION_SECONDS", "600")
    service.start()
    key_id = await _issued_key(service.app, "neg-expired")
    seller = seller_client(service.app)
    await seller.adjust_key_balance(key_id, GOODWILL, **repeating("adjust-expired"))

    service.advance(601)
    with pytest.raises(RefusalError) as expired:
        await seller.adjust_key_balance(key_id, GOODWILL, **repeating("adjust-expired"))

    assert (expired.value.status, expired.value.code) == (410, "exact_retry_expired")
    assert _adjustments(service, key_id) == [10]
    assert _balance(service, key_id) == 15


async def test_a_lost_issuance_answer_is_superseded_by_its_retry_and_no_secret_is_kept(service: Service) -> None:
    """marketplace-identity "An issuance answer is lost": the issuance runs
    again, the unused key's secret is rotated so the first fails to
    authenticate, and the replay store holds neither."""
    await seed_quota(service.app)
    seller = seller_client(service.app)
    request = credit_request("neg-lost-answer", 5)
    lost = await seller.submit_credit_issuance(request, **repeating("issue-1"))

    retried = await seller.submit_credit_issuance(request, **repeating("issue-1"))
    gated = gated_client(service.app)
    first_secret, second_secret = lost.secret, retried.secret

    assert retried.already_issued is True and retried.key_id == lost.key_id
    assert first_secret and second_secret and second_secret != first_secret
    assert (await gated.verify(lost.key_id, {"secret": first_secret})).valid is False
    assert (await gated.verify(lost.key_id, {"secret": second_secret})).valid is True
    stored = [cell if isinstance(cell, bytes) else str(cell).encode() for row in service.replay_rows() for cell in row]
    assert stored
    for secret in (first_secret, second_secret):
        private = secret.split(".", 1)[1].encode()
        assert not [cell for cell in stored if private in cell]
