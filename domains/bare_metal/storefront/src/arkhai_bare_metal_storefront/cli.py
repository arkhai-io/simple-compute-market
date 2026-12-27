"""Command-line entry point for the bare-metal storefront."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from typing import Any

import httpx
import typer
from market_arkhai_payments import check_configured_payments_access
from market_contact_exchange_storefront import IntroductionPayloadsDeletedError

from .admin_cli import refuse_in_operator_mode, reporting_failures
from .administrator_cli import administrator_app, status
from .config import load_storefront_settings
from .config_migration import config_app
from .deals_cli import deals_app
from .pool_override_cli import pool_override_app
from .publication_cli import (
    approve_publication,
    close_all_open_listings,
    list_publication_approvals,
    reporting_refusals,
    run_publication_cycle,
)

app = typer.Typer(no_args_is_help=True)
app.add_typer(deals_app, name="deals", help="Submit seller notice under the accepted Agreement.")
app.add_typer(config_app, name="config", help="Migrate public seller configuration.")
app.add_typer(
    pool_override_app,
    name="pool-override",
    help="Read and replace the storefront's own per-pool terms over its admin API.",
)
app.add_typer(
    administrator_app,
    name="administrator",
    help="Create an operator's administrator key.",
)
app.command("status")(status)

#: The seller command re-delivering an introduction, as its refusal names it.
REDELIVER_COMMAND = "bare-metal-storefront redeliver-introduction"


def _version_callback(value: bool) -> None:
    if not value:
        return
    try:
        installed_version = version("arkhai-bare-metal-storefront")
    except PackageNotFoundError:
        installed_version = "unknown (not installed)"
    typer.echo(f"bare-metal-storefront version {installed_version}")
    raise typer.Exit()


@app.callback()
def main(
    version_flag: bool = typer.Option(
        None,
        "--version",
        "-v",
        callback=_version_callback,
        is_eager=True,
        help="Show version and exit.",
    ),
) -> None:
    """Operate the seller-side bare-metal storefront."""


@dataclass(frozen=True)
class ServeProcess:
    """What ``serve`` runs: given as the command line's context object, it
    replaces the storefront's HTTP process, which runs when none is given."""

    run: Callable[..., None]


@app.command("serve")
def serve_cmd(
    context: typer.Context,
    host: str = typer.Option("0.0.0.0", "--host", help="Bind interface."),
    port: int | None = typer.Option(
        None, "--port", help="Bind port; defaults to the configured port."
    ),
    root_path: str = typer.Option("", "--root-path", help="ASGI root path."),
) -> None:
    """Run the storefront HTTP process."""
    process = context.find_object(ServeProcess)
    if process is None:
        # Importing the server composes the application; only serve needs it.
        from .server import run_serve

        process = ServeProcess(run=run_serve)
    process.run(host=host, port=port, root_path=root_path)


publish_app = typer.Typer()
app.add_typer(publish_app, name="publish")

_STOREFRONT_URL = typer.Option(
    None,
    "--storefront-url",
    "-a",
    help="Storefront base URL; defaults to the configured base_url.",
)


@publish_app.callback(invoke_without_command=True)
def publish_cmd(
    context: typer.Context,
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Report what one publication cycle would do, and do none of it.",
    ),
    abort_all: bool = typer.Option(
        False,
        "--abort-all",
        help=(
            "Close every open listing as the seller. Reconciliation does not "
            "reopen a listing its seller closed; resume one to re-list it."
        ),
    ),
    storefront_url: str | None = _STOREFRONT_URL,
) -> None:
    """Run, or preview, one cycle of the running storefront's publication loop.

    The cycle runs in the storefront, through its administrator API, as the
    loop's timer runs it; the command opens no database. ``--abort-all``
    instead closes every open listing as its seller.
    """
    context.obj = storefront_url
    if context.invoked_subcommand is not None:
        if dry_run or abort_all:
            raise typer.BadParameter(
                "--dry-run and --abort-all do not apply to "
                f"`publish {context.invoked_subcommand}`"
            )
        return
    if abort_all and dry_run:
        raise typer.BadParameter("--abort-all cannot be combined with --dry-run")
    with reporting_failures():
        if abort_all:
            report: dict[str, object] = {"closed": close_all_open_listings(storefront_url)}
        else:
            report = run_publication_cycle(storefront_url, dry_run=dry_run)
    typer.echo(json.dumps(report, sort_keys=True))


@publish_app.command("approve")
def publish_approve_cmd(
    context: typer.Context,
    derivation_key: str = typer.Argument(
        ..., help="The candidate's derivation key, as a preview reports it."
    ),
    terms: str = typer.Option(
        ...,
        "--terms",
        help="The terms digest being approved: sha256: and 64 hex digits.",
    ),
    epoch: int = typer.Option(
        ...,
        "--epoch",
        min=0,
        help="The withdrawal epoch previewed with those terms.",
    ),
    storefront_url: str | None = _STOREFRONT_URL,
) -> None:
    """Approve a candidate's current terms, so publication may offer them."""
    with reporting_failures(), reporting_refusals():
        approved = approve_publication(
            storefront_url or context.obj, derivation_key, terms, epoch
        )
    typer.echo(json.dumps(approved.model_dump(mode="json"), sort_keys=True))


@publish_app.command("approvals")
def publish_approvals_cmd(
    context: typer.Context,
    storefront_url: str | None = _STOREFRONT_URL,
) -> None:
    """List each site's approvals and the candidates awaiting or held."""
    with reporting_failures(), reporting_refusals():
        listed = list_publication_approvals(storefront_url or context.obj)
    typer.echo(json.dumps(listed, sort_keys=True))


def payments_section() -> Any:
    """The storefront's ``[Settlement.arkhai_payments]`` section, read from the
    configuration files ``serve`` reads, or ``None`` when it configures none.

    A configuration that cannot be read raises ``ValueError``.
    """
    return load_storefront_settings().settlement.get("arkhai_payments")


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


@app.command("redeliver-introduction")
def redeliver_introduction_cmd(
    obligation_ref: str = typer.Option(
        ...,
        "--obligation-ref",
        help="The deal whose revealed introduction should be sent again.",
    ),
) -> None:
    """Send an already-revealed introduction to this operator's sinks again."""

    import asyncio

    # Imported here so only this command composes the storefront's runtime and
    # database; ``publish`` and the other administrator commands load neither.
    from .runtime import build_runtime_from_configuration

    # First, so operator mode is refused before the runtime opens the database.
    refuse_in_operator_mode(REDELIVER_COMMAND)
    runtime = build_runtime_from_configuration()
    delivery = runtime.introduction_delivery
    if delivery is None:
        raise typer.BadParameter("no delivery sinks are configured")
    try:
        outcomes = delivery.redeliver(
            *asyncio.run(runtime.contact_exchange.seller_view(obligation_ref))
        )
    except IntroductionPayloadsDeletedError as exc:
        # Nothing was sent: the payloads are gone, and no sink was contacted.
        typer.echo(
            json.dumps(
                {
                    "obligation_ref": obligation_ref,
                    "delivered": False,
                    "payloads_deleted_at": exc.payloads_deleted_at,
                },
                sort_keys=True,
            ),
            err=True,
        )
        raise typer.Exit(code=1) from exc
    typer.echo(
        json.dumps(
            [
                {
                    "sink": outcome.sink,
                    "delivered": outcome.delivered,
                    "detail": outcome.describe(),
                }
                for outcome in outcomes
            ],
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    app()
