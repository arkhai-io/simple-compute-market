"""VM-owned settlement entries and immutable accepted-work recovery."""

from __future__ import annotations

import base64
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import typer
from arkhai_vms import normalize_vm_provision_terms
from core_buyer import BuyConfig
from core_buyer.deal_helpers import exact_agreed_amount, require_settlement_request
from core_buyer.negotiation_client import display_to_base_units
from core_buyer.orchestration import (
    AgreedTerms as CoreAgreedTerms,
    make_escrow_settle_hook,
    submit_settlement_request,
    wait_for_settlement,
)
from market_alkahest.plans import require_escrow_terms_fund_plan
from market_alkahest.settlement_config import alkahest_billing_basis
from market_alkahest import alkahest_address_book
from market_alkahest.proposals import (
    ReleaseConditionError,
    derive_accepted_escrow_terms,
    validate_selected_escrow_plan,
)
from market_alkahest.release_authorization import release_conditions_record
from market_alkahest.schemas import (
    accepted_recipient_address,
    accepted_token_address,
)
from market_arkhai_payments import (
    PaymentSettlementData, PaymentsAuthorityMismatch, PreparedApproval,
    RecordedApprovalMalformed, prepared_from_event,
)
from market_alkahest.token import TokenResolutionError, resolve_token
from market_deal_lifecycle_buyer import WaitClock
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .evidence import evidence_store
from .lifecycle import buyer_lifecycle, run_sync
from . import common
from .arkhai_payments import (
    AgreedTerms,
    make_payment_settle_hook,
    payer_selection,
    payment_buyer,
    settle_payment,
    sync_sleep,
)
from .deal_helpers import ChainSettings, resolve_chain_settings
from .escrow_client import (
    accepted_proposal_recipient,
    looks_like_propagation_lag,
    make_alkahest_settlement_payload_fn,
    make_buyer_payment_escrow_terms_fn,
    make_create_escrow_fn,
)
from .run_log import read_run


@dataclass(frozen=True)
class BuyerStageContext:
    config: BuyConfig
    provision: Any
    resolve_policy: Callable[[], Any]
    poll_interval: float
    timeout: float
    sleep: Callable[[float], None]
    confirm: Callable | None = None
    buyer_evm_address: str = ""
    build_escrow_terms: Callable | None = None
    create_escrow: Callable | None = None
    #: The command's wait clock, pacing a payment's commit and settlement wait
    #: and timing the Alkahest settlement wait, which pauses on ``sleep``; the
    #: buy command gives ``sleep`` as this clock's, made synchronous.
    clock: WaitClock = WaitClock()


@dataclass(frozen=True)
class BuyerResumeContext:
    run_id: str
    deal: Any
    log: Any
    signer: Any
    resolve_seller_principals: Callable
    resolve_policy: Callable[[], Any]
    #: The Alkahest address book the buyer names for a chain, by chain name.
    resolve_address_book: Callable[[str], str | None]
    poll_interval: float
    timeout: float
    console: Console
    #: The command's wait clock, pacing the resumed commit and settlement wait.
    clock: WaitClock = WaitClock()


