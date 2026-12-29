"""API-credits storefront admin CLI — `apicredits-storefront` console script.

Subcommands:
    serve      Run the storefront HTTP server in-process.
    publish    Create + publish a listing backed by a quota resource, through
               the running storefront.
    listings   List the running storefront's local listings.
    check-payments
               Read one account's balance from the payments service with the
               storefront's own configuration, credential and trust.
    check-mediation
               Check a dispute authority's access with the storefront's own
               credential and trust, and the rule system its options name.

``publish`` and ``listings`` are clients of a running storefront: a listing
created with no storefront serving it is one no buyer can negotiate, so neither
command builds the storefront's services or opens its database. Neither do the
checks: ``check-payments`` contacts only the payments service, and
``check-mediation`` only the authority and, where the storefront has no entry of
its own for it, the registries.
"""

from __future__ import annotations

import dataclasses
import json
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import httpx
import typer
from market_alkahest.alkahest import get_erc20_escrow_obligation_default
from market_arkhai_mediation.access_check import check_configured_mediation_access
from market_arkhai_payments import check_configured_payments_access
from market_deal_lifecycle.configuration import (
    DisputeConfig,
    DisputeCredential,
    DisputeEntry,
    dispute_config,
)
from market_deal_lifecycle.terms import DisputeAuthority
from market_identity import Signer, TrustedIdentitySet
from market_storefront_kit.dispute_configuration import offered_entry
from storefront_client import StorefrontClientError, SyncStorefrontClient

from apicredits_storefront.listing_publication import SyncApiCreditListingClient

app = typer.Typer(no_args_is_help=True)

_STOREFRONT_URL_HELP = (
    "The running storefront's origin; the configured base_url, else "
    "http://localhost:<port>, when omitted."
)


def _open_storefront(url: str, signer: Signer | None) -> SyncStorefrontClient:
    """The typed client the listing commands reach the storefront through,
    signing as the storefront's own principal when ``signer`` is given."""
    if signer is None:
        return SyncStorefrontClient(url)
    return SyncStorefrontClient(
        url,
        signer=signer,
        caller_role="seller",
        expected_publishers=TrustedIdentitySet(identities=(signer.identity,)),
    )


def _storefront_url(explicit: str | None) -> str:
    # Imported when a command runs, after the root `--config` option: the
    # storefront's settings resolve when its config module is first imported.
    from apicredits_storefront.utils.config import BASE_URL_OVERRIDE, settings

    return explicit or BASE_URL_OVERRIDE or f"http://localhost:{settings.port}"


def _refused(url: str, exc: Exception) -> typer.Exit:
    """Report a refusal or an unreachable storefront, naming where it was sent."""
    if isinstance(exc, httpx.HTTPError):
        typer.echo(
            f"no storefront answered at {url} ({type(exc).__name__})", err=True
        )
    else:
        typer.echo(f"the storefront at {url} refused: {exc}", err=True)
    return typer.Exit(code=1)


def version_callback(value: bool) -> None:
    if value:
        try:
            __version__ = version("arkhai-apicredits-storefront")
        except PackageNotFoundError:
            __version__ = "unknown (not installed)"
        typer.echo(f"apicredits-storefront version {__version__}")
        raise typer.Exit()


def _config_path_callback(value: str | None) -> str | None:
    if value:
        from market_config.config_loader import set_user_config_path

        set_user_config_path(Path(value))
    return value


@app.callback()
def main(
    version_flag: bool = typer.Option(
        None,
        "--version",
        "-v",
        callback=version_callback,
        is_eager=True,
        help="Show version and exit.",
    ),
    config_file: str | None = typer.Option(
        None,
        "--config",
        callback=_config_path_callback,
        is_eager=True,
        help="Path to an explicit storefront.toml.",
    ),
) -> None:
    """apicredits-storefront — seller-side admin CLI for the API-credits domain."""


@app.command("serve")
def serve_cmd(
    host: str = typer.Option("0.0.0.0", "--host", help="Bind interface."),
    port: int | None = typer.Option(None, "--port", help="Override port from config."),
) -> None:
    """Run the storefront HTTP server (uvicorn, foreground)."""
    from apicredits_storefront.server import run_serve

    run_serve(host=host, port=port)


