"""Command-line entry point for the bare-metal storefront."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import httpx
import typer
from core_storefront.connection.checks import (
    CONFIGURATION,
    INPUT_NOT_GIVEN,
    NOT_APPLICABLE,
    PAID_CHECKS,
    CheckName,
    CheckOperation,
    CheckResult,
    access_result,
    combined_result,
    not_applicable_checks,
    run_storefront_checks,
)
from core_storefront.connection.endpoint import endpoint_check
from core_storefront.connection.inputs import (
    ConnectionInputError,
    check_connection_inputs,
    check_layer_files,
    configured_path_settings,
)
from core_storefront.connection.registry_write import (
    check_registry_write,
    seller_registry_clients,
)
from market_arkhai_mediation.access_check import (
    check_configured_mediation_access,
    check_each_mediation_access,
)
from market_arkhai_mediation.contract import INTERFACE as MEDIATION_INTERFACE
from market_arkhai_payments import ArkhaiPaymentsConfig, check_configured_payments_access
from market_arkhai_payments.models import AccountId
from market_config.explicit_layers import StorefrontLayerError, StorefrontLayers
from market_contact_exchange_storefront import IntroductionPayloadsDeletedError
from market_deal_lifecycle.configuration import (
    DisputeConfig,
    DisputeCredential,
    DisputeEntry,
    dispute_config,
)
from market_deal_lifecycle.terms import DisputeAuthority
from market_storefront_kit.dispute_configuration import offered_entry
from pydantic import ValidationError
from storefront_client import StorefrontClientError, SyncStorefrontClient

from .admin_cli import refuse_in_operator_mode, reporting_failures, storefront_url
from .administrator_cli import administrator_app, status
from .config import (
    BareMetalConfigurationError,
    BareMetalStorefrontSettings,
    load_storefront_settings,
    settings_source,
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


def payments_section(settings: BareMetalStorefrontSettings | None = None) -> Any:
    """The storefront's ``[Settlement.arkhai_payments]`` section, read from
    ``settings``, else from the configuration files ``serve`` reads, or ``None``
    when it configures none.

    A configuration that cannot be read raises ``ValueError``.
    """
    active = load_storefront_settings() if settings is None else settings
    return active.settlement.get("arkhai_payments")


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


def _payments_check(
    settings: BareMetalStorefrontSettings, account: str | None
) -> CheckOperation:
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
                lambda: payments_section(settings), account, transport=payments_transport()
            ),
        )

    return run


def _mediation_check(settings: BareMetalStorefrontSettings) -> CheckOperation:
    """The Mediation access check of each ``arkhai.mediation.v1`` dispute
    credential, read as ``serve`` reads them."""

    def run() -> CheckResult:
        try:
            credentials = dispute_config(settings.model_dump(), role="seller").credentials
        except ValueError:
            return CheckResult.failed(
                "mediation", CONFIGURATION,
                "the storefront's [[DisputeCredential]] entries cannot be read: correct them",
            )
        outcomes = check_each_mediation_access(credentials, transport=mediation_transport())
        if not outcomes:
            return CheckResult.failed(
                "mediation", CONFIGURATION,
                f"no {MEDIATION_INTERFACE} [[DisputeCredential]] is configured: configure the "
                "credential of the storefront's dispute authority",
            )
        return combined_result(
            "mediation", [access_result("mediation", outcome) for outcome in outcomes]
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


def _endpoint_check(url: str, *, named_by: str) -> CheckOperation:
    def read_health() -> Any:
        with SyncStorefrontClient(url, transport=storefront_transport()) as client:
            return client.get_health_body()

    return endpoint_check(read_health, named_by=named_by, errors=(StorefrontClientError,))


def _settlement_check(settings: BareMetalStorefrontSettings) -> CheckOperation:
    def run() -> CheckResult:
        # Imported here because the preflight reads the database: the other
        # commands load none of the storefront's database modules.
        from .settlement_preflight import settlement_preflight

        return settlement_preflight(settings)

    return run


#: The path-valued settings ``check`` reads: the address books the settlement
#: preflight reads, and, for the paid checks, the CA bundles the Payments and
#: Mediation checks read.
_ADDRESS_BOOKS = ("Settlement.alkahest.address_books.*",)
_PAID_BUNDLES = (
    "Settlement.arkhai_payments.ca_bundle_path",
    "DisputeCredential.*.ca_bundle_path",
)


def _path_settings(source: Any, excluded: tuple[CheckName, ...]) -> list[tuple[str, str]]:
    paid = not set(PAID_CHECKS) <= set(excluded)
    return configured_path_settings(
        source.as_dict(), _ADDRESS_BOOKS + (_PAID_BUNDLES if paid else ())
    )


def check_operations(
    settings: BareMetalStorefrontSettings, *, account: str | None, storefront_url_option: str | None
) -> dict[CheckName, CheckOperation]:
    """The checks this storefront's ``check`` supplies."""
    named_by = "--storefront-url" if storefront_url_option else "base_url"
    return {
        "payments": _payments_check(settings, account),
        "mediation": _mediation_check(settings),
        "settlement": _settlement_check(settings),
        "registry_write": _registry_write_check(settings),
        "endpoint": _endpoint_check(
            storefront_url(storefront_url_option, settings.base_url), named_by=named_by
        ),
    }


