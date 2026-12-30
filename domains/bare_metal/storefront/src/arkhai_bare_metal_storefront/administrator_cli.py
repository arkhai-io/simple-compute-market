"""`bare-metal-storefront status` and `bare-metal-storefront administrator create-key`.

``status`` reads the storefront's signed system status through the
administrator client, which signs with the operator's credential where
``[Administrator.credential]`` names one: it is how an operator confirms that
the storefront admits a newly pinned key, and the one place the storefront's
report of configured principals it does not hold active reaches them.
``administrator create-key`` generates an operator's administrator key.
"""

from __future__ import annotations

import json

import typer
from bare_metal_storefront_client import BareMetalStorefrontClient
from core_storefront.administrator_key import (
    AdministratorKeyError,
    create_administrator_key,
    parse_credential_reference,
)
from core_storefront.administrator_output import (
    NOT_REPORTED,
    PIN_THE_PRINCIPAL,
    created_key_document,
    status_document,
)

from .admin_cli import reporting_failures, storefront_admin_client

administrator_app = typer.Typer(
    no_args_is_help=True, help="An operator's administrator key."
)


def status_client(explicit_url: str | None) -> BareMetalStorefrontClient:
    """The client ``status`` reads through: the administrator client."""
    return storefront_admin_client(explicit_url)


def status(
    storefront_url: str | None = typer.Option(
        None,
        "--storefront-url",
        "-a",
        help="Storefront base URL; defaults to the configured base_url.",
    ),
) -> None:
    """Read the storefront's signed system status as its administrator."""
    with reporting_failures(), status_client(storefront_url) as client:
        document = status_document(client.get_system_status_sync_without_preload_content().json())
    typer.echo(json.dumps(document, indent=2, sort_keys=True))
    if document["identity"] is None:
        typer.secho(NOT_REPORTED, err=True, fg=typer.colors.YELLOW)


@administrator_app.command("create-key")
def create_key(
    reference: str = typer.Option(
        ...,
        "--reference",
        help=(
            "Where to generate the key, <provider>:<locator>: "
            "secret_file.v1:<absolute path> or keyring.v1:<service>/<entry>."
        ),
    ),
) -> None:
    """Generate an Ed25519 administrator key, exclusively, at the reference, and
    print the principal to pin under an administrator subject of its own."""
    try:
        created = create_administrator_key(parse_credential_reference(reference))
    except AdministratorKeyError as exc:
        typer.secho(str(exc), err=True, fg=typer.colors.RED)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(created_key_document(created), indent=2, sort_keys=True))
    typer.secho(PIN_THE_PRINCIPAL, err=True)
