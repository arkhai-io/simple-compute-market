"""API-credits storefront admin CLI — `apicredits-storefront` console script.

Subcommands:
    serve      Run the storefront HTTP server in-process.
    listings   List the running storefront's local listings.
    check-payments
               Read one account's balance from the payments service with the
               storefront's own configuration, credential and trust.

``listings`` is a client of a running storefront: it builds none of the
storefront's services and opens no database, and neither does
``check-payments``, which contacts only the payments service. No command
creates a listing: the storefront derives its listings from its authority's
routes and its configured offers.
"""

from __future__ import annotations

import dataclasses
import json
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import httpx
import typer
from market_arkhai_payments import check_configured_payments_access
from market_identity import Signer, TrustedIdentitySet
from storefront_client import StorefrontClientError, SyncStorefrontClient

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
            page = client.list_listings(status=status, limit=limit)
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


if __name__ == "__main__":
    app()
