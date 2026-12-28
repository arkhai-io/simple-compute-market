"""`market-storefront escrow` — seller-side escrow lifecycle commands.

Three verbs:
  claim  — collect an escrow on-chain after fulfillment.
  refund — direct ERC-20 transfer from the provider wallet, used when
           a deal can't settle through the normal release path
           (e.g. provisioning failed post-claim, dispute).
  show   — read-only EVM inspection via the matching escrow codec.

Counterpart on the buyer side:
``market settlement alkahest escrow show|reclaim``. Reclaim is buyer-only;
claim/refund are seller-only; show is symmetric.
"""

from __future__ import annotations

import typer
from market_identity import Identity
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from storefront_client import StorefrontClientError, SyncStorefrontClient

from ..cli_common import resolve_storefront_url, seller_client

escrow_app = typer.Typer(no_args_is_help=True)


def _format_obligation_value(value: object) -> str:
    if isinstance(value, (bytes, bytearray)):
        return "0x" + bytes(value).hex()
    if isinstance(value, list):
        return "[" + ", ".join(_format_obligation_value(v) for v in value) + "]"
    return str(value)


def _get_obligation_field(obligation: object, field: str) -> object | None:
    if isinstance(obligation, dict):
        return obligation.get(field)
    return getattr(obligation, field, None)


def _render_obligation_data(body: Table, obligation: object) -> None:
    fields = [
        "arbiter",
        "demand",
        "token",
        "tokenId",
        "amount",
        "nativeAmount",
        "erc20Tokens",
        "erc20Amounts",
        "erc721Tokens",
        "erc721TokenIds",
        "erc1155Tokens",
        "erc1155TokenIds",
        "erc1155Amounts",
        "attestation",
        "attestationUid",
    ]
    rendered = False
    for field in fields:
        value = _get_obligation_field(obligation, field)
        if value is None:
            continue
        body.add_row(field, _format_obligation_value(value))
        rendered = True
    if not rendered:
        body.add_row("Data", str(obligation))


#: The seller commands claiming and refunding a deal, as their refusals name them.
CLAIM_COMMAND = "market-storefront escrow claim"
REFUND_COMMAND = "market-storefront escrow refund"


def _seller_client(agent_url: str, *, command: str) -> SyncStorefrontClient:
    return seller_client(agent_url, command=command)


def _submit_claim(
    agent_url: str,
    listing_id: str,
    escrow_uid: str,
    fulfillment_uid: str,
) -> dict:
    """POST /listings/claim; returns the storefront's response as a dict."""
    with _seller_client(agent_url, command=CLAIM_COMMAND) as client:
        try:
            resp = client.claim_listing(
                listing_id=listing_id,
                escrow_uid=escrow_uid,
                fulfillment_uid=fulfillment_uid,
            )
        except StorefrontClientError as exc:
            typer.secho(f"Storefront error: {exc}", err=True, fg=typer.colors.RED)
            raise typer.Exit(code=1) from exc
    return {
        "status": resp.status,
        "listing_id": resp.listing_id,
        "fulfillment_uid": resp.fulfillment_uid,
        "claim_tx": resp.claim_tx,
        **resp.extra,
    }


def _submit_refund(
    agent_url: str,
    listing_id: str,
    buyer_principal: Identity,
    buyer_address: str,
    amount: str | None,
    token: str | None,
) -> dict:
    """POST /listings/refund; returns the storefront's response as a dict."""
    with _seller_client(agent_url, command=REFUND_COMMAND) as client:
        try:
            resp = client.refund_listing(
                listing_id=listing_id,
                buyer_principal=buyer_principal,
                buyer_evm_address=buyer_address,
                amount=amount,
                token=token,
            )
        except StorefrontClientError as exc:
            typer.secho(f"Storefront error: {exc}", err=True, fg=typer.colors.RED)
            raise typer.Exit(code=1) from exc
    return {
        "status": resp.status,
        "listing_id": resp.listing_id,
        "refund_tx": resp.refund_tx,
        **resp.extra,
    }