@app.command("publish")
def publish_cmd(
    resource_id: str = typer.Option(
        ...,
        "--resource-id",
        help="Quota resource in the credits service's ledger the listing derives from.",
    ),
    service_name: str = typer.Option(..., "--service-name"),
    price_per_token: str | None = typer.Option(
        None,
        "--price-per-token",
        help=(
            "Optional Alkahest rate in base units per token; omit to publish "
            "configured settlement clauses only."
        ),
    ),
    token: str | None = typer.Option(
        None,
        "--token",
        help="Alkahest payment token contract address (0x…).",
    ),
    chain: str | None = typer.Option(
        None,
        "--chain",
        help="Alkahest chain name from [chains.<name>] config.",
    ),
    escrow_address: str | None = typer.Option(
        None,
        "--escrow-address",
        help="Alkahest escrow contract; resolved from the chain config when omitted.",
    ),
    description: str | None = typer.Option(None, "--description"),
    openapi_url: str | None = typer.Option(None, "--openapi-url"),
    base_url: str | None = typer.Option(
        None,
        "--base-url",
        help="Base URL of the token-gated service.",
    ),
    paused: bool = typer.Option(False, "--paused"),
    storefront_url: str | None = typer.Option(
        None, "--storefront-url", "-a", help=_STOREFRONT_URL_HELP
    ),
) -> None:
    """Create + publish a listing backed by a quota resource.

    Pass the Alkahest rate, token, and chain together to publish an escrow
    option. Omit all three to publish configured settlement clauses, such as
    Arkhai payments, without requiring an EVM chain. The running storefront
    creates the listing; the command signs as the storefront's own principal,
    from the configuration and the file its ``[identity] credential_file`` names.
    """
    # Imported only once ``--config`` has run: the storefront's settings
    # resolve when its config module is first imported.
    from apicredits_storefront.utils.config import (
        CHAINS,
        chain_address_books,
        resolve_identity_signer,
    )

    legacy_requested = any(
        value is not None for value in (price_per_token, token, chain)
    )
    if escrow_address is not None and not legacy_requested:
        typer.echo(
            "--escrow-address requires the Alkahest rate, token, and chain.", err=True
        )
        raise typer.Exit(code=2)
    accepted_escrows: list[dict[str, Any]] = []
    if legacy_requested:
        if price_per_token is None or token is None or chain is None:
            typer.echo(
                "Alkahest publication requires --price-per-token, --token, and --chain together.",
                err=True,
            )
            raise typer.Exit(code=2)
        if not price_per_token.strip().isdigit():
            typer.echo("--price-per-token must be a base-unit integer", err=True)
            raise typer.Exit(code=2)

        resolved_escrow = escrow_address
        if not resolved_escrow:
            if chain not in CHAINS:
                typer.echo(f"chain {chain!r} is not configured", err=True)
                raise typer.Exit(code=2)
            try:
                address_book = chain_address_books()[chain]
            except ValueError as exc:
                typer.echo(str(exc), err=True)
                raise typer.Exit(code=2) from exc
            resolved_escrow = get_erc20_escrow_obligation_default(
                chain, config_path=address_book
            )
        accepted_escrows = [
            {
                "chain_name": chain,
                "escrow_address": resolved_escrow.lower(),
                "literal_fields": {"token": token},
                "rates": [
                    {"field": "amount", "per": "token", "value": price_per_token}
                ],
            }
        ]

    signer = resolve_identity_signer()
    url = _storefront_url(storefront_url)
    request = {
        "resource_id": resource_id,
        "service_name": service_name,
        "accepted_escrows": accepted_escrows,
        "description": description,
        "openapi_url": openapi_url,
        "base_url": base_url,
        "paused": paused,
    }
    try:
        with _open_storefront(url, signer) as client:
            result = SyncApiCreditListingClient(client).publish_from_quota(request)
    except (StorefrontClientError, httpx.HTTPError) as exc:
        raise _refused(url, exc) from exc
    typer.echo(json.dumps(result.model_dump(mode="json"), indent=2))


@app.command("listings")
def listings_cmd(
    status: str | None = typer.Option(None, "--status"),
    limit: int = typer.Option(50, "--limit"),
    storefront_url: str | None = typer.Option(
        None, "--storefront-url", "-a", help=_STOREFRONT_URL_HELP
    ),
) -> None:
    """List the running storefront's local listings."""
    url = _storefront_url(storefront_url)
    try:
        # The listing route is public, so the read needs no credential.
        with _open_storefront(url, None) as client:
            page = SyncApiCreditListingClient(client).list_listings(
                status=status, limit=limit
            )
    except (StorefrontClientError, httpx.HTTPError) as exc:
        raise _refused(url, exc) from exc
    typer.echo(json.dumps(dataclasses.asdict(page), indent=2, default=str))


