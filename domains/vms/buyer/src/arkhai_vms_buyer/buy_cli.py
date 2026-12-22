"""`market buy` — pure-client sequential buy.

No buyer agent, no event pipeline. Drives the deal end-to-end from the
CLI process:

    discover (registry) →
    negotiate each match (sync HTTP rounds) →
    pick agreed match →
    invoke the accepted Agreement's buyer settlement entry →
    submit to the seller →
    poll until ready/failed →
    with --watchdog, probe the delivered VM's disclosed SSH endpoint in the
    foreground until the watchdog's stop of a rate deal is answered, the deal ends, or the
    buyer interrupts it. Only while it runs, if that endpoint stops accepting
    connections, the loss is detected within at most interval x threshold +
    probe timeout; the authority's acknowledgement and any priced notice come
    after that, and billing continues until the stop lands.

The command composes VM inputs over core buyer orchestration.
"""

from __future__ import annotations

from .evidence import evidence_store

import json
import os
from typing import Any

import injected_time
import typer
from arkhai_vms import VmConnectionDetails, make_vm_provision_terms
from core_buyer import build_buyer_explanation, explain_registry_query
from core_buyer.action_policy import (
    ACTION_REQUIRED_EXIT_CODE,
    BuyerActionRequired,
)
from core_buyer.deal_helpers import hold_run
from market_alkahest.schemas import EscrowProposal
from market_alkahest.token import TokenResolutionError, resolve_token
from market_core.schemas import SettlementSelection
from market_deal_lifecycle_buyer import (
    RUN_SPELLINGS,
    WATCHDOG_REJECTED_EXIT_CODE,
    EndTarget,
    Probe,
    WaitClock,
    WatchdogJournal,
    WatchdogOutcome,
    WatchdogSettings,
    run_monitor,
    tcp_reachable,
    watchdog_interval_option,
    watchdog_option,
    watchdog_settings,
    watchdog_threshold_option,
)
from market_settlement_runtime.buyer_terms import (
    UNPROTECTED_TERMS_FLAG, UNPROTECTED_TERMS_HELP, WAIVERS_BY_TERM, term_waivers, waiver_flags,
)
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .buy_orchestrator import (
    BuyConfig,
    BuyConstraints,
    make_legacy_negotiate_hook,
    make_legacy_settle_hook,
    query_registry_for_matches_multi,
    run_buy,
)
from .arkhai_payments import sync_sleep
from .buyer_client import ResumeState, negotiate_with_seller
from . import end_cli
from .cli_helpers import (
    emit_buyer_explanation,
    emit_lifecycle_disclosure,
    requested_duration_seconds,
)
from .cli_helpers import (
    resolve_prices_from_matches as _resolve_prices_from_matches,
)
from .cli_helpers import emit_term_refusals
from . import common
from .common import resolve_config_value
from .deal_helpers import (
    is_negotiation_complete,
    load_deal_context,
    load_negotiation_resume_point,
    make_publisher_trust_resolver,
    open_run_log,
    recorded_waivers,
)
from .listing_cli import settlement_clause_error_message
from .negotiation_amounts import priced_at_opening_shape
from .opening_shape import SHAPE_HELP, SHAPE_OPTION, parse_shape_option, shape_excess
from .registry_listing import domain_listing_record
from .run_log import RunLog
from .settle_cli import run_settle_from_log
from .settlement_composition import (
    buyer_stage,
    buyer_compute_disclosure,
    buyer_lifecycle_disclosure,
    resolve_buyer_settlement_policy,
)