@dataclass(frozen=True)
class AlkahestBuyerStage:
    """Bind accepted escrow artifacts and EVM effects to the Alkahest helper."""

    def validate_acceptance(self, outcome):
        if outcome.accepted_escrow_proposal is None:
            raise RuntimeError("seller omitted accepted_escrow_proposal for Alkahest")
        if outcome.settlement_selection is not None and outcome.settlement_plan is None:
            raise RuntimeError("seller omitted settlement_plan for Alkahest")

    def readiness_resources(self):
        chains = common.buyer_chains()
        address, _private_key = common.resolve_buyer_wallet()
        resources = {"chains": chains, "wallet": {"address": address}}
        if len(chains) == 1:
            resources["default_chain"] = next(iter(chains))
        return resources

    def prepare_selection(self, selected):
        return selected

    def plan_validator(self, listing, selected):
        """Check the seller's plan funds the escrow the selection names.

        The seller materializes the selected entry into a concrete escrow
        obligation, so its parameters are the escrow's, not the option's, and
        its release condition is the one the listing authorizes on its chain.
        """
        entry = self.accepted_entry(selected)
        # The demand is compared as the arbiter's codec encodes it, resolved
        # from the arbiter's address through the configured chain's address
        # book, or the SDK's deployment addresses for a public chain that names
        # none. The local development chain has no SDK addresses, so there an
        # unconfigured chain leaves the condition unreadable and the plan refused.
        addr_config_path = common.chain_address_book(str(entry.get("chain_name") or ""))

        def validate(plan):
            try:
                validate_selected_escrow_plan(
                    plan,
                    listing=dict(listing),
                    entry=entry,
                    addr_config_path=addr_config_path,
                )
            except ValueError as exc:
                raise RuntimeError(str(exc)) from exc

        return validate

    def accepted_entry(self, selected):
        value = selected.option.settlement_params.get("accepted_escrow")
        if not isinstance(value, Mapping):
            raise ValueError("selected Alkahest option has no accepted escrow payload")
        return dict(value)

    def listing_record(self, listing):
        """The listing's advertised release conditions, which a resumed run derives from."""
        return release_conditions_record(listing)

    def negotiation_prices(
        self, selected, *, policy, initial_price, max_price,
        initial_explicit, max_explicit,
    ):
        entry = self.accepted_entry(selected)
        if not policy.compatible(entry):
            raise ValueError("selected Alkahest option is incompatible with buyer policy")
        name = entry.get("chain_name")
        if not isinstance(name, str) or not name:
            raise ValueError("selected Alkahest option has no chain identity")
        chain = common.chain_by_name(name)
        address, private_key = common.resolve_buyer_wallet()
        if not address or not private_key:
            raise ValueError("selected Alkahest settlement requires [Wallet] credentials")
        if initial_explicit or max_explicit:
            try:
                decimals = resolve_token(
                    accepted_token_address(entry), rpc_url=chain.rpc_url,
                    chain_id=chain.chain_id,
                ).decimals
            except (TokenResolutionError, RuntimeError) as exc:
                raise ValueError("could not resolve selected Alkahest token decimals") from exc
            if initial_explicit and initial_price is not None:
                initial_price = display_to_base_units(
                    initial_price, decimals, field="--initial-price"
                )
            if max_explicit and max_price is not None:
                max_price = display_to_base_units(
                    max_price, decimals, field="--max-price"
                )
        return initial_price, max_price

    def proposal(self, match, selected):
        return selected.selection

    def enrich_deal(self, deal):
        if deal.accepted_escrow_proposal is not None:
            recipient = accepted_recipient_address(deal.accepted_escrow_proposal)
            if recipient:
                deal.seller_wallet_address = recipient
            token = accepted_token_address(deal.accepted_escrow_proposal)
            if token:
                deal.token_contract = token

    def settle(self, context, negotiation, on_event):
        self.validate_acceptance(negotiation.outcome)
        build_terms = context.build_escrow_terms
        create = context.create_escrow
        address = context.buyer_evm_address
        if build_terms is None or create is None:
            proposal = negotiation.outcome.accepted_escrow_proposal
            chain = common.chain_by_name(proposal.chain_name)
            address, private_key = common.resolve_buyer_wallet()
            if not address or not private_key:
                raise ValueError("selected Alkahest settlement requires [Wallet] credentials")
            # Escrow terms and the escrow itself read this chain's own book.
            path = alkahest_address_book(
                context.resolve_policy().config.mechanism_config("alkahest"), chain.name
            )
            build_terms = build_terms or make_buyer_payment_escrow_terms_fn(
                chain_name=chain.name, addr_config_path=path,
            )
            create = create or make_create_escrow_fn(
                private_key=private_key, rpc_url=chain.rpc_url,
                chain_name=chain.name, addr_config_path=path,
            )
        confirm = None
        if context.confirm is not None:
            def confirm(terms: CoreAgreedTerms, match):
                return context.confirm(AgreedTerms(
                    terms.seller_url, terms.seller_wallet_address,
                    terms.negotiation_id, terms.listing_id, terms.agreed_amount,
                    context.provision.duration_seconds,
                ), match)
        hook = make_escrow_settle_hook(
            config=context.config,
            unit_count=float(context.provision.duration_seconds) / 3600.0,
            duration_seconds=context.provision.duration_seconds,
            build_escrow_terms=build_terms,
            check_escrows_fund_plan=require_escrow_terms_fund_plan,
            create_escrow=create,
            settlement_recipient=accepted_proposal_recipient,
            build_settlement_payload=make_alkahest_settlement_payload_fn(
                buyer_evm_address=address,
            ),
            settlement_submit_max_attempts=6,
            settlement_submit_retryable=looks_like_propagation_lag,
            confirm_settlement=confirm,
            settlement_poll_interval=context.poll_interval,
            settlement_total_timeout=context.timeout, sleep=context.sleep,
            monotonic=context.clock.monotonic,
        )
        def record(stage, payload):
            if stage == "escrow_created":
                evidence_store().remember_commitment(negotiation.outcome.negotiation_id, payload["escrow_uid"])
            on_event(stage, payload)
        return hook(negotiation, record)

    def resume(self, context):
        return _resume_alkahest(context)

    def lifecycle(self, context):
        return _buyer_lifecycle(context)


