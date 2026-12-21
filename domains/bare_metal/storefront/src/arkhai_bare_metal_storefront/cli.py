"""Command-line entry point for the bare-metal storefront."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from typing import Any

import httpx
import typer
from core_storefront.connection.checks import (
    CONFIGURATION,
    INPUT_NOT_GIVEN,
    NOT_APPLICABLE,
    CheckName,
    CheckOperation,
    CheckResult,
    access_result,
    combined_result,
    run_storefront_checks,
)
from core_storefront.connection.endpoint import endpoint_check
from core_storefront.connection.registry_write import (
    check_registry_write,
    seller_registry_clients,
)
from market_arkhai_mediation.access_check import check_configured_mediation_access
from market_arkhai_mediation.contract import INTERFACE as MEDIATION_INTERFACE
from market_arkhai_payments import ArkhaiPaymentsConfig, check_configured_payments_access
from market_arkhai_payments.models import AccountId
from market_contact_exchange_storefront import IntroductionPayloadsDeletedError
from market_deal_lifecycle.configuration import dispute_config
from pydantic import ValidationError
from storefront_client import StorefrontClientError, SyncStorefrontClient
from storefront_client.models import HealthResponse

from .admin_cli import refuse_in_operator_mode, reporting_failures, storefront_url
from .administrator_cli import administrator_app, status
from .config import (
    BareMetalConfigurationError,
    BareMetalStorefrontSettings,
    load_storefront_settings,
)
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


def registry_transport() -> httpx.BaseTransport | None:
    """The transport ``check`` reaches each registry through; ``None`` gives
    the registry client its own."""
    return None


def storefront_transport() -> httpx.BaseTransport | None:
    """The transport ``check`` reaches the storefront's endpoint through;
    ``None`` gives the storefront client its own."""
    return None


def mediation_transport() -> httpx.AsyncBaseTransport | None:
    """The transport ``check`` reaches each dispute authority through; ``None``
    gives the mediation client its own."""
    return None


def _takes_payments(section: Any) -> bool:
    """Whether ``[Settlement.arkhai_payments]`` is configured and enabled. A
    section that does not validate is taken as configured, so the Payments
    check runs and reports it."""
    if section is None:
        return False
    try:
        return ArkhaiPaymentsConfig.model_validate(section).enabled
    except ValidationError:
        return True


def _payments_check(account: str | None) -> CheckOperation:
    def run() -> CheckResult:
        if account is None:
            return CheckResult.not_run(
                "payments", INPUT_NOT_GIVEN,
                "pass --account, the payee account the storefront's Arkhai payments "
                "options name",
            )
        return access_result(
            "payments",
            check_configured_payments_access(
                payments_section, account, transport=payments_transport()
            ),
        )

    return run


def _mediation_check(settings: BareMetalStorefrontSettings) -> CheckOperation:
    """The Mediation access check at each origin an ``arkhai.mediation.v1``
    dispute credential names, read as ``serve`` reads them."""

    def run() -> CheckResult:
        try:
            credentials = dispute_config(settings.model_dump(), role="seller").credentials
        except ValueError:
            return CheckResult.failed(
                "mediation", CONFIGURATION,
                "the storefront's [[DisputeCredential]] entries cannot be read: correct them",
            )
        origins = list(
            dict.fromkeys(
                credential.origin
                for credential in credentials
                if credential.interface == MEDIATION_INTERFACE
            )
        )
        if not origins:
            return CheckResult.failed(
                "mediation", CONFIGURATION,
                f"no {MEDIATION_INTERFACE} [[DisputeCredential]] is configured: configure the "
                "credential of the storefront's dispute authority",
            )
        return combined_result(
            "mediation",
            [
                access_result(
                    "mediation",
                    check_configured_mediation_access(
                        lambda: credentials, origin, transport=mediation_transport()
                    ),
                )
                for origin in origins
            ],
        )

    return run


def _registry_write_check(settings: BareMetalStorefrontSettings) -> CheckOperation:
    def run() -> CheckResult:
        try:
            keys = settings.registry_auth()
            authorities = settings.registry_authorities()
            signer = settings.signer() if keys else None
        except (KeyError, TypeError, ValueError, OSError):
            # The credential loader refuses a missing or unreadable file as a
            # ValueError; an OSError from any other read is configuration too. No
            # refusal's text is reported, which may quote a value.
            return CheckResult.failed(
                "registry_write", CONFIGURATION,
                "correct [registry] and [Identity] in the storefront's configuration, "
                "and make the credential file it names readable here",
            )
        if signer is None:
            return CheckResult.not_run("registry_write", NOT_APPLICABLE)
        return check_registry_write(
            keys,
            authorities,
            client=seller_registry_clients(signer, transport=registry_transport()),
        )

    return run


def _endpoint_check(url: str) -> CheckOperation:
    def read_health() -> HealthResponse:
        with SyncStorefrontClient(url, transport=storefront_transport()) as client:
            return client.get_health()

    return endpoint_check(url, read_health, errors=(StorefrontClientError,))


def check_operations(
    settings: BareMetalStorefrontSettings, *, account: str | None, storefront_url_option: str | None
) -> dict[CheckName, CheckOperation]:
    """The checks this storefront's ``check`` supplies. Its settlement preflight
    is not among them: it reads the runtime's settlement composition over its
    database, which ``check`` does not open."""
    return {
        "payments": _payments_check(account),
        "mediation": _mediation_check(settings),
        "registry_write": _registry_write_check(settings),
        "endpoint": _endpoint_check(storefront_url(storefront_url_option, settings.base_url)),
    }


@app.command("check")
def check_cmd(
    account: str | None = typer.Option(
        None,
        "--account",
        help="The seller's payee account, whose balance the Payments check reads: "
        "the service answers only for the credential's own account.",
    ),
    storefront_url_option: str | None = typer.Option(
        None,
        "--storefront-url",
        "-a",
        help="Storefront base URL whose endpoint is checked; defaults to the "
        "configured base_url.",
    ),
) -> None:
    """Check the storefront's readiness from its configuration, writing nothing.

    Runs the Payments and Mediation access checks, the registry write-key check
    of each [registry.auth] key and the endpoint's reachability, and prints one
    JSON document with every check and no secret: a check this command does not
    run, the settlement preflight among them, or that does not apply, is
    not_run. The Payments and Mediation checks do not apply to a storefront
    connected for introductions, or unconnected and taking no Arkhai payments; a
    paid connection taking none fails them as configuration. The payout check
    applies only to a paid connection. Exits 1 on any failed check, having
    printed every one. Nothing is written: no file, listing or storefront state,
    and at a registry only the replay record its admission keeps of the signed
    check.
    """
    if account is not None:
        try:
            AccountId.model_validate(account)
        except ValidationError as exc:
            raise typer.BadParameter("not a payments account id", param_hint="--account") from exc
    try:
        settings = load_storefront_settings()
    except BareMetalConfigurationError as exc:
        raise typer.BadParameter(str(exc)) from exc
    run = run_storefront_checks(
        check_operations(settings, account=account, storefront_url_option=storefront_url_option),
        installed=settings.storefrontconnection.installed,
        takes_payments=_takes_payments(settings.settlement.get("arkhai_payments")),
    )
    typer.echo(json.dumps(run.document(), indent=2))
    if run.failed:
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