@escrow_app.command("claim")
def claim_cmd(
    listing_id: str = typer.Argument(
        ..., help="Local listing ID on the provider storefront."
    ),
    escrow_uid: str = typer.Option(
        ..., "--escrow-uid", help="Exact accepted escrow obligation UID."
    ),
    fulfillment_uid: str = typer.Option(
        ..., "--fulfillment-uid", help="Exact seller fulfillment attestation UID."
    ),
    storefront_url: str | None = typer.Option(
        None,
        "--storefront-url",
        "-a",
        help="Provider storefront base URL (default: base_url from storefront.toml).",
    ),
) -> None:
    """Collect an escrow on-chain after fulfillment.

    Once the fulfillment attestation is on-chain, this asks the storefront's
    shared settlement runtime to bind it to the exact accepted obligation and
    collect idempotently. Useful when automatic servicing was interrupted by a
    storefront restart or RPC outage.
    """
    console = Console()
    base_url = resolve_storefront_url(storefront_url, default_port=8001)

    header = Table.grid(padding=(0, 2))
    header.add_column(style="bold")
    header.add_column()
    header.add_row("Storefront", base_url)
    header.add_row("Listing", listing_id)
    if fulfillment_uid:
        header.add_row("Fulfillment UID override", fulfillment_uid)
    console.print(
        Panel(header, title="market-storefront escrow claim", border_style="cyan")
    )

    try:
        resp = _submit_claim(base_url, listing_id, escrow_uid, fulfillment_uid)
    except typer.Exit:
        raise

    status = str(resp.get("status", "?"))
    if status != "claimed":
        typer.secho(
            f"Claim did not succeed: status={status} detail={resp}",
            err=True,
            fg=typer.colors.RED,
        )
        raise typer.Exit(7)

    result = Table.grid(padding=(0, 2))
    result.add_column(style="bold")
    result.add_column()
    result.add_row("Status", "claimed (listing closed)")
    result.add_row("Escrow UID", str(resp.get("escrow_uid", "-")))
    result.add_row("Escrow kind", str(resp.get("escrow_kind", "-")))
    result.add_row("Fulfillment UID", str(resp.get("fulfillment_uid", "-")))
    result.add_row("Collect result", str(resp.get("collect_result", "-")))
    console.print(Panel(result, title="Claim complete", border_style="green"))


@escrow_app.command("refund")
def refund_cmd(
    listing_id: str = typer.Argument(
        ..., help="Local listing ID on the provider storefront."
    ),
    buyer_address: str = typer.Option(
        ...,
        "--buyer",
        "-b",
        help="EVM mechanism address that receives the refund.",
    ),
    buyer_scheme: str = typer.Option(
        ..., "--buyer-scheme", help="Durable marketplace buyer identity scheme."
    ),
    buyer_identifier: str = typer.Option(
        ..., "--buyer-identifier", help="Durable marketplace buyer identifier."
    ),
    amount: str | None = typer.Option(
        None,
        "--amount",
        "-n",
        help="Refund amount in base units (decimal-digit string; uint256-safe). "
        "Defaults to the listing's accepted_escrows[0] primary rate x "
        "agreed_duration_seconds // 3600.",
    ),
    token: str | None = typer.Option(
        None,
        "--token",
        help="Override the refund token (0x contract address). Defaults to the "
        "token on the listing's accepted_escrows[0].",
    ),
    storefront_url: str | None = typer.Option(
        None,
        "--storefront-url",
        "-a",
        help="Provider storefront base URL (default: base_url from storefront.toml).",
    ),
) -> None:
    """Refund a deal via direct ERC-20 transfer from the provider wallet.

    Bypasses the escrow contract: the provider pays the buyer out of
    their own balance. Use when provisioning failed post-claim, or the
    deal otherwise can't settle through the normal escrow release path.
    """
    console = Console()
    base_url = resolve_storefront_url(storefront_url, default_port=8001)
    buyer_principal = Identity.model_validate(
        {"scheme": buyer_scheme, "identifier": buyer_identifier}
    )

    header = Table.grid(padding=(0, 2))
    header.add_column(style="bold")
    header.add_column()
    header.add_row("Storefront", base_url)
    header.add_row("Listing", listing_id)
    header.add_row("Buyer", buyer_address or "[dim]from listing record[/dim]")
    if amount:
        header.add_row("Amount", f"{amount} {token or '(listing default)'}")
    else:
        header.add_row("Amount", "[dim]default from listing[/dim]")
    console.print(
        Panel(header, title="market-storefront escrow refund", border_style="yellow")
    )

    try:
        resp = _submit_refund(
            base_url,
            listing_id,
            buyer_principal,
            buyer_address,
            amount,
            token,
        )
    except typer.Exit:
        raise

    status = str(resp.get("status", "?"))
    if status != "refunded":
        typer.secho(
            f"Refund did not succeed: status={status} detail={resp}",
            err=True,
            fg=typer.colors.RED,
        )
        raise typer.Exit(6)

    result = Table.grid(padding=(0, 2))
    result.add_column(style="bold")
    result.add_column()
    result.add_row("Status", "refunded")
    result.add_row("Tx hash", str(resp.get("tx_hash", "-")))
    result.add_row("From", str(resp.get("from_address", "-")))
    result.add_row("To", str(resp.get("to_address", "-")))
    from market_alkahest.token import render_token

    result.add_row("Token", render_token(resp.get("token")))
    result.add_row("Amount (raw)", str(resp.get("amount_raw", "-")))
    result.add_row("Block", str(resp.get("block_number", "-")))
    console.print(Panel(result, title="Refund complete", border_style="green"))


