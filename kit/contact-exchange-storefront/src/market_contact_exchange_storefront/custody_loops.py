"""Introduction custody's two workers as a storefront's lifecycle loops.

A storefront's loop controller gates, times and locks its own loops, so it runs
each worker's ``run_cycle`` as the loop's step and its ``preview`` as the
loop's preview, never the worker's own timer. These are those steps and
previews, framework-free like the reveal service, each answering what a
storefront's lifecycle route returns for it, beside the worker's status: the
retention sweep's beside its window and how far past it the oldest unredacted
introduction is, and the re-encryption worker's beside the primary key and what
each key still holds, so an operator previewing or stepping either reads its
status, and after a rotation reads the old key's count fall to zero. The same
two statuses, read live rather than from a cycle, are what a storefront's
administrator status carries. A step given no worker answers that the loop is
disabled, as a storefront answers while contact exchange is not composed.
See openspec/specs/contact-exchange-settlement/spec.md, "A storefront holds its
introductions in introduction custody".
"""

from __future__ import annotations

import logging
from typing import Any

from market_introduction_custody import IntroductionRekey, IntroductionRetentionSweep

from .retention import INTRODUCTION_RETENTION_LOOP

#: The loop name a storefront registers the re-encryption worker under, and the
#: route name its lifecycle controls step and preview it by.
INTRODUCTION_REKEY_LOOP = "introduction_rekey"
INTRODUCTION_REKEY_ROUTE = "introduction-rekey"

#: How often a storefront re-encrypts contacts under custody's primary key
#: unless ``[introduction_custody] rekey_interval_seconds`` says otherwise.
INTRODUCTION_REKEY_INTERVAL_SECONDS = 3600

logger = logging.getLogger(__name__)


def _disabled(loop: str) -> dict[str, Any]:
    return {"loop": loop, "enabled": False}


async def _overdue(sweep: IntroductionRetentionSweep) -> dict[str, Any]:
    status = await sweep.status()
    return {
        "window_seconds": status["window_seconds"],
        "oldest_overdue_seconds": status["oldest_overdue_seconds"],
    }


async def retention_cycle(sweep: IntroductionRetentionSweep | None) -> dict[str, Any]:
    """One sweep cycle: the payloads of every eligible introduction in one batch
    deleted, with how overdue the oldest remaining introduction is."""

    if sweep is None:
        return _disabled(INTRODUCTION_RETENTION_LOOP)
    report = await sweep.run_cycle()
    if report["redacted"]:
        logger.info("[RETENTION] deleted payloads of %d introduction(s)", report["redacted"])
    return {
        "loop": INTRODUCTION_RETENTION_LOOP,
        "deleted": report["redacted"],
        **(await _overdue(sweep)),
    }


async def retention_preview(sweep: IntroductionRetentionSweep | None) -> dict[str, Any]:
    """The introductions the next sweep cycle would delete, deleting none, with
    how far past the window the oldest unredacted introduction is."""

    if sweep is None:
        return _disabled(INTRODUCTION_RETENTION_LOOP)
    return {
        "loop": INTRODUCTION_RETENTION_LOOP,
        **(await sweep.preview()),
        **(await _overdue(sweep)),
    }


async def retention_drain(sweep: IntroductionRetentionSweep) -> dict[str, Any]:
    """The startup sweep: cycles until nothing eligible remains, logging how overdue
    the oldest introduction was before it, which a storefront runs before it
    accepts requests."""

    report = await sweep.drain()
    logger.info(
        "[STARTUP] Introduction retention drained: deleted payloads of %d introduction(s); "
        "oldest_overdue_seconds=%s",
        report["redacted"],
        report["oldest_overdue_seconds"],
    )
    return report


async def _key_holdings(rekey: IntroductionRekey) -> dict[str, Any]:
    status = await rekey.status()
    return {"primary_key_id": status["primary_key_id"], "keys": status["keys"]}


async def rekey_cycle(rekey: IntroductionRekey | None) -> dict[str, Any]:
    """One re-encryption cycle, with each key's holdings once it has run."""

    if rekey is None:
        return _disabled(INTRODUCTION_REKEY_LOOP)
    report = await rekey.run_cycle()
    if report["reencrypted"] or report["held_reencrypted"]:
        logger.info(
            "[REKEY] re-encrypted %d introduction(s) and %d held contact(s) under the primary key",
            report["reencrypted"],
            report["held_reencrypted"],
        )
    return {"loop": INTRODUCTION_REKEY_LOOP, **report, **(await _key_holdings(rekey))}


async def rekey_preview(rekey: IntroductionRekey | None) -> dict[str, Any]:
    """What the next re-encryption cycle would re-encrypt, with each key's holdings."""

    if rekey is None:
        return _disabled(INTRODUCTION_REKEY_LOOP)
    return {
        "loop": INTRODUCTION_REKEY_LOOP,
        **(await rekey.preview()),
        **(await _key_holdings(rekey)),
    }


async def custody_status(
    sweep: IntroductionRetentionSweep, rekey: IntroductionRekey
) -> dict[str, Any]:
    """Custody's live status for a storefront's administrator status: the
    sweep's window and how far past it the oldest unredacted introduction is,
    and the primary key with what each key holds, read when asked rather than
    left by the last cycle, so an operator watching a rotation sees the old
    key's count fall to zero before removing it."""

    return {
        "retention": await _overdue(sweep),
        "rekey": await _key_holdings(rekey),
    }


__all__ = [
    "INTRODUCTION_REKEY_INTERVAL_SECONDS",
    "INTRODUCTION_REKEY_LOOP",
    "INTRODUCTION_REKEY_ROUTE",
    "custody_status",
    "rekey_cycle",
    "rekey_preview",
    "retention_cycle",
    "retention_drain",
    "retention_preview",
]