@app.command("check")
def check_cmd(
    config: Path = typer.Option(
        ..., "--config", help="The storefront's public configuration (.toml or .json)."
    ),
    secrets_file: Path = typer.Option(
        ..., "--secrets-file", help="The storefront's secret overlay (.toml)."
    ),
    credential_file: Path | None = typer.Option(
        None,
        "--credential-file",
        help="The storefront's credential (default: the configuration's "
        "[Identity] credential_file).",
    ),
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

    Reads the configuration `--config` and `--secrets-file` name, over the
    packaged defaults and the environment as the storefront merges them, and
    never the files under the configuration directory. Runs the Payments and
    Mediation access checks, the settlement preflight, the registry write-key
    check of each [registry.auth] key and the endpoint's reachability, and
    prints one JSON document with every check and no secret: a check this
    command does not run, or that does not apply, is not_run. The settlement
    preflight also reads the storefront's database at `db_path`, read-only. The
    Payments and Mediation checks do not apply to a storefront connected for
    introductions, or unconnected and taking no Arkhai payments; a paid
    connection taking none fails them as configuration. The payout check applies
    only to a paid connection. Exits 1 on any failed check, having printed every
    one, and 2, before any check, on an input it cannot read. Nothing is
    written: no file, listing, database or storefront state, and at a registry
    only the replay record its admission keeps of the signed check.
    """
    if account is not None:
        try:
            AccountId.model_validate(account)
        except ValidationError as exc:
            raise typer.BadParameter("not a payments account id", param_hint="--account") from exc
    try:
        check_layer_files(config=config, secrets_file=secrets_file)
        source = settings_source(StorefrontLayers(public=(config,), overlay=secrets_file))
        if credential_file is not None:
            source.set("identity.credential_file", str(credential_file))
        settings = load_storefront_settings(source)
        takes_payments = _takes_payments(settings.settlement.get("arkhai_payments"))
        excluded = not_applicable_checks(
            settings.storefrontconnection.installed, takes_payments=takes_payments
        )
        credential = settings.identity.credential_file
        check_connection_inputs(
            config=config,
            secrets_file=secrets_file,
            credential=None if not credential else Path(credential),
            path_settings=_path_settings(source, excluded),
            read_only=True,
        )
    except (ConnectionInputError, BareMetalConfigurationError, StorefrontLayerError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    except Exception:
        # A value of the wrong type surfaces as whatever its reader raises, and
        # that text, or a traceback, may quote it.
        raise typer.BadParameter(
            "the configuration `--config` and `--secrets-file` name cannot be read"
        ) from None
    run = run_storefront_checks(
        check_operations(settings, account=account, storefront_url_option=storefront_url_option),
        installed=settings.storefrontconnection.installed,
        takes_payments=takes_payments,
    )
    typer.echo(json.dumps(run.document(), indent=2))
    if run.failed:
        raise typer.Exit(code=1)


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
