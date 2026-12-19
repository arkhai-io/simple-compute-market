"""Retention of the fee quotes a storefront recorded.

A recorded quote is the seller's evidence of the fee the payments service
promised for a checkout, which a dispute or refund on a long rental may need
long after acceptance, so by default every quote is kept. A seller's finite
``fee_quote_retention_seconds`` deletes each quote once that many seconds have
passed since its deadline, whether or not the acceptance it was obtained for
was recorded. The window governs only how long the storefront keeps its
evidence, never the fee. No retained row refers to a quote, so deleting one
leaves nothing dangling.

A storefront runs :meth:`FeeQuoteRetentionSweep.run_cycle` as one of its
lifecycle loops under :data:`FEE_QUOTE_RETENTION_LOOP`, every
``fee_quote_retention_sweep_interval_seconds``, and its lifecycle controls step
and preview the loop by :data:`FEE_QUOTE_RETENTION_ROUTE`. Pruning needs neither
the payments service nor its key, so the sweep keeps running while Arkhai
payments are switched off. Given no sweep, :func:`run_fee_quote_retention` and
:func:`preview_fee_quote_retention` answer that the loop is disabled.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import injected_time

from .quote_store import SQLiteFeeQuoteStore
from .settlement_config import INDEFINITE_FEE_QUOTE_RETENTION, ArkhaiPaymentsConfig

#: The loop name a storefront registers the sweep under, and the route name its
#: lifecycle controls step and preview it by.
FEE_QUOTE_RETENTION_LOOP = "fee_quote_retention"
FEE_QUOTE_RETENTION_ROUTE = "fee-quote-retention"

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class FeeQuoteRetention:
    """The configured window, counted from each quote's deadline, and how often
    the sweep runs. A ``window_seconds`` of ``None`` keeps every quote."""

    window_seconds: int | None
    sweep_interval_seconds: int

    def cutoff(self, now: int) -> int | None:
        """The deadline before which a quote is past the window at ``now``, in
        Unix seconds; ``None`` when every quote is kept."""

        if self.window_seconds is None:
            return None
        return now - self.window_seconds


def fee_quote_retention(config: ArkhaiPaymentsConfig) -> FeeQuoteRetention:
    """The retention ``[Settlement.arkhai_payments]`` configures."""

    window = config.fee_quote_retention_seconds
    return FeeQuoteRetention(
        window_seconds=None if window == INDEFINITE_FEE_QUOTE_RETENTION else int(window),
        sweep_interval_seconds=config.fee_quote_retention_sweep_interval_seconds,
    )


class FeeQuoteRetentionSweep:
    """One storefront's sweep of its recorded quotes under its configured window.

    It reads the time from the process's time source at each cycle and
    preview, so a quote becomes eligible as that time passes its deadline plus
    the window.
    """

    def __init__(self, store: SQLiteFeeQuoteStore, retention: FeeQuoteRetention) -> None:
        self._store = store
        self._retention = retention

    @property
    def retention(self) -> FeeQuoteRetention:
        return self._retention

    async def run_cycle(self) -> dict[str, Any]:
        """Delete every quote past the window; how many, beside the window."""

        cutoff = self._retention.cutoff(injected_time.now())
        deleted = 0 if cutoff is None else await self._store.delete_deadlines_before(cutoff)
        if deleted:
            logger.info("[RETENTION] deleted %d fee quote(s) past retention", deleted)
        return {
            "loop": FEE_QUOTE_RETENTION_LOOP,
            "deleted": deleted,
            "window_seconds": self._retention.window_seconds,
        }

    async def preview(self) -> dict[str, Any]:
        """How many quotes the next cycle would delete if it ran now, deleting none."""

        cutoff = self._retention.cutoff(injected_time.now())
        eligible = 0 if cutoff is None else await self._store.count_deadlines_before(cutoff)
        return {
            "loop": FEE_QUOTE_RETENTION_LOOP,
            "dry_run": True,
            "eligible_count": eligible,
            "window_seconds": self._retention.window_seconds,
        }


def fee_quote_retention_sweep(
    section: object, db_path: str | Path
) -> FeeQuoteRetentionSweep | None:
    """A storefront's sweep over the quotes recorded in its database, under
    ``section``'s retention, or ``None`` when ``section`` is no payments section.

    ``section`` is what the storefront's settlement configuration holds under
    ``[Settlement.arkhai_payments]``. A sweep is built whether or not the
    section is enabled: pruning needs neither the payments service nor its key.
    """

    if not isinstance(section, ArkhaiPaymentsConfig):
        return None
    return FeeQuoteRetentionSweep(SQLiteFeeQuoteStore(db_path), fee_quote_retention(section))


def _disabled() -> dict[str, Any]:
    return {"loop": FEE_QUOTE_RETENTION_LOOP, "enabled": False}


async def run_fee_quote_retention(sweep: FeeQuoteRetentionSweep | None) -> dict[str, Any]:
    """The loop's step: one sweep cycle, or that the loop is disabled."""

    return _disabled() if sweep is None else await sweep.run_cycle()


async def preview_fee_quote_retention(sweep: FeeQuoteRetentionSweep | None) -> dict[str, Any]:
    """The loop's preview: what one cycle would delete, or that the loop is disabled."""

    return _disabled() if sweep is None else await sweep.preview()


__all__ = [
    "FEE_QUOTE_RETENTION_LOOP",
    "FEE_QUOTE_RETENTION_ROUTE",
    "FeeQuoteRetention",
    "FeeQuoteRetentionSweep",
    "fee_quote_retention",
    "fee_quote_retention_sweep",
    "preview_fee_quote_retention",
    "run_fee_quote_retention",
]