def payments_section() -> Any:
    """The storefront's ``[Settlement.arkhai_payments]`` section, read from the
    configuration ``serve`` reads, or ``None`` when it configures none.

    A configuration that cannot be read raises ``ValueError``.
    """
    # Imported only once ``--config`` has run: the storefront's settings
    # resolve when its config module is first imported.
    from apicredits_storefront.utils.config import settlement_config_mapping

    return settlement_config_mapping().get("arkhai_payments")


def payments_transport() -> httpx.BaseTransport | None:
    """The transport the check reaches the payments service through; ``None``
    gives the payments client its own."""
    return None


@app.command("check-payments")
def check_payments_cmd(
    account: str = typer.Option(
        ...,
        "--account",
        help="The payments account whose balance is read, normally the seller's "
        "payee account: the service answers only for the credential's own account.",
    ),
) -> None:
    """Read one account's balance with the storefront's payments configuration.

    Prints one JSON outcome, which never carries the credential, and exits 1
    naming the failing step: configuration, credential, transport, or the
    service's refusal. Starts no server, opens no database, and contacts
    nothing but the payments service.
    """
    try:
        outcome = check_configured_payments_access(
            payments_section, account, transport=payments_transport()
        )
    except ValueError as exc:
        raise typer.BadParameter("not a payments account id", param_hint="--account") from exc
    typer.echo(outcome.json_line())
    if not outcome.ok:
        raise typer.Exit(code=1)


def dispute_preferences() -> DisputeConfig:
    """The storefront's dispute preferences and credentials, read from the
    configuration ``serve`` reads, its secret overlay included.

    A configuration that cannot be read raises ``ValueError``.
    """
    # Imported only once ``--config`` has run: the storefront's settings
    # resolve when its config module is first imported.
    from apicredits_storefront.utils.config import settings

    return dispute_config(settings.as_dict(), role="seller")


def dispute_credentials() -> list[DisputeCredential]:
    """The storefront's ``[[DisputeCredential]]`` entries."""
    return list(dispute_preferences().credentials)


def registry_client() -> Any:
    """The client publication reads the storefront's registries through, signed as
    the storefront. A configuration it cannot be built from raises ``ValueError``."""
    # Imported only where a registry is read: publication's module loads the
    # storefront's listing code.
    from apicredits_storefront.services.publication_service import build_registry_client
    # Imported when the command runs, as ``dispute_preferences`` imports the settings.
    from apicredits_storefront.utils.config import resolve_identity_signer

    try:
        return build_registry_client(resolve_identity_signer())
    except RuntimeError as exc:
        # What the storefront's own readers raise for a principal or a registry
        # pin they cannot read, which refuses its startup.
        raise ValueError("the storefront's identity or registries cannot be read") from exc


async def offered_dispute_entry(authority: DisputeAuthority) -> DisputeEntry | None:
    """The entry the storefront's options under ``authority`` take. Without
    ``enable_registry_discovery`` it publishes to no registry and reads none."""
    # Imported when the command runs, as ``dispute_preferences`` imports them.
    from apicredits_storefront.utils.config import settings

    return await offered_entry(
        dispute_preferences(), authority,
        registry_client if settings.enable_registry_discovery else None,
    )


def mediation_transport() -> httpx.AsyncBaseTransport | None:
    """The transport the check reaches the authority through; ``None`` gives
    the mediation client its own."""
    return None


@app.command("check-mediation")
def check_mediation_cmd(
    origin: str = typer.Option(
        ...,
        "--origin",
        help="The dispute authority's origin, as the storefront's dispute "
        "credential for it names it.",
    ),
) -> None:
    """Check the storefront's access to a dispute authority, and which of its rule
    systems a case under the storefront's options takes.

    Prints one JSON outcome, which never carries a credential, and exits 1
    naming the failing step: configuration, credential, transport, the
    authority's refusal, registry, or rule_system. Reads the authority's
    respondent listing with the storefront's own credential, where any listing
    is access, then its public description. The rule system is the one the
    storefront's [[Dispute]] entry names or, without an entry of its own, the
    one its registries recommend, which it reads as the storefront does at
    startup. Fails at rule_system where the authority does not hold the name.
    Starts no server, opens no database, changes nothing, and contacts nothing
    but the authority and, where no entry of its own settles it, the registries.
    """
    try:
        outcome = check_configured_mediation_access(
            dispute_credentials, offered_dispute_entry, origin,
            transport=mediation_transport(),
        )
    except ValueError as exc:
        raise typer.BadParameter("not an authority origin", param_hint="--origin") from exc
    typer.echo(outcome.json_line())
    if not outcome.ok:
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