@escrow_app.command("show")
def show_cmd(
    escrow_uid: str = typer.Option(
        ...,
        "--escrow-uid",
        "-u",
        help="0x-prefixed escrow UID to inspect.",
    ),
    chain_name: str = typer.Option(
        None,
        "--chain",
        help="Chain name (matching a [chains.<name>] table). Required when "
        "more than one chain is configured; defaults to the only chain "
        "otherwise.",
    ),
    escrow_address: str | None = typer.Option(
        None,
        "--escrow-address",
        help="Escrow obligation contract address. When omitted, the command "
        "tries registered codecs on the selected chain.",
    ),
) -> None:
    """Read an escrow attestation from chain state.

    Symmetric with ``market settlement alkahest escrow show`` on the buyer
    side. The chain is selected by ``--chain`` (or implicitly when only one is
    configured); the EAS contract address comes from that chain's Alkahest
    address config.
    """
    import asyncio

    from alkahest_py import AlkahestClient
    from market_alkahest.alkahest import (
        get_alkahest_network,
        get_escrow_obligation_with_codec,
        prewarm_alkahest_address_config_cache,
        resolve_alkahest_address_config,
    )

    # Imported when the command runs, after the root `--config` option: the
    # storefront's settings resolve when its config module is first imported.
    from ..utils.config import CHAINS, chain_address_book, get_evm_wallet_private_key

    if not CHAINS:
        typer.secho(
            "No [chains.<name>] tables configured in storefront.toml.",
            err=True,
            fg=typer.colors.RED,
        )
        raise typer.Exit(2)

    if chain_name is None:
        if len(CHAINS) == 1:
            chain_name = next(iter(CHAINS))
        else:
            typer.secho(
                f"Multiple chains configured ({sorted(CHAINS)}); pass --chain to pick one.",
                err=True,
                fg=typer.colors.RED,
            )
            raise typer.Exit(2)

    chain = CHAINS.get(chain_name)
    if chain is None:
        typer.secho(
            f"Chain {chain_name!r} not configured. Available: {sorted(CHAINS)}",
            err=True,
            fg=typer.colors.RED,
        )
        raise typer.Exit(2)

    private_key = get_evm_wallet_private_key()
    if not private_key:
        typer.secho(
            "Missing wallet.private_key — Alkahest inspection requires an "
            "explicit EVM mechanism credential.",
            err=True,
            fg=typer.colors.RED,
        )
        raise typer.Exit(2)

    try:
        address_book = chain_address_book(chain.name)
        prewarm_alkahest_address_config_cache(address_book)
        address_config = resolve_alkahest_address_config(
            get_alkahest_network(chain.name),
            config_path=address_book,
        )
    except Exception as exc:
        typer.secho(str(exc), err=True, fg=typer.colors.RED)
        raise typer.Exit(2) from exc

    client = AlkahestClient(
        private_key=private_key,
        rpc_url=chain.rpc_url,
        address_config=address_config,
    )

    try:
        codec, decoded = asyncio.run(
            get_escrow_obligation_with_codec(
                client,
                escrow_uid,
                chain_name=chain.name,
                config_path=address_book,
                escrow_address=escrow_address,
            )
        )
    except Exception as exc:
        typer.secho(
            f"alkahest get_obligation failed: {exc}",
            err=True,
            fg=typer.colors.RED,
        )
        raise typer.Exit(4) from exc

    att = decoded["attestation"]
    obligation = decoded["data"]
    is_revoked = bool(att.revocation_time)

    console = Console()
    head = Table.grid(padding=(0, 2))
    head.add_column(style="bold")
    head.add_column()
    head.add_row("Escrow UID", att.uid)
    head.add_row("Escrow kind", codec.kind)
    head.add_row("Schema", att.schema)
    head.add_row("Attester", att.attester)
    head.add_row("Recipient", att.recipient)
    head.add_row("Created at (unix)", str(att.time))
    head.add_row("Expiration (unix)", str(att.expiration_time) or "(no expiry)")
    head.add_row("Revoked at (unix)", str(att.revocation_time) or "(not revoked)")
    head.add_row("Ref UID", att.ref_uid)
    head.add_row("Revocable", "yes" if att.revocable else "no")
    border = "red" if is_revoked else "green"
    console.print(Panel(head, title="Escrow attestation", border_style=border))

    body = Table.grid(padding=(0, 2))
    body.add_column(style="bold")
    body.add_column()
    _render_obligation_data(body, obligation)
    console.print(Panel(body, title="Escrow obligation data", border_style="cyan"))
