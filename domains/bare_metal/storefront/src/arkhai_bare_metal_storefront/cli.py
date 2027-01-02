"""Command-line entry point for the bare-metal storefront."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from typing import Any

import httpx
import typer
from market_arkhai_mediation.access_check import check_configured_mediation_access
from market_arkhai_payments import check_configured_payments_access
from market_contact_exchange_storefront import IntroductionPayloadsDeletedError
from market_deal_lifecycle.configuration import (
    DisputeConfig,
    DisputeCredential,
    DisputeEntry,
    dispute_config,
)
from market_deal_lifecycle.terms import DisputeAuthority
from market_storefront_kit.dispute_configuration import offered_entry

from .admin_cli import refuse_in_operator_mode, reporting_failures
from .administrator_cli import administrator_app, status
from .config import load_storefront_settings
from .config_migration import config_app
from .deals_cli import deals_app
from .pool_override_cli import pool_override_app
from .publication_cli import close_all_open_listings, run_publication_cycle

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


@app.command("publish")
def publish_cmd(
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
    storefront_url: str | None = typer.Option(
        None,
        "--storefront-url",
        "-a",
        help="Storefront base URL; defaults to the configured base_url.",
    ),
) -> None:
    """Run, or preview, one cycle of the running storefront's publication loop.

    The cycle runs in the storefront, through its administrator API, as the
    loop's timer runs it; the command opens no database. ``--abort-all``
    instead closes every open listing as its seller.
    """
    if abort_all and dry_run:
        raise typer.BadParameter("--abort-all cannot be combined with --dry-run")
    with reporting_failures():
        if abort_all:
            report: dict[str, object] = {"closed": close_all_open_listings(storefront_url)}
        else:
            report = run_publication_cycle(storefront_url, dry_run=dry_run)
    typer.echo(json.dumps(report, sort_keys=True))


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


def dispute_preferences() -> DisputeConfig:
    """The storefront's dispute preferences and credentials, read from the
    configuration files ``serve`` reads.

    A configuration that cannot be read raises ``ValueError``.
    """
    return dispute_config(load_storefront_settings().model_dump(), role="seller")


def dispute_credentials() -> list[DisputeCredential]:
    """The storefront's ``[[DisputeCredential]]`` entries."""
    return list(dispute_preferences().credentials)


def registry_client() -> Any:
    """The client publication reads the storefront's registries through, signed as
    the storefront. A configuration it cannot be built from raises ``ValueError``."""
    # Imported here so only a check that reads a registry loads publication, whose
    # module imports the storefront's database layer.
    from .publication_service import BareMetalRegistryConfiguration

    settings = load_storefront_settings()
    registries = BareMetalRegistryConfiguration(
        authorities=settings.registry_authorities(), auth=settings.registry_auth()
    )
    return registries.client_factory(settings.signer())()


async def offered_dispute_entry(authority: DisputeAuthority) -> DisputeEntry | None:
    """The entry the storefront's options under ``authority`` take."""
    return await offered_entry(dispute_preferences(), authority, registry_client)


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
