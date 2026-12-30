"""`market negotiate` — buyer-as-client sync negotiation, one deal.

The CLI runs entirely as an HTTP client of the seller through
``buyer_client.negotiate_with_seller()``: it opens a negotiation with
``/negotiate/new``, or resumes one by run-id, and continues it through
``/negotiate/{id}``.
"""

from __future__ import annotations

from .evidence import evidence_store

import json
from typing import Any

import injected_time
import typer
from core_buyer.storefront_calls import STOREFRONT_FAILURES, failure_text
from market_core.schemas import SettlementSelection
from market_identity import TrustedIdentitySet
from market_settlement_runtime import CompiledSettlementClause
from market_settlement_runtime.buyer_terms import (
    UNPROTECTED_TERMS_FLAG, UNPROTECTED_TERMS_HELP, WAIVERS_BY_TERM, term_waivers, waiver_flags,
)
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .buy_orchestrator import fetch_listing_dict
from .buyer_client import ResumeState, load_buyer_chain, negotiate_with_seller
from .cli_helpers import (
    emit_lifecycle_disclosure,
    requested_duration_seconds,
    resolve_prices_from_matches,
)
from .common import resolve_negotiation_config
from .cli_helpers import emit_term_refusals
from .deal_helpers import (
    load_negotiation_resume_point,
    make_publisher_trust_resolver,
    recorded_waivers,
)
from .listing_cli import settlement_clause_error_message
from .negotiation_amounts import priced_at_opening_shape, retained_pricing_record
from .opening_shape import SHAPE_HELP, SHAPE_OPTION, parse_shape_option, shape_excess
from .registry_listing import domain_listing_record
from .run_log import RunLog
from .settlement_composition import (
    buyer_stage,
    resolve_buyer_settlement_policy,
    buyer_compute_disclosure,
    buyer_lifecycle_disclosure,
)
from .storefront_calls import vm_storefront_calls