@dataclass(frozen=True)
class PaymentsBuyerStage:
    """Bind mandate validation and owner-scoped payment approval."""

    def validate_acceptance(self, outcome):
        if outcome.settlement_data is None:
            raise RuntimeError("seller did not supply payment settlement data")
        PaymentSettlementData.parse(outcome.settlement_data)

    def readiness_resources(self):
        return {}

    def prepare_selection(self, selected):
        return payer_selection(selected)

    def accepted_entry(self, selected):
        return None

    def negotiation_prices(self, selected, *, initial_price, max_price, **_):
        return initial_price, max_price

    def plan_validator(self, listing, selected):
        # A payment selection's accepted state is its Agreement, not a plan.
        return None

    def listing_record(self, listing):
        # A payment derives from its mandate, which acceptance records.
        return {}

    def proposal(self, match, selected):
        return selected.selection

    def enrich_deal(self, deal):
        pass

    def settle(self, context, negotiation, on_event):
        self.validate_acceptance(negotiation.outcome)
        return make_payment_settle_hook(
            config=context.config, policy=context.resolve_policy(),
            timeout=context.timeout, interval=context.poll_interval,
            confirm_settlement=context.confirm, clock=context.clock,
        )(negotiation, on_event)

    def lifecycle(self, context):
        try:
            approval = payment_buyer(context.resolve_policy())
        except ValueError:
            # A removed payment configuration removes financial capability,
            # not the committed buyer's receipt-only surrender capability.
            approval = None
        return _buyer_lifecycle(context, payment=True, approval=approval)

    def resume(self, context):
        deal, log = context.deal, context.log
        if deal.agreement_bytes is None or deal.settlement_data is None:
            raise ValueError("run has no accepted Agreement and payment mandate")
        recorded = recorded_approval(deal)
        try:
            final = settle_payment(
                buyer=payment_buyer(context.resolve_policy()),
                agreement_bytes=deal.agreement_bytes, settlement_data=deal.settlement_data,
                seller_url=deal.seller_url, principal=deal.buyer_principal,
                signer=context.signer,
                resolve_seller_principals=context.resolve_seller_principals,
                negotiation_id=deal.negotiation_id, timeout=context.timeout,
                interval=context.poll_interval,
                on_event=lambda stage, body: log.event(stage, **body),
                clock=context.clock, recorded=recorded,
            )
        except PaymentsAuthorityMismatch as exc:
            # Nothing was sent: the recorded key is known only to the recorded
            # service, so the run waits for its configuration to name it again.
            error = f"Run {context.run_id}: {exc}"
            log.end("error", error=error)
            typer.secho(error, err=True, fg=typer.colors.RED)
            raise typer.Exit(2) from exc
        except TimeoutError as exc:
            # A wait that runs out ends the resumed run ``timeout``, as a fresh
            # buy's does; the run stays resumable from its log.
            final = {"status": "timeout", "reason": str(exc)}
        log.end(final.get("status") or "unknown", escrow_uid=deal.negotiation_id)
        context.console.print(Panel(str(final), title="Settlement complete"))
        if final.get("status") != "ready":
            raise typer.Exit(7)
        return final


