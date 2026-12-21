"""`market credits settle` — resume a selected mechanism from a deal log.

For Alkahest, create the accepted on-chain escrow if needed before submitting
the settlement request. For Arkhai payments, recover the exact accepted
Agreement, approve its deterministic mandate, and submit the resulting
transaction reference. Both paths poll the seller until credits are issued
and deliver credentials through the same signed status channel.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Optional

import typer
from core_buyer.buyer_config import ResolvedBuyerIdentity
from core_buyer.deal_helpers import (
    exact_agreed_amount,
    hold_run,
    open_run_log,
    require_settlement_request,
)
from core_buyer.orchestration import (
    DEFAULT_SETTLEMENT_POLL_INTERVAL,
    DEFAULT_SETTLEMENT_TIMEOUT,
    make_publisher_trust_resolver,
    submit_settlement_request,
    wait_for_settlement,
)
from core_buyer.orchestrator import BuyConfig
from core_buyer.run_log import read_run
from market_alkahest.proposals import derive_accepted_escrow_terms
from market_alkahest.settlement_config import alkahest_billing_basis
from market_arkhai_payments import (
    PaymentsAuthorityMismatch,
    RecordedApprovalMalformed,
    prepared_from_event,
)
from market_identity import Signer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from . import common
from .deal_helpers import load_deal_context
from .escrow_client import (
    looks_like_propagation_lag,
    make_create_escrow_fn,
)
from .payments import WaitClock, configured_payer_account, settle_api_credit_payment
from .settlement_composition import buyer_stage, resolve_buyer_settlement_policy


def chain_address_book(chain_name: str) -> str | None:
    """The Alkahest address book the buyer names for ``chain_name``."""
    return common.chain_address_book(chain_name)


def wait_clock() -> WaitClock:
    """The clock a resumed settlement's wait runs on."""
    return WaitClock()


def _chain_name_from_run_log(run_id: str, *, signer: Signer) -> Optional[str]:
    """Look up the chain the deal targets from signer-bound recovery state."""
    for ev in read_run(run_id, signer=signer):
        if ev.get("event") == "escrow_created":
            cn = ev.get("chain_name")
            if isinstance(cn, str) and cn:
                return cn
            terms = ev.get("terms") or {}
            cn = terms.get("chain_name")
            if isinstance(cn, str) and cn:
                return cn
        if ev.get("event") == "run_started":
            cn = ev.get("chain_name")
            if isinstance(cn, str) and cn:
                return cn
    return None


def _accepted_proposal_chain(deal) -> Optional[str]:
    proposal = getattr(deal, "accepted_escrow_proposal", None)
    if isinstance(proposal, dict):
        chain = proposal.get("chain_name")
        if isinstance(chain, str) and chain:
            return chain
    return None


def render_credentials(console: Console, credentials: dict) -> None:
    """Show the issued key once — the secret is never returned again.

    The same credentials are appended to the run-log
    (``credentials_delivered``), which is the buyer's durable copy.
    """
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold")
    table.add_column()
    for label, key in (
        ("Key ID", "key_id"),
        ("Secret", "secret"),
        ("Base URL", "base_url"),
        ("Balance", "balance"),
    ):
        if credentials.get(key) is not None:
            table.add_row(label, str(credentials[key]))
    console.print(
        Panel(
            table,
            title="API key issued — shown once; saved to the run-log",
            border_style="green",
        )
    )


def _refuse_without_release_condition(log, reason: str) -> None:
    """End a settlement whose escrow the buyer cannot derive and check.

    A resumed run funds only the escrow it derives from its accepted proposal
    and the release conditions its listing advertised at acceptance, held to
    the seller's recorded plan; without them it creates nothing.
    """
    error = (
        f"Cannot create the escrow: {reason}. A resumed run creates only the "
        "escrow it derives from its accepted proposal and the release conditions "
        "its run-log recorded at acceptance."
    )
    log.event("escrow_release_condition_missing", error=error)
    log.end("error", error=error)
    typer.secho(error, err=True, fg=typer.colors.RED)
    raise typer.Exit(3)


