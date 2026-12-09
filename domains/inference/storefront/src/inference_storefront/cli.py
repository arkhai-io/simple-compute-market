"""Inference storefront admin CLI — the `inference-storefront` console script.

``listings`` is a client of a running storefront: it builds none of the
storefront's services and opens no database. No command creates a listing: the
storefront derives its listings from its authority's routes and its configured
offers.
"""

from __future__ import annotations

import dataclasses
import json
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import httpx
import typer
from market_config.config_loader import set_user_config_path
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
    from inference_storefront.utils.config import BASE_URL_OVERRIDE, settings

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
            __version__ = version("arkhai-inference-storefront")
        except PackageNotFoundError:
            __version__ = "unknown (not installed)"
        typer.echo(f"inference-storefront version {__version__}")
        raise typer.Exit()


def _config_path_callback(value: str | None) -> str | None:
    if value:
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
    """inference-storefront — seller-side admin CLI for the inference domain."""


@app.command("serve")
def serve_cmd(
    host: str = typer.Option("0.0.0.0", "--host", help="Bind interface."),
    port: int | None = typer.Option(None, "--port", help="Override port from config."),
) -> None:
    """Run the storefront HTTP server (uvicorn, foreground)."""
    # Imported only once ``--config`` has run: the storefront's settings
    # resolve when its config module is first imported.
    from inference_storefront.server import run_serve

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


if __name__ == "__main__":
    app()
