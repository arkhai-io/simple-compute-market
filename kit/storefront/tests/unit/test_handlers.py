"""The handlers every storefront answers the same operations with, called as its routes call them."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import HTTPException
from market_storefront_kit import StorefrontLoopController, TradingPause
from market_storefront_kit.handlers import storefront_handlers


def _handlers(*, pause: TradingPause | None = None, loops: StorefrontLoopController | None = None) -> dict[str, Any]:
    def no_repository() -> Any:
        raise AssertionError("the request reads no stage event")

    held = pause or TradingPause()
    return storefront_handlers(
        get_trading_pause=lambda: held, get_loops=lambda: loops, get_repository=no_repository
    )


async def test_a_pause_holds_trading_until_it_is_resumed() -> None:
    pause = TradingPause()
    handlers = _handlers(pause=pause)

    assert ((await handlers["admin_pause"]()).paused, pause.paused) == (True, True)
    assert ((await handlers["admin_resume"]()).paused, pause.paused) == (False, False)


@pytest.mark.parametrize(
    ("operation", "arguments"),
    [
        ("admin_pause_lifecycle_loops", ()),
        ("admin_resume_lifecycle_loops", ()),
        ("admin_run_lifecycle_cycle", ("listing-seed",)),
        ("admin_dry_run_lifecycle_cycle", ("listing-seed",)),
    ],
)
async def test_a_storefront_whose_loops_are_not_made_yet_is_unavailable(operation, arguments) -> None:
    with pytest.raises(HTTPException) as refused:
        await _handlers()[operation](*arguments)

    assert refused.value.status_code == 503


@pytest.mark.parametrize("operation", ["admin_run_lifecycle_cycle", "admin_dry_run_lifecycle_cycle"])
async def test_a_loop_the_storefront_does_not_run_is_not_found(operation) -> None:
    with pytest.raises(HTTPException) as refused:
        await _handlers(loops=StorefrontLoopController())[operation]("no-such-loop")

    assert refused.value.status_code == 404


async def test_a_loops_cycle_answers_what_its_step_reports() -> None:
    async def step() -> dict[str, Any]:
        return {"state": "done"}

    loops = StorefrontLoopController()
    loops.register_step("listing-seed", route="listing-seed", step=step)

    assert await _handlers(loops=loops)["admin_run_lifecycle_cycle"]("listing-seed") == {"state": "done"}


async def test_a_stream_of_stage_events_is_refused_before_any_is_read() -> None:
    with pytest.raises(HTTPException) as refused:
        await _handlers()["get_events"](
            since_id=0, limit=100, stream="sse", stage=None, listing_id=None, negotiation_id=None
        )

    assert refused.value.status_code == 400