def run_settle_from_log(
    *,
    run_id: str,
    escrow_uid: Optional[str],
    identity: ResolvedBuyerIdentity,
    evm_address: Optional[str],
    evm_private_key: Optional[str],
    chain_name: Optional[str],
    poll_interval: float,
    settlement_timeout: float,
    console: Optional[Console] = None,
    clock: WaitClock = WaitClock(),
) -> dict:
    """Resume settlement from a buyer run-log, holding the run while it works.

    The run is held from reading what it recorded through the last send, so no
    other resume of it reads the same record and sends another request. See
    :func:`_settle_from_log`.
    """
    with hold_run(run_id):
        return _settle_from_log(
            run_id=run_id,
            escrow_uid=escrow_uid,
            identity=identity,
            evm_address=evm_address,
            evm_private_key=evm_private_key,
            chain_name=chain_name,
            poll_interval=poll_interval,
            settlement_timeout=settlement_timeout,
            console=console,
            clock=clock,
        )


def _settle_from_log(
    *,
    run_id: str,
    escrow_uid: Optional[str],
    identity: ResolvedBuyerIdentity,
    evm_address: Optional[str],
    evm_private_key: Optional[str],
    chain_name: Optional[str],
    poll_interval: float,
    settlement_timeout: float,
    console: Optional[Console] = None,
    clock: WaitClock = WaitClock(),
) -> dict:
    """Resume settlement from a buyer run-log.

    Reusable by ``market credits settle`` and ``market credits buy --from``.
    The accepted mechanism decides whether the buyer creates an Alkahest
    escrow or approves an Arkhai payments mandate. Both paths submit to the
    seller, poll until terminal, and append any issued credentials to the
    same run-log.

    Returns the final settle-status body. Raises ``typer.Exit`` on fatal
    errors.
    """
    console = console or Console()
    signer = identity.signer
    from .common import (
        chain_by_name,
        make_run_publisher_principals_refresh,
        resolve_buyer_wallet,
        resolve_discovery_timeout,
        resolve_indexer_urls,
        resolve_registry_api_keys,
        resolve_registry_authorities,
    )

    deal = load_deal_context(
        run_id,
        signer=signer,
        refresh_publisher_principals=make_run_publisher_principals_refresh(
            run_id, signer=signer
        ),
    )
    stage = buyer_stage(deal.agreement)

    def _payment():
        if not deal.agreement or not deal.agreement_bytes:
            typer.secho(
                "Run-log is missing the accepted Agreement required for payments.",
                err=True,
                fg=typer.colors.RED,
            )
            raise typer.Exit(2)

        # A run with no recorded request sent nothing, and approves anew; one
        # whose records are malformed or in conflict sends nothing.
        request = require_settlement_request(deal)
        try:
            recorded = prepared_from_event(request)
        except RecordedApprovalMalformed as exc:
            raise typer.BadParameter(str(exc)) from exc
        log = open_run_log(run_id, signer=signer, profile_id=identity.profile_id)
        log.event("settle_resumed")
        registry_urls = resolve_indexer_urls()
        registry_authorities = resolve_registry_authorities(registry_urls)
        buy_config = BuyConfig.from_resolved_identity(
            identity=identity,
            registry_urls=registry_urls,
            registry_authorities=registry_authorities,
            discovery_timeout=resolve_discovery_timeout(),
            registry_api_keys=resolve_registry_api_keys(),
        )
        listing = {
            "listing_id": deal.listing_id,
            "publisher_id": deal.publisher_id,
            "publisher_principals": deal.publisher_principals.model_dump(mode="json"),
            "storefront_url": deal.seller_url,
            "source_registry_url": deal.source_registry_url,
            "source_registry_authority": deal.source_registry_authority,
        }
        resolve_seller_principals = make_publisher_trust_resolver(
            config=buy_config,
            listing=listing,
            on_update=lambda event, fields: log.event(event, **fields),
        )
        header = Table.grid(padding=(0, 2))
        header.add_column(style="bold")
        header.add_column()
        header.add_row("Run ID", run_id)
        header.add_row("Seller", deal.seller_url)
        header.add_row("Negotiation", deal.negotiation_id)
        header.add_row("Agreed amount (total)", str(deal.agreed_amount))
        console.print(Panel(header, title="market credits settle", border_style="cyan"))
        try:
            transaction, final = settle_api_credit_payment(
                seller_url=deal.seller_url,
                listing=listing,
                negotiation_id=deal.negotiation_id,
                buyer=identity,
                buy_config=buy_config,
                settlement_config=resolve_buyer_settlement_policy(
                    identity=identity
                ).config,
                payer_account=configured_payer_account(),
                agreement=deal.agreement,
                agreement_bytes=deal.agreement_bytes,
                settlement_selection=deal.settlement_selection,
                settlement_data=deal.settlement_data,
                poll_interval=poll_interval,
                total_timeout=settlement_timeout,
                on_event=lambda event, body: log.event(event, **body),
                recorded=recorded,
                clock=clock,
            )
        except PaymentsAuthorityMismatch as exc:
            # Nothing was sent: the recorded key is known only to the recorded
            # service, so the run waits for its configuration to name it again.
            error = f"Run {run_id}: {exc}"
            log.end("error", error=error)
            typer.secho(error, err=True, fg=typer.colors.RED)
            raise typer.Exit(2) from exc
        except Exception as exc:
            log.event("settlement_failed", error=str(exc))
            log.end("error", error=str(exc))
            typer.secho(
                f"Payment settlement failed: {exc}", err=True, fg=typer.colors.RED
            )
            raise typer.Exit(5) from exc
        credentials = final.get("tenant_credentials")
        if isinstance(credentials, dict) and credentials:
            log.event("credentials_delivered", credentials=credentials)
        log.end(
            final.get("status") or "unknown",
            settlement_ref=transaction,
            fulfillment_uid=final.get("fulfillment_uid"),
        )
        result = Table.grid(padding=(0, 2))
        result.add_column(style="bold")
        result.add_column()
        result.add_row("Status", str(final.get("status")))
        result.add_row("Settlement ref", transaction)
        if final.get("fulfillment_uid"):
            result.add_row("Fulfillment UID", str(final["fulfillment_uid"]))
        if final.get("reason"):
            result.add_row("Reason", str(final["reason"]))
        border = "green" if final.get("status") == "ready" else "red"
        console.print(Panel(result, title="Settlement complete", border_style=border))
        if isinstance(credentials, dict) and credentials:
            render_credentials(console, credentials)
        if final.get("status") != "ready":
            raise typer.Exit(7)
        return final


    def _alkahest():
        chain_cfg_name = (
            chain_name
            or _accepted_proposal_chain(deal)
            or _chain_name_from_run_log(run_id, signer=signer)
        )
        if not chain_cfg_name:
            typer.secho(
                "Could not determine the chain from the run-log or deal context. Pass --chain to specify which configured chain to settle on.",
                err=True,
                fg=typer.colors.RED,
            )
            raise typer.Exit(2)
        chain_cfg = chain_by_name(chain_cfg_name)
        if deal.accepted_escrow_proposal is None:
            typer.secho(
                "Run-log carries no seller-accepted escrow proposal. Re-run negotiation so the accepted proposal is captured — token settlement always settles the seller-confirmed shape.",
                err=True,
                fg=typer.colors.RED,
            )
            raise typer.Exit(2)
        resolved_evm_address, resolved_evm_private_key = resolve_buyer_wallet(
            override_addr=evm_address, override_pk=evm_private_key
        )
        if not resolved_evm_address or not resolved_evm_private_key:
            typer.secho(
                "Missing explicit EVM settlement credentials: wallet.address and wallet.private_key are required for Alkahest.",
                err=True,
                fg=typer.colors.RED,
            )
            raise typer.Exit(2)
        chain = SimpleNamespace(
            buyer_address=resolved_evm_address,
            buyer_private_key=resolved_evm_private_key,
            rpc_url=chain_cfg.rpc_url,
            chain_name=chain_cfg.name,
            alkahest_addr_config=chain_address_book(chain_cfg.name),
        )
        log = open_run_log(run_id, signer=signer, profile_id=identity.profile_id)
        log.event("settle_resumed")
        registry_urls = resolve_indexer_urls()
        registry_authorities = resolve_registry_authorities(registry_urls)
        resolve_seller_principals = make_publisher_trust_resolver(
            config=BuyConfig.from_resolved_identity(
                identity=identity,
                registry_urls=registry_urls,
                registry_authorities=registry_authorities,
                discovery_timeout=resolve_discovery_timeout(),
                registry_api_keys=resolve_registry_api_keys(),
            ),
            listing={
                "listing_id": deal.listing_id,
                "publisher_id": deal.publisher_id,
                "publisher_principals": deal.publisher_principals.model_dump(mode="json"),
                "storefront_url": deal.seller_url,
                "source_registry_url": deal.source_registry_url,
                "source_registry_authority": deal.source_registry_authority,
            },
            on_update=lambda event, fields: log.event(event, **fields),
        )
        resolved_uid = escrow_uid or deal.escrow_uid
        header = Table.grid(padding=(0, 2))
        header.add_column(style="bold")
        header.add_column()
        header.add_row("Run ID", run_id)
        header.add_row("Seller", deal.seller_url)
        header.add_row("Negotiation", deal.negotiation_id)
        header.add_row("Agreed amount (total)", str(deal.agreed_amount))
        if resolved_uid:
            header.add_row("Escrow UID", resolved_uid + " (skip create)")
        console.print(Panel(header, title="market credits settle", border_style="cyan"))
        if not resolved_uid:
            log.event(
                "escrow_create_start",
                terms={
                    "seller_url": deal.seller_url,
                    "listing_id": deal.listing_id,
                    "negotiation_id": deal.negotiation_id,
                    "agreed_amount": deal.agreed_amount,
                    "duration_seconds": 0,
                },
            )
            console.print("[dim]escrow.create[/dim]  approve + create on-chain…")
            try:
                escrow_terms_list = derive_accepted_escrow_terms(
                    accepted_proposal=deal.accepted_escrow_proposal,
                    listing_record=deal.listing_record,
                    agreed_amount=exact_agreed_amount(deal, project_billing=alkahest_billing_basis),
                    duration_seconds=0,
                    settlement_plan=deal.settlement_plan,
                    addr_config_path=chain.alkahest_addr_config,
                )
            except ValueError as exc:
                _refuse_without_release_condition(log, str(exc))
            create_escrow = make_create_escrow_fn(
                private_key=chain.buyer_private_key,
                rpc_url=chain.rpc_url,
                chain_name=chain.chain_name,
                addr_config_path=chain.alkahest_addr_config,
            )
            try:
                uids = create_escrow(escrow_terms_list)
            except Exception as exc:
                log.event("escrow_create_failed", error=str(exc))
                log.end("error", error=f"escrow_create: {exc}")
                typer.secho(
                    f"escrow.create failed on-chain: {exc}", err=True, fg=typer.colors.RED
                )
                raise typer.Exit(4) from exc
            if not uids:
                log.event("escrow_create_failed", error="no uid returned")
                log.end("error", error="escrow_create: no uid returned")
                typer.secho(
                    "escrow.create returned no uid — buyer terms list was empty.",
                    err=True,
                    fg=typer.colors.RED,
                )
                raise typer.Exit(4)
            resolved_uid = uids[0]
            log.event(
                "escrow_created", escrow_uid=resolved_uid, chain_name=chain.chain_name
            )
            console.print(f"[green]escrow created[/green]  {resolved_uid}")
        try:
            submit_body = submit_settlement_request(
                seller_url=deal.seller_url,
                escrow_uid=resolved_uid,
                payload={
                    "negotiation_id": deal.negotiation_id,
                    "buyer_evm_address": chain.buyer_address,
                    "chain_name": chain.chain_name,
                },
                principal=deal.buyer_principal,
                signer=signer,
                max_attempts=6,
                retryable=looks_like_propagation_lag,
                resolve_seller_principals=resolve_seller_principals,
            )
        except RuntimeError as exc:
            log.event("settle_submit_failed", error=str(exc))
            log.end("error", error=f"settle_submit: {exc}")
            typer.secho(f"/settle submit failed: {exc}", err=True, fg=typer.colors.RED)
            raise typer.Exit(5) from exc
        log.event("settle_submitted", body=submit_body)
        console.print(f"[dim]submitted[/dim]  initial body={submit_body}")

        def _on_poll(attempt: int, body: dict) -> None:
            log.event("settle_status", attempt=attempt, body=body)

        try:
            final = wait_for_settlement(
                seller_url=deal.seller_url,
                escrow_uid=resolved_uid,
                principal=deal.buyer_principal,
                signer=signer,
                poll_interval=poll_interval,
                total_timeout=settlement_timeout,
                on_poll=_on_poll,
                resolve_seller_principals=resolve_seller_principals,
            )
        except TimeoutError as exc:
            log.event("settle_terminal", status="timeout", error=str(exc))
            log.end("timeout", escrow_uid=resolved_uid, error=str(exc))
            typer.secho(
                f"settlement polling timed out: {exc}", err=True, fg=typer.colors.YELLOW
            )
            raise typer.Exit(6) from exc
        log.event("settle_terminal", body=final)
        credentials = final.get("tenant_credentials")
        if isinstance(credentials, dict) and credentials:
            log.event("credentials_delivered", credentials=credentials)
        log.end(
            final.get("status") or "unknown",
            escrow_uid=resolved_uid,
            fulfillment_uid=final.get("fulfillment_uid"),
        )
        result = Table.grid(padding=(0, 2))
        result.add_column(style="bold")
        result.add_column()
        result.add_row("Status", str(final.get("status")))
        result.add_row("Escrow UID", resolved_uid)
        if final.get("fulfillment_uid"):
            result.add_row("Fulfillment UID", str(final["fulfillment_uid"]))
        if final.get("reason"):
            result.add_row("Reason", str(final["reason"]))
        border = "green" if final.get("status") == "ready" else "yellow"
        console.print(Panel(result, title="Settlement complete", border_style=border))
        if isinstance(credentials, dict) and credentials:
            render_credentials(console, credentials)
        if final.get("status") != "ready":
            raise typer.Exit(7)
        return final


    return stage.resume(payment=_payment, alkahest=_alkahest)


