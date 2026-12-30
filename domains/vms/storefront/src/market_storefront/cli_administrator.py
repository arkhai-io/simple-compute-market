"""`market-storefront status` and `market-storefront administrator create-key`.

``status`` reads the storefront's signed system status through the
administrator client, which signs with the operator's credential where
``[Administrator.credential]`` names one: it is how an operator confirms that
the storefront admits a newly pinned key, and the one place the storefront's
report of configured principals it does not hold active reaches them.
``administrator create-key`` generates an operator's administrator key.
"""

from __future__ import annotations

import json
from typing import Any

import typer
from core_storefront.administrator_key import (
    AdministratorKeyError,
    create_administrator_key,
    parse_credential_reference,
)
from core_storefront.administrator_output import (
    NOT_REPORTED,
    PIN_THE_PRINCIPAL,
    created_key_document,
)
from vm_storefront_client import VmStorefrontClient
from vm_storefront_client.generated import IdentityReport

from .cli_common import (
    STOREFRONT_FAILURES,
    admin_client,
    resolve_storefront_url,
    storefront_failure_message,
)

administrator_app = typer.Typer(
    no_args_is_help=True, help="An operator's administrator key."
)


def status_client(base_url: str) -> VmStorefrontClient:
    """The client ``status`` reads through: the administrator client."""
    return admin_client(base_url)


def _sent_status(client: VmStorefrontClient) -> dict[str, Any]:
    """The status as the storefront sent it, once its client has verified it.

    ``identity`` is ``None`` only where the storefront left it out. The client's own
    class requires the field, so it could not tell a storefront that does not report
    from one whose report is malformed.
    """
    document = client.get_system_status_sync_without_preload_content().json()
    if "identity" not in document:
        return {**document, "identity": None}
    try:
        IdentityReport.model_validate(document["identity"])
    except ValueError as exc:
        raise ValueError(f"the status's identity field is malformed: {exc}") from exc
    return document


def status(
    storefront_url: str | None = typer.Option(
        None,
        "--storefront-url",
        "-a",
        help="Storefront base URL (default: base_url from storefront.toml).",
    ),
) -> None:
    """Read the storefront's signed system status as its administrator."""
    base_url = resolve_storefront_url(storefront_url, default_port=8001)
    try:
        with status_client(base_url) as client:
            document = _sent_status(client)
    except STOREFRONT_FAILURES as exc:
        typer.secho(storefront_failure_message(exc), err=True, fg=typer.colors.RED)
        raise typer.Exit(code=1) from exc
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