def recorded_approval(deal) -> PreparedApproval | None:
    """The approval request the run recorded before first sending it, if any.

    A run with none sent nothing, and approves anew. A run whose records are
    malformed or in conflict is refused: a send of any request could start a
    second operation.
    """
    request = require_settlement_request(deal)
    try:
        return prepared_from_event(request)
    except RecordedApprovalMalformed as exc:
        raise typer.BadParameter(str(exc)) from exc


def _buyer_lifecycle(context, *, payment=False, approval=None):
    deal = context.deal
    if not deal.agreement_bytes:
        raise ValueError("delivery lifecycle requires retained accepted Agreement bytes")
    if payment:
        data = PaymentSettlementData.parse(deal.settlement_data)
        retained = evidence_store()
        # Approval records a verified commitment before the peer handoff; an
        # accepted but unfunded negotiation is not a delivery-stage command.
        record = run_sync(lambda: retained.read(deal.negotiation_id))
        if not any(item.commitment_ref == data.transaction_id and not item.superseded for item in record.commitments):
            raise ValueError("delivery lifecycle requires a retained verified payment commitment")
    return buyer_lifecycle(
        agreement_bytes=base64.b64decode(deal.agreement_bytes, validate=True),
        settlement_data=deal.settlement_data, seller_url=deal.seller_url,
        signer=context.signer, publishers=context.resolve_seller_principals(),
        commitment_ref=deal.settlement_ref or deal.escrow_uid,
        approval=approval, timeout=context.timeout,
    )


def _chain_name_from_run_log(run_id: str, *, signer) -> str | None:
    """Look up the explicit EVM mechanism chain recorded for a run."""
    for ev in read_run(run_id, signer=signer):
        if ev.get("event") == "escrow_created":
            chain_name = ev.get("chain_name")
            if isinstance(chain_name, str) and chain_name:
                return chain_name
            terms = ev.get("terms") or {}
            chain_name = terms.get("chain_name")
            if isinstance(chain_name, str) and chain_name:
                return chain_name
        if ev.get("event") == "run_started":
            chain_name = ev.get("chain_name")
            if isinstance(chain_name, str) and chain_name:
                return chain_name
    return None


def _first_listing_chain(deal) -> str | None:
    """Fallback: pick the chain from the deal's listing accepted_escrows."""
    listing = getattr(deal, "listing", None)
    if isinstance(listing, dict):
        for entry in listing.get("accepted_escrows") or []:
            if isinstance(entry, dict):
                cn = entry.get("chain_name")
                if isinstance(cn, str) and cn:
                    return cn
    return None


def _accepted_proposal_chain(deal) -> str | None:
    proposal = getattr(deal, "accepted_escrow_proposal", None)
    if isinstance(proposal, dict):
        chain = proposal.get("chain_name")
        if isinstance(chain, str) and chain:
            return chain
    return None