def register(credits_app: typer.Typer) -> None:
    """Register `market credits settle`."""

    @credits_app.command("settle")
    def settle(
        run_id: str = typer.Option(
            ...,
            "--from",
            "--run",
            "-r",
            help="Buyer run-id from a prior `market credits negotiate` to resume from (see the buy-runs log directory).",
        ),
        escrow_uid: Optional[str] = typer.Option(
            None,
            "--escrow-uid",
            "-u",
            help="Skip escrow.create when the on-chain escrow already exists. If absent, the run-log is checked for an `escrow_created` event.",
        ),
        evm_address: Optional[str] = typer.Option(
            None,
            "--evm-address",
            help="EVM address required for the Alkahest settlement effect.",
        ),
        evm_private_key: Optional[str] = typer.Option(
            None,
            "--evm-private-key",
            help="EVM private key required only for Alkahest escrow creation.",
        ),
        chain_name: Optional[str] = typer.Option(
            None,
            "--chain",
            help="Override which configured [chains.<name>] entry to settle on. When omitted, reads chain_name from the accepted proposal or escrow_created event.",
        ),
        poll_interval: float = typer.Option(
            DEFAULT_SETTLEMENT_POLL_INTERVAL,
            "--poll-interval",
            help="Seconds between /settle/status polls.",
        ),
        settlement_timeout: float = typer.Option(
            DEFAULT_SETTLEMENT_TIMEOUT,
            "--settlement-timeout",
            help="Max seconds to wait for issuance before giving up.",
        ),
    ) -> None:
        """Resume a credit buy from the post-negotiation point.

        Reads the buyer run-log for `<run_id>`, creates the on-chain
        escrow if not already present, POSTs `/settle/{escrow_uid}` to
        the seller, and polls until terminal. The issued credentials
        land in the same run-log (``credentials_delivered``) — the
        seller returns the secret exactly once.

        Requires the run-log to contain an `agreed` negotiation outcome.
        """
        from .common import resolve_recovery_buyer_identity

        identity = resolve_recovery_buyer_identity(run_id)
        run_settle_from_log(
            run_id=run_id,
            escrow_uid=escrow_uid,
            identity=identity,
            evm_address=evm_address,
            evm_private_key=evm_private_key,
            chain_name=chain_name,
            poll_interval=poll_interval,
            settlement_timeout=settlement_timeout,
            clock=wait_clock(),
        )
