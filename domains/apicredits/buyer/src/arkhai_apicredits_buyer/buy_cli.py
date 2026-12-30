"""`market credits buy` — pure-client sequential credit buy.

Discovery and negotiation use the shared buyer orchestration. The accepted
settlement then follows its selected mechanism: Alkahest creates an on-chain
escrow; Arkhai payments approves a deterministic mandate and verifies its
signed receipt. The seller issues credits only after its settlement gate and
returns the credentials once through the signed status response.

This command wires the API-credit quantity and key disposition fixed at round
zero, mechanism-specific settlement adapters, and credential delivery.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Iterable
from typing import Any, Optional

import injected_time
import typer
from core_buyer import (
    BuyConfig,
    BuyConstraints,
    query_registry_for_matches_multi,
    run_buy,
)
from core_buyer.deal_helpers import is_negotiation_complete
from core_buyer.orchestration import make_negotiate_hook, make_settle_hook, make_escrow_settle_hook
from core_buyer.run_log import RunLog
from core_buyer.storefront_calls import STOREFRONT_FAILURES, failure_text
from market_alkahest.plans import require_escrow_terms_fund_plan
from market_alkahest.proposals import escrow_proposal_from_accepted_entry
from market_alkahest.schemas import EscrowProposal
from market_alkahest.token import TokenResolutionError, resolve_token
from market_core.schemas import SettlementOption, SettlementSelection
from market_policy.scalar_policies import selected_settlement_artifact
from market_settlement_runtime.buyer_terms import rule_system_row
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

import arkhai_apicredits.negotiation.buyer_policies as buyer_policies
from arkhai_apicredits.negotiation import (
    ApiCreditsProvisionTerms,
    make_api_credits_provision_terms,
)

from . import common
from .buyer_client import load_buyer_chain
from .cli_helpers import resolve_prices_from_matches
from .common import resolve_config_value
from .escrow_selection import select_escrow_entry
from .payments import configured_payer_account
from .settle_cli import render_credentials, run_settle_from_log
from .settlement_composition import (
    BUYER_STAGES,
    accepted_listing_record,
    resolve_buyer_settlement_policy,
    validate_buyer_acceptance,
    select_buyer_proposal,
)
from .storefront_calls import credits_storefront_calls


def chain_address_book(chain_name: str) -> str | None:
    """The Alkahest address book the buyer names for ``chain_name``."""
    return common.chain_address_book(chain_name)


def _confirm_settlement_interactive(
    *, terms, listing: dict, quantity: int, console: Console
) -> bool:
    """Prompt before creating the negotiated Alkahest escrow.

    Declining before the on-chain call is a clean exit; payments has its
    own prompt after validating the seller's exact mandate.
    """
    per_token = terms.agreed_amount / quantity if quantity else 0
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold")
    table.add_column()
    table.add_row("Seller", str(terms.seller_url))
    table.add_row("Listing", str(terms.listing_id))
    table.add_row("Negotiation", str(terms.negotiation_id))
    table.add_row("Quantity", str(quantity))
    table.add_row("Per-token rate", f"{per_token:.6g} (raw token units)")
    table.add_row("Total payment", f"{terms.agreed_amount} (raw token units)")
    console.print(Panel(table, title="Confirm settlement", border_style="yellow"))
    try:
        return typer.confirm(
            "Proceed to settlement (create Alkahest escrow + poll)?", default=True
        )
    except typer.Abort:
        return False


def payment_panel(
    *, transaction_id: str, listing: dict, option: SettlementOption, quantity: int,
) -> Panel:
    """The payment a buyer is asked to approve."""
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold")
    table.add_column()
    table.add_row(
        "Seller",
        str(listing.get("storefront_url") or listing.get("seller_url") or ""),
    )
    table.add_row("Listing", str(listing.get("listing_id") or ""))
    table.add_row("Quantity", str(quantity))
    table.add_row("Transaction", transaction_id)
    table.add_row(*rule_system_row(option))
    return Panel(table, title="Confirm Arkhai payment", border_style="yellow")


def _confirm_payment_interactive(
    *, mandate: Any, transaction_id: str, listing: dict, option: SettlementOption,
    quantity: int, console: Console,
) -> bool:
    """Show the validated Arkhai mandate before approving its payment."""
    console.print(payment_panel(
        transaction_id=transaction_id, listing=listing, option=option, quantity=quantity,
    ))
    console.print(
        Panel(
            json.dumps(mandate.model_dump(mode="json", by_alias=True), indent=2),
            title="Validated mandate",
            border_style="dim",
        )
    )
    try:
        return typer.confirm("Approve this payment mandate?", default=True)
    except typer.Abort:
        return False


def select_settlement_for_matches(
    matches: Iterable[dict[str, Any]],
    build_proposal: Callable[[dict[str, Any]], Any],
    *,
    encode_escrow_proposal: Callable[[Any], dict[str, Any]],
    limit: int,
) -> list[dict[str, Any]]:
    """Choose each listing's settlement, in discovery order, until `limit` are usable.

    A listing with no proposal the buyer can make, or whose proposal resolves to
    nothing it advertises, is skipped without taking one of the `limit` tries.
    Selection stops at the limit because choosing can prompt the buyer or read
    its wallet, which no listing past the limit should cost.

    The opening and ceiling are priced from the selected settlement asset, not
    the first legacy escrow advertised beside it, so each kept listing carries
    only its selected artifact, and its proposal so that selection is not
    repeated during negotiation.
    """

    selected: list[dict[str, Any]] = []
    for match in matches:
        if len(selected) >= limit:
            break
        proposal = build_proposal(match)
        if proposal is None:
            continue
        is_selection = isinstance(proposal, SettlementSelection)
        wire = (
            {"settlement_selection": proposal.model_dump(mode="json")}
            if is_selection
            else encode_escrow_proposal(proposal)
        )
        artifact = selected_settlement_artifact(match, wire)
        if artifact is None:
            continue
        normalized = dict(match)
        normalized["_selected_buyer_proposal"] = proposal
        normalized["accepted_escrows"] = [] if is_selection else [artifact]
        if is_selection:
            normalized["settlement_options"] = [artifact]
        selected.append(normalized)
    return selected


def register(credits_app: typer.Typer) -> None:
    """Register `market credits buy`.

    Pricing flags are not defined here: the configured negotiation
    policy contributes its own parameter surface at app-assembly time
    (openspec/specs/buyer-orchestration/architecture.md, "Ownership of buyer inputs")
    — the scalar
    policies contribute --initial-price/--max-price/--price-markup
    (per-token rates), plus the --policy-param escape hatch.
    """
    from core_buyer.cli import (
        assume_yes_option,
        parse_key_value_options,
        register_policy_verb,
    )
    from core_buyer.policy_surface import configured_buyer_policy

    _policy = configured_buyer_policy()

    def buy(
        assume_yes: bool = assume_yes_option(
            "Skip ALL interactive prompts (price defaults + pre-settlement confirmation). Set this for scripts, CI, or non-interactive runs."
        ),
        quantity: Optional[int] = typer.Option(
            None,
            "--quantity",
            "-n",
            help="How many credits to buy. Required for fresh runs — fixed at round 0 in the provision terms and the unit count that scales per-token prices to absolute amounts. Resumed runs read the prior totals from the run-log.",
        ),
        new_key: bool = typer.Option(
            False,
            "--new-key",
            help="Issue a fresh API key for this purchase (the default disposition; the seller binds it to your marketplace principal).",
        ),
        key_id: Optional[str] = typer.Option(
            None,
            "--key-id",
            help="Top up an existing key instead of issuing a new one. The key must be bound to the authenticated marketplace principal or carry no ownership claim.",
        ),
        resource_query: Optional[str] = typer.Option(
            None,
            "--resource",
            help="Typed resource constraints, for example 'service_name=weather token in [0xabc,0xdef]'.",
        ),
        from_run: Optional[str] = typer.Option(
            None,
            "--from",
            help=(
                "Resume a partial buy run-id end-to-end. Continues negotiation if needed, "
                "then approves or creates the selected settlement and polls for issuance. "
                "The same run-log captures the lifecycle."
            ),
        ),
        registry_urls: Optional[str] = typer.Option(
            None,
            "--registry-urls",
            help="Comma-separated registry base URLs (default: registry.urls from config.toml). Discovery is the union across all listed registries, deduped by listing_id.",
        ),
        discovery_timeout: Optional[float] = typer.Option(
            None,
            "--discovery-timeout",
            help="Per-registry deadline in seconds (default: registry.discovery_timeout from config.toml, fallback 5).",
        ),
        token_contract: Optional[str] = typer.Option(
            None,
            "--token-contract",
            help="Optional filter: only consider listings whose accepted escrow uses this ERC-20. Required when passing explicit --initial-price/--max-price (decimals scaling).",
        ),
        token_decimals: Optional[int] = typer.Option(
            None,
            "--token-decimals",
            help="ERC-20 token decimals override. When omitted, decimals are resolved on chain via the token contract's decimals() view.",
        ),
        chain_name: Optional[str] = typer.Option(
            None,
            "--chain",
            help="Pick which configured [chains.<name>] entry to operate on. Required when --yes is set and the buyer has more than one chain configured; otherwise the buyer prompts.",
        ),
        expiration_seconds: int = typer.Option(
            3600,
            "--expiration",
            help="Escrow deadline (seconds from now) for the reclaim_expired escape hatch. Default 1h.",
        ),
        max_matches: int = typer.Option(
            5,
            "--max-matches",
            help=(
                "How many sellers with a usable settlement option to negotiate "
                "with before giving up; listings you cannot settle with are skipped "
                "without counting."
            ),
        ),
        aggregate_by: Optional[str] = typer.Option(
            None,
            "--aggregate-by",
            help="Across-seller aggregation policy. Default: [aggregation].policy from buyer.toml, falling back to 'best_price'.",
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
            help="Max seconds to wait for issuance before giving up.",
        ),
        evm_address: Optional[str] = typer.Option(
            None,
            "--evm-address",
            help="EVM address required for the selected Alkahest effect.",
        ),
        evm_private_key: Optional[str] = typer.Option(
            None,
            "--evm-private-key",
            help="EVM private key required only to create the Alkahest escrow.",
        ),
        **policy_values: Any,
    ) -> None:
        """Buy API credits end-to-end as a pure HTTP/web3 client.

        No buyer agent is started or consulted; every step is either a
        signed HTTP call to a seller, a registry query, or a direct
        on-chain call. The issued credentials are shown once and saved
        to the run-log.

        When ``--from <run_id>`` is supplied, picks up wherever the
        When ``--from <run_id>`` is supplied, resumes the saved deal: it
        finishes negotiation if needed, then follows the selected
        mechanism and polls for issued credentials.
        """
        console = Console()
        policy_params_all: dict[str, Any] = {
            k: v for k, v in policy_values.items() if k != "policy_param"
        }
        policy_params_all.update(
            parse_key_value_options(
                policy_values.get("policy_param") or [], option_name="--policy-param"
            )
        )
        initial_price: Optional[float] = policy_params_all.get("initial_price")
        max_price: Optional[float] = policy_params_all.get("max_price")
        from .common import (
            resolve_fresh_buyer_identity,
            resolve_recovery_buyer_identity,
        )

        identity = (
            resolve_recovery_buyer_identity(from_run)
            if from_run
            else resolve_fresh_buyer_identity()
        )
        signer = identity.signer
        principal = identity.principal
        buyer_settlement = resolve_buyer_settlement_policy(
            identity=identity, registry_urls=registry_urls,
        )
        alkahest_config = buyer_settlement.config.mechanism_config("alkahest")
        alkahest_enabled = bool(
            alkahest_config is not None and getattr(alkahest_config, "enabled", False)
        )
        payments_config = buyer_settlement.config.mechanism_config("arkhai_payments")
        payments_enabled = bool(
            payments_config is not None and getattr(payments_config, "enabled", False)
        )
        payer_account = configured_payer_account() if payments_enabled else None
        if not alkahest_enabled and not payments_enabled:
            raise typer.BadParameter("no buyer settlement mechanism is enabled")
        if from_run:
            if not is_negotiation_complete(from_run, signer=signer):
                typer.secho(
                    "Run-log has no agreed negotiation. Resume the round loop with `market credits negotiate --from <run-id>` first, then settle.",
                    err=True,
                    fg=typer.colors.RED,
                )
                raise typer.Exit(2)
            run_settle_from_log(
                identity=identity,
                run_id=from_run,
                escrow_uid=None,
                evm_address=evm_address,
                evm_private_key=evm_private_key,
                chain_name=chain_name,
                poll_interval=poll_interval,
                settlement_timeout=settlement_timeout,
                console=console,
            )
            return
        if quantity is None or quantity < 1:
            typer.secho(
                "Fresh `market credits buy` runs require --quantity >= 1 (how many credits to buy).",
                err=True,
                fg=typer.colors.RED,
            )
            raise typer.Exit(2)
        from .common import resolve_key_disposition

        key_mode, resolved_key_id = resolve_key_disposition(
            new_key=new_key, key_id=key_id
        )
        explicit_prices = initial_price is not None and max_price is not None
        if not explicit_prices and (initial_price is not None) != (
            max_price is not None
        ):
            typer.secho(
                "Pass both --initial-price and --max-price, or neither (in which case prices are derived from the advertised rate).",
                err=True,
                fg=typer.colors.RED,
            )
            raise typer.Exit(2)
        from .common import (
            APICREDITS_SCHEMA_ID,
            buyer_chains,
            resolve_buyer_wallet,
            resolve_discovery_timeout,
            resolve_indexer_urls,
            resolve_indexer_urls_for_schema,
            resolve_registry_api_keys,
            resolve_registry_authorities,
            select_chain_for_listing,
        )

        deadline = resolve_discovery_timeout(override=discovery_timeout)
        candidate_urls = resolve_indexer_urls(override=registry_urls)
        registry_authorities = resolve_registry_authorities(candidate_urls)
        reg_urls = resolve_indexer_urls_for_schema(
            APICREDITS_SCHEMA_ID,
            signer=signer,
            registry_authorities=registry_authorities,
            override=registry_urls,
            timeout=deadline,
        )
        registry_authorities = {url: registry_authorities[url] for url in reg_urls}
        all_registry_api_keys = resolve_registry_api_keys()
        registry_api_keys = {
            url: all_registry_api_keys[url]
            for url in reg_urls
            if url in all_registry_api_keys
        }
        evm_addr = evm_key = None
        chain_cfg = None
        selected_chain_name = None
        rpc = None
        addr_cfg = None
        alkahest_available = False
        if alkahest_enabled:
            evm_addr, evm_key = resolve_buyer_wallet(
                override_addr=evm_address, override_pk=evm_private_key
            )
            if evm_addr and evm_key and buyer_chains():
                chain_cfg = select_chain_for_listing(
                    listing=None, override=chain_name, yes=assume_yes
                )
                selected_chain_name = chain_cfg.name
                rpc = chain_cfg.rpc_url
                addr_cfg = chain_address_book(chain_cfg.name)
                alkahest_available = True
        missing = [name for name, value in (("registry_urls", reg_urls),) if not value]
        if alkahest_enabled and not payments_enabled and not alkahest_available:
            if not evm_addr:
                missing.append("buyer_evm_address")
            if not evm_key:
                missing.append("buyer_evm_private_key")
            if not buyer_chains():
                missing.append("chain configuration")
        if missing:
            typer.secho("Missing required config:", err=True, fg=typer.colors.RED)
            key_for = {
                "buyer_evm_address": "wallet.address",
                "buyer_evm_private_key": "wallet.private_key",
                "chain configuration": "chains.<name>",
                "registry_urls": "registry.urls",
            }
            for name in missing:
                typer.secho(
                    f"  • {name} — set with: market config set {key_for[name]} <value>",
                    err=True,
                    fg=typer.colors.RED,
                )
            raise typer.Exit(2)
        tc = token_contract
        if explicit_prices and alkahest_available and not tc:
            typer.secho(
                "--initial-price and --max-price require --token-contract when settling with Alkahest.",
                err=True,
                fg=typer.colors.RED,
            )
            raise typer.Exit(2)
        if explicit_prices and alkahest_available:
            if token_decimals is None:

                try:
                    meta = resolve_token(tc, rpc_url=rpc, chain_id=chain_cfg.chain_id)
                    token_decimals = meta.decimals
                except (TokenResolutionError, RuntimeError) as exc:
                    typer.secho(
                        f"Could not resolve token {tc} on chain {chain_cfg.name!r} — pass --token-decimals or check the chain's rpc_url. ({exc})",
                        err=True,
                        fg=typer.colors.RED,
                    )
                    raise typer.Exit(2)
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
        from .escrow_client import (
            accepted_proposal_recipient,
            encode_escrow_proposal,
            looks_like_propagation_lag,
        )

        build_escrow_terms = None
        create_escrow = None
        if alkahest_available:
            from .escrow_client import (
                make_alkahest_settlement_payload_fn,
                make_buyer_payment_escrow_terms_fn,
                make_create_escrow_fn,
            )

            build_escrow_terms = make_buyer_payment_escrow_terms_fn(
                chain_name=selected_chain_name, addr_config_path=addr_cfg or None
            )
            create_escrow = make_create_escrow_fn(
                private_key=evm_key,
                rpc_url=rpc,
                chain_name=selected_chain_name,
                addr_config_path=addr_cfg or None,
            )
        try:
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
            raise typer.Exit(3)
        if not matches:
            typer.secho(
                "No listings matched the resource constraints.",
                err=True,
                fg=typer.colors.YELLOW,
            )
            raise typer.Exit(0)
        expiration_unix = injected_time.now() + int(expiration_seconds)

        def build_escrow_proposal_for_match(match: dict) -> EscrowProposal | Any | None:
            if "_selected_buyer_proposal" in match:
                return match["_selected_buyer_proposal"]
            return select_buyer_proposal(
                buyer_settlement, match, expiration_unix=expiration_unix,
                payer_account=payer_account,
                alkahest=(lambda: alkahest_proposal(match)) if alkahest_available else None,
            )

        def alkahest_proposal(match: dict) -> EscrowProposal | None:
            entry = select_escrow_entry(
                match,
                chain_name=selected_chain_name,
                token_contract_filter=tc,
                assume_yes=assume_yes,
                rpc_url=rpc,
                buyer_address=evm_addr,
                console=console,
                compatible=_policy.compatible,
                preference=_policy.prefer_settlement,
            )
            if entry is None:
                return None
            return escrow_proposal_from_accepted_entry(
                listing=match, entry=entry, expiration_unix=expiration_unix
            )

        matches = select_settlement_for_matches(
            matches,
            build_escrow_proposal_for_match,
            encode_escrow_proposal=encode_escrow_proposal,
            limit=max_matches,
        )

        if not explicit_prices:
            from core_buyer.cli import interactive_disposition

            initial_price, max_price = resolve_prices_from_matches(
                matches=matches,
                console=console,
                params=policy_params_all,
                interactive=interactive_disposition(assume_yes),
            )
            if initial_price is None or max_price is None:
                raise typer.Exit(2)
        aggregation_policy = (
            aggregate_by or resolve_config_value(toml_path="aggregation.policy") or None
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
        provision = make_api_credits_provision_terms(
            quantity=int(quantity), key_mode=key_mode, key_id=resolved_key_id
        )
        run_log = RunLog.start(
            profile_id=identity.profile_id,
            principal=identity.principal,
            command="market credits buy",
            buyer_evm_address=evm_addr,
            registry_urls=reg_urls,
            policy=_policy.name,
            policy_params=policy_params_all,
            initial_price=initial_price,
            max_price=max_price,
            quantity=quantity,
            key_mode=key_mode,
            key_id=resolved_key_id,
            max_matches=max_matches,
            max_rounds=max_rounds,
            chain_name=selected_chain_name,
        )
        header = Table.grid(padding=(0, 2))
        header.add_column(style="bold")
        header.add_column()
        header.add_row("Run ID", run_log.run_id)
        header.add_row("Registries", ", ".join(reg_urls))
        header.add_row(
            "Marketplace principal", f"{principal.scheme.value}:{principal.identifier}"
        )
        if evm_addr:
            header.add_row("EVM chain wallet", evm_addr)
        header.add_row("Quantity", str(quantity))
        header.add_row(
            "Key", key_mode + (f" ({resolved_key_id})" if resolved_key_id else "")
        )
        header.add_row(
            "Opening bid / ceiling (per token)", f"{initial_price} / {max_price}"
        )
        header.add_row("Max matches", str(max_matches))
        if resource_query is not None:
            header.add_row("Resource query", "applied")
        console.print(Panel(header, title="market credits buy", border_style="cyan"))

        def _observe(stage: str, body: dict) -> None:
            run_log.event(stage, **body)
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
                proposal = their.get("proposal") or {}
                amount = (proposal.get("fields") or {}).get("amount", "-")
                console.print(
                    f"[dim]  round {rd}[/dim]  → {their.get('action', '-')} @ {amount}"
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
                    terms=terms,
                    listing=listing,
                    quantity=int(quantity),
                    console=console,
                )

        from .common import resolve_negotiation_config

        policies, policy_mode = resolve_negotiation_config()
        negotiation_chain = load_buyer_chain(
            policies=policies,
            policy_mode=policy_mode,
            default_guards=buyer_policies.APICREDITS_BUYER_GUARDS,
        )
        storefront_calls = credits_storefront_calls(config.signer)
        negotiate_hook = make_negotiate_hook(
            config=config,
            storefront_calls=storefront_calls,
            constraints=constraints,
            provision=provision,
            unit_count=float(quantity),
            build_escrow_proposal=build_escrow_proposal_for_match,
            encode_escrow_proposal=encode_escrow_proposal,
            max_negotiation_rounds=max_rounds,
            derive_prices=None,
            chain=negotiation_chain,
            decode_provision_terms=ApiCreditsProvisionTerms.model_validate,
            decode_escrow_proposal=EscrowProposal.model_validate,
            validate_acceptance=validate_buyer_acceptance,
            accepted_listing_record=accepted_listing_record,
        )
        alkahest_settle_hook = None
        if alkahest_available:
            if build_escrow_terms is None or create_escrow is None:
                raise RuntimeError("Alkahest settlement adapters were not initialized")
            alkahest_settle_hook = make_escrow_settle_hook(
                config=config,
                storefront_calls=storefront_calls,
                unit_count=float(quantity),
                duration_seconds=0,
                build_escrow_terms=build_escrow_terms,
                check_escrows_fund_plan=require_escrow_terms_fund_plan,
                create_escrow=create_escrow,
                settlement_recipient=accepted_proposal_recipient,
                build_settlement_payload=make_alkahest_settlement_payload_fn(
                    buyer_evm_address=evm_addr
                ),
                settlement_submit_max_attempts=6,
                settlement_submit_retryable=looks_like_propagation_lag,
                confirm_settlement=confirm_settlement_cb,
                settlement_poll_interval=poll_interval,
                settlement_total_timeout=settlement_timeout,
                sleep=time.sleep,
            )

        def invoke_stage(stage, negotiation, on_event):
            payment_confirmation = None
            if not assume_yes and os.isatty(0):
                payment_confirmation = lambda mandate, transaction_id: _confirm_payment_interactive(
                    mandate=mandate, transaction_id=transaction_id,
                    listing=negotiation.match or {},
                    option=negotiation.outcome.agreement.settlement,
                    quantity=int(quantity), console=console,
                )
            return stage.settle(
                negotiation, on_event, alkahest=alkahest_settle_hook,
                payment={
                    "buyer": identity, "buy_config": config,
                    "settlement_config": buyer_settlement.config,
                    "payer_account": payer_account, "poll_interval": poll_interval,
                    "total_timeout": settlement_timeout,
                    "confirm_payment": payment_confirmation,
                },
            )

        settle_hook = make_settle_hook(stages=BUYER_STAGES, invoke=invoke_stage)

        try:
            result = run_buy(
                config=config,
                constraints=constraints,
                provision=provision,
                negotiate=negotiate_hook,
                settle=settle_hook,
                matches=matches,
                max_matches_to_try=max_matches,
                on_event=_observe,
            )
        except STOREFRONT_FAILURES as exc:
            error = failure_text(exc)
            run_log.end("error", error=error)
            typer.secho(f"Buy failed: {error}", err=True, fg=typer.colors.RED)
            raise typer.Exit(3)
        credentials = (
            result.tenant_credentials
            if isinstance(result.tenant_credentials, dict)
            else None
        )
        if credentials:
            run_log.event("credentials_delivered", credentials=credentials)
        run_log.end(
            result.status,
            seller_url=result.seller_url,
            negotiation_id=result.negotiation_id,
            agreed_amount=result.agreed_amount,
            escrow_uid=result.escrow_uid,
            settlement_ref=result.settlement_ref,
            fulfillment_uid=result.fulfillment_uid,
            reason=result.reason,
        )
        tbl = Table.grid(padding=(0, 2))
        tbl.add_column(style="bold")
        tbl.add_column()
        tbl.add_row("Status", result.status)
        for label, val in (
            ("Seller", result.seller_url),
            ("Negotiation", result.negotiation_id),
            ("Agreed amount (total)", result.agreed_amount),
            ("Escrow UID", result.escrow_uid),
            ("Settlement ref", result.settlement_ref),
            ("Fulfillment UID", result.fulfillment_uid),
            ("Reason", result.reason),
        ):
            if val:
                tbl.add_row(label, str(val))
        border = {
            "ready": "green",
            "failed": "red",
            "timeout": "red",
            "exited": "yellow",
            "no_matches": "yellow",
        }.get(result.status, "white")
        console.print(Panel(tbl, title="Buy complete", border_style=border))
        if credentials:
            render_credentials(console, credentials)
        if result.status != "ready":
            raise typer.Exit(4)

    register_policy_verb(credits_app, "buy", buy, _policy)
