"""Resume the immutable accepted VM settlement through its declared buyer stage."""

from __future__ import annotations

import base64

import typer
from market_core.schemas import Agreement
from core_buyer.buyer_config import ResolvedBuyerIdentity
from core_buyer.storefront_calls import STOREFRONT_FAILURES, failure_text
from market_deal_lifecycle_buyer import WaitClock
from rich.console import Console

from .buy_orchestrator import (
    DEFAULT_SETTLEMENT_POLL_INTERVAL,
    DEFAULT_SETTLEMENT_TIMEOUT,
)
from . import common
from .deal_helpers import (
    accepted_settlement_mechanism,
    load_deal_context,
    make_deal_publisher_trust_resolver,
    open_run_log,
    recorded_waivers,
)
from .settlement_composition import (
    buyer_stage,
    disclose_accepted_agreement,
    resolve_buyer_settlement_policy,
)
from .settlement_stages import BuyerResumeContext


def chain_address_book(chain_name: str) -> str | None:
    """The Alkahest address book the buyer names for ``chain_name``."""
    return common.chain_address_book(chain_name)


def run_settle_from_log(
    *, run_id: str, poll_interval: float, settlement_timeout: float,
    console: Console | None = None, identity: ResolvedBuyerIdentity | None = None,
    clock: WaitClock = WaitClock(),
) -> dict:
    """Resolve accepted support before any mechanism resources or seller effects.

    ``clock`` paces the resumed commit and settlement wait.
    """
    identity = identity or common.resolve_recovery_buyer_identity(run_id)
    signer = identity.signer
    try:
        deal = load_deal_context(run_id, signer=signer)
        stage = buyer_stage(accepted_settlement_mechanism(deal))
        waivers = recorded_waivers(run_id, signer=signer)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    log = open_run_log(run_id, signer=signer, profile_id=identity.profile_id)
    if getattr(deal, "agreement_bytes", None) is not None:
        disclose_accepted_agreement(Agreement.model_validate_json(
            base64.b64decode(deal.agreement_bytes, validate=True),
        ), waivers=waivers)
    log.event("settle_resumed", resumed_from=run_id)
    context = BuyerResumeContext(
        run_id=run_id, deal=deal, log=log, signer=signer,
        resolve_seller_principals=make_deal_publisher_trust_resolver(run_id, deal, signer),
        # The run's own waivers, with the dispute authorities this buyer accepts now.
        resolve_policy=lambda: resolve_buyer_settlement_policy(identity=identity, waivers=waivers),
        resolve_address_book=chain_address_book,
        poll_interval=poll_interval, timeout=settlement_timeout,
        console=console or Console(), clock=clock,
    )
    try:
        return stage.resume(context)
    except typer.Exit:
        # A stage that ended the run itself; a ``typer.Exit`` is a ``RuntimeError``.
        raise
    except STOREFRONT_FAILURES as exc:
        error = failure_text(exc)
        log.end("error", error=error)
        typer.secho(f"Settlement failed: {error}", err=True, fg=typer.colors.RED)
        raise typer.Exit(1) from exc


def register(app: typer.Typer) -> None:
    """Register the top-level `market settle` command."""

    @app.command("settle")
    def settle(
        run_id: str = typer.Option(
            ...,
            "--from",
            "--run",
            "-r",
            help="Buyer run-id with an accepted settlement to resume (see `market logs runs`).",
        ),
        poll_interval: float = typer.Option(
            DEFAULT_SETTLEMENT_POLL_INTERVAL,
            "--poll-interval",
            help="Seconds between /settle/status polls.",
        ),
        settlement_timeout: float = typer.Option(
            DEFAULT_SETTLEMENT_TIMEOUT,
            "--settlement-timeout",
            help="Max seconds to wait for provisioning before giving up.",
        ),
    ) -> None:
        """Resume a buy from the post-negotiation point.

        Reads the accepted settlement from the buyer run-log, starts or resumes
        its pinned obligation, submits fulfillment to the seller, and polls until
        terminal. The same run-log is appended throughout.

        Requires the run-log to contain an accepted negotiation outcome.
        For mid-negotiation resume use `market buy --from <id>` instead.
        """
        run_settle_from_log(
            run_id=run_id,
            poll_interval=poll_interval,
            settlement_timeout=settlement_timeout,
        )