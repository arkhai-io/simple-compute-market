"""A listing's send turn and state lock."""

from __future__ import annotations

import asyncio

import pytest
from operator_doubles import (
    BOUND,
    Hooks,
    Registries,
    Repository,
    candidate,
    listing,
    runtime,
)

from market_capacity_publication import ListingLocks


@pytest.mark.asyncio
async def test_two_runtimes_over_one_instance_share_a_listings_turn():
    repository = Repository(listing())
    registries = Registries(repository)
    locks = ListingLocks()
    first = runtime(repository, registries, locks=locks)
    arriving = Hooks()
    second = runtime(repository, registries, locks=locks, hooks=arriving)
    registries.hold = "publish"

    sending = asyncio.create_task(first.publish(candidate(repository)))
    await asyncio.wait_for(registries.held.wait(), BOUND)
    waiting = asyncio.create_task(second.publish(candidate(repository)))
    await asyncio.wait_for(arriving.validated.wait(), BOUND)
    assert registries.sent() == [("publish", registries.urls[0])]

    registries.release.set()
    await asyncio.wait_for(asyncio.gather(sending, waiting), BOUND)

    assert len(registries.sent()) == 2
    assert locks.held == 0


@pytest.mark.asyncio
async def test_listings_take_turns_independently():
    locks = ListingLocks()

    async with locks.send_turn("listing-1"):

        async def other() -> None:
            async with locks.send_turn("listing-2"):
                pass

        await asyncio.wait_for(asyncio.create_task(other()), BOUND)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["send_turn", "state"])
async def test_a_cancelled_holder_releases_and_a_cancelled_waiter_leaves_nothing(kind):
    locks = ListingLocks()
    take = getattr(locks, kind)
    entered = asyncio.Event()
    arriving = asyncio.Event()

    async def hold() -> None:
        arriving.set()
        async with take("listing-1"):
            entered.set()
            await asyncio.Event().wait()

    holder = asyncio.create_task(hold())
    await asyncio.wait_for(entered.wait(), BOUND)
    arriving.clear()
    waiter = asyncio.create_task(hold())
    await asyncio.wait_for(arriving.wait(), BOUND)
    waiter.cancel()
    holder.cancel()
    await asyncio.wait_for(
        asyncio.gather(holder, waiter, return_exceptions=True), BOUND
    )

    assert locks.held == 0

    async def after() -> None:
        async with take("listing-1"):
            pass

    await asyncio.wait_for(after(), BOUND)


@pytest.mark.asyncio
async def test_a_turn_under_a_state_lock_is_refused_rather_than_deadlocking():
    locks = ListingLocks()
    turn_taken = asyncio.Event()
    state_taken = asyncio.Event()

    async def turn_then_state() -> None:
        async with locks.send_turn("listing-1"):
            turn_taken.set()
            await asyncio.wait_for(state_taken.wait(), BOUND)
            async with locks.state("listing-1"):
                pass

    async def state_then_turn() -> None:
        await asyncio.wait_for(turn_taken.wait(), BOUND)
        async with locks.state("listing-1"):
            state_taken.set()
            async with locks.send_turn("listing-1"):
                pass

    ordered, inverted = await asyncio.wait_for(
        asyncio.gather(turn_then_state(), state_then_turn(), return_exceptions=True),
        BOUND,
    )

    assert ordered is None
    assert isinstance(inverted, RuntimeError)
    assert locks.held == 0