def _normalize_start_utc(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() == "now":
        return None
    return text


def _pricing_listing_for_selection(
    listing: dict[str, Any],
    selected,
    *,
    accepted_escrow: dict[str, Any] | None,
) -> dict[str, Any]:
    """Expose only the selected option to generic listed-price derivation."""

    pricing_listing = dict(listing)
    pricing_listing["settlement_options"] = [selected.option.model_dump(mode="json")]
    pricing_listing["accepted_escrows"] = (
        [dict(accepted_escrow)] if accepted_escrow is not None else []
    )
    return pricing_listing


def register(app: typer.Typer) -> None:
    """Register the top-level `market negotiate` command.

    Pricing flags come from the configured negotiation policy
    (openspec/specs/buyer-orchestration/architecture.md, "Ownership of buyer inputs"),
    injected at app assembly —
    the scalar policies contribute --initial-price/--max-price/
    --price-markup, plus the --policy-param escape hatch.
    """
    from core_buyer.cli import assume_yes_option, register_policy_verb

    from .policy_surface import configured_buyer_policy

    _policy = configured_buyer_policy()

    def negotiate(  # registered below after policy-param injection
        seller_url: str | None = typer.Option(
            None,
            "--seller",
            "-s",
            help="Seller agent base URL. Optional — resolved from the "
            "registry given --listing-id; resumed runs (--from) "
            "read it from the run-log. Pass explicitly to override.",
        ),
        listing_id: str | None = typer.Option(
            None,
            "--listing-id",
            help="The seller's listing_id. Required for fresh runs; "
            "resumed runs (--from) read it from the run-log.",
        ),
        registry_urls: str | None = typer.Option(
            None,
            "--registry-urls",
            help="Comma-separated registry base URLs (default: "
            "registry.urls from config.toml). Used to resolve the "
            "seller URL and price floor from a listing_id; the "
            "first registry that knows the listing wins.",
        ),
        discovery_timeout: float | None = typer.Option(
            None,
            "--discovery-timeout",
            help="Per-registry deadline in seconds (default: "
            "registry.discovery_timeout from config.toml, fallback 5).",
        ),
        settlement: list[str] | None = typer.Option(
            None,
            "--settlement",
            help="Repeatable typed settlement alternative, for example "
            "'mechanism=alkahest alkahest.chain=base_sepolia'.",
        ),
        assume_yes: bool = assume_yes_option(
            "Skip interactive confirmations on auto-derived prices.",
        ),
        max_rounds: int = typer.Option(
            10,
            "--max-rounds",
            help="Walk away after this many buyer-initiated counters.",
        ),
        from_run: str | None = typer.Option(
            None,
            "--from",
            help="Resume the round loop of a prior `market negotiate` run "
            "(by run-id). Skips /negotiate/new; replays the seller's "
            "last counter into the strategy and continues. Useful "
            "when the buyer crashed mid-round but the seller's "
            "thread state is still live.",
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
        duration_hours: float | None = typer.Option(
            None,
            "--duration-hours",
            "-t",
            help="Lease duration the buyer wants (hours, fractional ok). "
            "Required for reserved; optional for recurring — sent on /negotiate/new and "
            "validated server-side against the listing's max_duration_seconds. "
            "Resumed runs read it from the run-log. Not with --duration-seconds.",
        ),
        duration_seconds_option: int | None = typer.Option(
            None,
            "--duration-seconds",
            help="The lease duration in whole seconds; the same request as "
            "--duration-hours, which it excludes.",
        ),
        start_utc: str | None = typer.Option(
            None,
            "--start-utc",
            help="Requested lease start time in UTC (ISO-8601 or YYYY-MM-DD HH:MM). "
            "Omit or pass 'now' for immediate start.",
        ),
        ssh_public_key: str | None = typer.Option(
            None,
            "--ssh-public-key",
            help="SSH public key pinned in accepted provisioning terms "
            "(default: provisioning.ssh_public_key).",
        ),
        shape: str | None = typer.Option(None, SHAPE_OPTION, help=SHAPE_HELP),
        **policy_values: Any,
    ) -> None:
        """Drive a synchronous negotiation with one seller, round-by-round.

        Each round is a signed HTTP POST to the seller. The seller's
        policy decides counter/accept/exit and returns the decision
        inline. The buyer's policy decides locally in this process
        (default: listed_price — pay what's published).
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
        requested_shape = parse_shape_option(shape)
        if from_run and requested_shape is not None:
            raise typer.BadParameter(
                f"{SHAPE_OPTION} applies only to fresh negotiation; resume "
                "uses the shape its negotiation opened with"
            )

        from core_buyer.cli import parse_key_value_options

        # The configured policy's parameters arrive through the injected
        # flags. One policy-owned namespace: declared flag values merged
        # with parsed --policy-param pairs.
        policy_params_all: dict[str, Any] = {
            k: v for k, v in policy_values.items() if k != "policy_param"
        }
        policy_params_all.update(
            parse_key_value_options(
                policy_values.get("policy_param") or [],
                option_name="--policy-param",
            )
        )
        initial_price: float | None = policy_params_all.get("initial_price")
        max_price: float | None = policy_params_all.get("max_price")

        # Capture which prices the user passed explicitly — auto-derived
        # values (from the listing's advertised min_price) are already
        # in base units and must not be scaled again below.
        _initial_explicit = initial_price is not None
        _max_explicit = max_price is not None

        from .common import (
            resolve_fresh_buyer_identity,
            resolve_recovery_buyer_identity,
            resolve_ssh_public_key,
        )

        identity = (
            resolve_recovery_buyer_identity(from_run)
            if from_run
            else resolve_fresh_buyer_identity()
        )
        signer = identity.signer

        if from_run and settlement:
            raise typer.BadParameter(
                "--settlement applies only to fresh negotiation; resume uses "
                "the prior run's accepted option"
            )
        resume_state = None
        if from_run:
            if initial_price is not None or max_price is not None:
                raise typer.BadParameter(
                    "price options apply only to fresh negotiation; resume uses "
                    "the persisted scaled opening and ceiling"
                )
            if ssh_public_key is not None:
                raise typer.BadParameter(
                    "--ssh-public-key applies only to fresh negotiation; resume "
                    "uses persisted accepted provision terms"
                )
            if waivers:
                raise typer.BadParameter(
                    "default-refusal waivers apply only to fresh negotiation; resume "
                    "uses the waivers its run recorded"
                )
            try:
                waivers = recorded_waivers(from_run, signer=signer)
            except ValueError as exc:
                raise typer.BadParameter(str(exc)) from exc
            resume_point = load_negotiation_resume_point(from_run, signer=signer)
            seller_url = seller_url or resume_point.seller_url
            listing_id = listing_id or resume_point.listing_id
            initial_price = resume_point.initial_price
            max_price = resume_point.max_price
            resume_state = ResumeState(
                negotiation_id=resume_point.negotiation_id,
                transcript=resume_point.transcript,
                last_seller_proposal=resume_point.last_seller_proposal,
                rounds_completed=resume_point.rounds_completed,
                accepted_provision_terms=resume_point.accepted_provision_terms,
                accepted_escrow_proposal=resume_point.accepted_escrow_proposal,
                settlement_plan=resume_point.settlement_plan,
                settlement_selection=resume_point.settlement_selection,
            )

        settlement_policy = None
        settlement_clauses: tuple[CompiledSettlementClause, ...] = ()
        resolved_ssh_public_key: str | None = None
        if resume_state is None:
            try:
                settlement_policy = resolve_buyer_settlement_policy(
                    identity=identity,
                    action_capable=True,
                    registry_urls=registry_urls,
                    waivers=waivers,
                )
            except ValueError as exc:
                raise typer.BadParameter(str(exc)) from exc
            try:
                settlement_clauses = settlement_policy.compile_clauses(settlement or ())
            except ValueError as exc:
                raise typer.BadParameter(
                    settlement_clause_error_message(exc, settlement_policy)
                ) from exc
            resolved_ssh_public_key = resolve_ssh_public_key(override=ssh_public_key)
            if not resolved_ssh_public_key:
                raise typer.BadParameter(
                    "fresh negotiation requires provisioning.ssh_public_key "
                    "or --ssh-public-key"
                )

        # Resolve and authenticate registry discovery separately from the
        # standalone negotiation's explicit Alkahest wallet.
        from .common import (
            COMPUTE_SCHEMA_ID,
            resolve_discovery_timeout,
            resolve_indexer_urls,
            resolve_indexer_urls_for_schema,
            resolve_registry_api_keys,
            resolve_registry_authorities,
        )

        if resume_state is None:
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
        else:
            deadline = 0.0
            reg_urls = []
            registry_authorities = {}
            registry_api_keys = {}

        # Fetch the listing — needed for both --seller auto-resolution
        # and picking an accepted_escrows entry. Skipped in resume mode
        # (the saved run-log carries the prior commitments).
        listing_dict: dict | None = None
        if listing_id and resume_state is None:
            source_registry_url: str | None = None
            last_error: RuntimeError | None = None
            for registry_url in reg_urls:
                try:
                    listing_dict = fetch_listing_dict(
                        registry_url,
                        listing_id,
                        timeout=deadline,
                        signer=signer,
                        registry_authority=registry_authorities[registry_url],
                        api_key=registry_api_keys.get(registry_url),
                    )
                except RuntimeError as exc:
                    last_error = exc
                    continue
                if listing_dict is not None:
                    source_registry_url = registry_url
                    break
            if not listing_dict or source_registry_url is None:
                detail = f": {last_error}" if last_error is not None else ""
                typer.secho(
                    f"No listing {listing_id!r} in any of "
                    f"{len(reg_urls)} registries{detail}.",
                    err=True,
                    fg=typer.colors.RED,
                )
                raise typer.Exit(2)
            listing_dict = domain_listing_record(listing_dict)
            listing_dict["source_registry_url"] = source_registry_url
            listing_dict["source_registry_authority"] = registry_authorities[
                source_registry_url
            ].authority
            if not seller_url:
                seller_url = listing_dict.get("storefront_url")
                if not seller_url:
                    typer.secho(
                        f"Listing {listing_id} has no `storefront_url` field; "
                        "pass --seller explicitly.",
                        err=True,
                        fg=typer.colors.RED,
                    )
                    raise typer.Exit(2)
        if requested_shape is not None and listing_dict is not None:
            excess = shape_excess(requested_shape, listing_dict)
            if excess:
                raise typer.BadParameter(
                    f"listing {listing_id!r} sells at most its advertised shape: "
                    + "; ".join(excess),
                    param_hint=SHAPE_OPTION,
                )

        if not seller_url or not listing_id:
            typer.secho(
                "Missing required negotiation inputs. For a fresh run pass "
                "--listing-id (and optionally --seller); for a resume pass --from <run-id>.",
                err=True,
                fg=typer.colors.RED,
            )
            raise typer.Exit(2)

        requested_start_utc = _normalize_start_utc(start_utc)

        selected_settlement = None
        picked_entry: dict | None = None
        selected_stage = None
        if listing_dict is not None:
            assert settlement_policy is not None
            try:
                selected_settlement = settlement_policy.select(
                    listing_dict,
                    expiration_unix=injected_time.now() + 3600,
                    clauses=settlement_clauses,
                )
            except ValueError as exc:
                raise typer.BadParameter(str(exc)) from exc
            if selected_settlement is None:
                emit_term_refusals(settlement_policy)
                raise typer.BadParameter(
                    f"listing {listing_id!r} has no installed, enabled, compatible "
                    "settlement option"
                )

            try:
                rows = buyer_compute_disclosure(
                    selected_settlement.option, listing=listing_dict, duration_seconds=duration_seconds,
                )
            except ValueError as exc:
                raise typer.BadParameter(str(exc)) from exc
            emit_lifecycle_disclosure(
                rows + buyer_lifecycle_disclosure(selected_settlement.option, waivers=waivers),
                title=f"Selected option {selected_settlement.option.option_id}: lifecycle terms",
            )
            selected_stage = buyer_stage(
                selected_settlement.selection.settlement_schema
            )
            try:
                selected_settlement = selected_stage.prepare_selection(selected_settlement)
                picked_entry = selected_stage.accepted_entry(selected_settlement)
                initial_price, max_price = selected_stage.negotiation_prices(
                    selected_settlement, policy=_policy,
                    initial_price=initial_price, max_price=max_price,
                    initial_explicit=_initial_explicit, max_explicit=_max_explicit,
                )
            except ValueError as exc:
                raise typer.BadParameter(str(exc)) from exc

            if initial_price is None or max_price is None:
                pricing_params = dict(policy_params_all)
                if _initial_explicit:
                    pricing_params["initial_price"] = initial_price
                if _max_explicit:
                    pricing_params["max_price"] = max_price
                try:
                    pricing_listing = priced_at_opening_shape(
                        _pricing_listing_for_selection(
                            listing_dict,
                            selected_settlement,
                            accepted_escrow=picked_entry,
                        ),
                        requested_shape,
                    )
                except ValueError as exc:
                    raise typer.BadParameter(str(exc)) from exc
                initial_price, max_price = resolve_prices_from_matches(
                    matches=[pricing_listing],
                    console=console,
                    params=pricing_params,
                )
        if initial_price is None or max_price is None:
            message = (
                "Resume requires persisted scaled opening and ceiling prices."
                if resume_state is not None
                else "Fresh runs require --initial-price and --max-price (or a "
                "selected settlement option with an advertised rate)."
            )
            typer.secho(message, err=True, fg=typer.colors.RED)
            raise typer.Exit(2)
        if listing_dict is not None:
            expected_seller_principals = TrustedIdentitySet.model_validate_json(
                json.dumps(listing_dict.get("publisher_principals"))
            )
            publisher_id = str(listing_dict.get("publisher_id") or "").strip()
            source_registry_url = str(
                listing_dict.get("source_registry_url") or ""
            ).strip()
            source_registry_authority = str(
                listing_dict.get("source_registry_authority") or ""
            ).strip()
        else:
            expected_seller_principals = resume_point.publisher_principals
            publisher_id = resume_point.publisher_id
            source_registry_url = resume_point.source_registry_url
            source_registry_authority = resume_point.source_registry_authority
        if not publisher_id or not source_registry_url or not source_registry_authority:
            raise typer.BadParameter("listing publisher provenance is incomplete")
        # What the selected entry records about the listing, such as the release
        # conditions it advertised; a resumed run carries its first run's record.
        if selected_stage is not None and listing_dict is not None:
            listing_record = selected_stage.listing_record(listing_dict)
            if listing_dict.get("rate_structure"):
                listing_record = {**listing_record, **retained_pricing_record(listing_dict)}
        elif resume_state is not None:
            listing_record = resume_point.listing_record
        else:
            listing_record = None
        run_log = RunLog.start(
            command="market negotiate",
            compute_term_waivers=list(waiver_flags(waivers)),
            profile_id=identity.profile_id,
            principal=identity.principal,
            seller_url=seller_url,
            listing_id=listing_id,
            publisher_principals=expected_seller_principals.model_dump(mode="json"),
            publisher_id=publisher_id,
            source_registry_url=source_registry_url,
            source_registry_authority=source_registry_authority,
            policy=_policy.name,
            policy_params=policy_params_all,
            initial_price=initial_price,
            max_price=max_price,
            max_rounds=max_rounds,
            duration_seconds=duration_seconds,
            resumed_from=from_run,
            listing_record=listing_record,
            **({"compute_resource": requested_shape} if requested_shape else {}),
            **(
                settlement_policy.public_run_metadata()
                if settlement_policy is not None
                else {}
            ),
        )

        header = Table.grid(padding=(0, 2))
        header.add_column(style="bold")
        header.add_column()
        header.add_row("Run ID", run_log.run_id)
        if from_run:
            header.add_row("Resumed from", from_run)
        header.add_row("Seller", seller_url)
        header.add_row("Listing", listing_id)
        if initial_price is not None:
            header.add_row("Opening bid", str(initial_price))
        header.add_row("Ceiling", str(max_price))
        header.add_row("Max rounds", str(max_rounds))
        console.print(Panel(header, title="market negotiate", border_style="cyan"))

        round_table = Table(title="Rounds", show_lines=False)
        round_table.add_column("#")
        round_table.add_column("Our action")
        round_table.add_column("Our price")
        round_table.add_column("Seller action")
        round_table.add_column("Seller price")

        def _observe(round_idx: int, our_msg: dict, reply: dict) -> None:
            run_log.event(
                "negotiation_round",
                round=round_idx,
                our_message=our_msg,
                their_reply=reply,
            )
            round_table.add_row(
                str(round_idx),
                str(our_msg.get("action", "propose")),
                str(our_msg.get("price") or our_msg.get("initial_price") or "-"),
                str(reply.get("action", "-")),
                str(reply.get("price", "-")),
            )

        # Project the selected stage's proposal onto the existing wire carriers.
        # Resume skips round zero and reuses its persisted accepted artifacts.
        from arkhai_vms import VmProvisionTerms, make_vm_provision_terms
        from market_alkahest.schemas import EscrowProposal

        provision_terms: VmProvisionTerms | None = None
        escrow_proposal: EscrowProposal | None = None
        settlement_selection: SettlementSelection | None = None
        if resume_state is None:
            assert selected_settlement is not None
            assert resolved_ssh_public_key is not None
            provision_terms = make_vm_provision_terms(
                duration_seconds=duration_seconds,
                start_utc=requested_start_utc,
                ssh_public_key=resolved_ssh_public_key,
                compute_resource=requested_shape,
            )

            assert selected_stage is not None
            proposal = selected_stage.proposal(listing_dict or {}, selected_settlement)
            if isinstance(proposal, SettlementSelection):
                settlement_selection = proposal
            else:
                escrow_proposal = proposal

        # Honor optional [negotiation] policies / policy_mode overrides
        # in buyer.toml, mirroring the seller's [negotiation] knob.
        # `policies` is the explicit ordered list; `policy_mode` is the
        # legacy single-terminal key. The buyer wheel installs without
        # torch by default, and an `rl` policy then exits its first round
        # with `torch_unavailable`. When both are unset, negotiate_with_seller
        # falls through to its default chain.
        chain = None
        if resume_state is not None:
            policies = None
            policy_mode = resume_point.policy
        else:
            policies, policy_mode = resolve_negotiation_config()
        if policies or policy_mode:
            chain = load_buyer_chain(policies=policies, policy_mode=policy_mode)

        resolve_seller_principals = make_publisher_trust_resolver(
            run_id=run_log.run_id,
            listing_id=listing_id,
            publisher_id=publisher_id,
            source_registry_url=source_registry_url,
            source_registry_authority=source_registry_authority,
            current=expected_seller_principals,
            signer=signer,
        )

        negotiation_policy_params = dict(policy_params_all)
        if selected_settlement is not None:
            negotiation_policy_params["_selected_settlement_option"] = (
                selected_settlement.option.model_dump(mode="json")
            )
        try:
            outcome = negotiate_with_seller(
                seller_url=seller_url,
                principal=identity.principal,
                storefront_calls=vm_storefront_calls(signer, capture=evidence_store().capture),
                listing_id=listing_id,
                listing=listing_dict if listing_dict is not None else listing_record,
                initial_price=initial_price or 0,
                max_price=max_price,
                provision_terms=provision_terms,
                escrow_proposal=escrow_proposal,
                settlement_selection=settlement_selection,
                max_rounds=max_rounds,
                on_round=_observe,
                resume=resume_state,
                chain=chain,
                resolve_seller_principals=resolve_seller_principals,
                policy_params=negotiation_policy_params,
                waivers=waivers,
                validate_advertised_plan=(
                    selected_stage.plan_validator(listing_dict or {}, selected_settlement)
                    if selected_stage is not None and selected_settlement is not None
                    else None
                ),
            )
        except STOREFRONT_FAILURES as exc:
            error = failure_text(exc)
            run_log.end("error", error=error)
            typer.secho(f"Negotiation failed: {error}", err=True, fg=typer.colors.RED)
            raise typer.Exit(3) from exc

        from core_buyer.deal_helpers import settlement_acceptance_fields

        accepted_settlement = settlement_acceptance_fields(
            negotiation_id=outcome.negotiation_id or "",
            selection=outcome.settlement_selection,
            plan=outcome.settlement_plan,
        )
        run_log.end(
            outcome.status,
            negotiation_id=outcome.negotiation_id,
            agreed_amount=outcome.agreed_amount,
            rounds=outcome.rounds,
            reason=outcome.reason,
            accepted_escrow_proposal=(
                outcome.accepted_escrow_proposal.model_dump()
                if outcome.accepted_escrow_proposal is not None
                else None
            ),
            **accepted_settlement,
            agreement_bytes=outcome.agreement_bytes,
            settlement_data=outcome.settlement_data,
            listing_record=listing_record,
            accepted_provision_terms=(
                outcome.accepted_provision_terms.model_dump()
                if outcome.accepted_provision_terms is not None
                else None
            ),
        )

        console.print(round_table)

        result_table = Table.grid(padding=(0, 2))
        result_table.add_column(style="bold")
        result_table.add_column()
        result_table.add_row("Status", outcome.status)
        if outcome.negotiation_id:
            result_table.add_row("Negotiation", outcome.negotiation_id)
        if outcome.agreed_amount is not None:
            result_table.add_row("Agreed price", str(outcome.agreed_amount))
        if outcome.reason:
            result_table.add_row("Reason", outcome.reason)
        result_table.add_row("Rounds", str(outcome.rounds))

        border = "green" if outcome.status == "agreed" else "yellow"
        console.print(Panel(result_table, title="Outcome", border_style=border))

        if outcome.status != "agreed":
            raise typer.Exit(4)

    register_policy_verb(app, "negotiate", negotiate, _policy)