def _attempt_digest(attempts: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Reduce collected negotiation attempts to a reportable summary.

    An attempt carries the whole candidate listing and the whole
    negotiation outcome — too much for a console panel or for the
    run-log's terminal event. These are the fields that say which
    candidate was tried and why it did not become a deal.
    """
    digest: list[dict[str, str]] = []
    for attempt in attempts:
        match = attempt.get("match") or {}
        outcome = attempt.get("outcome") or {}
        summary = {
            "listing_id": attempt.get("listing_id") or match.get("listing_id"),
            "seller_url": attempt.get("seller_url") or match.get("storefront_url"),
            "error": attempt.get("error"),
            "status": outcome.get("status"),
            "reason": outcome.get("reason"),
            "rounds": outcome.get("rounds"),
            "agreed_amount": outcome.get("agreed_amount"),
        }
        digest.append({k: str(v) for k, v in summary.items() if v is not None})
    return digest


# The watchdog's collaborators, and the run's deal it opens, are built through
# the factories below, the buy command's seam for them.


def watchdog_journal() -> WatchdogJournal:
    """The buyer's per-deal watchdog record, in its evidence store."""
    return evidence_store().watchdog


def watchdog_target(run_id: str) -> EndTarget:
    """The run's deal as the ``end`` verb opens it, for the watchdog's stop."""
    return end_cli.end_target(run_id)


def watchdog_probe(connection_details: Any) -> Probe:
    """Reachability of the delivered VM's SSH endpoint, as its delivery disclosed it.

    The probe asks only whether the endpoint accepts a connection: what "stops
    answering" means is the buyer's access, not its workload.
    """
    if isinstance(connection_details, str):
        details = VmConnectionDetails.model_validate_json(connection_details)
    else:
        details = VmConnectionDetails.model_validate(connection_details or {})
    if not details.host or not details.port:
        raise ValueError("the delivery disclosed no SSH endpoint for the watchdog to probe")
    host, port = details.host, details.port
    return lambda: tcp_reachable(host, port)


def wait_clock() -> WaitClock:
    """The clock ``buy``'s waits run on: a payment's commit, its settlement wait
    and the watchdog's probes."""
    return WaitClock()


def buy_orchestration() -> Any:
    """The orchestration a fresh buy runs, from negotiation through settlement."""
    return run_buy


def settle_resumption() -> Any:
    """The settlement a resumed buy runs once its negotiation has agreed."""
    return run_settle_from_log


def _watch(
    run_id: str, negotiation_id: str | None, connection_details: Any, console: Console,
    clock: WaitClock,
) -> None:
    """Run the watchdog over a delivered run's deal when the deal opted in, on
    ``clock``, the clock the run's settlement waited on.

    A deal that never opted in opens nothing: its run is not read again.
    """
    if not negotiation_id or watchdog_journal().state(negotiation_id) is None:
        return
    target = watchdog_target(run_id)
    try:
        probe = watchdog_probe(connection_details)
    except ValueError as exc:
        console.print(f"[yellow]Watchdog not running:[/yellow] {exc}; the deal is unmonitored.")
        return
    _exit_on_refused_stop(run_monitor(target, probe=probe, clock=clock))


def _exit_on_refused_stop(outcome: WatchdogOutcome | None) -> None:
    # A stop the payment authority refused leaves the deal billing; the command
    # fails as ``end`` does on a stop it did not accept.
    if outcome is not None and outcome.reason == "rejected":
        raise typer.Exit(WATCHDOG_REJECTED_EXIT_CODE)


def run_negotiation_id(run_id: str, signer: Any) -> str | None:
    """The negotiation of a run's accepted deal, or ``None`` when it has none."""
    try:
        return load_deal_context(run_id, signer=signer).negotiation_id
    except ValueError:
        # A run with no loadable accepted deal holds no deal that could have
        # opted into the watchdog.
        return None


def _carry_journaled_stop(run_id: str, signer: Any) -> bool:
    """Carry a watchdog stop journaled before a restart to the payment authority.

    It needs no settle, no delivery and no probe, so a storefront that is down,
    the case the watchdog exists for, cannot keep the stop from landing.
    """
    negotiation_id = run_negotiation_id(run_id, signer)
    state = watchdog_journal().state(negotiation_id) if negotiation_id else None
    if state is None or state.stop is None:
        return False
    _exit_on_refused_stop(run_monitor(watchdog_target(run_id), probe=None, clock=wait_clock()))
    return True


def _opt_in(run_log: RunLog, negotiation_id: str | None, settings: WatchdogSettings | None) -> None:
    """Persist the watchdog opt-in for the deal, before it is known to be delivered.

    The opt-in records only that the buyer asked; the deal reads as monitored
    only while a running loop records probes.
    """
    if settings is None or not negotiation_id:
        return
    watchdog_journal().opt_in(negotiation_id, settings)
    run_log.event("watchdog_opted_in", negotiation_id=negotiation_id, **settings.to_json())


def _normalize_start_utc(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() == "now":
        return None
    return text


def _confirm_settlement_interactive(*, terms, listing: dict, console: Console) -> bool:
    """Prompt the buyer to approve settlement at the negotiated price.

    Shown after negotiation agrees but BEFORE create_escrow runs — i.e.,
    no on-chain transaction has been emitted and the seller's /settle
    endpoint hasn't been touched yet. Declining here is a clean exit.

    Show the accepted monetary quote unchanged, with its billing unit, alongside
    the effective horizon. Confirmation must never rescale accepted money.
    """
    duration_hours = terms.duration_seconds / 3600
    quote = getattr(terms, "quote", None)
    price_unit = f"per_period ({quote.period})" if quote is not None and quote.unit == "per_period" else "total"
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold")
    table.add_column()
    table.add_row("Seller", str(terms.seller_url))
    table.add_row("Listing", str(terms.listing_id))
    table.add_row("Negotiation", str(terms.negotiation_id))
    table.add_row("Agreed price", f"{terms.agreed_amount} ({price_unit}, raw token units)")
    table.add_row("Duration", f"{terms.duration_seconds}s ({duration_hours:.4g}h)")
    table.add_row("Period charge" if price_unit != "total" else "Total payment", f"{terms.agreed_amount} (raw token units)")
    console.print(Panel(table, title="Confirm settlement", border_style="yellow"))
    try:
        return typer.confirm(
            "Proceed to settlement (escrow + /settle + poll)?", default=True
        )
    except typer.Abort:
        return False


def _run_resume_from(
    *,
    from_run: str,
    max_price: float | None,
    max_rounds: int,
    poll_interval: float,
    settlement_timeout: float,
    console: Console,
) -> None:
    """Composite resume: finish negotiation if mid-stream, then settle.

    The same run-log is appended throughout — fresh `negotiate`-style
    events when finishing the negotiation, then `settle_*` events from
    ``run_settle_from_log``.
    """
    from .common import resolve_recovery_buyer_identity

    identity = resolve_recovery_buyer_identity(from_run)
    signer = identity.signer
    if not is_negotiation_complete(from_run, signer=signer):
        if max_price is not None:
            raise typer.BadParameter(
                "--max-price applies only to fresh buys; resume uses the persisted scaled negotiation ceiling"
            )
        resume_point = load_negotiation_resume_point(from_run, signer=signer)
        try:
            resumed_waivers = recorded_waivers(from_run, signer=signer)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
        resumed_initial_price = resume_point.initial_price
        resumed_max_price = resume_point.max_price
        run_log = open_run_log(from_run, signer=signer, profile_id=identity.profile_id)
        run_log.event(
            "negotiation_resumed",
            from_run=from_run,
            negotiation_id=resume_point.negotiation_id,
            rounds_completed=resume_point.rounds_completed,
        )
        header = Table.grid(padding=(0, 2))
        header.add_column(style="bold")
        header.add_column()
        header.add_row("Run ID", from_run)
        header.add_row("Mode", "resume (mid-negotiation)")
        header.add_row("Seller", resume_point.seller_url)
        header.add_row("Listing", resume_point.listing_id)
        header.add_row("Negotiation", resume_point.negotiation_id)
        header.add_row("Rounds completed", str(resume_point.rounds_completed))
        header.add_row("Ceiling", str(resumed_max_price))
        console.print(Panel(header, title="market buy --from", border_style="cyan"))

        def _observe(round_idx: int, our_msg: dict, reply: dict) -> None:
            run_log.event(
                "negotiation_round",
                round=round_idx,
                our_message=our_msg,
                their_reply=reply,
            )
            their = reply or {}
            console.print(
                f"[dim]  round {round_idx}[/dim]  → {their.get('action', '-')} @ {their.get('price', '-')}"
            )

        resume_chain = None
        if getattr(resume_point, "policy", None):
            from .buyer_client import load_buyer_chain

            resume_chain = load_buyer_chain(policy_mode=str(resume_point.policy))
        resolve_seller_principals = make_publisher_trust_resolver(
            run_id=from_run,
            listing_id=resume_point.listing_id,
            publisher_id=resume_point.publisher_id,
            source_registry_url=resume_point.source_registry_url,
            source_registry_authority=resume_point.source_registry_authority,
            current=resume_point.publisher_principals,
            signer=signer,
        )
        try:
            outcome = negotiate_with_seller(
                seller_url=resume_point.seller_url,
                principal=resume_point.buyer_principal,
                signer=signer,
                listing_id=resume_point.listing_id,
                listing=resume_point.listing_record,
                initial_price=resumed_initial_price,
                max_price=resumed_max_price,
                max_rounds=max_rounds,
                chain=resume_chain,
                on_round=_observe,
                resume=ResumeState(
                    negotiation_id=resume_point.negotiation_id,
                    transcript=resume_point.transcript,
                    last_seller_proposal=resume_point.last_seller_proposal,
                    rounds_completed=resume_point.rounds_completed,
                    accepted_provision_terms=resume_point.accepted_provision_terms,
                    accepted_escrow_proposal=resume_point.accepted_escrow_proposal,
                    settlement_selection=resume_point.settlement_selection,
                    settlement_plan=resume_point.settlement_plan,
                ),
                resolve_seller_principals=resolve_seller_principals,
                capture=evidence_store().capture,
                waivers=resumed_waivers,
            )
        except RuntimeError as exc:
            run_log.event("negotiation_failed", error=str(exc))
            run_log.end("error", error=str(exc))
            typer.secho(
                f"Resumed negotiation failed: {exc}", err=True, fg=typer.colors.RED
            )
            raise typer.Exit(3) from exc
        from core_buyer.deal_helpers import settlement_acceptance_fields

        accepted_settlement = settlement_acceptance_fields(
            negotiation_id=outcome.negotiation_id or "",
            selection=outcome.settlement_selection,
            plan=outcome.settlement_plan,
        )
        run_log.event(
            "negotiation_completed",
            seller_url=resume_point.seller_url,
            status=outcome.status,
            agreed_amount=outcome.agreed_amount,
            rounds=outcome.rounds,
            reason=outcome.reason,
            negotiation_id=outcome.negotiation_id,
            listing_id=resume_point.listing_id,
            accepted_escrow_proposal=outcome.accepted_escrow_proposal.model_dump()
            if outcome.accepted_escrow_proposal is not None
            else None,
            **accepted_settlement,
            agreement=outcome.agreement.model_dump(mode="json", exclude_none=True)
            if outcome.agreement is not None else None,
            agreement_bytes=outcome.agreement_bytes,
            settlement_data=outcome.settlement_data,
            listing_record=resume_point.listing_record,
            accepted_provision_terms=outcome.accepted_provision_terms.model_dump()
            if outcome.accepted_provision_terms is not None
            else None,
        )
        if outcome.status != "agreed" or outcome.agreed_amount is None:
            run_log.end(
                outcome.status,
                negotiation_id=outcome.negotiation_id,
                rounds=outcome.rounds,
                reason=outcome.reason,
            )
            color = "yellow" if outcome.status == "exited" else "red"
            typer.secho(
                f"Negotiation did not agree (status={outcome.status}, reason={outcome.reason!r}). Settlement skipped.",
                err=True,
                fg=getattr(typer.colors, color.upper(), typer.colors.YELLOW),
            )
            raise typer.Exit(4)
        console.print(
            f"[green]negotiation agreed[/green]  price={outcome.agreed_amount} rounds={outcome.rounds}"
        )
    if _carry_journaled_stop(from_run, signer):
        return
    clock = wait_clock()
    final = settle_resumption()(
        run_id=from_run,
        poll_interval=poll_interval,
        settlement_timeout=settlement_timeout,
        console=console,
        identity=identity,
        clock=clock,
    )
    # The settled deal re-enters the watchdog it opted into before a restart.
    final = final or {}
    negotiation_id = final.get("negotiation_id") or run_negotiation_id(from_run, signer)
    _watch(from_run, negotiation_id, final.get("connection_details"), console, clock)


def register(app: typer.Typer) -> None:
    """Register the top-level `market buy` command.

    Pricing flags are not defined here: the configured negotiation
    policy contributes its own parameter surface at app-assembly time
    (openspec/specs/buyer-orchestration/architecture.md, "Ownership of buyer inputs")
    — the scalar policies
    contribute --initial-price/--max-price/--price-markup, so the
    default surface is unchanged; a different policy contributes
    different knobs, plus the --policy-param escape hatch.
    """
    from core_buyer.cli import (
        assume_yes_option,
        parse_key_value_options,
        register_policy_verb,
    )

    from .policy_surface import configured_buyer_policy

    _policy = configured_buyer_policy()

    def buy(
        assume_yes: bool = assume_yes_option(
            "Skip ALL interactive prompts (price defaults + pre-settlement confirmation). Same effect as running without a TTY — defaults are accepted automatically. Set this for scripts, CI, or non-interactive runs."
        ),
        quiet: bool = typer.Option(
            False,
            "--quiet",
            "-q",
            help="Condensed output: drop the per-step progress panels and print one concise summary (deal, escrow, VM, connection) when the buy settles. Provisioning shows a simple progress line. Good for scripts and clean terminals.",
        ),
        duration_hours: float | None = typer.Option(
            None,
            "--duration-hours",
            "-t",
            help="Lease duration the buyer wants (hours, fractional ok). Required for reserved selections; optional for recurring selections — sent to the seller's /negotiate/new and validated against the listing's max_duration_seconds. Resumed runs read it from the run-log. Not with --duration-seconds.",
        ),
        duration_seconds_option: int | None = typer.Option(
            None,
            "--duration-seconds",
            help="The lease duration in whole seconds; the same request as --duration-hours, which it excludes.",
        ),
        start_utc: str | None = typer.Option(
            None,
            "--start-utc",
            help="Requested lease start time in UTC (ISO-8601 or YYYY-MM-DD HH:MM). Omit or pass 'now' for immediate start.",
        ),
        resource_query: str | None = typer.Option(
            None,
            "--resource",
            help="Typed resource constraints, for example 'gpu_model in [H200,A100] ram_gb>=64 static_ip=true'.",
        ),
        from_run: str | None = typer.Option(
            None,
            *RUN_SPELLINGS,
            help="Resume a partial buy run-id end-to-end. Continues negotiation if it stopped mid-stream, then drives escrow.create + /settle + poll, and re-enters the watchdog where the deal opted in and still runs. The same run-log is appended to so `market logs show <id>` captures the full lifecycle.",
        ),
        watchdog: bool = watchdog_option(),
        watchdog_interval: int = watchdog_interval_option(),
        watchdog_threshold: int = watchdog_threshold_option(),
        registry_urls: str | None = typer.Option(
            None,
            "--registry-urls",
            help="Comma-separated registry base URLs (default: "
            "registry.urls from config.toml). Discovery is the "
            "union across all listed registries, deduped by registry authority and listing_id.",
        ),
        discovery_timeout: float | None = typer.Option(
            None,
            "--discovery-timeout",
            help="Per-registry deadline in seconds (default: registry.discovery_timeout from config.toml, fallback 5).",
        ),
        settlement: list[str] | None = typer.Option(
            None,
            "--settlement",
            help="Repeatable typed settlement alternative, for example 'mechanism=alkahest.v1'.",
        ),
        allow_no_delivery_deadline: bool = typer.Option(
            False, WAIVERS_BY_TERM["no_delivery_deadline"].flag,
            help=WAIVERS_BY_TERM["no_delivery_deadline"].help,
        ),
        allow_no_penalty: bool = typer.Option(
            False, WAIVERS_BY_TERM["no_penalty"].flag, help=WAIVERS_BY_TERM["no_penalty"].help,
        ),
        allow_charged_preemption: bool = typer.Option(
            False, WAIVERS_BY_TERM["charged_preemption"].flag,
            help=WAIVERS_BY_TERM["charged_preemption"].help,
        ),
        allow_charged_term_end: bool = typer.Option(
            False, WAIVERS_BY_TERM["charged_term_end"].flag,
            help=WAIVERS_BY_TERM["charged_term_end"].help,
        ),
        allow_unprotected_terms: bool = typer.Option(
            False, UNPROTECTED_TERMS_FLAG, help=UNPROTECTED_TERMS_HELP,
        ),
        explain: bool = typer.Option(
            False,
            "--explain",
            help="Render a read-only selection plan and stop before negotiation.",
        ),
        expiration_seconds: int = typer.Option(
            3600,
            "--expiration",
            help="Escrow deadline (seconds from now) for the reclaim_expired escape hatch. Default 1h.",
        ),
        max_matches: int = typer.Option(
            5,
            "--max-matches",
            help="How many matching seller orders to try before giving up.",
        ),
        aggregate_by: str | None = typer.Option(
            None,
            "--aggregate-by",
            help="Across-seller aggregation policy. Default: [aggregation].policy from buyer.toml, falling back to 'best_price'. Built-ins: best_price, fastest_agreed, cheapest_first, registry_order, random_shuffle, priceless_last.",
        ),
        max_rounds: int = typer.Option(
            10, "--max-rounds", help="Per-negotiation round cap."
        ),
        poll_interval: float = typer.Option(
            5.0, "--poll-interval", help="Seconds between /settle/status polls."
        ),
        settlement_timeout: float = typer.Option(
            600.0,
            "--settlement-timeout",
            help="Max seconds to wait for provisioning before giving up.",
        ),
        ssh_public_key: str | None = typer.Option(
            None,
            "--ssh-public-key",
            help="SSH public key for provisioning (default: wallet.ssh_public_key).",
        ),
        shape: str | None = typer.Option(None, SHAPE_OPTION, help=SHAPE_HELP),
        **policy_values: Any,
    ) -> None:
        """Run or resume a complete buyer lifecycle without a buyer daemon.

        Discovery and negotiation use authenticated registry and seller HTTP
        calls. The accepted settlement plan then dispatches to its installed
        Alkahest mechanism.

        ``--from <run_id>`` resumes the recorded negotiation and accepted
        settlement identities rather than discovering or buying again.
        """
        console = Console()
        duration_seconds = requested_duration_seconds(
            duration_hours=duration_hours, duration_seconds=duration_seconds_option,
        )
        waivers = term_waivers(
            no_delivery_deadline=allow_no_delivery_deadline, no_penalty=allow_no_penalty,
            charged_preemption=allow_charged_preemption, charged_term_end=allow_charged_term_end,
            unprotected_terms=allow_unprotected_terms,
        )
        policy_params_all: dict[str, Any] = {
            k: v for k, v in policy_values.items() if k != "policy_param"
        }
        policy_params_all.update(
            parse_key_value_options(
                policy_values.get("policy_param") or [], option_name="--policy-param"
            )
        )
        initial_price: float | None = policy_params_all.get("initial_price")
        max_price: float | None = policy_params_all.get("max_price")
        requested_shape = parse_shape_option(shape)
        monitor = watchdog_settings(watchdog, watchdog_interval, watchdog_threshold)
        if from_run:
            if explain:
                raise typer.BadParameter(
                    "--explain applies to fresh discovery; it cannot resume a run"
                )
            if requested_shape is not None:
                raise typer.BadParameter(
                    f"{SHAPE_OPTION} applies only to fresh buys; resume uses the "
                    "shape its negotiation opened with"
                )
            if waivers:
                raise typer.BadParameter(
                    "default-refusal waivers apply only to fresh buys; resume uses "
                    "the waivers its run recorded"
                )
            if watchdog:
                raise typer.BadParameter(
                    "--watchdog applies only to fresh buys; resume re-enters the "
                    "watchdog its deal opted into"
                )
            _run_resume_from(
                from_run=from_run,
                max_price=max_price,
                max_rounds=max_rounds,
                poll_interval=poll_interval,
                settlement_timeout=settlement_timeout,
                console=console,
            )
            return
        requested_start_utc = _normalize_start_utc(start_utc)
        explicit_prices = initial_price is not None and max_price is not None
        if not explain and (initial_price is not None) != (max_price is not None):
            typer.secho(
                "Pass both --initial-price and --max-price, or neither (in which case prices are derived from seller min_price).",
                err=True,
                fg=typer.colors.RED,
            )
            raise typer.Exit(2)
        from .common import (
            COMPUTE_SCHEMA_ID,
            resolve_discovery_timeout,
            resolve_fresh_buyer_identity,
            resolve_indexer_urls,
            resolve_indexer_urls_for_schema,
            resolve_registry_api_keys,
            resolve_registry_authorities,
            resolve_ssh_public_key,
        )

        identity = resolve_fresh_buyer_identity()
        signer = identity.signer
        ssh = None if explain else resolve_ssh_public_key(override=ssh_public_key)
        try:
            settlement_policy = resolve_buyer_settlement_policy(
                identity=identity, registry_urls=registry_urls, waivers=waivers,
            )
        except ValueError as exc:
            typer.secho(str(exc), err=True, fg=typer.colors.RED)
            raise typer.Exit(2) from exc
        try:
            settlement_clauses = settlement_policy.compile_clauses(settlement or ())
        except ValueError as exc:
            typer.secho(
                settlement_clause_error_message(exc, settlement_policy),
                err=True,
                fg=typer.colors.RED,
            )
            raise typer.Exit(2) from exc
        configured_reg_urls = resolve_indexer_urls(override=registry_urls)
        registry_authorities = resolve_registry_authorities(configured_reg_urls)
        deadline = resolve_discovery_timeout(override=discovery_timeout)
        reg_urls = resolve_indexer_urls_for_schema(
            COMPUTE_SCHEMA_ID,
            signer=signer,
            registry_authorities=registry_authorities,
            override=registry_urls,
            timeout=deadline,
        )
        registry_authorities = {url: registry_authorities[url] for url in reg_urls}
        registry_api_keys = {
            url: key
            for url, key in resolve_registry_api_keys().items()
            if url in registry_authorities
        }
        required_values: list[tuple[str, object]] = [("registry_urls", reg_urls)]
        if not explain:
            required_values.append(("ssh_public_key", ssh))
        missing = [name for name, value in required_values if not value]
        if missing:
            typer.secho("Missing required config:", err=True, fg=typer.colors.RED)
            for name in missing:
                key = {
                    "ssh_public_key": "provisioning.ssh_public_key",
                    "registry_urls": "registry.urls",
                }[name]
                typer.secho(
                    f"  • {name} — set with: market config set {key} <value>",
                    err=True,
                    fg=typer.colors.RED,
                )
            raise typer.Exit(2)
        discovery = None
        try:
            if explain:
                discovery = explain_registry_query(
                    reg_urls,
                    timeout=deadline,
                    signer=signer,
                    registry_authorities=registry_authorities,
                    resource_query=resource_query,
                    api_keys=registry_api_keys,
                )
                matches = list(discovery.listings)
            else:
                matches = query_registry_for_matches_multi(
                    reg_urls,
                    timeout=deadline,
                    signer=signer,
                    registry_authorities=registry_authorities,
                    resource_query=resource_query,
                    api_keys=registry_api_keys,
                )
        except RuntimeError as exc:
            typer.secho(f"Registry query failed: {exc}", err=True, fg=typer.colors.RED)
            raise typer.Exit(3) from exc
        expiration_unix = injected_time.now() + int(expiration_seconds)
        if explain:
            assert discovery is not None
            trace = settlement_policy.explain_listings(
                matches, clauses=settlement_clauses, expiration_unix=expiration_unix
            )
            emit_buyer_explanation(build_buyer_explanation(discovery, trace))
            return
        selected_matches = settlement_policy.select_listings(
            matches, clauses=settlement_clauses, expiration_unix=expiration_unix
        )
        matches = []
        for match, selected in selected_matches:
            selected = buyer_stage(
                selected.selection.settlement_schema
            ).prepare_selection(selected)
            try:
                rows = buyer_compute_disclosure(
                    selected.option, listing=match, duration_seconds=duration_seconds,
                )
            except ValueError as exc:
                raise typer.BadParameter(str(exc)) from exc
            emit_lifecycle_disclosure(
                rows + buyer_lifecycle_disclosure(selected.option, waivers=waivers),
                title=f"Selected option {selected.option.option_id}: price, horizon and lifecycle terms",
            )
            normalized = domain_listing_record(match)
            normalized["_selected_settlement"] = selected
            normalized["settlement_options"] = [selected.option.model_dump(mode="json")]
            matches.append(normalized)

        if not matches:
            typer.secho(
                "No listings matched the resource and settlement constraints.",
                err=True,
                fg=typer.colors.YELLOW,
            )
            raise typer.Exit(2 if emit_term_refusals(settlement_policy) else 0)
        if requested_shape is not None:
            excess = [
                (match, shape_excess(requested_shape, match)) for match in matches
            ]
            matches = [match for match, reasons in excess if not reasons]
            refusals = [
                f"{match.get('listing_id')}: {', '.join(reasons)}"
                for match, reasons in excess
                if reasons
            ]
            if not matches:
                typer.secho(
                    "A listing sells at most its advertised shape, and the "
                    f"{SHAPE_OPTION} exceeds every matching listing's: "
                    + "; ".join(refusals),
                    err=True,
                    fg=typer.colors.RED,
                )
                raise typer.Exit(2)
            if not quiet:
                for refusal in refusals:
                    console.print(f"[dim]skip[/dim]      {refusal}")
        chain_cfg = None
        selected_chain_name = ""
        rpc = ""
        from market_alkahest.schemas import accepted_token_address

        from .settlement_composition import alkahest_entry_from_selection

        evm_matches: list[dict[str, Any]] = []
        advertised_chains: list[str] = []
        advertised_tokens: list[str] = []
        for candidate in matches:
            selected = candidate["_selected_settlement"]
            entry = alkahest_entry_from_selection(selected)
            if entry is None:
                evm_matches.append(candidate)
                continue
            advertised_chain = entry.get("chain_name")
            if not isinstance(advertised_chain, str) or not advertised_chain:
                continue
            if not _policy.compatible(entry):
                continue
            evm_matches.append(candidate)
            advertised_chains.append(advertised_chain)
            entry_token = accepted_token_address(entry)
            if isinstance(entry_token, str) and entry_token:
                advertised_tokens.append(entry_token)
        matches = evm_matches
        available_chains = tuple(dict.fromkeys(advertised_chains))
        if advertised_chains and explicit_prices:
            if len(available_chains) != 1:
                typer.secho(
                    "Selected Alkahest options span multiple chains; constrain selection with --settlement 'mechanism=alkahest alkahest.chain=<name>'.",
                    err=True,
                    fg=typer.colors.RED,
                )
                raise typer.Exit(2)
            selected_chain_name = available_chains[0]
            chain_cfg = common.chain_by_name(selected_chain_name)
            rpc = chain_cfg.rpc_url
            if explicit_prices:
                unique_tokens = tuple(
                    dict.fromkeys((token.lower() for token in advertised_tokens))
                )
                if len(unique_tokens) != 1:
                    raise typer.BadParameter(
                        "explicit Alkahest prices require one selected asset; constrain it with --settlement asset=<token>"
                    )
                try:
                    token_decimals = resolve_token(
                        unique_tokens[0], rpc_url=rpc, chain_id=chain_cfg.chain_id
                    ).decimals
                except (TokenResolutionError, RuntimeError) as exc:
                    raise typer.BadParameter(
                        "could not resolve the selected Alkahest asset decimals"
                    ) from exc
                from core_buyer.negotiation_client import display_to_base_units

                try:
                    initial_price = display_to_base_units(
                        initial_price, token_decimals, field="--initial-price"
                    )
                    max_price = display_to_base_units(
                        max_price, token_decimals, field="--max-price"
                    )
                except ValueError as exc:
                    raise typer.BadParameter(str(exc)) from exc
        if not explicit_prices:
            from core_buyer.cli import interactive_disposition

            pricing_matches = []
            priceable = []
            for match in matches:
                # A candidate whose selected asset cannot price the shape would
                # refuse it at the seller; skip it as a too-small one is skipped.
                try:
                    pricing_matches.append(priced_at_opening_shape(match, requested_shape))
                except ValueError as exc:
                    if not quiet:
                        console.print(f"[dim]skip[/dim]      {match.get('listing_id')}: {exc}")
                    continue
                priceable.append(match)
            if not priceable:
                typer.secho(
                    f"No matching listing can price the {SHAPE_OPTION}.",
                    err=True,
                    fg=typer.colors.RED,
                )
                raise typer.Exit(2)
            matches = priceable
            initial_price, max_price = _resolve_prices_from_matches(
                matches=pricing_matches,
                console=console,
                params=policy_params_all,
                interactive=interactive_disposition(assume_yes),
            )
            if initial_price is None or max_price is None:
                raise typer.Exit(2)
        aggregation_policy = (
            aggregate_by
            or resolve_config_value(toml_path="aggregation.policy")
            or "best_price"
        )
        config = BuyConfig.from_resolved_identity(
            identity=identity,
            registry_urls=reg_urls,
            registry_authorities=registry_authorities,
            discovery_timeout=deadline,
            registry_api_keys=registry_api_keys,
            aggregation_policy=aggregation_policy,
        )
        constraints = BuyConstraints(
            max_price=max_price,
            initial_price=initial_price,
            policy_params=policy_params_all,
        )
        provision = make_vm_provision_terms(
            duration_seconds=duration_seconds,
            start_utc=requested_start_utc,
            ssh_public_key=ssh,
            compute_resource=requested_shape,
        )

        def build_escrow_proposal_for_match(
            match: dict,
        ) -> EscrowProposal | SettlementSelection | None:
            selected = match.get("_selected_settlement")
            if selected is None:
                return None
            return buyer_stage(selected.selection.settlement_schema).proposal(
                match, selected
            )

        run_log = RunLog.start(
            command="market buy",
            compute_term_waivers=list(waiver_flags(waivers)),
            profile_id=identity.profile_id,
            principal=identity.principal,
            registry_urls=reg_urls,
            policy=_policy.name,
            policy_params=policy_params_all,
            initial_price=initial_price,
            max_price=max_price,
            duration_seconds=duration_seconds,
            start_utc=requested_start_utc,
            max_matches=max_matches,
            max_rounds=max_rounds,
            **({"compute_resource": requested_shape} if requested_shape else {}),
            **settlement_policy.public_run_metadata(),
        )
        header = Table.grid(padding=(0, 2))
        header.add_column(style="bold")
        header.add_column()
        header.add_row("Run ID", run_log.run_id)
        header.add_row("Registries", ", ".join(reg_urls))
        header.add_row(
            "Buyer principal",
            f"{identity.principal.scheme.value}:{identity.principal.identifier}",
        )
        header.add_row("Opening bid / ceiling", f"{initial_price} / {max_price}")
        header.add_row("Max matches", str(max_matches))
        if resource_query is not None:
            header.add_row("Resource query", "applied")
        if not quiet:
            console.print(Panel(header, title="market buy-sync", border_style="cyan"))

        def _observe(stage: str, body: dict) -> None:
            run_log.event(stage, **body)
            if stage == "payment_approved":
                # Persisted before commit, so a restart's resume finds it.
                _opt_in(run_log, body.get("negotiation_id"), monitor)
            if quiet:
                if stage == "settlement_submitted":
                    console.print("provisioning ", end="")
                elif stage == "settlement_poll":
                    console.print(".", end="")
                return
            if stage == "discover":
                console.print(
                    f"[dim]discover[/dim]  {body.get('match_count', 0)} match(es)"
                )
            elif stage == "negotiation_started":
                console.print(
                    f"[dim]negotiate →[/dim] {body.get('seller_url')} ({body.get('listing_id')})"
                )
            elif stage == "negotiation_round":
                rd = body.get("round", "?")
                their = body.get("their_reply") or {}
                console.print(
                    f"[dim]  round {rd}[/dim]  → {their.get('action', '-')} @ {their.get('price', '-')}"
                )
            elif stage == "negotiation_completed":
                color = "green" if body.get("status") == "agreed" else "yellow"
                console.print(
                    f"[{color}]negotiate ←[/{color}] {body.get('status')} @ {body.get('agreed_amount', '-')}  ({body.get('rounds', '-')} rounds)"
                )
            elif stage == "negotiation_failed":
                console.print(f"[red]negotiate ✗[/red]  {body.get('error')}")
            elif stage == "escrow_created":
                console.print(f"[green]escrow[/green]    {body.get('escrow_uid')}")
            elif stage == "settlement_submitted":
                console.print(f"[dim]settle →[/dim]  {body.get('escrow_uid')}")
            elif stage == "settlement_poll":
                st = (body.get("body") or {}).get("status")
                console.print(f"[dim]poll #{body.get('attempt')}[/dim]  status={st}")

        confirm_settlement_cb = None
        if not assume_yes and os.isatty(0):

            def confirm_settlement_cb(terms, listing):
                return _confirm_settlement_interactive(
                    terms=terms, listing=listing, console=console
                )

        negotiation_chain = None
        from .common import resolve_negotiation_config

        policies, policy_mode = resolve_negotiation_config()
        if policies or policy_mode:
            from .buyer_client import load_buyer_chain

            negotiation_chain = load_buyer_chain(
                policies=policies, policy_mode=policy_mode
            )
        negotiate_hook = make_legacy_negotiate_hook(
            config=config,
            constraints=constraints,
            provision=provision,
            build_escrow_proposal=build_escrow_proposal_for_match,
            max_negotiation_rounds=max_rounds,
            derive_prices=None,
            chain=negotiation_chain,
            capture=evidence_store().capture,
            waivers=waivers,
        )
        clock = wait_clock()
        settle_hook = make_legacy_settle_hook(
            config=config,
            provision=provision,
            confirm_settlement=confirm_settlement_cb,
            settlement_poll_interval=poll_interval,
            settlement_total_timeout=settlement_timeout,
            sleep=sync_sleep(clock),
            settlement_policy=settlement_policy,
            clock=clock,
        )
        try:
            # The run is held from before its acceptance is logged until its
            # settlement returns, so no resume of it prepares another request.
            with hold_run(run_log.run_id):
                result = buy_orchestration()(
                    config=config,
                    constraints=constraints,
                    provision=provision,
                    negotiate=negotiate_hook,
                    settle=settle_hook,
                    matches=matches,
                    max_matches_to_try=max_matches,
                    on_event=_observe,
                )
        except BuyerActionRequired as exc:
            typer.secho(str(exc), err=True, fg=typer.colors.YELLOW)
            raise typer.Exit(ACTION_REQUIRED_EXIT_CODE) from exc
        except RuntimeError as exc:
            run_log.end("error", error=str(exc))
            typer.secho(f"Buy failed: {exc}", err=True, fg=typer.colors.RED)
            raise typer.Exit(3) from exc

        attempt_digest = _attempt_digest(result.attempts)
        run_log.end(
            result.status,
            seller_url=result.seller_url,
            negotiation_id=result.negotiation_id,
            agreed_amount=result.agreed_amount,
            escrow_uid=result.escrow_uid,
            fulfillment_uid=result.fulfillment_uid,
            reason=result.reason,
            attempts=attempt_digest,
        )

        # Quiet mode: one concise block instead of the full panel. Where to
        # connect is what the seller's storefront recorded from the delivery.
        if quiet:
            console.print()  # end the "provisioning …" line
            details: VmConnectionDetails | None = None
            if result.connection_details:
                try:
                    details = VmConnectionDetails.model_validate_json(
                        result.connection_details
                    )
                except ValueError:
                    details = None
            console.print(f"status   {result.status}")
            if result.escrow_uid:
                console.print(f"escrow   {result.escrow_uid}")
            if details is not None and details.connect:
                console.print(f"connect  {details.connect}")
            if result.status != "ready":
                raise typer.Exit(4)
            _watch(run_log.run_id, result.negotiation_id, result.connection_details, console, clock)
            return
        tbl = Table.grid(padding=(0, 2))
        tbl.add_column(style="bold")
        tbl.add_column()
        tbl.add_row("Status", result.status)
        for label, val in (
            ("Seller", result.seller_url),
            ("Negotiation", result.negotiation_id),
            ("Agreed price", result.agreed_amount),
            ("Escrow UID", result.escrow_uid),
            ("Fulfillment UID", result.fulfillment_uid),
            ("Reason", result.reason),
        ):
            if val:
                tbl.add_row(label, str(val))
        if result.connection_details:
            tbl.add_row("Connection", result.connection_details)
        if result.tenant_credentials:
            tbl.add_row("Tenant creds", json.dumps(result.tenant_credentials))
        border = {
            "ready": "green",
            "failed": "red",
            "timeout": "red",
            "exited": "yellow",
            "no_matches": "yellow",
        }.get(result.status, "white")
        console.print(Panel(tbl, title="Buy complete", border_style=border))

        # A buy that agreed with nobody reports the aggregate
        # "no_match_agreed_to_terms" and, until now, nothing about why any
        # individual candidate declined — the per-candidate reasons were
        # collected and then dropped. Print them on any non-ready outcome.
        if result.status != "ready" and attempt_digest:
            attempt_tbl = Table.grid(padding=(0, 2))
            attempt_tbl.add_column(style="bold")
            attempt_tbl.add_column()
            for index, attempt in enumerate(attempt_digest):
                attempt_tbl.add_row(
                    str(index),
                    " ".join(f"{k}={v}" for k, v in attempt.items()),
                )
            console.print(
                Panel(
                    attempt_tbl,
                    title="Candidates tried",
                    border_style=border,
                )
            )

        if result.status != "ready":
            raise typer.Exit(4)
        _watch(run_log.run_id, result.negotiation_id, result.connection_details, console, clock)

    register_policy_verb(app, "buy", buy, _policy)
