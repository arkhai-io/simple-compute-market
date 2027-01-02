"""Seller notice commands through the signed lifecycle API."""

from __future__ import annotations

import json

import typer
from bare_metal_storefront_client import BareMetalStorefrontClient

from .admin_cli import reporting_failures, storefront_admin_client

deals_app = typer.Typer(no_args_is_help=True)


def lifecycle_client(storefront_url: str | None) -> BareMetalStorefrontClient:
    """The administrator's client, which gives the seller's notice."""
    return storefront_admin_client(storefront_url)


@deals_app.command("preempt")
def preempt(
    negotiation_id: str,
    operation_key: str = typer.Option(..., "--operation-key", help="Keep this key and --at unchanged on retry."),
    at: int | None = typer.Option(None, "--at", min=0, help="Requested Unix second; the authority enforces notice."),
    storefront_url: str | None = typer.Option(None, "--storefront-url", "-a"),
) -> None:
    """Submit seller notice; only the authority's returned records establish an end."""
    with reporting_failures(), lifecycle_client(storefront_url) as client:
        result = client.lifecycle_notice_sync(negotiation_id, operation_key=operation_key, at=at)
    typer.echo(json.dumps(result.to_dict(), indent=2))
    if result.outcome.status == "rejected":
        raise typer.Exit(1)