def _accepted_provision_inputs(deal) -> tuple[str | None, int]:
    """Recover immutable provision inputs, reserving config for legacy absence."""
    raw = deal.accepted_provision_terms
    if raw is None:
        if deal.settlement_selection is not None or deal.settlement_plan is not None:
            raise typer.BadParameter(
                "accepted settlement state omitted accepted_provision_terms; current configuration will not reinterpret this run"
            )
        return (None, int(deal.duration_seconds))
    try:
        accepted = normalize_vm_provision_terms(raw)
    except (TypeError, ValueError) as exc:
        raise typer.BadParameter(
            "run-log has malformed accepted VM provision terms"
        ) from exc
    ssh_public_key = accepted.ssh_public_key.strip()
    if not ssh_public_key:
        raise typer.BadParameter(
            "accepted VM provision terms have no SSH public key; current configuration will not reinterpret this run"
        )
    return (ssh_public_key, accepted.duration_seconds)


def _refuse_without_release_condition(log: Any, reason: str) -> None:
    """End a resumed settlement whose escrow the buyer cannot derive and check.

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


def derive_resumed_escrow_terms(
    deal,
    log: Any,
    *,
    duration_seconds: int,
    addr_config_path: str | None,
    refuse: Callable[[Any, str], None] = _refuse_without_release_condition,
) -> list:
    """The escrow a resumed run funds: derived from its record, held to the seller's plan.

    Derived from the accepted proposal and the release conditions the run
    recorded at acceptance, and checked against the seller's recorded plan.
    ``refuse`` stops the command, naming why, when the run recorded no accepted
    proposal, was accepted before release conditions were recorded, or derives
    terms the plan does not commit to; it must not return.
    """
    if deal.accepted_escrow_proposal is None:
        refuse(log, "the run-log records no accepted escrow proposal")
    try:
        return derive_accepted_escrow_terms(
            accepted_proposal=deal.accepted_escrow_proposal,
            listing_record=deal.listing_record,
            agreed_amount=exact_agreed_amount(deal, project_billing=alkahest_billing_basis),
            duration_seconds=int(duration_seconds),
            settlement_plan=deal.settlement_plan,
            addr_config_path=addr_config_path,
        )
    except (ReleaseConditionError, ValueError) as exc:
        refuse(log, str(exc))
        raise


def _resume_alkahest(context: BuyerResumeContext) -> dict:
    run_id, deal, log, signer = context.run_id, context.deal, context.log, context.signer
    resolve_seller_principals = context.resolve_seller_principals
    poll_interval, settlement_timeout = context.poll_interval, context.timeout
    console = context.console
    if not deal.escrow_uid and deal.accepted_escrow_proposal is None:
        raise typer.BadParameter("accepted Alkahest work has no escrow artifacts; recovery will not synthesize them")
    accepted_ssh_public_key, effective_duration = _accepted_provision_inputs(deal)
    effective_token = deal.token_contract
    effective_token_decimals: int | None = (
        int(deal.token_decimals) if deal.token_decimals is not None else None
    )
    chain_cfg_name = (
        _accepted_proposal_chain(deal)
        or _chain_name_from_run_log(run_id, signer=signer)
        or _first_listing_chain(deal)
    )
    if not chain_cfg_name:
        typer.secho(
            "Could not derive the selected EVM chain from accepted state.",
            err=True,
            fg=typer.colors.RED,
        )
        raise typer.Exit(2)
    chain_cfg = common.chain_by_name(chain_cfg_name)
    address_book = context.resolve_address_book(chain_cfg.name)
    chain: SimpleNamespace | ChainSettings
    if deal.accepted_escrow_proposal is not None:
        resolved_buyer_address, resolved_buyer_private_key = common.resolve_buyer_wallet()
        missing: list[str] = []
        if not resolved_buyer_address:
            missing.append("wallet.address")
        if not resolved_buyer_private_key:
            missing.append("wallet.private_key")
        if missing:
            typer.secho(
                "Missing required EVM config: " + ", ".join(missing),
                err=True,
                fg=typer.colors.RED,
            )
            raise typer.Exit(2)
        chain = SimpleNamespace(
            buyer_address=resolved_buyer_address,
            buyer_private_key=resolved_buyer_private_key,
            rpc_url=chain_cfg.rpc_url,
            chain_name=chain_cfg.name,
            alkahest_addr_config=address_book,
            token_contract=effective_token or "",
            token_decimals=effective_token_decimals,
        )
    else:
        chain = resolve_chain_settings(
            buyer_address=None,
            buyer_private_key=None,
            ssh_public_key=accepted_ssh_public_key,
            chain=chain_cfg,
            token_contract=effective_token,
            token_decimals=effective_token_decimals,
        )
        chain.alkahest_addr_config = address_book
    resolved_uid = deal.escrow_uid
    header = Table.grid(padding=(0, 2))
    header.add_column(style="bold")
    header.add_column()
    header.add_row("Run ID", run_id)
    header.add_row("Seller", deal.seller_url)
    header.add_row("Negotiation", deal.negotiation_id)
    header.add_row("Agreed price (total)", str(
        exact_agreed_amount(deal, project_billing=alkahest_billing_basis)
    ))
    header.add_row("Duration (seconds)", str(effective_duration))
    if chain.token_contract:
        header.add_row(
            "Token", f"{chain.token_contract} (decimals={chain.token_decimals})"
        )
    if resolved_uid:
        header.add_row("Escrow UID", resolved_uid + " (skip create)")
    console.print(Panel(header, title="market settle", border_style="cyan"))
    if not resolved_uid:
        seller_wallet = deal.seller_wallet_address
        if not seller_wallet and deal.accepted_escrow_proposal is None:
            error = "Run-log does not contain a seller recipient. Re-run negotiation so the accepted escrow proposal is captured."
            log.event("escrow_recipient_missing", error=error)
            log.end("error", error=error)
            typer.secho(error, err=True, fg=typer.colors.RED)
            raise typer.Exit(3)
        terms = AgreedTerms(
            seller_url=deal.seller_url,
            seller_wallet_address=seller_wallet or "",
            negotiation_id=deal.negotiation_id,
            listing_id=deal.listing_id,
            agreed_amount=deal.agreed_amount,
            duration_seconds=effective_duration,
        )
        log.event("escrow_create_start", terms=terms.__dict__)
        console.print("[dim]escrow.create[/dim]  approve + create on-chain…")
        escrow_terms_list = derive_resumed_escrow_terms(
            deal,
            log,
            duration_seconds=effective_duration,
            addr_config_path=chain.alkahest_addr_config,
        )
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
        evidence_store().remember_commitment(deal.negotiation_id, resolved_uid)
        log.event("escrow_created", escrow_uid=resolved_uid)
        console.print(f"[green]escrow created[/green]  {resolved_uid}")
    try:
        submit_body = submit_settlement_request(
            seller_url=deal.seller_url,
            escrow_uid=resolved_uid,
            payload={
                "negotiation_id": deal.negotiation_id,
                "buyer_evm_address": chain.buyer_address,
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
            resolve_seller_principals=resolve_seller_principals,
            poll_interval=poll_interval,
            total_timeout=settlement_timeout,
            on_poll=_on_poll,
            sleep=sync_sleep(context.clock),
            monotonic=context.clock.monotonic,
        )
    except TimeoutError as exc:
        log.event("settle_terminal", status="timeout", error=str(exc))
        log.end("timeout", escrow_uid=resolved_uid, error=str(exc))
        typer.secho(
            f"settlement polling timed out: {exc}", err=True, fg=typer.colors.YELLOW
        )
        raise typer.Exit(6) from exc
    log.event("settle_terminal", body=final)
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
    if final.get("connection_details"):
        result.add_row("Connection", str(final["connection_details"]))
    if final.get("reason"):
        result.add_row("Reason", str(final["reason"]))
    border = "green" if final.get("status") == "ready" else "yellow"
    console.print(Panel(result, title="Settlement complete", border_style=border))
    if final.get("status") != "ready":
        raise typer.Exit(7)
    return final
